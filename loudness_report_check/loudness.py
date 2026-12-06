import math
from typing import Dict, List, Optional, Sequence

from .kfilter import k_weight
from .model import BLOCK, STEP

WEIGHTS: Dict[str, float] = {"L": 1.0, "R": 1.0, "C": 1.0, "Ls": 1.41, "Rs": 1.41, "LFE": 0.0}


def block_count(n: int) -> int:
    return n // STEP - 3 if n >= BLOCK else 0


def segment_sums(y: Sequence[float], count: int) -> List[float]:
    out: List[float] = []
    for k in range(count):
        seg = y[k * STEP:(k + 1) * STEP]
        out.append(sum(v * v for v in seg))
    return out


def channel_powers(x: Sequence[float], blocks: int) -> List[float]:
    sums = segment_sums(k_weight(x), blocks + 3)
    return [(sums[j] + sums[j + 1] + sums[j + 2] + sums[j + 3]) / BLOCK for j in range(blocks)]


def loudness_of(power: float) -> float:
    return -0.691 + 10.0 * math.log10(power) if power > 0.0 else -math.inf


def integrated_loudness(channels: Sequence[Sequence[float]], names: Sequence[str]) -> Optional[float]:
    """BS.1770-5 Annex 1 integrated loudness in LKFS; None when no block passes the gates."""
    blocks = block_count(len(channels[0])) if channels else 0
    if blocks == 0:
        return None
    total = [0.0] * blocks
    seen: List[Sequence[float]] = []
    cached: List[List[float]] = []
    for x, name in zip(channels, names):
        weight = WEIGHTS[name]
        if weight == 0.0:
            continue
        powers: Optional[List[float]] = None
        for other, result in zip(seen, cached):
            if other is x or other == x:
                powers = result
                break
        if powers is None:
            powers = channel_powers(x, blocks)
            seen.append(x)
            cached.append(powers)
        for j in range(blocks):
            total[j] += weight * powers[j]
    loud = [loudness_of(p) for p in total]
    above = [p for p, lj in zip(total, loud) if lj > -70.0]
    if not above:
        return None
    gate = loudness_of(sum(above) / len(above)) - 10.0
    kept = [p for p, lj in zip(total, loud) if lj > -70.0 and lj > gate]
    return loudness_of(sum(kept) / len(kept))
