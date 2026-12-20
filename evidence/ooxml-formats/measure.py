"""Observe the capacities already compared by X01, in an isolated copy."""
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

root = Path(__file__).resolve().parents[2]
with TemporaryDirectory() as work:
    dst = Path(work)
    for name in ("Cargo.toml", "Cargo.lock", "build.rs", "rust-toolchain.toml"):
        shutil.copy(root / name, dst / name)
    shutil.copytree(root / "src", dst / "src")
    src = dst / "src/ooxml/excel.rs"
    original = src.read_text()
    site = "sizes.push(bytes);"
    assert original.count(site) == 1
    src.write_text(original.replace(site, '''
                println!("retained class={c:?} far={far} cells={} capacity={} bytes={bytes}",
                    all.cells.len(), all.cells.capacity());
                sizes.push(bytes);'''))
    out = subprocess.check_output(
        ["cargo", "test", "--locked", "--offline", "--lib", "--features", "ooxml-prototype",
         "x01_ok_sparse_clipping_and_retained_capacity", "--", "--nocapture"],
        cwd=dst, env=dict(os.environ, CARGO_TARGET_DIR=str(dst / "target")), text=True)
    measurements = [line for line in out.splitlines() if line.startswith("retained ")]
    assert len(measurements) == 4, out
    print(subprocess.check_output(["rustc", "-Vv"], text=True).strip())
    print(*measurements, sep="\n")
