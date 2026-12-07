import base64
import binascii
import struct
import sys
import zlib
from array import array
from dataclasses import dataclass
from typing import Dict, List

from .model import MAX_CHANNELS, MAX_WAV_BYTES, RATE, InputError

QUOTE = "BS.1770-5 says its filter coefficients " + chr(34) + "are for a sampling rate of 48 kHz" + chr(34)


@dataclass
class Wav:
    rate: int
    bits: int
    channels: List[array]


def unpack_text(data: bytes) -> bytes:
    """A .wav.z64 file is base64 text of a zlib-compressed WAV, so samples can be ASCII."""
    try:
        raw = base64.b64decode(b"".join(data.split()), validate=True)
        packer = zlib.decompressobj()
        out = packer.decompress(raw, MAX_WAV_BYTES + 1)
        while packer.unconsumed_tail and len(out) <= MAX_WAV_BYTES:
            prev_tail_len = len(packer.unconsumed_tail)
            chunk = packer.decompress(packer.unconsumed_tail, MAX_WAV_BYTES + 1 - len(out))
            out += chunk
            if not chunk and len(packer.unconsumed_tail) == prev_tail_len:
                break
        if len(out) <= MAX_WAV_BYTES:
            out += packer.flush()
    except (binascii.Error, zlib.error):
        raise InputError("not valid base64 zlib text")
    if len(out) > MAX_WAV_BYTES:
        raise InputError("WAV is larger than " + str(MAX_WAV_BYTES) + " bytes")
    if not packer.eof or packer.unused_data:
        raise InputError("not valid base64 zlib text")
    return out


def read_chunks(data: bytes, end: int) -> Dict[bytes, bytes]:
    chunks: Dict[bytes, bytes] = {}
    pos = 12
    while pos + 8 <= end:
        tag = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        if pos + 8 + size > end:
            raise InputError("WAV chunk is truncated")
        body = data[pos + 8:pos + 8 + size]
        if tag not in chunks:
            chunks[tag] = body
        pos += 8 + size + (size & 1)
    if pos < end:
        raise InputError("WAV chunk is truncated")
    return chunks


def parse_wav(data: bytes) -> Wav:
    if len(data) > MAX_WAV_BYTES:
        raise InputError("WAV is larger than " + str(MAX_WAV_BYTES) + " bytes")
    if len(data) < 12 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise InputError("not a RIFF WAVE file")
    riff_size = struct.unpack("<I", data[4:8])[0]
    if riff_size < 4:
        raise InputError("not a RIFF WAVE file")
    end = 8 + riff_size
    if end > len(data):
        raise InputError("WAV is truncated")
    chunks = read_chunks(data, end)
    fmt = chunks.get(b"fmt ")
    pcm = chunks.get(b"data")
    if fmt is None or len(fmt) < 16 or pcm is None:
        raise InputError("WAV has no fmt or data chunk")
    tag, count, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag != 1 or bits not in (16, 24):
        raise InputError("WAV is not 16- or 24-bit PCM (format " + str(tag) + ", " + str(bits) + " bits)")
    if rate != RATE:
        raise InputError("sample rate " + str(rate) + " Hz is not supported; " + QUOTE)
    if count < 1 or count > MAX_CHANNELS:
        raise InputError("WAV has " + str(count) + " channels; 1 to " + str(MAX_CHANNELS) + " are supported")
    width = bits // 8
    frame_bytes = width * count
    if len(pcm) % frame_bytes != 0:
        raise InputError("WAV data chunk has an incomplete PCM frame")
    if bits == 16:
        raw = array("h")
        raw.frombytes(pcm)
        if sys.byteorder == "big":
            raw.byteswap()
        values = array("d", (v / 32768.0 for v in raw))
    else:
        b0, b1, b2 = pcm[0::3], pcm[1::3], pcm[2::3]
        values = array("d", ((((((c << 16) | (b << 8) | a) ^ 8388608) - 8388608) / 8388608.0) for a, b, c in zip(b0, b1, b2)))
    return Wav(rate, bits, [values[c::count] for c in range(count)])
