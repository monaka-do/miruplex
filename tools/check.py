"""Initial handoff checks and finite examples only. Requires Python 3.9+ and PyYAML."""
from pathlib import Path
import subprocess
import sys
import yaml
from check_tracking import check_index, load

root = Path(__file__).resolve().parents[1]
def read(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))

spec = {p.stem: read(p) for p in (root / "spec").glob("*.yaml") if p.name != "decisions-08.yaml"}
assert set(spec) == set("requirements architecture state-machines cache-policy memory-policy scheduler invariants verification-plan benchmark-plan roadmap".split())
assert all(d["version"] == "0.8" for d in spec.values())
assert spec["roadmap"]["initial_scope"] == [0, 1, 2]
assert spec["scheduler"]["max_running_engine"] == 1
assert spec["cache-policy"]["prefetch"]["radius"] == 2
assert set(spec["requirements"]["priority_A"]) == {"status"} | {f"A{i:02}" for i in range(1,13)}
assert spec["requirements"]["priority_A"]["status"] == "agreed"
assert "lastDisplayedSequence" not in spec["cache-policy"]["CACHE-CONTENT-001"]["fields"]
assert spec["scheduler"]["initial_positions_per_document"] == 1
ids = check_index(load('tracking/cases.yaml'))
for item in spec["verification-plan"]["phase_1_2"]:
    assert set(item["targets"]) <= set(spec["invariants"]["properties"])
    for case in item["cases"]:
        if str(case).startswith("CT-"):
            assert case in ids
vectors = read(root / "tests/vectors.yaml")
def distance(i,j,n):
    return min(abs(i-j), n-abs(i-j))
for n,i,r,expected in vectors["navigation"]:
    got = sorted({(i+d)%n for d in range(-r,r+1)} - {i}) if n else []
    assert got == expected == [j for j in range(n) if 0 < distance(i,j,n) <= r]
def rank(e):
    pos, _, used, inserted = e
    return (-distance(50,pos,100), used is not None, used or 0, inserted)
for case in vectors["cache"]:
    old, new = case["entries"], case["incoming"]
    trial = sorted(old+[new], key=rank)
    while sum(e[1] for e in trial) > 20:
        if trial.pop(0) == new:
            trial = old
            break
    assert sorted(e[0] for e in trial) == case["expected"], case
print(f"OK: 10 specs, {len(ids)} cases indexed, 6 navigation + 6 cache examples")

# Keep the source-free register checks in the spec suite. Live probes are separate.
subprocess.run([sys.executable, "-B", "tests/test_office_variations.py"], cwd=root, check=True)
