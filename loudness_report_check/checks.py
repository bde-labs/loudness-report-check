from typing import List, Optional, Sequence

from .loudness import integrated_loudness
from .model import BLOCK, CHECKS, SEVERITIES, Finding, Item
from .truepeak import peaks


def f2(value: float) -> str:
    return "%.2f" % value


def audit_item(item: Item, channels: Sequence[Sequence[float]]) -> List[Finding]:
    out: List[Finding] = []

    def add(check: str, severity: str, message: str) -> None:
        out.append(Finding(item.id, check, severity, message))

    measured = integrated_loudness(channels, item.channels)
    if measured is None:
        if len(channels[0]) < BLOCK:
            add("integrated", "error", "file is shorter than one 400 ms block")
        else:
            add("integrated", "error", "no block above -70 LKFS")
    else:
        add("integrated", "info", "measured " + f2(measured) + " LUFS, stated " + f2(item.stated_integrated))
    true_peak, sample_peak = peaks(channels)
    add("true_peak", "info", "measured true peak " + f2(true_peak) + " dBTP, sample peak " + f2(sample_peak) + " dBFS")
    if measured is not None and abs(measured - item.stated_integrated) > 0.2:
        add("claims", "error", "stated " + f2(item.stated_integrated) + " LUFS but measured " + f2(measured) + " LUFS (QC tolerance 0.2 LU)")
    stated_tp = item.stated_true_peak
    if stated_tp is not None:
        delta = stated_tp - true_peak
        if delta > 0.2 or delta < -0.4:
            add("claims", "error", "stated true peak " + f2(stated_tp) + " dBTP but measured " + f2(true_peak) + " dBTP (allowed +0.2/-0.4 dB)")
        if abs(stated_tp - sample_peak) <= 0.05 and true_peak - sample_peak >= 0.5:
            add("claims", "warning", "sample peak reported as true peak: stated " + f2(stated_tp) + " equals the sample peak " + f2(sample_peak) + " dBFS, true peak is " + f2(true_peak) + " dBTP")
    if item.stated_sample_peak is not None and abs(item.stated_sample_peak - sample_peak) > 0.1:
        add("claims", "error", "stated sample peak " + f2(item.stated_sample_peak) + " dBFS but measured " + f2(sample_peak) + " dBFS (tolerance 0.1 dB)")
    profile = item.profile
    if measured is not None and abs(measured - profile.target) > profile.tolerance:
        add("profile", "error", "measured " + f2(measured) + " LUFS is outside " + profile.name + " " + f2(profile.target) + " +/- " + f2(profile.tolerance) + " LU")
    if true_peak > profile.max_true_peak:
        add("profile", "error", "measured true peak " + f2(true_peak) + " dBTP is above the " + profile.name + " limit " + f2(profile.max_true_peak) + " dBTP")
    if profile.name == "custom" and profile.tolerance == 0.5 and "r128" in (item.id + " " + item.note).lower():
        add("profile", "info", "+/- 0.5 LU was EBU R 128 V3 (2014) wording; the 2023 text has +/- 1.0 LU for live programmes and +/- 0.2 LU for QC measurement")
    out.sort(key=lambda f: (CHECKS.index(f.check), SEVERITIES.index(f.severity), f.message))
    return out
