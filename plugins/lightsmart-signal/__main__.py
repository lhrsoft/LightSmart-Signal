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

from client import COLORS, EVENTS, Settings, check, send


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def transition(db, event, target, now):
    """Keep only hashes and pending transitions. Never persist hook input or credentials."""
    name = event.get("hook_event_name")
    turn = event.get("turn_id")
    if not isinstance(turn, str) or not turn:
        return EVENTS.get(name)
    turn = fingerprint(turn)
    tool = fingerprint(str(event.get("tool_name") or ""))
    db.execute("CREATE TABLE IF NOT EXISTS turns (lamp TEXT, turn TEXT, phase TEXT, tool TEXT, stamp REAL, PRIMARY KEY(lamp,turn))")
    db.execute("DELETE FROM turns WHERE stamp<?", (now - 86400,))
    previous = db.execute("SELECT phase,tool FROM turns WHERE lamp=? AND turn=?", (target, turn)).fetchone()
    if previous and previous[0] in ("done", "interrupted"):
        return None
    if name == "PostToolUse":
        # Ordinary tool results never cause a light change or repeat a dismissed alert.
        if previous != ("waiting", tool):
            return None
        phase = "working"
    elif name in EVENTS:
        phase = EVENTS[name]
    else:
        return None
    if previous and (name == "UserPromptSubmit" or previous == (phase, tool)):
        return None
    db.execute("INSERT OR REPLACE INTO turns VALUES (?,?,?,?,?)", (target, turn, phase, tool, now))
    return phase


def dispatch(event, directory, settings, sender=send):
    name = event.get("hook_event_name")
    if name not in EVENTS and name != "PostToolUse":
        return
    path = directory / "signal-state.sqlite"
    if name == "PostToolUse" and not path.exists():
        return
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    with closing(sqlite3.connect(path, timeout=1.4)) as db, db:
        # Serialize short requests across independent hook processes so a slow blue
        # request cannot arrive after a green one for the same turn.
        db.execute("BEGIN IMMEDIATE")
        phase = transition(db, event, fingerprint(settings.region + settings.device), time.time())
        if phase:
            sender(settings, COLORS[phase])


def hook(stream):
    try:
        raw = stream.read(2 * 1024 * 1024 + 1)
        if len(raw) <= 2 * 1024 * 1024:
            event = json.loads(raw)
            name = event.get("hook_event_name")
            if name in EVENTS or name == "PostToolUse":
                data = Path(os.environ["PLUGIN_DATA"])
                if data.is_absolute() and (name != "PostToolUse" or (data / "signal-state.sqlite").exists()):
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
        for event, phase in EVENTS.items():
            print(event, phase, "#" + COLORS[phase])
        print("PostToolUse (after approval request)", "working", "#" + COLORS["working"])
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
        result = check(settings) if args.check else send(settings, COLORS[args.show], wait=True)
        print(result)
        return 0 if result in ("ready", "device_applied") else 1
    except (ImportError, ModuleNotFoundError):
        print("Install keyring for this Python environment or set all three LIGHTSMART variables.", file=sys.stderr)
    except Exception:
        print("Check the OS credential manager, region, developer key, device ID and connection.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
