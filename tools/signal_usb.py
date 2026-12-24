"""Optional LightSmart Signal diagnostics. Pair in the app over Bluetooth."""
import argparse
import getpass
import json
import re
import secrets
import sys
import time
import warnings

PINS = {
    "s3": (48, 38, 21, 47, 1, 2, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18),
    "c3": (8, 7, 10, 1, 3, 4, 5, 6),
    "c6": (8, 2, 3, 10, 11, 18, 19, 20, 21, 22, 23),
    "c5": (27, 3, 4),
}
COLORS = {"red": 0xff0000, "green": 0x00ff00, "blue": 0x0000ff, "white": 0xffffff,
          "amber": 0xff6800, "off": 0}
STARTUP_COLOR_FIRMWARE = ("0.4.2", "0.4.3")
PAIR_BUTTON_FIRMWARE = ("0.4.1",) + STARTUP_COLOR_FIRMWARE
SUPPORTED_FIRMWARE = ("0.1.0", "0.2.0", "0.3.0", "0.3.1", "0.4.0") + PAIR_BUTTON_FIRMWARE


def color(text):
    value = text.strip().lower()
    if value in COLORS:
        return COLORS[value]
    if re.fullmatch(r"#?[a-f0-9]{6}", value):
        return int(value.lstrip("#"), 16)
    raise ValueError("Use a color name or six RGB hex digits.")


def preview(chip, pin, rgb, ceiling):
    if (chip not in PINS or type(pin) is not int or pin not in PINS[chip]
            or not 1 <= ceiling <= 32 or not 0 <= rgb <= 0xffffff):
        raise ValueError("Check the selected chip, LED pin and output limit.")
    return dict(op="preview", pin=pin, ceiling=ceiling, rgb=rgb)


def join(chip, ticket, region, ssid, password):
    ticket = ticket.strip().replace(" ", "").upper()
    if chip not in PINS or region not in ("cn", "us") or not re.fullmatch("[A-F0-9]{12}", ticket):
        raise ValueError("Check chip, region and 12-digit pairing code.")
    if "\x00" in ssid + password or not 1 <= len(ssid.encode()) <= 32 or not 8 <= len(password.encode()) <= 63:
        raise ValueError("SSID must be 1–32 bytes and Wi-Fi password 8–63 bytes.")
    return dict(op="join", chip=chip, ssid=ssid, password=password, ticket=ticket,
                secret=secrets.token_hex(32), region=region)


def exchange(port, body, timeout=3):
    data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    if len(data) > 765:
        raise ValueError("Serial request too long.")
    port.write(data + b"\n")
    port.flush()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        line = port.read_until(b"\n", size=300).strip()
        if not line.startswith(b"SIGNAL "):
            continue
        if line == b"SIGNAL ERROR":
            raise ValueError("Board rejected the request. Check the firmware, settings and pairing status.")
        if body["op"] == "info" and line.startswith(b"SIGNAL {"):
            obj = json.loads(line[7:])
            if (isinstance(obj, dict) and obj.get("chip") in PINS and obj.get("firmware") in SUPPORTED_FIRMWARE
                    and ("provisioning" not in obj or type(obj["provisioning"]) is bool)
                    and all(type(obj.get(k)) is bool for k in ("paired","connected")) and type(obj.get("pin")) is int):
                return obj
            raise ValueError("Unexpected signal firmware.")
        if body["op"] != "info" and line == b"SIGNAL OK":
            return None
    raise TimeoutError("No reply. Check the USB-to-UART port and close other serial monitors.")


def identify(port):
    for attempt in range(3):
        try:
            return exchange(port, {"op":"info"}, 1.3)
        except TimeoutError:
            if attempt == 2:
                raise


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", help="USB-to-UART port, e.g. COM5 or /dev/ttyUSB0")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("ports")
    sub.add_parser("info")
    t = sub.add_parser("preview")
    t.add_argument("--pin", type=int, required=True)
    t.add_argument("--color", default="amber")
    t.add_argument("--limit", type=int, default=3)
    sub.add_parser("join",help="Legacy firmware 0.1.0 only. Use Add Device in LightSmart for newer boards.")
    sub.add_parser("erase")
    args = p.parse_args(argv)
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        p.error("Install pyserial with python -m pip install pyserial")
    if args.command == "ports":
        for item in list_ports.comports():
            print(item.device, item.description)
        return
    if not args.port:
        p.error("Select the USB-to-UART port with --port before the command.")
    with serial.Serial(port=None, baudrate=115200, timeout=.25, write_timeout=2) as port:
        port.dtr = port.rts = False
        port.port = args.port
        port.open()
        info = identify(port)
        chip = info["chip"]
        print("ESP32-"+chip.upper(), info["firmware"], "paired:", info["paired"],
              "connected:", info["connected"], "GPIO:", info["pin"] or "unset", "on:", info.get("on", "unknown"),
              "region:", info.get("region") or "unknown")
        if "provisioning" in info:
            print("provisioning:", info["provisioning"])
        if args.command == "info":
            return
        if args.command == "join" and info["firmware"] != "0.1.0":
            if info["firmware"] in PAIR_BUTTON_FIRMWARE and not info.get("provisioning"):
                if info["firmware"] in STARTUP_COLOR_FIRMWARE:
                    print("The 60-second startup colors can be interrupted immediately.")
                print("An unpaired light pulses soft white in standby. Hold the Pair button for 5 seconds and release it. Pairing opens for 3 minutes.")
            print("Use Add Device in LightSmart. Choose the nearby signal light and your development board.")
            if info["firmware"] == "0.2.0":
                print("For firmware 0.2.0, press the Pair button when its LED flashes blue.")
            elif info["firmware"] in PAIR_BUTTON_FIRMWARE:
                print("Confirm the slowly pulsing blue light in the app, then choose Wi-Fi.")
            else:
                print("Confirm the flashing blue LED in the app, then choose Wi-Fi.")
            return
        if args.command == "erase":
            if input("Unbind in the app first. Type ERASE to clear this board's network and credential: ") == "ERASE":
                exchange(port, {"op":"erase"})
                print("Local settings cleared. The board will restart.")
            return
        if info["paired"]:
            raise ValueError("Already paired. Unbind in the app before clearing local settings.")
        if args.command == "preview":
            exchange(port, preview(chip, args.pin, color(args.color), args.limit))
            print("Preview accepted. Preview ends in 60 seconds. Confirm the LED visually.")
            return
        if not sys.stdin.isatty():
            raise ValueError("Use an interactive terminal for setup.")
        warnings.simplefilter("error", getpass.GetPassWarning)
        region = input("Region shown in app (cn/us): ").strip().lower()
        ticket = getpass.getpass("Pairing code: ")
        ssid = input("2.4 GHz Wi-Fi name: ")
        password = getpass.getpass("Wi-Fi password: ")
        exchange(port, join(chip, ticket, region, ssid, password))
        print("Settings written. Wait for the device to appear in the app to confirm pairing.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError, getpass.GetPassWarning, KeyboardInterrupt) as e:
        print(str(e) if type(e) in (ValueError,TimeoutError) else "Serial setup did not finish.", file=sys.stderr)
        sys.exit(1)
