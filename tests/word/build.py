"""Build a separate, offline DOCX experiment using the pinned engine dependencies."""
from pathlib import Path
from shutil import copyfile
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT/"target/word"
SITE = OUT/"site"


def build():
    src = OUT/"src"
    src.mkdir(parents=True, exist_ok=True)
    SITE.mkdir(exist_ok=True)
    for name in ("error.rs", "opc.rs", "package.rs"):
        copyfile(ROOT/"src"/name, src/name)
    for name in ("lib.rs", "reader.rs", "unit.rs"):
        copyfile(HERE/name, src/name)
    for name in ("Cargo.toml", "Cargo.lock"):
        copyfile(ROOT/name, OUT/name)
    subprocess.run(["cargo", "build", "--manifest-path", str(OUT/"Cargo.toml"), "--locked",
                    "--offline", "--target", "wasm32-unknown-unknown", "--release",
                    "--target-dir", str(OUT/"build")], cwd=ROOT, check=True)
    copyfile(OUT/"build/wasm32-unknown-unknown/release/miruplex.wasm", SITE/"word.wasm")
    subprocess.run(["node_modules/.bin/tsc", "--strict", "--noEmitOnError", "--target", "ES2022",
                    "--module", "ES2022", "--outDir", str(SITE), str(HERE/"worker.ts"),
                    str(HERE/"word.ts")], cwd=ROOT, check=True)
    for name in ("index.html", "word.css"):
        copyfile(HERE/name, SITE/name)


if __name__ == "__main__":
    build()
