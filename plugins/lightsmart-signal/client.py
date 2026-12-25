"""Small HTTPS client shared by the desktop plugin and the standalone example."""
from dataclasses import dataclass, field
from http.client import HTTPSConnection
import json
import os
import re
import sys
import time
import uuid

HOSTS = {"cn": "smart.c2345.com", "us": "smart-us.c2345.com"}
COLORS = {"working": "298BFF", "waiting": "FF8600", "done": "00DA58",
          "interrupted": "FF2828", "message": "B740FF", "off": "000000"}
EVENTS = {"UserPromptSubmit": "working", "Stop": "done", "Interrupt": "interrupted"}
EFFECTS = {"working": "breathe", "waiting": "breathe", "done": "steady", "interrupted": "steady"}
VAULT = ("LightSmart.Signal", "codex")


def vault():
    # Allow native protected storage only. Never fall back to plaintext files.
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        return Keyring()
    raise ImportError("Use environment variables on this platform")


@dataclass(frozen=True)
class Settings:
    region: str
    device: str = field(repr=False)
    key: str = field(repr=False)

    def __post_init__(self):
        if self.region not in HOSTS or not re.fullmatch(r"sg-[0-9a-f]{32}", self.device):
            raise ValueError("Invalid signal light target")
        if not re.fullmatch(r"ls_key_[A-Za-z0-9_-]{43}", self.key):
            raise ValueError("Developer key required")

    @classmethod
    def load(cls):
        # Never combine an environment override with another user's saved device.
        names = ("LIGHTSMART_REGION", "LIGHTSMART_DEVICE_ID", "LIGHTSMART_KEY")
        if any(name in os.environ for name in names):
            return cls(*(os.environ[name] for name in names))
        return cls(*json.loads(vault().get_password(*VAULT)))

    def save(self):
        vault().set_password(*VAULT, json.dumps([self.region, self.device, self.key]))

    @staticmethod
    def forget():
        vault().delete_password(*VAULT)


class UnsupportedEffect(RuntimeError):
    """The server rejected the explicit effect before queuing the color."""


def api(settings, path, data=None):
    conn = HTTPSConnection(HOSTS[settings.region], timeout=1.8)
    try:
        conn.request("POST" if data else "GET", "/api/v1/" + path,
                     json.dumps(data).encode() if data else None,
                     {"Authorization": "Bearer " + settings.key, "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status == 422 and data and "effect" in data:
            raise UnsupportedEffect()
        if response.status not in (200, 202):
            raise RuntimeError("Unexpected HTTP response")
        return json.loads(response.read(262144 if path == "devices" else 8192))
    finally:
        conn.close()


def check(settings):
    for device in api(settings, "devices")["devices"]:
        if device["id"] != settings.device:
            continue
        caps = device.get("api") or {}
        if (device.get("productID") != "lightsmart.signal.v1" or device.get("virtual") is not False
                or "color" not in caps.get("kinds", [])):
            return "unsupported"
        if not caps.get("online"):
            return "offline"
        return "pending" if caps.get("busy") else "ready"
    return "not_found"


def send(settings, value, wait=False, *, effect=None):
    if not re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        raise ValueError("Expected a six-digit RGB color")
    raw = bytes.fromhex(value.lstrip("#"))
    payload = {"kind": "color", "color": dict(zip(("red", "green", "blue"), (v / 255 for v in raw))),
               "brightness": 1, "ttlSeconds": 15, "requestID": uuid.uuid4().hex}
    if effect:
        payload.update(effect=effect, brightness=0.6)
    path = "devices/" + settings.device + "/actions"
    try:
        reply = api(settings, path, payload)
    except UnsupportedEffect:
        # Pre-0.4.0 devices use the original color and their configured brightness ceiling.
        legacy = {k: v for k, v in payload.items() if k != "effect"}
        reply = api(settings, path, dict(legacy, brightness=1))
    action = reply["actionID"]
    if not re.fullmatch(r"[a-f0-9]{32}", action):
        raise ValueError("Invalid receipt")
    if wait:
        deadline = time.monotonic() + 12
        while reply["status"] == "queued" and time.monotonic() < deadline:
            time.sleep(.8)
            reply = api(settings, "actions/" + action)
            if reply["actionID"] != action or reply.get("deviceID", settings.device) != settings.device:
                raise ValueError("Invalid receipt")
    return reply["status"]


def send_status(settings, phase, wait=False):
    return send(settings, COLORS[phase], wait, effect=EFFECTS.get(phase))
