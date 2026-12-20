"""Check the regression tests against isolated copies. Never edit the worktree."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess
import re

ROOT = Path(__file__).resolve().parents[2]
MUTANTS = [
    ("word", "prev[i].merge_start\n", "Some(self.rows.len())\n", "w01_ok_controls_and_merged_grid"),
    ("excel", "area.intersect(view)", "Some(area)", "x01_ok_sparse_clipping_and_retained_capacity"),
    ("slides", "series.push(std::mem::take(&mut values));", "series.insert(0, std::mem::take(&mut values));", "p01_ok_chart_or_image_once"),
]


def test(folder, name):
    proc = subprocess.run(["cargo", "test", "--locked", "--offline", "--lib", "--features",
                           "ooxml-prototype", name, "--", "--format", "pretty", "--color", "never"],
                          cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=180)
    if name == "ooxml::":
        if proc.returncode or "test result: ok." not in proc.stdout:
            raise RuntimeError(proc.stdout[-1000:])
    elif not (proc.returncode and re.search(r"^test ooxml::\S+::" + name + r" \.\.\. FAILED$", proc.stdout, re.M)
              and "test result: FAILED. 0 passed; 1 failed;" in proc.stdout):
        raise RuntimeError("mutation not caught by expected test: " + proc.stdout[-1000:])
    print("baseline passed" if name == "ooxml::" else "detected " + name, flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        for f in ("Cargo.toml", "Cargo.lock", "build.rs", "rust-toolchain.toml"):
            shutil.copy(ROOT/f, folder/f)
        shutil.copytree(ROOT/"src", folder/"src")
        test(folder, "ooxml::")
        for module, old, new, name in MUTANTS:
            path = folder/"src/ooxml"/(module + ".rs")
            original = path.read_text()
            if original.count(old) != 1:
                raise ValueError("mutation site changed: " + name)
            path.write_text(original.replace(old, new))
            test(folder, name)
            path.write_text(original)
