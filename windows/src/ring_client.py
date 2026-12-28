# Derived from LightSmart-Signal. See LICENSE.
"""Ring24 Codex integration. Explicit opt-in, one selected device per Windows user."""
from contextlib import closing
import hashlib
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import uuid

# Reuse the exact choice-card parser and task state machine from the single-light plugin.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from client import HOSTS, Settings
import device
import events
import task_details as cards

STATES = {"working": "1", "waiting": "2", "done": "3", "interrupted": "4"}
LEASE_REFRESH, FINISH, IDLE = 30, 15, 1800
HOST_LIMIT, SEND_INTERVAL = 4, 2.5
DATA = device.STATE / "ring-data"
ROUTE = "devices/{}/signal-tasks"


class SourceLimit(RuntimeError):
    """All four computers already have a lease on this ring."""


class RateLimit(RuntimeError):
    """Account-level rate limit. Do not release the local session."""


def wire(packet):
    return json.dumps(packet, ensure_ascii=False, separators=(',', ':')).encode('utf8')


def post_snapshot(settings, path, packet, *, revision=None):
    # 只识别服务端的固定错误标识，不输出正文或请求头。
    # 离开旧灯只释放本机租约。加入和续报都要重新核对当前选灯授权。
    if packet.get("online") is not False:
        device.authorize((settings.region, settings.key, settings.device, "LS-SG02"))
    if any('detail' in item for item in packet['tasks']):
        if not revision or cards.revision(target(settings)) != revision:
            raise ValueError('Task preference changed')
        if not cards.supported(settings.region):
            packet = dict(packet, tasks=[dict(id=t['id'], state=t['state']) for t in packet['tasks']])
        elif cards.revision(target(settings)) != revision:
            raise ValueError('Task preference changed')
    conn = HTTPSConnection(HOSTS[settings.region], timeout=1.8)
    try:
        conn.request("POST", "/api/v1/"+path, wire(packet),
                     {"Authorization": "Bearer "+settings.key, "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status == 422 and any('detail' in t for t in packet['tasks']):
            error = json.loads(response.read(512))
            if isinstance(error, dict) and error.get('error') == 'Invalid signal task detail':
                # 只有明确拒收详情才允许原序号降为纯灯态。超时和不确定结果不重发。
                conn.close()
                plain = [dict(id=t['id'], state=t['state']) for t in packet['tasks']]
                return post_snapshot(settings, path, dict(packet, tasks=plain))
        if response.status == 429:
            try:
                error = json.loads(response.read(512))
            except ValueError:
                error = None
            if isinstance(error, dict) and error.get("error") == "Signal source limit reached":
                raise SourceLimit()
            raise RateLimit()
        if response.status != 200:
            if 'taskDisplay' in packet:raise device.Problem("http_"+str(response.status))
            raise RuntimeError("Unexpected ring response")
        return json.loads(response.read(8192))
    finally:
        conn.close()


def validate_range(start, count):
    if (type(start) is not int or type(count) is not int or
            not 1 <= start <= 24 or not 1 <= count <= 24 or
            (count < 24 and start + count > 25)):
        raise ValueError("Expected 1..24 or a fixed non-wrapping interval.")
    return start, count


def valid_reply(obj):
    return (isinstance(obj, dict) and type(obj.get("ringVersion")) is int and
            obj["ringVersion"] == 1 and isinstance(obj.get("slots"), str)
            and bool(re.fullmatch(r"[0-4]{24}", obj["slots"])))


def membership(obj):
    if (not valid_reply(obj) or obj.get("maxSources") != HOST_LIMIT or
            type(obj.get("activeSources")) is not int or not 0 <= obj["activeSources"] <= HOST_LIMIT):
        raise ValueError("Missing Ring24 computer support")
    return obj["activeSources"]


def assigned_range(obj):
    hosts = membership(obj)
    part = obj.get("range")
    if not hosts or not isinstance(part, dict) or part.get("mode") not in ("auto", "manual"):
        raise ValueError("Invalid computer allocation")
    start, count = validate_range(part.get("start"), part.get("count"))
    if start + count > 25 or (part["mode"] == "auto" and (count != 24 // hosts or (start-1) % count)):
        raise ValueError("Invalid computer allocation")
    return {"start":start, "count":count, "mode":part["mode"]}


def target(settings):
    return events.fingerprint(settings.region + settings.device)


def load_settings():
    cfg=device.load(allow_ring=True)
    if len(cfg)<4:
        raise ValueError("No ring")
    return Settings(cfg[0],cfg[2],cfg[1])


def database(directory=DATA):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "tasks.sqlite", timeout=1.8)
    db.execute("PRAGMA foreign_keys=ON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        cards.prepare(db)
        db.execute("""CREATE TABLE IF NOT EXISTS local_ring(
            rowid INTEGER PRIMARY KEY CHECK(rowid=1), lamp TEXT, source TEXT, start INTEGER,
            count INTEGER, seq INTEGER, sent TEXT, updated REAL, ack TEXT, last_event REAL,
            enabled INTEGER NOT NULL DEFAULT 0)""")
        if "enabled" not in {r[1] for r in db.execute("PRAGMA table_info(local_ring)")}:
            # Earlier previews sent only while busy. Require an explicit login before staying online.
            db.execute("ALTER TABLE local_ring ADD COLUMN enabled INTEGER NOT NULL DEFAULT 0")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='retained'").fetchone():
            db.execute("""CREATE TABLE retained(lamp TEXT, session TEXT, turn TEXT, stamp REAL,
                PRIMARY KEY(lamp,session))""")
            # 仅接续仍在线的旧版所选灯。每个会话只取最近主轮，不回放整天的历史。
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone():
                now = time.time()
                db.execute("""INSERT INTO retained
                    SELECT lamp,session,turn,stamp FROM (
                        SELECT t.*,row_number() OVER (PARTITION BY t.session ORDER BY t.stamp DESC,t.rowid DESC) AS n
                        FROM tasks t JOIN local_ring r USING(lamp)
                        WHERE r.enabled=1 AND r.updated>=? AND t.stamp>=? AND t.phase IN ('working','done','interrupted'))
                    WHERE n=1 AND phase='done' ORDER BY stamp DESC LIMIT 24""", (now-90, now-IDLE))
    return db


def configure(db, lamp, start=1, count=24):
    validate_range(start, count)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT lamp FROM local_ring").fetchone()
        if row and row[0] == lamp:
            db.execute("UPDATE local_ring SET start=?,count=?,enabled=1,sent=NULL,ack=NULL", (start,count))
        else:
            events.prepare(db, lamp, time.time())
            for name in ("questions", "tasks", "retained", "lights", "local_ring"):
                db.execute("DELETE FROM " + name)
            db.execute("INSERT INTO local_ring VALUES(1,?,?,?,?,0,NULL,0,NULL,0,1)",
                       (lamp, uuid.uuid4().hex, start, count))


def relevant(event):
    return isinstance(event, dict) and (events.relevant(event) or cards.plan_event(event))


def accept(db, event, now):
    if not relevant(event):
        return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT lamp FROM local_ring WHERE enabled=1").fetchone()
        if not row:
            return False
        if cards.plan_event(event):
            if not all(isinstance(event.get(k), str) and event[k] for k in ('session_id','turn_id')):
                return False
            key = row[0], events.fingerprint(event['session_id']), events.fingerprint(event['turn_id'])
            if not cards.plan(event) or not db.execute("""UPDATE tasks SET stamp=? WHERE lamp=? AND session=?
                    AND turn=? AND phase='working'""", (now, *key)).rowcount:
                return False
            change = 'plan'
        else:
            change = events.transition(db, event, row[0], now)
        if not change:
            return False
        try:
            cards.collect(db, event, row[0], now, change)
        except (OSError, ValueError, sqlite3.Error, AttributeError):
            # 无法保护文字时仍须更新灯态，尤其不能保留已答题干。
            db.execute('DELETE FROM task_cards WHERE lamp=? AND session=?',
                       (row[0], events.fingerprint(event['session_id'])))
        name = event["hook_event_name"]
        if not event.get("agent_id") and name != "SessionEnd" and not (
                name == "UserPromptSubmit" and change == "choice"):
            session = events.fingerprint(event["session_id"])
            turn = events.fingerprint(event["turn_id"])
            if name == "Stop":
                db.execute("INSERT OR REPLACE INTO retained VALUES(?,?,?,?)", (row[0], session, turn, now))
                db.execute("""DELETE FROM retained WHERE rowid IN
                    (SELECT rowid FROM retained ORDER BY stamp DESC,rowid DESC LIMIT -1 OFFSET 24)""")
            else:
                # 同一对话新一轮接替旧结果；其他对话的完成灯不受影响。
                db.execute("DELETE FROM retained WHERE lamp=? AND session=? AND turn<>?", (row[0], session, turn))
        db.execute("UPDATE local_ring SET last_event=?", (now,))
        return change


def task_key(source, session, turn):
    return hashlib.sha256(f"{source}/{session}/{turn}".encode()).hexdigest()[:32]


def tasks_for(db, lamp, source, now, vault=None):
    """Keep active turn IDs stable. A question from a helper in the same turn shares its slot."""
    rows = db.execute("""SELECT t.session,t.turn,t.phase,t.stamp,
        EXISTS(SELECT 1 FROM questions q WHERE q.lamp=t.lamp AND q.session=t.session
        AND q.turn=t.turn AND q.answered=0) AS waiting
        FROM tasks t WHERE t.lamp=? AND t.stamp>=? ORDER BY t.rowid""", (lamp, now-events.MAX_AGE))
    active, ended, keys = [], [], {}
    for session, turn, state, stamp, waiting in rows:
        if waiting:
            state = "waiting"
        elif state == "working" and stamp < now - IDLE:
            continue
        if state not in STATES:
            continue
        task_id = task_key(source, session, turn)
        keys[task_id] = (lamp, session, turn)
        item = {"id": task_id, "state": state}
        if state in ("working", "waiting"):
            active.append(item)
        elif state == "interrupted" and stamp > now - FINISH:
            ended.append((stamp, item))
    # 完成灯与用于事件去重的 24 小时历史分开。后台续租不修改完成时间。
    for session, turn, stamp in db.execute("SELECT session,turn,stamp FROM retained WHERE lamp=?", (lamp,)):
        keys[task_key(source, session, turn)] = (lamp, session, turn)
        ended.append((stamp, {"id": task_key(source, session, turn), "state": "done"}))
    # Never evict an active task to display a completed one or to reshuffle priorities.
    ordered = active + [e[1] for e in sorted(ended, key=lambda e:e[0], reverse=True)]
    chosen = ordered[:24]
    if vault:
        for item in chosen:
            detail = cards.export(db, keys[item['id']], vault, item['state'])
            if detail:
                item['detail'] = detail
    return chosen, max(0, len(active) - 24)


def disconnect(db, settings, now, transport=post_snapshot):
    """Disable hooks first. A newer sequence wins against any in-flight heartbeat."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT source,start,count,seq,enabled,lamp FROM local_ring").fetchone()
        if not row:
            return True
        source, start, count, seq, enabled, lamp = row
        seq = max(seq+1, int(now*1000))
        db.execute("UPDATE local_ring SET enabled=0,seq=?,ack=NULL,sent=NULL", (seq,))
        db.execute("DELETE FROM questions")
        db.execute("DELETE FROM tasks")
        db.execute("DELETE FROM retained")
    if not enabled:
        return True
    if settings is None or target(settings) != lamp:
        return False
    try:
        reply = transport(settings, ROUTE.format(settings.device),
                          dict(sourceID=source,start=start,count=count,sequence=seq,tasks=[],online=False))
        membership(reply)
        return "range" in reply and reply["range"] is None
    except (ValueError, RuntimeError, OSError, HTTPException):
        return False


def deliver(db, settings, now, transport=post_snapshot, *, task_display=None):
    """Serialize the renewal, choice and display paths, without blocking the event queue."""
    path=db.execute('PRAGMA database_list').fetchone()[2]
    if not path:
        return _deliver(db,settings,now,transport,task_display)
    # 不在任务库持锁等待网络。获得发送锁后再读取任务，防止较旧的帧覆盖问题或回复。
    with closing(sqlite3.connect(path+'.send',timeout=4.5)) as guard, guard:
        guard.execute('BEGIN IMMEDIATE')
        return _deliver(db,settings,now,transport,task_display)


def _deliver(db,settings,now,transport,task_display):
    """A user action may send a fresh snapshot. Renewals never repeat the action."""
    if task_display is not None and task_display not in (*STATES, 'resume'):
        raise device.Problem('bad_state')
    lamp = target(settings)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT source,start,count,seq,sent,updated
            FROM local_ring WHERE lamp=? AND enabled=1""", (lamp,)).fetchone()
        if not row:
            return False
        source, start, count, seq, last, updated = row
        validate_range(start, count)
        vault = cards.revision(lamp)
        db.execute('DELETE FROM task_cards WHERE vault IS NOT ?', (vault,))
        items, excess = tasks_for(db, lamp, source, now, vault)
        # A logged-in computer keeps its share even when the task list is empty.
        packet = dict(sourceID=source, start=start, count=count, tasks=items, online=True)
        if any(item["state"] == "done" for item in items):
            packet["retainDone"] = True
        if len(wire(packet)) > 32500:
            for item in sorted(reversed(items), key=lambda it: it['state']=='waiting'):
                item.pop('detail', None)
                if len(wire(packet)) <= 32500:
                    break
        fingerprint = events.fingerprint(json.dumps(packet))
        if task_display is None and fingerprint == last and now - updated < LEASE_REFRESH:
            return True
        seq = max(seq + 1, int(now * 1000))
        db.execute("UPDATE local_ring SET seq=?", (seq,))
    packet["sequence"] = seq
    if task_display is not None:
        packet["taskDisplay"] = task_display
    try:
        options = {'revision':vault} if transport is post_snapshot and vault else {}
        answer = transport(settings, ROUTE.format(settings.device), packet, **options)
    except SourceLimit:
        # Do not let subsequent Codex events keep knocking on a full ring.
        with db:
            changed = db.execute("""UPDATE local_ring SET enabled=0,sent=NULL,ack=?
                WHERE lamp=? AND source=? AND seq=?""",
                (json.dumps({"error":"full","at":int(now)}),lamp,source,seq)).rowcount
            if changed:
                db.execute("DELETE FROM questions")
                db.execute("DELETE FROM tasks")
                db.execute("DELETE FROM retained")
        return False
    except RateLimit:
        with db:
            db.execute("""UPDATE local_ring SET sent=NULL,ack=?
                WHERE lamp=? AND source=? AND seq=?""",
                (json.dumps({"error":"rate","at":int(now)}),lamp,source,seq))
        raise
    part = assigned_range(answer)
    if task_display is not None:
        slot = answer.get("trialSlot")
        if (answer.get("online") is not True or answer.get("taskDisplay") != "tasks" or
                type(slot) is not int or (slot != 0 and
                (task_display == 'resume' or not part["start"] <= slot < part["start"] + part["count"]
                 or answer["slots"][slot-1] != "0"))):
            raise device.Problem('receipt_error')
    if type(answer.get("overflow")) is not int or answer["overflow"] < 0:
        raise ValueError("Invalid ring reply")
    info = {"slots":answer["slots"], "overflow":excess+answer["overflow"], "at":int(now),
            "activeSources":answer["activeSources"], "range":part}
    if isinstance(answer.get('assigned'), list):
        ids = {item['id'] for item in items}
        info['refs'] = [x['ref'] for x in answer['assigned'] if isinstance(x, dict)
                        and x.get('id') in ids and isinstance(x.get('ref'), str)
                        and re.fullmatch('[a-f0-9]{32}', x['ref'])]
    with db:
        changed = db.execute("""UPDATE local_ring SET sent=?,updated=?,ack=?
            WHERE lamp=? AND source=? AND start=? AND count=? AND seq=?""",
            (fingerprint, now, json.dumps(info), lamp, source, start, count, seq)).rowcount
        # 服务器已确认按灭的旧结果让位或被挤出时，只释放本次快照里的对应项。
        assigned = answer.get("assigned")
        if changed and packet.get("retainDone") and isinstance(assigned, list):
            visible = {entry["id"] for entry in assigned}
            removed = {item["id"] for item in items if item["state"] == "done"} - visible
            if removed:
                held = db.execute("SELECT session,turn FROM retained WHERE lamp=?", (lamp,)).fetchall()
                db.executemany("DELETE FROM retained WHERE lamp=? AND session=? AND turn=?",
                    ((lamp,s,t) for s,t in held if task_key(source,s,t) in removed))
    if task_display is None:return True
    result={"trialSlot":slot}
    if slot and 'trialFrame' in answer:
        frame=answer['trialFrame']
        if type(frame)!=int or frame<=0 or frame!=answer.get("seq"):
            raise device.Problem('receipt_error')
        result.update(trialFrame=frame,part=part)
    return result


def worker(directory=DATA):
    # A single opt-in sender renews the login even with no active tasks. No startup task.
    with closing(database(directory)) as db, closing(sqlite3.connect(directory/"worker.lock", timeout=0.1)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return
        settings = None
        failures = 0
        while True:
            try:
                # Recheck the chosen device on every wake. A different light must stop this worker.
                settings = load_settings()
                if not deliver(db, settings, time.time()):
                    # Recheck after unlocking so a simultaneous login cannot lose its worker.
                    lock.commit()
                    row = db.execute("SELECT lamp FROM local_ring WHERE enabled=1").fetchone()
                    if not row:
                        return
                    try:
                        lock.execute("BEGIN IMMEDIATE")
                    except sqlite3.OperationalError:
                        return
                    if row[0] != target(settings):
                        settings = load_settings()
                        if target(settings) != row[0]:
                            return
                    continue
                failures = 0
                time.sleep(SEND_INTERVAL)
            except device.Problem as error:
                if str(error) not in ("offline", "pending") or failures >= 3:
                    return
                failures += 1
                time.sleep(5)
            except (ValueError, RuntimeError, OSError, HTTPException, sqlite3.Error) as error:
                failures += 1
                if failures >= 4:
                    return
                time.sleep(60 if isinstance(error, RateLimit) else max(SEND_INTERVAL,2 ** failures))


def worker_running(directory=DATA):
    with closing(sqlite3.connect(directory/"worker.lock", timeout=0.05)) as probe:
        try:
            probe.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return True
    return False


def ensure_worker(directory=DATA):
    if worker_running(directory):
        return
    opts = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                close_fds=True, cwd=str(HERE))
    if os.name == "nt":
        opts["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        opts["start_new_session"] = True
    subprocess.Popen([sys.executable, "-I", "-B", str(HERE/"ring_client.py"), "--worker"], **opts)



if __name__=="__main__" and sys.argv[1:]==["--worker"]:
    try:
        worker()
    except Exception:
        sys.exit(1)
