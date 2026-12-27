from dataclasses import dataclass, field
import re

HOSTS = {"cn": "smart.c2345.com", "us": "smart-us.c2345.com"}
COLORS = {"working": "298BFF", "waiting": "FF8600", "done": "00DA58",
          "interrupted": "FF2828", "message": "B740FF", "off": "000000"}
EVENTS = {"UserPromptSubmit": "working", "Stop": "done", "Interrupt": "interrupted"}
EFFECTS = {"working": "breathe", "waiting": "breathe", "done": "steady", "interrupted": "steady"}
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
