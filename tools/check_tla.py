"""Check the preview model and prove the harness detects three injected faults."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "formal/tla"
OUT = ROOT / "target/tla"
JAR = OUT / "tla2tools.jar"
# The v1.8.0 release asset is replaced upstream. Pin the source from the
# manifest of the already verified run13 binary instead of following that URL.
REVISION = "5e4bb0c6d36f18541dce9c5b22bc077b8445d5ff"
SHA = "23fd7a13617b05a86f2ed3de0d86776968fa1f4096bbff2f5db98190728d091d"


def check(jar, fault, expected):
    config = (MODEL / "Preview.cfg").read_text()
    if fault:
        config = config.replace(f"{fault} = FALSE", f"{fault} = TRUE")
    log = OUT / ((fault or "Preview") + ".log")
    with TemporaryDirectory() as tmp, log.open("wb") as output:
        shutil.copy(MODEL / "Preview.tla", tmp)
        (Path(tmp) / "Preview.cfg").write_text(config)
        cmd = ["java", "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(jar),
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


def pinned_build(folder):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=folder, text=True, timeout=180).strip()

    git("init", "-q")
    git("fetch", "--no-tags", "--depth=1", "https://github.com/tlaplus/tlaplus.git", REVISION)
    if git("rev-parse", "FETCH_HEAD") != REVISION:
        raise SystemExit("Unexpected TLC source revision")
    git("checkout", "-q", "-b", "pinned-tlc", REVISION)
    project = folder / "tlatools/org.lamport.tlatools"
    # Ant's optional info target walks all ancestors via JGit, which fails
    # on depth-1 checkouts. Supply the verified revision for the manifest.
    with (OUT / "build.log").open("wb") as log:
        result = subprocess.run(["ant", "-f", str(project / "customBuild.xml"), f"-Dgit.revision={REVISION}",
                         f"-Dgit.shortRevision={REVISION[:7]}", "compile", "compile-test", "dist"],
                       cwd=folder, stdout=log, stderr=subprocess.STDOUT, timeout=300)
        if result.returncode:
            raise SystemExit((OUT / "build.log").read_text(errors="replace")[-1200:])
    return project / "dist/tla2tools.jar"


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        if JAR.exists():
            if hashlib.sha256(JAR.read_bytes()).hexdigest() != SHA:
                raise SystemExit("Unexpected TLC jar digest")
            jar = JAR
        else:
            jar = pinned_build(Path(tmp))
        print("TLC", REVISION, "SHA-256", hashlib.sha256(jar.read_bytes()).hexdigest())
        check(jar, "", "")
        check(jar, "EarlyRelease", "LeaseSafe")
        check(jar, "IgnoreOverlap", "WithinBudget")
        check(jar, "IgnoreCancel", "NoStale")
