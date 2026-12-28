"""用同一组 Codex 事件驱动已确认的单灯、灯环或双灯。不读会话文件，不返回权限决定。"""
import hashlib
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device
import live
from events import answers, choice_positions, question_packet, question_text

START = 'UserPromptSubmit'
RESUME = 'PostToolUse'
MODEL = 'PreModelRequest'
EXIT = 'SessionEnd'
FINISH = {'Stop':'done','Interrupt':'interrupted'}
# Codex 可能自动处理 PermissionRequest。它不是用户选择题，也不代表有可见的弹窗。
EVENTS = (START, RESUME, MODEL, *FINISH, EXIT)
DB = device.STATE / 'activity.sqlite'
MAX_AGE = 24 * 60 * 60
WORK_LIMIT = 30 * 60
ACTIVE = ('working', 'waiting')


def digest(s):
    return hashlib.sha256(s.encode('utf-8')).digest()


def prepare(db, now):
    # 使用原有数据库，兼容正在运行的会话。
    db.execute('''CREATE TABLE IF NOT EXISTS turns (
        session BLOB, turn BLOB, phase TEXT, tool BLOB, stamp REAL,
        subtask INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(session,turn))''')
    db.execute('CREATE TABLE IF NOT EXISTS light (id INTEGER PRIMARY KEY, phase TEXT, stamp REAL, result TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS desired (id INTEGER PRIMARY KEY, phase TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS task_start (id INTEGER PRIMARY KEY, stamp REAL)')
    db.execute('''CREATE TABLE IF NOT EXISTS pending (
        session BLOB, turn BLOB, actor BLOB, tool BLOB, call_id BLOB, signature BLOB,
        UNIQUE(session,turn,actor,call_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS returned (
        session BLOB, turn BLOB, actor BLOB, call_id BLOB,
        PRIMARY KEY(session,turn,actor,call_id)) WITHOUT ROWID''')
    db.execute('''CREATE TABLE IF NOT EXISTS questions (
        session BLOB, turn BLOB, call_id BLOB, position INTEGER, answered INTEGER,
        PRIMARY KEY(session,call_id,position)) WITHOUT ROWID''')
    db.execute('''CREATE TABLE IF NOT EXISTS early_answers (
        session BLOB, call_id BLOB, position INTEGER, stamp REAL,
        PRIMARY KEY(session,call_id,position)) WITHOUT ROWID''')
    if 'subtask' not in {row[1] for row in db.execute('PRAGMA table_info(turns)')}:
        db.execute('ALTER TABLE turns ADD COLUMN subtask INTEGER NOT NULL DEFAULT 0')
        # 旧版子任务独占的轮次可能一直显示工作中。只处理同一会话内存在主轮、
        # 本轮全是子任务返回且没有任何待处理请求的记录。
        db.execute("""UPDATE turns AS t SET subtask=1,phase='idle'
            WHERE phase='working'
            AND EXISTS (SELECT 1 FROM returned r WHERE r.session=t.session AND r.turn=t.turn)
            AND NOT EXISTS (SELECT 1 FROM returned r WHERE r.session=t.session AND r.turn=t.turn AND r.actor=?)
            AND EXISTS (SELECT 1 FROM returned r WHERE r.session=t.session AND r.turn<>t.turn AND r.actor=?)
            AND NOT EXISTS (SELECT 1 FROM pending p WHERE p.session=t.session AND p.turn=t.turn)
            AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.session=t.session AND q.turn=t.turn AND q.answered=0)""",
                   (digest(''),digest('')))
    db.execute('DELETE FROM early_answers WHERE stamp < ?', (now - MAX_AGE,))
    expired = db.execute('DELETE FROM turns WHERE stamp < ?', (now - MAX_AGE,)).rowcount
    if expired:
        db.execute('DELETE FROM pending WHERE (session,turn) NOT IN (SELECT session,turn FROM turns)')
        db.execute('DELETE FROM returned WHERE (session,turn) NOT IN (SELECT session,turn FROM turns)')
        db.execute('DELETE FROM questions WHERE (session,turn) NOT IN (SELECT session,turn FROM turns)')
    # 升级时解除旧版工具请求遗留的等待。保留仍有未答问题的轮次和其他会话。
    db.execute('DELETE FROM pending')
    db.execute('DELETE FROM returned')
    db.execute("""UPDATE turns AS t SET phase=CASE WHEN subtask=1 THEN 'idle' ELSE 'working' END,
                 tool=NULL WHERE phase='waiting' AND NOT EXISTS (
                 SELECT 1 FROM questions q WHERE q.session=t.session AND q.turn=t.turn AND q.answered=0)""")


