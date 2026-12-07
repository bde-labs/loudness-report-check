from dataclasses import dataclass
from typing import List, Optional

NL = chr(10)
RATE = 48000
BLOCK = 19200
STEP = 4800
MAX_REPORT_BYTES = 200000
MAX_WAV_BYTES = 16777216
MAX_ITEMS = 100
MAX_CHANNELS = 8
FLOOR_DB = -200.0
CHANNEL_NAMES = ("L", "R", "C", "Ls", "Rs", "LFE")
CHECKS = ("integrated", "true_peak", "claims", "profile")
SEVERITIES = ("error", "warning", "info")


class InputError(Exception):
    pass


@dataclass
class Profile:
    name: str
    target: float
    tolerance: float
    max_true_peak: float


@dataclass
class Item:
    id: str
    wav: str
    channels: List[str]
    profile: Profile
    stated_integrated: float
    stated_true_peak: Optional[float]
    stated_sample_peak: Optional[float]
    note: str


@dataclass
class Finding:
    item: str
    check: str
    severity: str
    message: str
