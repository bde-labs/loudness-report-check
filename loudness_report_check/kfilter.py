import cmath
import math
from array import array
from typing import Sequence

# ITU-R BS.1770-5 Annex 1, Table 1 (stage 1, head shelf) and Table 2 (stage 2, high-pass).
# The Recommendation states these coefficients are for a sampling rate of 48 kHz.
B1 = (1.53512485958697, -2.69169618940638, 1.19839281085285)
A1 = (-1.69065929318241, 0.73248077421585)
B2 = (1.0, -2.0, 1.0)
A2 = (-1.99004745483398, 0.99007225036621)


def k_weight(x: Sequence[float]) -> array:
    """Apply stage 1 then stage 2 (direct form II) with zero start-up state."""
    b0, b1, b2 = B1
    a1, a2 = A1
    c0, c1, c2 = B2
    d1, d2 = A2
    s1 = s2 = t1 = t2 = 0.0
    out = array("d")
    push = out.append
    for v in x:
        w = v - a1 * s1 - a2 * s2
        y = b0 * w + b1 * s1 + b2 * s2
        s2 = s1
        s1 = w
        u = y - d1 * t1 - d2 * t2
        push(c0 * u + c1 * t1 + c2 * t2)
        t2 = t1
        t1 = u
    return out


def stage_response(b: Sequence[float], a: Sequence[float], hz: float, rate: float) -> complex:
    z1 = cmath.exp(complex(0.0, -2.0 * math.pi * hz / rate))
    z2 = z1 * z1
    return (b[0] + b[1] * z1 + b[2] * z2) / (1.0 + a[0] * z1 + a[1] * z2)


def k_gain_db(hz: float) -> float:
    """Magnitude of the two stages together at 48 kHz, in dB."""
    h = stage_response(B1, A1, hz, 48000.0) * stage_response(B2, A2, hz, 48000.0)
    return 20.0 * math.log10(abs(h))