def task_phase(db, key, subtask):
    question = db.execute('SELECT 1 FROM questions WHERE session=? AND turn=? AND answered=0 LIMIT 1', key).fetchone()
    if question:
        return 'waiting'
    return 'idle' if subtask else 'working'


def record_answers(db, session, ids, now):
    # 回复可能由另一轮转交。只更新原题所属轮次，不把转交回复当作新任务。
    owners = set()
    for call, position in ids:
        item = (session,call,position)
        row = db.execute('SELECT turn,answered FROM questions WHERE session=? AND call_id=? AND position=?',item).fetchone()
        if not row:
            # 两个钩子独立执行，回复可能先于提问事件落库。
            db.execute('INSERT OR IGNORE INTO early_answers VALUES(?,?,?,?)', (*item,now))
        elif not row[1]:
            db.execute('UPDATE questions SET answered=1 WHERE session=? AND call_id=? AND position=?',item)
            owners.add(row[0])
    for turn in owners:
        key = (session,turn)
        row = db.execute("SELECT subtask FROM turns WHERE session=? AND turn=? AND phase='waiting'",key).fetchone()
        if row:
            db.execute('UPDATE turns SET phase=?,stamp=? WHERE session=? AND turn=?',
                       (task_phase(db,key,row[0]),now,*key))
    return bool(owners)


def track_choices(db, key, data, positions):
    # 同一提问的重复通知由 questions 主键去重，不记录题目和选项正文。
    call = digest(data['tool_use_id'])
    early = {row[0] for row in db.execute('SELECT position FROM early_answers WHERE session=? AND call_id=?',
                                          (key[0],call))}
    db.executemany('INSERT OR IGNORE INTO questions VALUES(?,?,?,?,?)',
                   ((*key,call,i,int(i in early)) for i in positions))
    db.execute('DELETE FROM early_answers WHERE session=? AND call_id=?', (key[0],call))


def aggregate(db, terminal):
    # 每个任务只改变自己的记录。只有全部任务都退出才显示最后的结束原因。
    active = {row[0] for row in db.execute("SELECT DISTINCT phase FROM turns WHERE phase IN ('waiting','working')")}
    if 'waiting' in active:
        return 'waiting'
    if 'working' in active:
        return 'working'
    if terminal == 'idle':
        # 子任务没有独立的工作灯。若主任务先结束，恢复最后一个主任务的结果。
        last = db.execute("""SELECT phase FROM turns WHERE subtask=0 AND phase IN ('done','interrupted')
                             ORDER BY stamp DESC LIMIT 1""").fetchone()
        return last[0] if last else 'working'
    return terminal


