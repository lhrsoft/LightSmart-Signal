# Derived from LightSmart-Signal. See LICENSE.
"""LightSmart Signal for local Codex. Python 3.10+, no third-party runtime required."""
from contextlib import closing
from http.client import HTTPException
import argparse
import getpass
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from client import EVENTS

ASK = "request_user_input_async"
REPLY = "send_user_message_question_reply"
CARD_ACTIONS = frozenset(("继续", "继续执行", "取消", "取消选择", "跳过", "continue", "cancel", "skip"))
HOOKS = set(EVENTS) | {"PreModelRequest", "PostToolUse", "SessionEnd"}
MAX_AGE = 86400


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def unpack(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            return None
    return value


def choice_positions(event):
    """Keep original positions when a card mixes free text and choices."""
    if event.get("tool_name") not in (ASK, "functions." + ASK):
        return ()
    call = event.get("tool_use_id")
    if not isinstance(call, str) or not call:
        return ()
    result = unpack(event.get("tool_response"))
    if isinstance(result, dict) and "output" in result:
        result = unpack(result["output"])
    if not isinstance(result, dict) or result.get("accepted") is not True:
        return ()
    params = unpack(event.get("tool_input"))
    questions = params.get("questions") if isinstance(params, dict) else None
    if not isinstance(questions, list) or len(questions) > 100:
        return ()
    return tuple(i for i, q in enumerate(questions)
                 if isinstance(q, dict) and isinstance(q.get("options"), list)
                 and any(isinstance(opt, str) and opt.strip() for opt in q["options"]))


# 只在用户主动选择「具体问题」时处理题干。明显含有凭据的卡片仍发通用文案。
_PRIVATE = re.compile(
    r"ls_(?:owner|key|signal)_|sg-[a-f0-9]{32}|(?:ghp_|github_pat_|sk-)[a-z0-9_-]{12,}|"
    r"-----BEGIN |Bearer\s+\S+|https?://[^/\s]+:[^/\s]+@|"
    r"(?:密码|验证码|密钥|口令|password|passcode|api[ _-]?key|secret|token|otp)"
    r"(?:\s*(?:是|为|[:：=])\s*\S+|\s+[^\s，。！？]+|[0-9]{4,})|"
    r"\b[A-Za-z0-9_-]{36,}\b", re.I)


def question_title(value):
    if not isinstance(value, str) or len(value)>8192:
        return ''
    # 换行收为一个空格，丢弃不可见的方向控制符，允许 emoji 使用连接符。
    text = ' '.join(''.join(ch for ch in value if ch.isspace() or ch=='\u200d'
                            or not unicodedata.category(ch).startswith('C')).split())
    if _PRIVATE.search(unicodedata.normalize('NFKC',text).replace('\u200d','')) or not any(
            unicodedata.category(ch)[0] in 'LNPS' for ch in text):
        return ''
    return text


def question_packet(event, positions, limit):
    """只经本机匿名管道传题号和题干。选项、回复和原始事件不入管道。"""
    params = unpack(event.get('tool_input'))
    questions = params.get('questions') if isinstance(params, dict) else None
    if not isinstance(questions, list):
        return b''
    rows = []
    remaining = 3800
    for i in sorted(positions):
        if not 0<=i<len(questions) or not isinstance(questions[i],dict):
            return b''
        title = question_title(questions[i].get('title',questions[i].get('question')))
        if not title:
            return b''
        row = json.dumps([i,title[:limit+1]],ensure_ascii=False).encode('utf8')
        if remaining < len(row)+1:
            break
        rows.append(row)
        remaining -= len(row)+1
    return b'['+b','.join(rows)+b']' if rows else b''


def question_text(packet, pending, limit):
    if not packet or not pending or not 0<len(packet)<=4096:
        return ''
    try:
        rows = json.loads(packet.decode('utf8'))
        if not isinstance(rows,list):
            return ''
        titles = [question_title(text) for index,text in rows if type(index) is int and index in pending]
    except (ValueError, TypeError, RecursionError):
        return ''
    if not titles or not all(titles):
        return ''
    text = titles[0] if len(titles)==1 else '  '.join(f'{n}. {title}' for n,title in enumerate(titles,1))
    return text if len(text)<=limit else text[:limit-1].rstrip()+'…'


def reply_rows(text):
    # 只读消息开头连续的回复块。按 JSON 边界解析，答复里引用的标签不是下一张卡。
    prefix, suffix = "<" + REPLY + ">", "</" + REPLY + ">"
    offset = 0
    decoder = json.JSONDecoder()
    while text.startswith(prefix, offset):
        offset += len(prefix)
        while offset < len(text) and text[offset].isspace():
            offset += 1
        try:
            rows, offset = decoder.raw_decode(text, offset)
        except (ValueError, RecursionError):
            return
        while offset < len(text) and text[offset].isspace():
            offset += 1
        if not isinstance(rows, list) or not text.startswith(suffix, offset):
            return
        yield from rows
        offset += len(suffix)
        while offset < len(text) and text[offset].isspace():
            offset += 1


def answers(prompt, pending=None, digest=fingerprint):
    """两种灯共用同一套答题规则。仅在明确操作且无题号时查询本轮待答卡。"""
    if not isinstance(prompt, str):
        return set()
    text = prompt.strip()
    if pending and len(text) <= 16 and text.casefold() in CARD_ACTIONS:
        items = set(pending())
        return items if len({call for call, _ in items}) == 1 else set()
    items = set()
    for row in reply_rows(text):
        item = unpack(row.get("questionItemId")) if isinstance(row, dict) else None
        if (isinstance(item, list) and len(item) == 3 and item[0] == ASK
                and isinstance(item[1], str) and item[1] and type(item[2]) is int and 0 <= item[2] < 100):
            try:
                items.add((digest(item[1]), item[2]))
            except UnicodeEncodeError:
                continue
    return items


def prepare(db, lamp, now):
    # Version 0.1.0 stored permissions without a session ID. They cannot identify a choice.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='turns'").fetchone():
        db.execute("DELETE FROM turns WHERE lamp=? OR stamp<?", (lamp, now - MAX_AGE))
    db.execute("""CREATE TABLE IF NOT EXISTS tasks (
        lamp TEXT, session TEXT, turn TEXT, phase TEXT, stamp REAL,
        PRIMARY KEY(lamp,session,turn))""")
    db.execute("""CREATE TABLE IF NOT EXISTS questions (
        lamp TEXT, session TEXT, turn TEXT, call TEXT, position INTEGER, answered INTEGER, stamp REAL,
        PRIMARY KEY(lamp,session,call,position),
        FOREIGN KEY(lamp,session,turn) REFERENCES tasks ON DELETE CASCADE)""")
    db.execute("CREATE TABLE IF NOT EXISTS lights (lamp TEXT PRIMARY KEY, desired TEXT, sent TEXT, stamp REAL)")
    db.execute("DELETE FROM tasks WHERE stamp<?", (now - MAX_AGE,))
    db.execute("DELETE FROM questions WHERE turn IS NULL AND stamp<?", (now - MAX_AGE,))
    db.execute("DELETE FROM lights WHERE stamp<?", (now - MAX_AGE,))


def aggregate(db, lamp):
    if db.execute("SELECT 1 FROM questions WHERE lamp=? AND answered=0 LIMIT 1", (lamp,)).fetchone():
        return "waiting"
    if db.execute("SELECT 1 FROM tasks WHERE lamp=? AND phase='working' LIMIT 1", (lamp,)).fetchone():
        return "working"
    # A child can finish after its parent. Restore the last main turn's outcome.
    last = db.execute("""SELECT phase FROM tasks WHERE lamp=? AND phase IN ('done','interrupted')
                         ORDER BY stamp DESC, rowid DESC LIMIT 1""", (lamp,)).fetchone()
    return last[0] if last else "working"


def transition(db, event, lamp, now):
    """One transaction per event. Persist only hashes, indices, state and timestamps."""
    name = event.get("hook_event_name")
    session, turn = event.get("session_id"), event.get("turn_id")
    if name not in HOOKS or not isinstance(session, str) or not session:
        return
    child = bool(event.get("agent_id"))
    if child and name != "PostToolUse":
        return
    scope = (lamp, fingerprint(session))
    prepare(db, lamp, now)

    def pending_card():
        if not isinstance(turn, str) or not turn:
            return ()
        return db.execute("""SELECT call,position FROM questions
            WHERE lamp=? AND session=? AND turn=? AND answered=0""", (*scope, fingerprint(turn)))

    replies = answers(event.get("prompt"), pending_card) if name == "UserPromptSubmit" else ()
    if replies:
        # Replies may arrive on another turn, or even before the asynchronous PostToolUse.
        changed = False
        for call, index in replies:
            item = (*scope, call, index)
            if db.execute("""UPDATE questions SET answered=1 WHERE lamp=? AND session=?
                    AND call=? AND position=? AND answered=0""", item).rowcount:
                changed = True
                # 回复可能由另一轮转交。只刷新实际答复的原轮，不让重放恢复已过期的任务。
                db.execute("""UPDATE tasks SET stamp=? WHERE lamp=? AND session=? AND phase='working'
                    AND turn=(SELECT turn FROM questions WHERE lamp=? AND session=? AND call=? AND position=?)""",
                    (now, *scope, *item))
            else:
                db.execute("INSERT OR IGNORE INTO questions VALUES(?,?,NULL,?,?,1,?)", (*item, now))
        if not changed:
            return
    elif name == "SessionEnd":
        # End active parent turns only. Resolved children must not overwrite a completed parent.
        pending = db.execute("SELECT 1 FROM questions WHERE lamp=? AND session=? AND answered=0", scope).fetchone()
        db.execute("DELETE FROM questions WHERE lamp=? AND session=?", scope)
        db.execute("UPDATE tasks SET phase='closed' WHERE lamp=? AND session=? AND phase='child'", scope)
        ended = db.execute("""UPDATE tasks SET phase='interrupted',stamp=?
                WHERE lamp=? AND session=? AND phase='working'""", (now, *scope)).rowcount
        if not ended and not pending:
            return
    else:
        if not isinstance(turn, str) or not turn:
            return
        key = (*scope, fingerprint(turn))
        row = db.execute("SELECT phase FROM tasks WHERE lamp=? AND session=? AND turn=?", key).fetchone()
        if row and row[0] in ("done", "interrupted", "closed"):
            return
        phase = "working"
        if name in ("Stop", "Interrupt"):
            phase = EVENTS[name]
            db.execute("DELETE FROM questions WHERE lamp=? AND session=? AND turn=?", key)
        elif name == "PostToolUse":
            positions = choice_positions(event)
            if not positions:
                return
            if child and (not row or row[0] == "child"):
                phase = "child"
        db.execute("""INSERT INTO tasks VALUES(?,?,?,?,?)
            ON CONFLICT(lamp,session,turn) DO UPDATE SET phase=excluded.phase,stamp=excluded.stamp""",
                   (*key, phase, now))
        if name == "PostToolUse":
            call = fingerprint(event["tool_use_id"])
            db.executemany("""INSERT INTO questions VALUES(?,?,?,?,?,0,?)
                ON CONFLICT(lamp,session,call,position) DO UPDATE SET turn=excluded.turn
                WHERE questions.turn IS NULL""", ((*key, call, i, now) for i in positions))
    phase = aggregate(db, lamp)
    db.execute("""INSERT INTO lights VALUES(?,?,NULL,?)
        ON CONFLICT(lamp) DO UPDATE SET desired=excluded.desired,stamp=excluded.stamp""", (lamp, phase, now))
    # 由实际落库结果决定是否立即同步，避免下游重新猜测无题号操作的含义。
    return "choice" if replies or name == "PostToolUse" else "task"


def relevant(event):
    name = event.get("hook_event_name")
    return name in HOOKS and (name != "PostToolUse" or bool(choice_positions(event)))


# CLI commands run outside Codex and do not have PLUGIN_DATA. Share only the current
# watch ticket with this user's CLI. The ticket contains no paths, settings or API keys.
