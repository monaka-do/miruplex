"""Negative controls for the comparison tool. No product claim."""
from pathlib import Path
import runpy
from copy import deepcopy

root = Path(__file__).resolve().parents[1]
tools = runpy.run_path(str(root / "tools/compare_protocol.py"))
ref = tools["reference"](root / "tests/fixtures/phase2-3.txt")
check = tools["compare"]
check(ref, deepcopy(ref))
for case, pos, field, wrong in [
    ("CT-33", 5, "growth", 0), ("CT-34", 4, "history", 1),
    ("CT-35", 4, "draining", 1), ("CT-33", 0, "reservation", True),
    ("CT-35", 0, None, None),
]:
    actual = deepcopy(ref)
    if field:
        actual[case][pos][field] = wrong
    else:
        actual[case].pop()
    try:
        check(ref, actual)
    except ValueError as error:
        assert case in str(error)
    else:
        raise RuntimeError("accepted invalid snapshot")
print("OK: one synthetic match, five synthetic mismatches detected")