def process(conn, data, now, completed=()):
    event = data.get('hook_event_name')
    raw_session, raw_turn = data.get('session_id'), data.get('turn_id')
    if event not in EVENTS or not isinstance(raw_session,str) or not raw_session:
        return
    child = data.get('agent_id')
    if child and event in (MODEL, START, EXIT):
        return
    session = digest(raw_session)
    has_turn = isinstance(raw_turn,str) and bool(raw_turn)
    prepare(conn, now)

    def pending():
        if not has_turn:
            return ()
        return conn.execute("""SELECT call_id,position FROM questions
            WHERE session=? AND turn=? AND answered=0""", (session,digest(raw_turn)))

    ids = answers(data.get('prompt'), pending, digest) if event == START else None
    if not ids and event != EXIT and not has_turn:
        return
    if ids:
        if not record_answers(conn,session,ids,now):
            return
        phase = 'idle'
    elif event == EXIT:
        conn.execute('DELETE FROM early_answers WHERE session=?', (session,))
        if not conn.execute("UPDATE turns SET phase='interrupted',stamp=? WHERE session=? AND phase IN ('working','waiting')", (now,session)).rowcount:
            return


        conn.execute('DELETE FROM questions WHERE session=?', (session,))
        phase = 'interrupted'
    else:
        key = (session,digest(raw_turn))
        row = conn.execute('SELECT phase,subtask FROM turns WHERE session=? AND turn=?', key).fetchone()
        if row and row[0] not in ACTIVE and row[0]!='idle':
            return
        if event == START and row and not row[1] and row[0]!='idle':
            return
        subtask = int(bool(child) and (not row or row[1]))
        positions = choice_positions(data) if event == RESUME else ()
        if event == RESUME and not row and not positions:
            return
        if event in FINISH and not child:
            phase = FINISH[event]


            conn.execute('DELETE FROM questions WHERE session=? AND turn=?', key)
        else:
            if event in FINISH and not row:
                return
            if positions:
                track_choices(conn,key,data,positions)
            # 子任务退出、普通工具返回和进度更新均不代替用户回答。
            phase = task_phase(conn, key, subtask)
        if event in (START, MODEL) and not child and (not row or row[1]):
            # 短按熄灭不改变上次发送的色值。新主轮即使同为蓝色也需送达一次。
            conn.execute('INSERT OR REPLACE INTO task_start VALUES(1,?)', (now,))
        conn.execute('INSERT OR REPLACE INTO turns(session,turn,phase,tool,stamp,subtask) VALUES(?,?,?,?,?,?)',
                     (*key,phase,None,now,subtask))
    # 先记录当前真实事件，再补齐另一路已收到的同一主轮结果，不能吞掉本次 Stop。
    # 仅排除过期工作，绝不推断成功或清除未答问题。
    if completed:
        conn.executemany("""UPDATE turns SET phase=?,stamp=?
            WHERE session=? AND turn=? AND subtask=0 AND phase='working' AND stamp<=?""", completed)
    conn.execute("UPDATE turns SET phase='idle' WHERE phase='working' AND stamp<?", (now-WORK_LIMIT,))
    target = aggregate(conn, phase)
    previous = conn.execute('SELECT phase FROM desired WHERE id=1').fetchone()
    conn.execute('INSERT OR REPLACE INTO desired VALUES(1,?)', (target,))
    if previous != (target,) or should_send(conn,target,now):
        return target


def should_send(conn, target, now):
    prior = conn.execute('SELECT phase,stamp,result FROM light WHERE id=1').fetchone()
    if not prior or prior[0] != target:
        return True
    if prior[2] in ('queued','device_applied'):
        return bool(target in ACTIVE and conn.execute(
            'SELECT 1 FROM task_start WHERE id=1 AND stamp>?', (prior[1],)).fetchone())
    # 离线、繁忙或网络错误不算送达。下次事件到来时限频重试当前状态。
    delay = 60 if prior[2] == 'http_429' else 3 if target == 'waiting' else 8
    return now - prior[1] >= delay


def flush(conn, path, sender, now, urgent):
    # 各 hook 是独立进程。用独立的 SQLite 写锁串行发灯，不让网络占用任务库的写锁。
    # 发送者被系统终止时锁会自动释放，后续事件重新读取最新的目标灯色。
    lockfile = path.with_name(path.name + '.send')
    with closing(sqlite3.connect(lockfile, timeout=0.8 if urgent else 4)) as lock, lock:
        lock.execute('BEGIN IMMEDIATE')
        result = None
        # 如果另一个短时限的结束事件已提交但等不到发送锁，当前进程也能带出新状态。
        for _ in range(2):
            target, = conn.execute('SELECT phase FROM desired WHERE id=1').fetchone()
            if not should_send(conn, target, now):
                break
            receipt = {}
            try:
                result = sender(target) if sender else device.send(device.load(receipt),target,receipt=receipt)
            except device.Problem as exc:
                result = str(exc)
            except Exception:
                result = 'connection_error'
            with conn:
                live.write(conn,target,receipt.get('stamp',now),result,'codex',
                           receipt.get('vault'),receipt.get('action'))
            if conn.execute('SELECT phase FROM desired WHERE id=1').fetchone() == (target,):
                break
        return result


