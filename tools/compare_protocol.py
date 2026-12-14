"""Compare per-event snapshots, not just the final state. Python 3.9+."""
import json
from pathlib import Path
import argparse

COLUMNS = """worker revision0 reservation growth capacity total held ticket queued
preparing displayed history leases draining memoryAtGrant latest shown lastRevision
leaseSequence freed""".split()
CASES = ("CT-33", "CT-34", "CT-35")


def reference(path):
    block = path.read_text(encoding="utf8").split("\nProtocolTests\n", 1)[1]
    decoder = json.JSONDecoder()
    result = {}
    for name in CASES:
        block = block.lstrip()
        rows, end = decoder.raw_decode(block)
        block = block[end:]
        if not rows or any(len(r) != len(COLUMNS) for r in rows):
            raise ValueError(name + " invalid snapshot size")
        result[name] = [dict(zip(COLUMNS, r)) for r in rows]
    if not block.strip().startswith("OK "):
        raise ValueError("Incomplete Lean log")
    return result


def compare(expected, actual):
    if type(actual) is not dict or actual.keys() != expected.keys():
        raise ValueError("case set mismatch")
    for case, rows in expected.items():
        got = actual[case]
        if type(got) is not list or len(got) != len(rows):
            raise ValueError(case + " event count mismatch")
        for seq, (row, record) in enumerate(zip(rows, got), 1):
            if type(record) is not dict or record.keys() != row.keys():
                raise ValueError(f"{case} step {seq} fields mismatch")
            for k, v in row.items():
                if type(record[k]) is not int or v != record[k]:
                    raise ValueError(f"{case} step {seq} {k} expected {v}, got {record[k]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    parser.add_argument("actual", type=Path, nargs="?")
    args = parser.parse_args()
    expected = reference(args.log)
    if args.actual:
        compare(expected, json.loads(args.actual.read_text(encoding="utf8")))
        print("OK", sum(map(len, expected.values())), "snapshots")
    else:
        print(json.dumps(expected, indent=2))
