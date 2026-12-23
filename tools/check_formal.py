"""Check ZipBudget and optionally the v0.8 models in a fresh directory with the pinned Lean toolchain."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import os, re, subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--legacy", action="store_true")
args = parser.parse_args()

root = Path(__file__).resolve().parents[1] / "formal"
version = (root / "lean-toolchain").read_text().strip().split(":v")[1]
actual = subprocess.check_output(["lean", "--version"], cwd=root, text=True)
if f"version {version}," not in actual:
    raise SystemExit(actual)
print(actual.strip())
modules = (
    "Navigation", "Cache", "Resources", "Engine", "Traces", "Safety",
    "Admission", "Allocations", "Integrated", "Contracts", "Ownership", "Scheduling", "Regression",
    "Protocol", "ProtocolTests", "ZipBudget",
)
if set(modules) != {p.stem for p in root.glob("*.lean")}:
    raise SystemExit("Review module order before running the audit")
with TemporaryDirectory() as out:
    for name in (modules if args.legacy else ("ZipBudget",)):
        source = root / (name + ".lean")
        cmd = ["lean", "-DwarningAsError=true", "-o", str(Path(out) / (name + ".olean")), source.name]
        result = subprocess.run(cmd, cwd=root, env=dict(os.environ, LEAN_PATH=out),
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(name, result.stdout, sep="\n", end="")
        result.check_returncode()
        for row in result.stdout.splitlines():
            if "depends on axioms:" in row:
                names = re.search(r"\[(.*)\]", row).group(1).split(", ")
                if set(names) - {"propext", "Classical.choice", "Quot.sound"}:
                    raise SystemExit("Unexpected axiom: " + row)
        src = source.read_text()
        for theorem in re.findall(r"^theorem (\w+)", src, re.M):
            if "#print axioms " + theorem not in src or "." + theorem + "'" not in result.stdout:
                raise SystemExit("Missing audit: " + theorem)
        print("OK", src.count("#guard "), "guards")

# Compare the audited executable definition with the production Rust type.
import sys
subprocess.run([sys.executable, "-B", "tests/rebuild/zip_pbt.py"], cwd=root.parent, check=True)