def dispatch(event, path=DB, sender=None, now=None, completed=(), *, on_choice=None):
    name = event.get('hook_event_name')
    if name not in EVENTS or (not path.exists() and (name == EXIT or name == RESUME and not choice_positions(event))):
        return
    now = time.time() if now is None else now
    urgent = name in (EXIT,'Interrupt')
    with closing(sqlite3.connect(path,timeout=1.0 if urgent else 4)) as conn:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            target = process(conn,event,now,completed)
        # 等待中又来一张卡时灯色不变，新卡仍需单独提醒。
        if on_choice:
            on_choice()
        if target:
            try:
                return flush(conn,path,sender,now,urgent)
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
                # 事件已提交；正在发灯的进程会重读目标，不能将排队说成已送达。
                return 'deferred'


def status():
    if not DB.exists():
        return dict(active=0, waiting=0, requests=0, questions=0, desired=None, last='no_events')
    with closing(sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True)) as conn:
        conn.execute('BEGIN')
        now = time.time()
        cutoff = now - MAX_AGE
        counts=dict(conn.execute("""SELECT phase,COUNT(*) FROM turns
            WHERE stamp>=? AND (phase<>'working' OR stamp>=?) GROUP BY phase""",(cutoff,now-WORK_LIMIT)))
        row=conn.execute('SELECT phase,stamp,result FROM light WHERE id=1').fetchone()
        tables = {name for name, in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        questions = 0
        if 'questions' in tables:
            questions, = conn.execute('SELECT COUNT(*) FROM questions JOIN turns USING(session,turn) WHERE answered=0 AND stamp>=?',(cutoff,)).fetchone()
        target = conn.execute('SELECT phase FROM desired WHERE id=1').fetchone() if 'desired' in tables else None
        desired = ('waiting' if counts.get('waiting') else 'working' if counts.get('working')
                   else target[0] if target and target[0] in FINISH.values() else None)
        return dict(active=counts.get('working',0),waiting=counts.get('waiting',0),
                    requests=0,questions=questions,desired=desired,
                    last=row[0] if row else 'no_events',time=int(row[1]) if row else 0,
                    result=row[2] if row else None)

def pending_positions(cfg, session, call):
    # 两路都收到卡片时，任一路已确认的答案都不再出现在手机上。
    rows = []
    if len(cfg) != 4 and DB.is_file():
        with closing(sqlite3.connect(DB.as_uri()+'?mode=ro', uri=True, timeout=.5)) as db:
            rows.extend(db.execute('SELECT position,answered FROM questions WHERE session=? AND call_id=?',
                                   (session, call)))
    if len(cfg) >= 4:
        import ring_desktop
        ring = ring_desktop.ring
        path = ring.DATA / 'tasks.sqlite'
        if path.is_file():
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.5)) as db:
                rows.extend(db.execute('''SELECT q.position,q.answered FROM questions q JOIN local_ring r ON r.lamp=q.lamp
                    WHERE r.enabled=1 AND q.lamp=? AND q.session=? AND q.call=?''',
                    (ring.target(ring_desktop.settings(cfg)), session.hex(), call.hex())))
    return {i for i,answer in rows if not answer} - {i for i,answer in rows if answer}


