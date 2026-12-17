"""Check the preview model and prove the harness detects three injected faults."""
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
JAR = OUT / "tla2tools.jar"
URL = "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
SHA = "b6cd3c359d6b9f5ee8af6699fb8e0e87606cbbff644954fbe79fd8f4b68da6f7"


def check(fault, expected):
    config = (MODEL / "Preview.cfg").read_text()
    if fault:
        config = config.replace(f"{fault} = FALSE", f"{fault} = TRUE")
    log = OUT / ((fault or "Preview") + ".log")
    with TemporaryDirectory() as tmp, log.open("wb") as output:
        shutil.copy(MODEL / "Preview.tla", tmp)
        (Path(tmp) / "Preview.cfg").write_text(config)
        cmd = ["java", "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(JAR),
               "tlc2.TLC", "-workers", "1", "Preview"]
        result = subprocess.run(cmd, cwd=tmp, stdout=output, stderr=subprocess.STDOUT, timeout=120)
    text = log.read_text()
    if expected:
        if result.returncode == 12 and f"Invariant {expected} is violated" in text:
            print(f"PASS {fault} -> {expected} ({len(re.findall('^State ', text, re.M))} states)")
            return
    elif result.returncode == 0 and "Model checking completed. No error" in text:
        print("PASS", next(line for line in text.splitlines() if re.match(r"^[0-9]+ states generated", line)))
        return
    raise SystemExit(f"{log.name} exit={result.returncode}\n{text[-950:]}")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if not JAR.exists():
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SHA:
            raise SystemExit("Unexpected TLC download digest")
        JAR.write_bytes(data)
    if hashlib.sha256(JAR.read_bytes()).hexdigest() != SHA:
        raise SystemExit("Unexpected TLC jar digest")
    check("", "")
    check("EarlyRelease", "LeaseSafe")
    check("IgnoreOverlap", "WithinBudget")
    check("IgnoreCancel", "NoStale")
