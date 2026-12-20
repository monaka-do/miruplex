"""Reject missing or skipped prototype test groups, including a zero-match cargo run."""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FORMATS = {"w01": "word", "x01": "excel", "p01": "slides",
           "w02": "visibility", "x02": "values", "p02": "scene", "implicit": "parts"}
REQUIRED = ("c01", "c02", "c03", "c04", "integration", *FORMATS)


def verify_tests(output, groups=REQUIRED):
    counts = Counter()
    seen = set()
    cases = set()
    for line in output.splitlines():
        if not line.startswith("test ooxml::"):
            continue
        name, sep, result = line[5:].partition(" ... ")
        if not sep or result != "ok":
            raise ValueError("prototype test did not pass: " + name)
        if name in seen:
            raise ValueError("duplicate OOXML test: " + name)
        seen.add(name)
        path = name.split("::")
        group, _, suffix = path[-1].partition("_")
        counts[group] += 1
        if group in FORMATS:
            if path[1] != FORMATS[group]:
                raise ValueError("wrong format module: " + name)
            case, _, detail = suffix.partition("_")
            if detail:
                cases.add((group, case))
    for group in set(groups).intersection(FORMATS):
        for case in ("ok", "reject"):
            if (group, case) not in cases:
                raise ValueError(f"missing {group} {case} test")
    missing = set(groups).difference(counts)
    if missing:
        raise ValueError(f"missing executed OOXML tests: {sorted(missing)}")
    summary = re.search(r"^test result: ok\. (\d+) passed; 0 failed; 0 ignored;", output, re.M)
    if not summary or int(summary[1]) != sum(counts.values()):
        raise ValueError("inconsistent OOXML test summary")
    return counts


if __name__ == "__main__":
    result = subprocess.run(["cargo", "test", "--locked", "--lib", "--features", "ooxml-prototype",
                             "ooxml::", "--", "--format", "pretty", "--color", "never"],
                            cwd=ROOT, text=True, stdout=subprocess.PIPE)
    print(result.stdout)
    if result.returncode:
        sys.exit(result.returncode)
    print("OOXML executed", dict(verify_tests(result.stdout)))
