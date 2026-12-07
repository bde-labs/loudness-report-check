import base64
import contextlib
import io
import json
import math
import os
import struct
import tempfile
import unittest
import zlib
from array import array
from typing import Dict, List, Optional, Sequence, Tuple

from loudness_report_check import cli
from loudness_report_check.checks import audit_item
from loudness_report_check.kfilter import k_gain_db
from loudness_report_check.loudness import integrated_loudness
from loudness_report_check.model import MAX_WAV_BYTES, InputError, Item, Profile
from loudness_report_check.report import R128, R128_LIVE
from loudness_report_check.truepeak import PHASES, peaks
from loudness_report_check.wav import parse_wav

HERE = os.path.dirname(os.path.abspath(__file__))
NL = chr(10)
RATE = 48000


def tone(db: float, seconds: float) -> array:
    amp = 10 ** (db / 20.0)
    return array("d", (amp * math.sin(2 * math.pi * 1000.0 * k / RATE) for k in range(int(round(seconds * RATE)))))


def join(*parts: array) -> array:
    out = array("d")
    for part in parts:
        out += part
    return out


def stereo(x: array) -> Tuple[array, array]:
    return (x, x)


def level(x: Sequence[float]) -> float:
    return integrated_loudness([x, x], ["L", "R"]) or 0.0


def faded_sine(cycles: float, amp: float, phase_deg: float, count: int = 4800) -> array:
    fade = 480
    out = array("d")
    for k in range(count):
        gain = min(1.0, k / fade, (count - 1 - k) / fade)
        out.append(gain * amp * math.sin(2 * math.pi * cycles * k + math.radians(phase_deg)))
    return out


def true_peak_db(x: array) -> float:
    return peaks([x, x])[0]


def wav_bytes(channels: Sequence[Sequence[float]], bits: int = 16, rate: int = RATE, tag: int = 1) -> bytes:
    width = bits // 8
    frames = len(channels[0])
    if bits == 16:
        body = struct.pack("<%dh" % (frames * len(channels)), *[int(round(c[i] * 32767.0)) for i in range(frames) for c in channels])
    elif bits == 24:
        body = b"".join(int(round(c[i] * 8388607.0)).to_bytes(3, "little", signed=True) for i in range(frames) for c in channels)
    else:
        body = struct.pack("<%df" % (frames * len(channels)), *[c[i] for i in range(frames) for c in channels])
    fmt = struct.pack("<HHIIHH", tag, len(channels), rate, rate * width * len(channels), width * len(channels), bits)
    return b"RIFF" + struct.pack("<I", 36 + len(body)) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(body)) + body


def report(**kw: object) -> bytes:
    item: Dict[str, object] = {"id": "a", "wav": "a.wav", "channels": ["L", "R"], "profile": "r128", "stated_integrated_lufs": -23.0}
    item.update(kw)
    return json.dumps({"items": [item]}).encode("utf-8")


def run(args: List[str], files: Dict[str, bytes]) -> Tuple[int, str, str]:
    def reader(path: str) -> bytes:
        if path in files:
            return files[path]
        raise OSError("missing")

    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args, reader)
    return code, out.getvalue(), err.getvalue()


def item(profile: Profile = R128, stated: float = -23.0, tp: Optional[float] = None, note: str = "", names: Optional[List[str]] = None) -> Item:
    return Item("a", "a.wav", names or ["L", "R"], profile, stated, tp, None, note)


def pairs(items: Item, x: array) -> List[Tuple[str, str]]:
    return [(f.check, f.severity) for f in audit_item(items, [x, x]) if f.severity != "info"]


SHORT = tone(-23.0, 2.0)
SHORT_QUIET = tone(-33.0, 2.0)
CASE16 = faded_sine(0.25, 0.5, 45.0)


