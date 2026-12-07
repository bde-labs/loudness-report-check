import json
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from .checks import audit_item
from .model import MAX_WAV_BYTES, NL, Finding, InputError, Item
from .report import parse_report
from .wav import parse_wav, unpack_text

USAGE = "error: expected [--json] REPORT.json..."


def read_file(path: str) -> bytes:
    limit = MAX_WAV_BYTES * 2 + 1 if path.endswith(".z64") else MAX_WAV_BYTES + 1
    with open(path, "rb") as fh:
        return fh.read(limit)


def load_wav(path: str, read: Callable[[str], bytes]) -> Any:
    data = read(path)
    if path.endswith(".z64"):
        data = unpack_text(data)
    elif len(data) > MAX_WAV_BYTES:
        raise InputError("WAV is larger than " + str(MAX_WAV_BYTES) + " bytes")
    return parse_wav(data)


def audit_report(path: str, read: Callable[[str], bytes]) -> List[Tuple[Item, List[Finding]]]:
    items = parse_report(read(path))
    results: List[Tuple[Item, List[Finding]]] = []
    for item in items:
        wav_path = os.path.join(os.path.dirname(path), item.wav)
        try:
            wav = load_wav(wav_path, read)
        except OSError:
            raise InputError("item " + item.id + ": cannot read " + item.wav)
        except InputError as exc:
            raise InputError("item " + item.id + ": " + item.wav + ": " + str(exc))
        if len(item.channels) != len(wav.channels):
            raise InputError("item " + item.id + ": channels lists " + str(len(item.channels)) + " entries but the file has " + str(len(wav.channels)) + " channels")
        results.append((item, audit_item(item, wav.channels)))
    return results


def main(argv: List[str], read: Optional[Callable[[str], bytes]] = None) -> int:
    reader = read or read_file
    as_json = False
    paths: List[str] = []
    for a in argv:
        if a == "--json" and not as_json:
            as_json = True
        elif a.startswith("--") or a == "":
            sys.stderr.write(USAGE + NL)
            return 2
        else:
            paths.append(a)
    if not paths:
        sys.stderr.write(USAGE + NL)
        return 2
    audited: List[Tuple[str, List[Tuple[Item, List[Finding]]]]] = []
    for p in paths:
        try:
            audited.append((p, audit_report(p, reader)))
        except OSError:
            sys.stderr.write("error: " + p + ": cannot read file" + NL)
            return 2
        except InputError as exc:
            sys.stderr.write("error: " + p + ": " + str(exc) + NL)
            return 2
    counts = {"error": 0, "warning": 0, "info": 0}
    items = 0
    shown: List[Dict[str, Any]] = []
    lines: List[str] = []
    for p, results in audited:
        for item, found in results:
            items += 1
            for f in found:
                counts[f.severity] += 1
                lines.append(p + ":" + f.item + " " + f.check + " " + f.severity + ": " + f.message)
                shown.append({"report": p, "id": f.item, "check": f.check, "severity": f.severity, "message": f.message})
    if as_json:
        print(json.dumps({"findings": shown, "reports": len(paths), "items": items, "errors": counts["error"], "warnings": counts["warning"]}, sort_keys=True))
    else:
        for line in lines:
            print(line)
        print("reports: " + str(len(paths)) + ", items: " + str(items) + ", errors: " + str(counts["error"]) + ", warnings: " + str(counts["warning"]))
    return 1 if counts["error"] else 0


def main_cli() -> int:
    return main(sys.argv[1:])