def queue_choice(cfg, event):
    import subprocess
    meta = {}
    if (event.get('hook_event_name') != RESUME or not choice_positions(event)
            or not event.get('session_id') or not event.get('turn_id')
            or device.load(meta, allow_ring=True) != cfg):
        return
    session, call = digest(event['session_id']), digest(event['tool_use_id'])
    positions = pending_positions(cfg, session, call)
    if not positions:
        return
    card = hashlib.sha256(b'codex-choice-v1/' + session + call).hexdigest()
    now = time.time()
    with closing(sqlite3.connect(device.STATE/'notices.sqlite', timeout=.5)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS notices (
            card TEXT PRIMARY KEY, session BLOB, call_id BLOB, vault INTEGER, stamp REAL, result TEXT)''')
        db.execute('DELETE FROM notices WHERE stamp<?', (now-MAX_AGE,))
        if not db.execute("INSERT OR IGNORE INTO notices VALUES(?,?,?,?,?,'queued')",
                          (card, session, call, meta['vault'], now)).rowcount:
            return
    # 单次短任务。网络延迟不占用灯的发送锁或阻塞 Codex，参数里仅有不可逆的卡片摘要。
    payload = b''
    if device.question_preview(meta['vault']):
        payload = question_packet(event, positions & set(choice_positions(event)), device.QUESTION_LIMIT)
    worker = subprocess.Popen([sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--choice', card],
                              stdin=subprocess.PIPE if payload else subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              close_fds=True, creationflags=subprocess.CREATE_NO_WINDOW, cwd=str(device.ROOT))
    if payload:
        try:
            worker.stdin.write(payload)
        finally:
            worker.stdin.close()
    return True


def deliver_choice(card, payload=b''):
    path = device.STATE/'notices.sqlite'
    if not path.is_file():
        return
    with closing(sqlite3.connect(path, timeout=1)) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            entry = db.execute("SELECT session,call_id,vault,stamp FROM notices WHERE card=? AND result='queued'",
                               (card,)).fetchone()
            if not entry:
                return
            db.execute("UPDATE notices SET result='sending' WHERE card=?", (card,))
        session, call, vault, stamp = entry
        result = 'cancelled'
        try:
            meta = {}
            cfg = device.load(meta, allow_ring=True)
            positions = set()
            def current():
                check = {}
                if not (0 <= time.time()-stamp < 15 and device.load(check, allow_ring=True) == cfg
                        and check['vault'] == vault):
                    return False
                positions.clear()
                positions.update(pending_positions(cfg, session, call))
                return bool(positions)
            def preview(limit):
                if device.question_preview(vault):
                    return question_text(payload, positions, limit)
                return ''
            if meta['vault'] == vault and current():
                enabled = payload and device.question_preview(vault)
                result = device.notify_choice(cfg, card, current, preview if enabled else None)
        except Exception:
            result = 'unknown'
        with db:
            db.execute('UPDATE notices SET result=? WHERE card=?', (result, card))


def route_hook(cfg, event):
    # 任一路提交了待答题号就可以排队。不要让灯的网络请求占完钩子的时限。
    queued = False
    def on_choice():
        nonlocal queued
        if not queued:
            try:
                queued = queue_choice(cfg, event)
            except Exception:
                # 通知失败不能影响灯光。
                pass

    choice = event.get('hook_event_name') == RESUME and choice_positions(event)
    route_lights(cfg, event, on_choice if choice else None)


def route_lights(cfg, event, on_choice=None):
    options = {'on_choice':on_choice} if on_choice else {}
    # 灯环使用本地任务队列，单灯只发送汇总。
    completed=()
    if len(cfg)>=4:
        try:
            import ring_desktop
            completed=ring_desktop.handle(cfg,event,**options) or ()
        except Exception:
            if len(cfg)==4:raise
    if len(cfg)!=4:
        dispatch(event,completed=completed,**options)
        import resume
        resume.ensure()


if __name__=='__main__':
    if sys.argv[1:]==['--hook']:
        try:
            raw=sys.stdin.buffer.read(4*1024*1024+1)
            if len(raw)<=4*1024*1024:
                event=json.loads(raw)
                if event.get('hook_event_name') in EVENTS:
                    route_hook(device.load(allow_ring=True),event)
        except Exception:
            pass
        print('{}')
    elif len(sys.argv)==3 and sys.argv[1]=='--choice':
        deliver_choice(sys.argv[2],sys.stdin.buffer.read(4097))
    elif sys.argv[1:]==['--status']:
        print(json.dumps(status()))
