"""Ring 24 任务摘要。只取当前任务的标题、结构化计划和未答题干。"""
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import re
import time
import unicodedata

import device
import events


class Blob(c.Structure):
    _fields_ = [('length', w.DWORD), ('data', c.c_void_p)]


def protect(data, scope, decrypt=False):
    # 绑定 Windows 用户、凭据版本和任务，不能在不同连接或任务之间挪用。
    api = c.WinDLL('crypt32', winmode=0x800)
    call = api.CryptUnprotectData if decrypt else api.CryptProtectData
    call.argtypes = [c.POINTER(Blob), c.c_void_p, c.POINTER(Blob), c.c_void_p,
                     c.c_void_p, w.DWORD, c.POINTER(Blob)]
    release = c.WinDLL('kernel32', winmode=0x800).LocalFree
    release.argtypes = [c.c_void_p]
    release.restype = c.c_void_p
    src = Blob(len(data), c.cast(c.c_char_p(data), c.c_void_p))
    salt = Blob(len(scope), c.cast(c.c_char_p(scope), c.c_void_p))
    dst = Blob()
    if not call(c.byref(src), None, c.byref(salt), None, None, 1, c.byref(dst)):
        raise OSError('Task protection unavailable')
    try:
        return c.string_at(dst.data, dst.length)
    finally:
        c.memset(dst.data, 0, dst.length)
        release(dst.data)


def summary(text, limit):
    text = events.question_title(text)
    plain = unicodedata.normalize('NFKC', text).replace('\u200d', '')
    if re.search(r'[a-f0-9]{32}|[a-z0-9_-]{36,}|gh[pousr]_[a-z0-9_-]{12,}', plain, re.I):
        return ''
    return text if len(text) <= limit else text[:limit-1].rstrip() + '…'


def title(event):
    for field in ('thread_name', 'thread_title', 'session_title'):
        if event.get(field):
            return summary(event[field], 48)
    # 只查标题索引里的本轮 ID。没有标题时保留匿名灯位，不用用户消息当标题。
    session = event.get('session_id')
    if not isinstance(session, str) or not re.fullmatch(r'[a-fA-F0-9-]{32,36}', session):
        return ''
    home = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')
    path = home/'session_index.jsonl'
    try:
        if not home.is_absolute() or path.is_symlink() or not path.is_file():
            return ''
        with path.open('rb') as stream:
            stream.seek(max(0, stream.seek(0, 2) - 2097152))
            lines = stream.read(2097152).splitlines()
        for row in reversed(lines):
            if session.encode('ascii') in row and len(row) < 32768:
                entry = json.loads(row)
                if isinstance(entry, dict) and entry.get('id') == session:
                    return summary(entry.get('thread_name'), 48)
    except (OSError, ValueError, RecursionError):
        pass
    return ''


def plan_event(event):
    return (event.get('hook_event_name') == 'PostToolUse' and not event.get('agent_id')
            and event.get('tool_name') in ('update_plan', 'functions.update_plan'))


def plan(event):
    params = events.unpack(event.get('tool_input'))
    result = events.unpack(event.get('tool_response'))
    rows = params.get('plan') if isinstance(params, dict) else None
    if (not isinstance(rows, list) or not 1 <= len(rows) <= 1000 or event.get('is_error')
            or isinstance(result, dict) and (result.get('error') or result.get('is_error') or result.get('success') is False)):
        return None
    completed = 0
    step = ''
    for item in rows:
        if not isinstance(item, dict) or item.get('status') not in ('pending', 'in_progress', 'completed'):
            return None
        completed += item['status'] == 'completed'
        if item['status'] == 'in_progress' and not step:
            step = summary(item.get('step'), 64)
    return dict(completed=completed, total=len(rows), **({'step': step} if step else {}))


def revision(lamp):
    meta = {}
    try:
        cfg = device.load(meta, allow_ring=True)
        if (len(cfg) >= 4 and events.fingerprint(cfg[0] + cfg[2]) == lamp
                and device.question_preview(meta.get('vault'))):
            return meta['vault']
    except (device.Problem, OSError, TypeError, ValueError):
        pass
    return None


def prepare(db):
    db.execute("""CREATE TABLE IF NOT EXISTS task_cards (
        lamp TEXT, session TEXT, turn TEXT, vault INTEGER, box BLOB,
        PRIMARY KEY(lamp,session,turn),
        FOREIGN KEY(lamp,session,turn) REFERENCES tasks ON DELETE CASCADE)""")


def read(db, key, vault):
    row = db.execute('SELECT box FROM task_cards WHERE lamp=? AND session=? AND turn=? AND vault=?',
                     (*key, vault)).fetchone()
    if not row:
        return {}
    scope = ('/'.join(key) + '/' + str(vault)).encode()
    try:
        return json.loads(protect(row[0], scope, True))
    except (OSError, ValueError, RecursionError):
        return {}


