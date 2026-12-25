"""LightSmart Signal for local Codex. Python 3.10+, no third-party runtime required."""
from contextlib import closing
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from client import COLORS, EFFECTS, EVENTS, Settings, check, send_status

ASK = "request_user_input_async"
REPLY = "send_user_message_question_reply"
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


def answers(prompt):
    text = prompt.strip() if isinstance(prompt, str) else ""
    prefix, suffix = "<" + REPLY + ">", "</" + REPLY + ">"
    if not text.startswith(prefix) or not text.endswith(suffix):
        return set()
    rows = unpack(text[len(prefix):-len(suffix)])
    items = set()
    if isinstance(rows, list):
        for row in rows:
            item = unpack(row.get("questionItemId")) if isinstance(row, dict) else None
            if (isinstance(item, list) and len(item) == 3 and item[0] == ASK
                    and isinstance(item[1], str) and item[1] and type(item[2]) is int and 0 <= item[2] < 100):
                items.add((fingerprint(item[1]), item[2]))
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
    replies = answers(event.get("prompt")) if name == "UserPromptSubmit" else ()
    prepare(db, lamp, now)
    if replies:
        # Replies may arrive on another turn, or even before the asynchronous PostToolUse.
        changed = False
        for call, index in replies:
            item = (*scope, call, index)
            changed |= bool(db.execute("""UPDATE questions SET answered=1 WHERE lamp=? AND session=?
                AND call=? AND position=? AND answered=0""", item).rowcount)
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
    return phase


def relevant(event):
    name = event.get("hook_event_name")
    return name in HOOKS and (name != "PostToolUse" or bool(choice_positions(event)))


def dispatch(event, directory, settings, sender=None):
    if not relevant(event):
        return
    path = directory / "signal-state.sqlite"
    lamp = fingerprint(settings.region + settings.device)
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    with closing(sqlite3.connect(path, timeout=1.4)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            db.execute("BEGIN IMMEDIATE")
            phase = transition(db, event, lamp, time.time())
        if not phase:
            return
        # Serialize network sends separately so short-lived hooks can commit while a send is slow.
        with closing(sqlite3.connect(path.with_suffix(".send"), timeout=1.4)) as lock, lock:
            lock.execute("BEGIN IMMEDIATE")
            for _ in range(2):
                desired, sent = db.execute("SELECT desired,sent FROM lights WHERE lamp=?", (lamp,)).fetchone()
                if desired == sent:
                    return
                if sender is None:
                    send_status(settings, desired)
                else:
                    sender(settings, COLORS[desired])
                with db:
                    db.execute("UPDATE lights SET sent=? WHERE lamp=?", (desired, lamp))


def hook(stream):
    try:
        raw = stream.read(2 * 1024 * 1024 + 1)
        if len(raw) <= 2 * 1024 * 1024:
            event = json.loads(raw)
            if relevant(event):
                data = Path(os.environ["PLUGIN_DATA"])
                if data.is_absolute():
                    dispatch(event, data, Settings.load())
    except Exception:
        pass
    # No decisions, no prompts, no command output. The task must not depend on the lamp.
    print("{}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--hook", action="store_true")
    group.add_argument("--configure", action="store_true", help="Store settings in the OS credential manager.")
    group.add_argument("--forget", action="store_true", help="Delete the stored settings from this computer.")
    group.add_argument("--check", action="store_true", help="Check access and availability without changing the light.")
    group.add_argument("--show", choices=COLORS, help="Send one color and wait for the board's receipt.")
    group.add_argument("--demo", action="store_true", help="Print the mapping offline, without credentials.")
    args = parser.parse_args()
    if args.hook:
        hook(sys.stdin.buffer)
        return 0
    if args.demo:
        for phase, effect in EFFECTS.items():
            print(phase, "#" + COLORS[phase], effect, "60%")
        print("Waiting requires an accepted request_user_input_async with choices.")
        return 0
    try:
        if args.configure:
            if not sys.stdin.isatty():
                parser.error("Use an interactive terminal. Do not pass keys on the command line.")
            region = input("Region (cn/us): ").strip().lower()
            device = input("Signal light ID (sg-...): ").strip()
            key = getpass.getpass("Developer key (hidden): ").strip()
            Settings(region, device, key).save()
            print("Saved in your OS credential manager. Use --check to verify.")
            return 0
        if args.forget:
            Settings.forget()
            print("Stored settings removed. Environment variables are unchanged.")
            return 0
        settings = Settings.load()
        result = check(settings) if args.check else send_status(settings, args.show, wait=True)
        print(result)
        return 0 if result in ("ready", "device_applied") else 1
    except (ImportError, ModuleNotFoundError):
        print("Install keyring for this Python environment or set all three LIGHTSMART variables.", file=sys.stderr)
    except Exception:
        print("Check the OS credential manager, region, developer key, device ID and connection.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
