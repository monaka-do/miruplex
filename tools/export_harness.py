"""Export only the reusable sources and demo. Never copy project history."""
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

TOOLS = Path(__file__).resolve().parent


def export(destination):
    entries = {f"harness/{name}.py": TOOLS/"harness"/f"{name}.py"
               for name in ("__init__", "__main__", "core", "memory", "metrics", "probes", "output", "proposals", "scoring")}
    for name in (".gitignore", "README.md", "harness.json", "probes.json", "src/label.py", "tests/test_label.py", "tests/run.py"):
        entries[name] = TOOLS/"starter"/name
    with ZipFile(destination, "x") as archive:
        for name, source in entries.items():
            archive.writestr(ZipInfo(name), source.read_bytes(), compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    export(Path(sys.argv[1]))