class IntegratedTests(unittest.TestCase):
    def test_case_1_stereo_minus_23(self) -> None:
        self.assertAlmostEqual(level(tone(-23.0, 20.0)), -22.9933, places=3)

    def test_case_2_stereo_minus_33(self) -> None:
        self.assertAlmostEqual(level(tone(-33.0, 20.0)), -32.9933, places=3)

    def test_case_3_relative_gate_drops_quiet_blocks(self) -> None:
        x = join(tone(-36.0, 10.0), tone(-23.0, 60.0), tone(-36.0, 10.0))
        self.assertAlmostEqual(level(x), -23.0139, places=3)

    def test_case_4_absolute_gate_drops_very_quiet_blocks(self) -> None:
        x = join(tone(-72.0, 10.0), tone(-36.0, 10.0), tone(-23.0, 60.0), tone(-36.0, 10.0), tone(-72.0, 10.0))
        self.assertAlmostEqual(level(x), -23.0139, places=3)

    def test_case_5_loud_burst_between_quiet_parts(self) -> None:
        x = join(tone(-26.0, 20.0), tone(-20.0, 20.1), tone(-26.0, 20.0))
        self.assertAlmostEqual(level(x), -22.9787, places=3)

    def test_case_6_five_channels_with_weights(self) -> None:
        left, centre, surround = tone(-28.0, 20.0), tone(-24.0, 20.0), tone(-30.0, 20.0)
        got = integrated_loudness([left, left, centre, surround, surround], ["L", "R", "C", "Ls", "Rs"])
        assert got is not None
        self.assertAlmostEqual(got, -23.0163, places=3)

    def test_lfe_channel_is_excluded(self) -> None:
        x = tone(-23.0, 2.0)
        with_lfe = integrated_loudness([x, x, tone(-3.0, 2.0)], ["L", "R", "LFE"])
        self.assertEqual(with_lfe, integrated_loudness([x, x], ["L", "R"]))

    def test_digital_silence_has_no_block(self) -> None:
        silence = array("d", bytes(8 * 96000))
        self.assertIsNone(integrated_loudness([silence, silence], ["L", "R"]))
        found = audit_item(item(), [silence, silence])
        self.assertEqual([(f.check, f.severity, f.message) for f in found if f.severity == "error"][0], ("integrated", "error", "no block above -70 LKFS"))

    def test_file_shorter_than_one_block_is_error(self) -> None:
        short = tone(-23.0, 0.3)
        self.assertIsNone(integrated_loudness([short], ["C"]))
        self.assertEqual(audit_item(item(names=["C"]), [short])[0].message, "file is shorter than one 400 ms block")


class KFilterTests(unittest.TestCase):
    def test_k_filter_gain_at_997_hz(self) -> None:
        self.assertAlmostEqual(k_gain_db(997.0), 0.691, delta=0.001)

    def test_true_peak_table_phases_mirror(self) -> None:
        self.assertEqual(PHASES[0], PHASES[3][::-1])
        self.assertEqual(PHASES[1], PHASES[2][::-1])
        self.assertAlmostEqual(sum(PHASES[0]), 1.001587, places=6)
        self.assertAlmostEqual(sum(PHASES[1]), 0.973022, places=6)


class TruePeakTests(unittest.TestCase):
    def test_case_15_fs_over_4_zero_degrees(self) -> None:
        self.assertAlmostEqual(true_peak_db(faded_sine(0.25, 0.5, 0.0)), -6.218, delta=0.01)

    def test_case_16_fs_over_4_45_degrees(self) -> None:
        self.assertAlmostEqual(true_peak_db(CASE16), -5.976, delta=0.01)

    def test_case_16_sample_peak(self) -> None:
        self.assertAlmostEqual(peaks([CASE16])[1], -9.03, delta=0.005)

    def test_case_17_fs_over_6_60_degrees(self) -> None:
        self.assertAlmostEqual(true_peak_db(faded_sine(1.0 / 6.0, 0.5, 60.0)), -6.316, delta=0.01)

    def test_case_18_fs_over_8_67_5_degrees(self) -> None:
        self.assertAlmostEqual(true_peak_db(faded_sine(0.125, 0.5, 67.5)), -6.028, delta=0.01)

    def test_case_19_fs_over_4_amplitude_1_41(self) -> None:
        self.assertAlmostEqual(true_peak_db(faded_sine(0.25, 1.41, 45.0)), 3.029, delta=0.01)

    def test_cases_15_to_19_inside_ebu_tolerance(self) -> None:
        cases = [(0.25, 0.5, 0.0, -6.0), (0.25, 0.5, 45.0, -6.0), (1.0 / 6.0, 0.5, 60.0, -6.0), (0.125, 0.5, 67.5, -6.0), (0.25, 1.41, 45.0, 3.0)]
        for cycles, amp, phase, expected in cases:
            got = true_peak_db(faded_sine(cycles, amp, phase))
            self.assertTrue(expected - 0.4 <= got <= expected + 0.2, (cycles, got))

    def test_silence_has_floor_peaks(self) -> None:
        self.assertEqual(peaks([array("d", bytes(80))]), (-200.0, -200.0))


