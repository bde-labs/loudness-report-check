import json
import math
from typing import Any, Dict, List, Optional

from .model import CHANNEL_NAMES, MAX_ITEMS, MAX_REPORT_BYTES, InputError, Item, Profile

R128 = Profile("r128", -23.0, 0.2, -1.0)
R128_LIVE = Profile("r128_live", -23.0, 1.0, -1.0)


def number(value: Any, what: str, low: float = -1000.0, high: float = 1000.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise InputError(what + " must be a number from " + str(low) + " to " + str(high))
    return float(value)


def text(value: Any, what: str) -> str:
    if not isinstance(value, str) or value == "" or len(value) > 200:
        raise InputError(what + " must be a non-empty string of at most 200 characters")
    return value


def parse_profile(value: Any) -> Profile:
    if value == "r128":
        return R128
    if value == "r128_live":
        return R128_LIVE
    if not isinstance(value, dict):
        raise InputError("profile must be r128, r128_live or an object")
    for key in ("target_lufs", "tolerance_lu", "max_true_peak_dbtp"):
        if key not in value:
            raise InputError("profile is missing " + key)
    return Profile("custom", number(value["target_lufs"], "target_lufs"), number(value["tolerance_lu"], "tolerance_lu", 0.0, 100.0), number(value["max_true_peak_dbtp"], "max_true_peak_dbtp"))


def optional_number(raw: Dict[str, Any], key: str) -> Optional[float]:
    return number(raw[key], key) if key in raw else None


def parse_item(raw: Any, seen: List[str]) -> Item:
    if not isinstance(raw, dict):
        raise InputError("each item must be an object")
    for key in ("id", "wav", "channels", "profile", "stated_integrated_lufs"):
        if key not in raw:
            raise InputError("item is missing " + key)
    item_id = text(raw["id"], "id")
    if item_id in seen:
        raise InputError("item " + item_id + ": id is repeated")
    seen.append(item_id)
    names = raw["channels"]
    if not isinstance(names, list) or not names or any(n not in CHANNEL_NAMES for n in names):
        raise InputError("item " + item_id + ": channels must be a list of " + ", ".join(CHANNEL_NAMES))
    note = raw.get("note", "")
    if not isinstance(note, str):
        raise InputError("item " + item_id + ": note must be a string")
    try:
        return Item(item_id, text(raw["wav"], "wav"), list(names), parse_profile(raw["profile"]), number(raw["stated_integrated_lufs"], "stated_integrated_lufs"),
                    optional_number(raw, "stated_true_peak_dbtp"), optional_number(raw, "stated_sample_peak_dbfs"), note)
    except InputError as exc:
        raise InputError("item " + item_id + ": " + str(exc))


def parse_report(data: bytes) -> List[Item]:
    if len(data) > MAX_REPORT_BYTES:
        raise InputError("larger than " + str(MAX_REPORT_BYTES) + " bytes")
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise InputError("invalid JSON")
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        raise InputError("missing key items (a list)")
    if not 1 <= len(doc["items"]) <= MAX_ITEMS:
        raise InputError("items must have 1 to " + str(MAX_ITEMS) + " entries")
    seen: List[str] = []
    return [parse_item(raw, seen) for raw in doc["items"]]
