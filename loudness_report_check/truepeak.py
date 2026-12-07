import math
from typing import List, Sequence, Tuple

from .model import FLOOR_DB

# ITU-R BS.1770-5 Annex 2: example 48-tap, 4-phase FIR interpolating filter (4 phases of 12 taps).
# Phase 3 is the mirror of phase 0 and phase 2 the mirror of phase 1.
PHASES: Tuple[Tuple[float, ...], ...] = (
    (0.0017089843750, 0.0109863281250, -0.0196533203125, 0.0332031250000, -0.0594482421875, 0.1373291015625,
     0.9721679687500, -0.1022949218750, 0.0476074218750, -0.0266113281250, 0.0148925781250, -0.0083007812500),
    (-0.0291748046875, 0.0292968750000, -0.0517578125000, 0.0891113281250, -0.1665039062500, 0.4650878906250,
     0.7797851562500, -0.2003173828125, 0.1015625000000, -0.0582275390625, 0.0330810546875, -0.0189208984375),
    (-0.0189208984375, 0.0330810546875, -0.0582275390625, 0.1015625000000, -0.2003173828125, 0.7797851562500,
     0.4650878906250, -0.1665039062500, 0.0891113281250, -0.0517578125000, 0.0292968750000, -0.0291748046875),
    (-0.0083007812500, 0.0148925781250, -0.0266113281250, 0.0476074218750, -0.1022949218750, 0.9721679687500,
     0.1373291015625, -0.0594482421875, 0.0332031250000, -0.0196533203125, 0.0109863281250, 0.0017089843750),
)
GAIN_DB = 20.0 * math.log10(4.0)
TAPS = 12


def to_db(linear: float) -> float:
    return 20.0 * math.log10(linear) if linear > 0.0 else FLOOR_DB


def interpolated_peak(x: Sequence[float]) -> float:
    """Largest absolute value of the 4x interpolated signal, after attenuating the input by 1/4."""
    pad = [0.0] * (TAPS - 1)
    p = pad + [v * 0.25 for v in x] + pad
    length = len(x) + TAPS - 1
    best = 0.0
    for taps in PHASES:
        acc = [taps[0] * v for v in p[TAPS - 1:TAPS - 1 + length]]
        for m in range(1, TAPS):
            h = taps[m]
            acc = [a + h * v for a, v in zip(acc, p[TAPS - 1 - m:TAPS - 1 - m + length])]
        best = max(best, max(acc), -min(acc))
    return best


def peaks(channels: Sequence[Sequence[float]]) -> Tuple[float, float]:
    """Return (true peak in dBTP, sample peak in dBFS) over all channels."""
    sample = 0.0
    true = 0.0
    done: List[Sequence[float]] = []
    for x in channels:
        if not x:
            continue
        sample = max(sample, max(x), -min(x))
        if any(other is x or other == x for other in done):
            continue
        done.append(x)
        true = max(true, interpolated_peak(x))
    return to_db(true) + GAIN_DB if true > 0.0 else FLOOR_DB, to_db(sample)