class ClaimsAndProfileTests(unittest.TestCase):
    def test_case_1_stated_minus_23_with_r128_is_clean(self) -> None:
        self.assertEqual(pairs(item(), SHORT), [])
        files = {"a.wav": wav_bytes([SHORT, SHORT]), "r.json": report()}
        code, out, err = run(["r.json"], files)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("reports: 1, items: 1, errors: 0, warnings: 0", out)

    def test_stated_minus_22_5_is_claim_error(self) -> None:
        self.assertEqual(pairs(item(stated=-22.5), SHORT), [("claims", "error")])

    def test_case_2_with_r128_is_profile_error(self) -> None:
        self.assertEqual(pairs(item(stated=-33.0), SHORT_QUIET), [("profile", "error")])

    def test_case_2_with_r128_live_is_still_profile_error(self) -> None:
        self.assertEqual(pairs(item(profile=R128_LIVE, stated=-33.0), SHORT_QUIET), [("profile", "error")])

    def test_live_profile_accepts_one_lu(self) -> None:
        x = tone(-24.0, 2.0)
        self.assertEqual(pairs(item(profile=R128_LIVE, stated=-24.0), x), [])
        self.assertEqual(pairs(item(profile=R128, stated=-24.0), x), [("profile", "error")])

    def test_case_16_stated_minus_9_is_error_and_warning(self) -> None:
        profile = Profile("custom", -3.0, 30.0, -1.0)
        long16 = faded_sine(0.25, 0.5, 45.0, 48000)
        got = pairs(item(profile=profile, stated=level(long16), tp=-9.0), long16)
        self.assertEqual(got, [("claims", "error"), ("claims", "warning")])

    def test_true_peak_over_limit_is_profile_error(self) -> None:
        profile = Profile("custom", -23.0, 30.0, -30.0)
        self.assertEqual(pairs(item(profile=profile), SHORT), [("profile", "error")])

    def test_stated_sample_peak_is_checked(self) -> None:
        bad = Item("a", "a.wav", ["L", "R"], R128, -23.0, None, -20.0, "")
        self.assertEqual(pairs(bad, SHORT), [("claims", "error")])

    def test_half_lu_custom_profile_named_r128_is_info(self) -> None:
        profile = Profile("custom", -23.0, 0.5, -1.0)
        found = audit_item(item(profile=profile, note="R128 delivery"), [SHORT, SHORT])
        self.assertEqual([f.message[:14] for f in found if f.check == "profile"], ["+/- 0.5 LU was"])
        self.assertEqual(pairs(item(profile=profile, note="R128 delivery"), SHORT), [])


