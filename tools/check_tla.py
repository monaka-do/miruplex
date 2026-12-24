"""Check Harness, ZipBudget and optionally Preview, including their negative controls."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "formal/tla"
OUT = ROOT / "target/tla"
URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
# v1.8.0 is republished. Pin the reviewed build (8650790, LiveWorker #1559)
# and isolate older cached downloads without trusting an unverified jar.
SHA = "146093074e502bcb04763af8c32bb70d29f7ce7bc1a0f1107b139725385dcf89"
JAR = OUT / f"tla2tools-{SHA}.jar"


def check(model, *, config=None, fault=None, invariant=None, temporal=None):
    config = config or model
    name = fault or config
    settings = (MODEL / f"{config}.cfg").read_text()
    if fault:
        settings = settings.replace(f"{fault} = FALSE", f"{fault} = TRUE")
    log = OUT / f"{name}.log"
    with TemporaryDirectory() as tmp, log.open("wb") as output:
        shutil.copy(MODEL / f"{model}.tla", tmp)
        (Path(tmp) / f"{model}.cfg").write_text(settings)
        cmd = ["java", "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(JAR),
               "tlc2.TLC", "-workers", "1", model]
        result = subprocess.run(cmd, cwd=tmp, stdout=output, stderr=subprocess.STDOUT, timeout=120)
    text = log.read_text()
    code = result.returncode
    if invariant or temporal:
        # TLC v1.8.0 returned 13 for Finishes in HarnessBefore.
        expected, message = ((13, f"Temporal property {temporal} was violated.") if temporal
                             else (12, f"Invariant {invariant} is violated."))
        if code == expected and f"Error: {message}" in text.splitlines():
            states = len(re.findall("^State ", text, re.M))
            print(f"PASS {name} -> {message} (exit={code}, {states} states)")
            return
    elif code == 0 and "Model checking completed. No error" in text:
        summary = next(line for line in text.splitlines() if re.match(r"^[0-9]+ states generated", line))
        print(f"PASS {name} (exit=0) {summary}")
        return
    raise SystemExit(f"{log.name} exit={code}\n{text[-950:]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not JAR.exists():
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SHA:
            raise SystemExit("Unexpected TLC download digest")
        JAR.write_bytes(data)
    if hashlib.sha256(JAR.read_bytes()).hexdigest() != SHA:
        raise SystemExit("Unexpected TLC jar digest")
    if args.legacy:
        check("Preview")
        check("Preview", fault="EarlyRelease", invariant="LeaseSafe")
        check("Preview", fault="IgnoreOverlap", invariant="WithinBudget")
        check("Preview", fault="IgnoreCancel", invariant="NoStale")
    check("Harness", config="HarnessBefore", temporal="Finishes")
    check("Harness")
    check("Harness", config="HarnessNoLimit", temporal="Finishes")
    check("Harness", config="HarnessNoAttention", invariant="AttentionSafe")
    check("ZipBudget")
    check("ZipBudget", fault="SkipCheck", invariant="Safe")
    check("ZipBudget", fault="SkipClose", temporal="Drains")
