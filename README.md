# loudness-report-check

Compare delivery-report loudness claims with an ITU-R BS.1770-5 measurement of a local WAV.

[![Checks](https://github.com/bde-labs/loudness-report-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/loudness-report-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/loudness-report-check loudness-report-check path/to/report.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/loudness-report-check
loudness-report-check path/to/report.json

# Or clone the repository and run the module
git clone https://github.com/bde-labs/loudness-report-check.git && cd loudness-report-check
python3 -B -m loudness_report_check samples/valid.json
```

A clean run of the bundled sample prints:

```
samples/valid.json:voice-r128 integrated info: measured -22.99 LUFS, stated -23.00
samples/valid.json:voice-r128 true_peak info: measured true peak -22.99 dBTP, sample peak -23.00 dBFS
samples/valid.json:music-minus14 integrated info: measured -14.00 LUFS, stated -14.00
samples/valid.json:music-minus14 true_peak info: measured true peak -10.99 dBTP, sample peak -11.00 dBFS
reports: 1, items: 2, errors: 0, warnings: 0
```

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/loudness-report-check/issues) or start a [discussion](https://github.com/bde-labs/loudness-report-check/discussions). Run `bash check` from the repository root to verify all tests offline.

An offline checker that measures a WAV file with ITU-R BS.1770-5 and compares the result with the loudness claims in a delivery report. It reads files only; it never normalises, resamples or writes audio, and it never uses the network.

This is an engineering check on synthetic data, not a certified meter. It is 48 kHz only by design: BS.1770-5 gives its filter coefficients for 48 kHz and says other rates need different values, so the tool refuses any other rate instead of guessing. EBU Tech 3341 cases 7, 8 and 20 to 23 are not covered. Momentary and short-term loudness, Loudness Range, dialogue gating and platform-specific rules are out of scope.

## Run

```
python3 -B -m loudness_report_check [--json] REPORT.json...
bash check
```

A report is `{"items": [...]}`. Each item has `id`, `wav` (a path relative to the report), `channels` (a list of L, R, C, Ls, Rs or LFE in file order), `profile` (`r128`, `r128_live` or an object with `target_lufs`, `tolerance_lu`, `max_true_peak_dbtp`), `stated_integrated_lufs`, and optionally `stated_true_peak_dbtp`, `stated_sample_peak_dbfs` and a free-text `note`.

WAV files must be 16- or 24-bit PCM at 48000 Hz. A path ending in `.z64` is read as base64 text of a zlib-compressed WAV; the committed samples use that form so they stay plain text.

Output is one line per finding, `<report>:<id> <check-id> <severity>: <message>`, then a totals line. Exit 0: no `error`. Exit 1: at least one `error`. Exit 2: invalid JSON, a missing key, a WAV that is not 16- or 24-bit PCM, a channel list whose length differs from the file, or a sample rate other than 48000 Hz (one `error:` line on stderr, nothing on stdout).

## Checks

- `integrated`: BS.1770-5 Annex 1. Two biquads with the Table 1 and 2 coefficients, channel weights (L, R, C 1.0; Ls, Rs 1.41; LFE excluded), 400 ms blocks every 100 ms, the -70 absolute gate and a relative gate 10 LU below the gated loudness. Silence gives an `error`.
- `true_peak`: Annex 2. The input is attenuated 12.04 dB, interpolated 4 times with the Annex 2 48-tap table (4 phases of 12 taps, transcribed in `truepeak.py`), and the absolute maximum is scaled back. The plain sample peak is shown next to it.
- `claims`: a stated integrated loudness more than 0.2 LU from the measurement is an `error`. A stated true peak outside +0.2/-0.4 dB of the measurement is an `error`; one that equals the sample peak while the true peak is 0.5 dB or more higher also gets a `warning`. A stated sample peak more than 0.1 dB off is an `error`.
- `profile`: `r128` is -23.0 LUFS +/- 0.2 LU (the QC measurement tolerance), `r128_live` is +/- 1.0 LU, both with true peak at most -1.0 dBTP. A custom profile uses its own target, tolerance and limit. A custom profile with tolerance 0.5 whose id or note mentions r128 gets an `info`: +/- 0.5 LU was EBU R 128 V3 (2014) wording, not the 2023 text.

## Limits and notes

- A signal that starts or stops abruptly can overshoot between samples; the tool reports that as true peak, as the standard filter does.
- The Annex 2 filter reads up to about 0.3 dB low on some signals; that is why the tolerance is asymmetric.
- Files are limited to 16 MiB (decompressed), 8 channels and 100 items per report.
- Not a normaliser: it never changes audio.