def pending(db, key):
    return {call + '/' + str(index) for call, index in db.execute(
        'SELECT call,position FROM questions WHERE lamp=? AND session=? AND turn=? AND answered=0', key)}


def collect(db, event, lamp, now, change):
    vault = revision(lamp)
    db.execute('DELETE FROM task_cards WHERE vault IS NOT ? OR lamp<>?', (vault, lamp))
    if not vault:
        return
    scope = (lamp, events.fingerprint(event['session_id']))
    name = event['hook_event_name']
    # 回复可能由新一轮转交。只清理该会话内已应答的题目。
    cleanup = name == 'SessionEnd' or (name == 'UserPromptSubmit' and change == 'choice')
    if cleanup:
        turns = [r[0] for r in db.execute('SELECT turn FROM task_cards WHERE lamp=? AND session=?', scope)]
    else:
        turns = [events.fingerprint(event['turn_id'])]
    for turn in turns:
        key = (*scope, turn)
        card = read(db, key, vault)
        if not cleanup:
            if name == 'UserPromptSubmit':
                card.setdefault('startedAt', int(now))
            if not event.get('agent_id') and (not card.get('title') or event.get('thread_name')):
                label = title(event)
                if label:
                    card['title'] = label
            if plan_event(event):
                update = plan(event)
                if update is not None:
                    card.pop('step', None)
                    card.update(update)
            elif name == 'PostToolUse':
                packet = events.question_packet(event, events.choice_positions(event), 120)
                if packet:
                    call = events.fingerprint(event['tool_use_id'])
                    for pos, value in json.loads(packet):
                        text = summary(value, 120)
                        if text:
                            card.setdefault('questions', {})[call+'/'+str(pos)] = text
        if 'questions' in card:
            active = pending(db, key)
            entries = [(k, v) for k, v in card.pop('questions').items() if k in active]
            if entries:
                card['questions'] = dict(entries[-32:])
        if name in ('Stop', 'Interrupt', 'SessionEnd'):
            card.pop('step', None)
        if not card:
            db.execute('DELETE FROM task_cards WHERE lamp=? AND session=? AND turn=?', key)
            continue
        salt = ('/'.join(key) + '/' + str(vault)).encode()
        box = protect(json.dumps(card, ensure_ascii=False).encode(), salt)
        db.execute('INSERT OR REPLACE INTO task_cards VALUES(?,?,?,?,?)', (*key, vault, box))


def export(db, key, vault, state):
    if not vault:
        return {}
    card = read(db, key, vault)
    questions = card.pop('questions', {})
    if state == 'waiting' and questions:
        active = pending(db, key)
        text = summary('  '.join(v for k, v in questions.items() if k in active), 120)
        if text:
            card['question'] = text
    return card


_capability = {}


def supported(region):
    now = time.monotonic()
    expiry, yes = _capability.get(region, (0, False))
    if expiry <= now:
        try:
            version = device.api(region, None, 'server', timeout=1.5).get('signalTaskDetailsVersion')
            yes = type(version) is int and version == 1
        except Exception:
            yes = False
        _capability[region] = (now + (300 if yes else 30), yes)
    return yes


def listing(plan, reveal, local_refs):
    parts, slots = plan['ranges'], plan['slots']
    rows = plan.get('taskDetails')
    if (type(plan.get('taskDetailsVersion')) is not int or plan['taskDetailsVersion'] != 1
            or not isinstance(rows, list) or len(rows) > 192):
        return []
    seen, lit, result = set(), set(), []
    for row in rows:
        if not isinstance(row, dict):
            return []
        ref, slot, source, state = (row.get(k) for k in ('ref', 'slot', 'source', 'state'))
        states = ('working','waiting','done','interrupted')
        if (not isinstance(ref, str) or not re.fullmatch('[a-f0-9]{32}', ref) or ref in seen
                or type(source) is not int or not 1 <= source <= len(parts)
                or type(slot) is not int or not 0 <= slot <= 24 or state not in states):
            return []
        part = parts[source-1]
        if slot:
            if (slot in lit or slots[slot-1] != str(states.index(state)+1)
                    or not part['start'] <= slot < part['start']+part['count']):
                return []
            lit.add(slot)
        seen.add(ref)
        item = dict(ref=ref, slot=slot, source=source, state=state, local=ref in local_refs)
        if reveal:
            for field, limit in (('title', 48), ('step', 64), ('question', 120)):
                if field == 'question' and state != 'waiting':
                    continue
                text = summary(row.get(field), limit)
                if text:
                    item[field] = text
            n, total = row.get('completed'), row.get('total')
            if type(n) is int and type(total) is int and 0 <= n <= total <= 1000000 and total:
                item.update(completed=n, total=total)
            start = row.get('startedAt')
            if type(start) is int and 1 <= start <= 253402300799:
                item['startedAt'] = start
        result.append(item)
    return result if len(lit) == sum(ch != '0' for ch in slots) else []
