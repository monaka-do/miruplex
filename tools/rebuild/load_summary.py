"""A1: measure the ordinary office::read entry point without publishing its model."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OFFICE = ROOT / "target/rebuild-vertical/debug/examples/office"
STAGES = {"Zip", "Opc", "Xml", "Mce", "Xsd", "Structure"}
ERRORS = {"limit", "unsupported", "invalid", "forbidden", "unsupported-png16", "unsupported-cmyk-jpeg"}


def baseline():
    """RC0 plus ten other synthetic examples. Never discover new files in evidence."""
    evidence = ROOT / "tests/fixtures"
    inputs = runpy.run_path(str(evidence / "rc0/truth.py"))["inputs"]
    yield from inputs.values()
    for path in (
        "advance-office/files/Miruplex-Advance.docx",
        "advance-office/files/Miruplex-Advance.xlsx",
        "advance-office/files/Miruplex-Advance.pptx",
        "compat/gradients.pptx",
        "iso-refresh/W6-intake.xlsx",
        "paginate/Miruplex-Pagination.docx",
        "paginate/report/Miruplex-Pagination-Report.docx",
        "rich/distinct/sample.docx",
        "rich/distinct/variant.docx",
        "wordflow/report/Miruplex-Wordflow.docx",
    ):
        yield (evidence / path).read_bytes()


def directory_inputs(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError

    def fail(error):
        raise error

    found = False
    for root, _, files in os.walk(directory, onerror=fail):
        for name in files:
            path = Path(root) / name
            if path.suffix.lower() in {".docx", ".xlsx", ".pptx"} and not path.is_symlink():
                if not path.is_file():
                    raise ValueError
                found = True
                yield path.read_bytes()
    if not found:
        raise ValueError


def diagnostic(result, compatible=False):
    if compatible and result.get("load") == "compatible" and result["compatibility"]["rule"] in (
            "W-DRAW-ID-01/1.0", "P-MASTER-OVERRIDE-01/1.0", "P-NOTES-ORDER-01/1.0", "P-BAR-AXIS-01/1.0",
            "P-DUP-PPR-01/1.0", "P-BULLET-SIZE-01/1.0", "P-CHEVRON-INSET-01/1.0", "P-WEB-OFF-01/1.0", "P-JPG-MIME-01/1.0",
            "P-LINE-PROFILE-01/1.0", "P-PNG-STREAM-01/1.0"):
        return "Read", "compatible", None
    # A layout stop after successful parsing is not a read failure.
    if result.get("load") == "strict":
        return "Read", "strict", None
    stage, status, part = result["stage"], result["status"], result["part"]
    if stage not in STAGES or status not in ERRORS or type(part) is not int or part < 0:
        raise ValueError
    return stage, f"{stage}.{status}", part or None


def summarize(inputs, compatible=False):
    command = [OFFICE, "--summary-compatible" if compatible else "--summary"]
    rows = []
    counts = Counter()
    for data in inputs:
        output = subprocess.run(command, input=data, capture_output=True, check=True)
        result = json.loads(output.stdout)
        stage, reason, part = diagnostic(result, compatible)
        detail = result.get("detail") or {}
        part = part or detail.pop("ordinal", None)
        rows.append(dict(sha256=sha256(data).hexdigest(), stage=stage, reason=reason, part=part, **detail))
        if stage != "Read":
            counts[reason] += 1
    ordered = sorted(counts, key=lambda reason: (-counts[reason], reason))
    return dict(total=len(rows), opened=len(rows) - sum(counts.values()),
                rejections=[dict(reason=r, count=counts[r]) for r in ordered],
                documents=sorted(rows, key=lambda row: row["sha256"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="synthetic DOCX, XLSX and PPTX (recursive)")
    parser.add_argument("--baseline", action="store_true", help="also include 20 repository examples")
    parser.add_argument("--compatible", action="store_true", help="opt in to approved Word and PowerPoint rules")
    args = parser.parse_args()
    try:
        result = summarize(chain(directory_inputs(args.directory), baseline() if args.baseline else ()), args.compatible)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        sys.exit("Measurement failed. Check inputs and the native office example.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