class WavAndCliTests(unittest.TestCase):
    def test_16_and_24_bit_wavs_are_read(self) -> None:
        x = tone(-20.0, 0.1)
        for bits in (16, 24):
            wav = parse_wav(wav_bytes([x, x], bits))
            self.assertEqual((wav.rate, wav.bits, len(wav.channels), len(wav.channels[0])), (RATE, bits, 2, 4800))
            self.assertAlmostEqual(max(wav.channels[1]), 0.1, places=3)

    def test_44_1_khz_wav_exits_2(self) -> None:
        files = {"a.wav": wav_bytes([SHORT, SHORT], rate=44100), "r.json": report()}
        code, out, err = run(["r.json"], files)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("are for a sampling rate of 48 kHz", err)
        self.assertTrue(err.startswith("error: r.json: item a: a.wav: sample rate 44100 Hz is not supported"))

    def test_32_bit_float_wav_exits_2(self) -> None:
        files = {"a.wav": wav_bytes([SHORT, SHORT], bits=32, tag=3), "r.json": report()}
        code, out, err = run(["r.json"], files)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("is not 16- or 24-bit PCM", err)

    def test_channel_count_mismatch_exits_2(self) -> None:
        files = {"a.wav": wav_bytes([SHORT]), "r.json": report()}
        code, out, err = run(["r.json"], files)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: r.json: item a: channels lists 2 entries but the file has 1 channels" + NL)

    def test_bad_reports_exit_2(self) -> None:
        wav = wav_bytes([SHORT, SHORT])
        bad = {"invalid JSON": b"{", "missing key items": b"{}", "item is missing wav": json.dumps({"items": [{"id": "a"}]}).encode("utf-8")}
        for message, data in bad.items():
            code, out, err = run(["r.json"], {"r.json": data, "a.wav": wav})
            self.assertEqual((code, out), (2, ""))
            self.assertIn(message, err)
        for key, value in (("profile", "loud"), ("channels", ["X"]), ("stated_integrated_lufs", "loud")):
            code, out, err = run(["r.json"], {"r.json": report(**{key: value}), "a.wav": wav})
            self.assertEqual((code, out), (2, ""), key)

    def test_unreadable_files_and_bad_flags_exit_2(self) -> None:
        self.assertEqual(run(["gone.json"], {})[2], "error: gone.json: cannot read file" + NL)
        code, out, err = run(["r.json"], {"r.json": report()})
        self.assertEqual((code, err), (2, "error: r.json: item a: cannot read a.wav" + NL))
        for argv in (["--bogus", "r.json"], [], ["--json", "--json", "r.json"]):
            self.assertEqual(run(argv, {})[0], 2)

    def test_wav_is_resolved_next_to_the_report(self) -> None:
        files = {os.path.join("dir", "a.wav"): wav_bytes([SHORT, SHORT]), os.path.join("dir", "r.json"): report()}
        self.assertEqual(run([os.path.join("dir", "r.json")], files)[0], 0)

    def test_json_output(self) -> None:
        files = {"a.wav": wav_bytes([SHORT, SHORT]), "r.json": report(stated_integrated_lufs=-22.5)}
        code, out, err = run(["--json", "r.json"], files)
        data = json.loads(out)
        self.assertEqual((code, data["errors"], data["items"]), (1, 1, 1))
        self.assertIn("claims", [f["check"] for f in data["findings"]])

    def test_valid_sample_report_exits_0(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([os.path.join(HERE, "..", "samples", "valid.json")])
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("items: 2, errors: 0, warnings: 0", out.getvalue())

    def test_fail_sample_report_exits_1(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([os.path.join(HERE, "..", "samples", "fail.json")])
        self.assertEqual((code, err.getvalue()), (1, ""))
        self.assertIn("items: 3, errors: 3, warnings: 1", out.getvalue())

    def test_text_z64_wav_is_decoded(self) -> None:
        bad = {"a.wav.z64": b"not base64 !!!", "r.json": report(wav="a.wav.z64")}
        code, out, err = run(["r.json"], bad)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not valid base64 zlib text", err)

    def test_oversized_wav_exits_2(self) -> None:
        pcm_size = MAX_WAV_BYTES
        fmt = struct.pack("<HHIIHH", 1, 2, RATE, RATE * 4, 4, 16)
        header = b"RIFF" + struct.pack("<I", 36 + pcm_size) + b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", pcm_size)
        big = header + b"\x00" * pcm_size
        with self.assertRaises(InputError) as ctx:
            parse_wav(big)
        self.assertIn("larger than " + str(MAX_WAV_BYTES) + " bytes", str(ctx.exception))
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = os.path.join(tmp, "a.wav")
            rep_path = os.path.join(tmp, "r.json")
            with open(wav_path, "wb") as fh:
                fh.write(big)
            with open(rep_path, "wb") as fh:
                fh.write(report())
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main([rep_path])
            self.assertEqual((code, out.getvalue()), (2, ""))
            self.assertIn("larger than " + str(MAX_WAV_BYTES) + " bytes", err.getvalue())

    def test_truncated_wav_chunk_exits_2(self) -> None:
        raw = wav_bytes([SHORT, SHORT])
        code, out, err = run(["r.json"], {"a.wav": raw[:-4], "r.json": report()})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("truncated", err)

    def test_wav_truncated_at_chunk_boundary_exits_2(self) -> None:
        base = wav_bytes([SHORT, SHORT])
        junk = b"JUNK" + struct.pack("<I", 8) + b"\x00" * 8
        with_junk = b"RIFF" + struct.pack("<I", len(base) - 8 + len(junk)) + base[8:] + junk
        # Truncate right at the chunk boundary, removing the trailing JUNK chunk.
        truncated = with_junk[:-len(junk)]
        code, out, err = run(["r.json"], {"a.wav": truncated, "r.json": report()})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("WAV is truncated", err)
        # Also reject a truncated chunk header inside the declared RIFF container.
        short_header = b"RIFF" + struct.pack("<I", len(base) - 8 + 4) + base[8:] + b"JUNK"
        code, out, err = run(["r.json"], {"a.wav": short_header, "r.json": report()})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("WAV chunk is truncated", err)
        # Also reject a chunk body overflowing the declared RIFF container even when trailing bytes exist.
        bad_riff = b"RIFF" + struct.pack("<I", len(base) - 12) + base[8:]
        code, out, err = run(["r.json"], {"a.wav": bad_riff, "r.json": report()})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("WAV chunk is truncated", err)

    def test_large_encoded_z64_within_decoded_limit_succeeds(self) -> None:
        raw = wav_bytes([SHORT, SHORT])
        encoded = base64.b64encode(zlib.compress(raw)) + b"\n" * (MAX_WAV_BYTES + 1)
        self.assertGreater(len(encoded), MAX_WAV_BYTES)
        code, out, err = run(["r.json"], {"a.wav.z64": encoded, "r.json": report(wav="a.wav.z64")})
        self.assertEqual((code, err), (0, ""))
        self.assertIn("errors: 0", out)
        with tempfile.TemporaryDirectory() as tmp:
            z64_path = os.path.join(tmp, "a.wav.z64")
            rep_path = os.path.join(tmp, "r.json")
            with open(z64_path, "wb") as fh:
                fh.write(encoded)
            with open(rep_path, "wb") as fh:
                fh.write(report(wav="a.wav.z64"))
            out_buf, err_buf = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                code = cli.main([rep_path])
            self.assertEqual((code, err_buf.getvalue()), (0, ""))
            self.assertIn("errors: 0", out_buf.getvalue())

    def test_oversized_decoded_z64_exits_2(self) -> None:
        encoded = base64.b64encode(zlib.compress(b"\x00" * (MAX_WAV_BYTES + 1)))
        code, out, err = run(["r.json"], {"a.wav.z64": encoded, "r.json": report(wav="a.wav.z64")})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("larger than " + str(MAX_WAV_BYTES) + " bytes", err)

    def test_truncated_zlib_z64_exits_2(self) -> None:
        raw = wav_bytes([SHORT, SHORT])
        compressed = zlib.compress(raw)
        # Drop the trailing 4-byte zlib checksum so decompress() yields full bytes with eof=False.
        truncated = base64.b64encode(compressed[:-4])
        code, out, err = run(["r.json"], {"a.wav.z64": truncated, "r.json": report(wav="a.wav.z64")})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not valid base64 zlib text", err)
        # Also reject trailing garbage appended after a valid zlib stream.
        trailing = base64.b64encode(compressed + b"\x00")
        code, out, err = run(["r.json"], {"a.wav.z64": trailing, "r.json": report(wav="a.wav.z64")})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not valid base64 zlib text", err)

    def test_incomplete_pcm_frame_exits_2(self) -> None:
        base = wav_bytes([SHORT, SHORT])
        # Locate the data chunk and remove 1 PCM byte while keeping RIFF and data chunk lengths valid.
        data_pos = base.index(b"data")
        data_size = struct.unpack("<I", base[data_pos + 4:data_pos + 8])[0]
        bad_size = data_size - 1
        pcm_trimmed = base[data_pos + 8:data_pos + 8 + bad_size]
        pad = b"\x00" if (bad_size & 1) else b""
        rebuilt_body = base[8:data_pos] + b"data" + struct.pack("<I", bad_size) + pcm_trimmed + pad
        malformed = b"RIFF" + struct.pack("<I", len(rebuilt_body)) + rebuilt_body
        with self.assertRaises(InputError) as ctx:
            parse_wav(malformed)
        self.assertIn("incomplete PCM frame", str(ctx.exception))
        code, out, err = run(["r.json"], {"a.wav": malformed, "r.json": report()})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("incomplete PCM frame", err)


if __name__ == "__main__":
    unittest.main()
