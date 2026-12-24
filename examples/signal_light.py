"""Small Python 3.10+ LightSmart example, standard library only."""
import argparse
import json
import os
from pathlib import Path
import sys

# Keep the command API and palette identical to those used by the installable plugin.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "lightsmart-signal"))
from client import COLORS, EVENTS, Settings, send


def set_color(value, wait=False):
    target = Settings(os.environ.get("LIGHTSMART_REGION", "cn").lower(),
                      os.environ["LIGHTSMART_DEVICE_ID"], os.environ["LIGHTSMART_KEY"])
    return send(target, value, wait)


def hook(stream):
    # Never forward prompts, tool inputs, paths, conversations or IDs.
    try:
        event = json.loads(stream.read(1024*1024+1)).get("hook_event_name")
        if event in EVENTS:
            set_color(COLORS[EVENTS[event]])
    except Exception:
        pass  # Best effort. Never make a task depend on the lamp.
    print("{}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", nargs="?", help=" / ".join(COLORS)+" / RRGGBB")
    parser.add_argument("--hook", action="store_true")
    parser.add_argument("--wait", action="store_true", help="Wait for the device's software acknowledgement.")
    args = parser.parse_args()
    if args.hook:
        hook(sys.stdin.buffer)
        return 0
    if not args.event:
        parser.error("Choose a status or RGB.")
    try:
        status = set_color(COLORS.get(args.event,args.event),args.wait)
    except Exception:
        print("Check the region, developer key, device ID, RGB and board connection.",file=sys.stderr)
        return 1
    print(status)
    return 0 if status == "device_applied" or (not args.wait and status == "queued") else 1


if __name__ == "__main__":
    sys.exit(main())
