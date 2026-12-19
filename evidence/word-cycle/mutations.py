"""Local finite sensitivity experiment, run from repository root after verify.py word."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

D = Path("target/word-run")
HERE = Path(__file__).resolve().parent
VARIANTS = {
    157: ("&self.character\n        };", "&None\n        };"),
    158: ('if n.has_tag_name((ns, "ins")) ||', 'if (depth == 0 && n.has_tag_name((ns, "ins"))) ||'),
    159: ('start = number(val(level, ns, "startOverride")?.ok_or(BROKEN)?)?;', 'let _ = start;'),
    160: ("if grid != 0 && columns as usize != grid", "if false && columns as usize != grid"),
    161: ('| "rStyle"\n', '\n'),
}


def build():
    copy = D/"mutant"
    shutil.copytree("target/word/src", copy/"src", dirs_exist_ok=True)
    for name in ("Cargo.lock", "Cargo.toml"):
        shutil.copyfile(Path("target/word")/name, copy/name)
    source = Path("tests/word/reader.rs").read_text()
    for n, (old, new) in VARIANTS.items():
        assert source.count(old) == 1, n
        (copy/"src/reader.rs").write_text(source.replace(old, new))
        subprocess.run(["cargo", "build", "--locked", "--offline", "--release",
                        "--manifest-path", str(copy/"Cargo.toml"), "--target", "wasm32-unknown-unknown",
                        "--target-dir", str(copy/"build")], check=True)
        site = D/str(n)
        site.mkdir(exist_ok=True)
        shutil.copyfile(copy/"build/wasm32-unknown-unknown/release/miruplex.wasm", site/"word.wasm")


def measure(n, suite):
    # Each run gets a fresh Python process and its own copy of the WASM.
    command = """import sys,runpy
from pathlib import Path
sys.path.insert(0,'tests/word')
import check
check.SITE = Path(sys.argv[1])
runpy.run_path(sys.argv[2],run_name='__main__')"""
    result = subprocess.run([sys.executable, "-c", command, str(D/str(n)), str(suite)],
                            capture_output=True, text=True, timeout=30)
    if result.returncode == 0 and "PASS Word WASM boundaries" in result.stdout:
        return "passed"
    if result.returncode == 1 and result.stderr.rstrip().endswith("AssertionError"):
        return "detected"
    raise RuntimeError(result.stderr[-500:])


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
    else:
        for n in list(map(int, sys.argv[1:])) or VARIANTS:
            print(json.dumps(dict(case=n, before=measure(n, HERE/"before.txt"),
                                  after=measure(n, "tests/word/boundaries.py"))))
