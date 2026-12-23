"""Review-generated regressions. Only run in a trusted checkout."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import subprocess
import sys
import unittest

from check_tracking import ROOT


def test_path(root, name):
    if not isinstance(name, str) or not re.fullmatch(r"tests/regressions/test_[a-z0-9_]+\.py", name):
        raise ValueError("invalid regression path")
    path = root/name
    if path.resolve() != path:
        raise ValueError("unexpected symlink in regression path")
    return path


def validate(row, root=ROOT):
    path = test_path(root, row["regression_test"])
    criterion = row["resolution"]["criterion"]
    digest = hashlib.sha256(path.read_bytes() + b"\0" + criterion.encode()).hexdigest()
    if row.get("regression_digest") != digest:
        raise ValueError(f"{row['id']}: changed regression or criterion")
    return path


def generate(path, probe):
    """Generate a fixed assertion for a synthetic paragraph-only DOCX."""
    if not isinstance(probe, dict) or set(probe) != {"body", "text"} or not all(
            isinstance(v, str) and len(v) <= 8192 for v in probe.values()):
        raise ValueError("word_probe requires body and text")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        f.write(f'''import subprocess
import unittest
from formats import digest, run, word


class WordRegression(unittest.TestCase):
    def test_text(self):
        subprocess.run(["cargo", "build", "--locked", "--manifest-path", "src/rebuild/Cargo.toml",
                        "--target-dir", "target/rebuild-vertical", "--example", "office"], check=True)
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body>' + {probe["body"]!r} + '</w:body></w:document>')
        part = dict(xml=xml, sha256=digest(xml.encode()))
        result = run(word("Transitional", dict(parts={{"word/document.xml": part}})))
        text = "".join(item["text"] for page in result["pages"] for item in page["items"])
        self.assertEqual(text, {probe["text"]!r})
''')


def run(path, *, red=False):
    result = subprocess.run([sys.executable, "-B", str(ROOT/"tools/regressions.py"), str(path)],
                            cwd=ROOT, timeout=60, capture_output=True, text=True)
    if result.returncode != (3 if red else 0):
        raise ValueError(f"{path.name}: expected {'a failing assertion' if red else 'success'} "
                         f"(status {result.returncode}) {result.stderr[-360:]}")


def record(data, row, *, checkpoint):
    from review_finding import register
    path = test_path(ROOT, data.get("test"))
    probe = data.pop("word_probe", None)
    if not data.get("scope"):
        raise ValueError("missing scope")
    if probe is not None and data.get("scope") != "word":
        raise ValueError("word_probe requires word scope")
    generated = None
    if probe is not None:
        # Exercise the probe privately. Its tracked destination must remain
        # untouched until the coordinator records the complete write plan.
        with TemporaryDirectory(dir=ROOT/"target/work") as folder:
            staged = Path(folder)/path.name
            generate(staged, probe)
            run(staged, red=True)
            generated = staged.read_bytes()
    else:
        run(path, red=True)
    case = register(ROOT, data, files=row["task"]["files"], generated=generated, checkpoint=checkpoint)
    row.setdefault("findings", []).append(case)
    row["history"][-1]["finding"] = case


def single(path):
    # Empty suites, skips, expected failures and errors are never evidence.
    sys.path[:0] = [str(ROOT/"tests/rebuild"), str(ROOT)]
    suite = unittest.defaultTestLoader.discover(str(path.parent), pattern=path.name)
    result = unittest.TextTestRunner().run(suite)
    if not result.testsRun or result.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses:
        return 2
    return 3 if result.failures else 0


def run_registered(rows):
    # Validate every case/criterion binding, even when cases share a script.
    scripts = dict.fromkeys(validate(row) for row in rows if "regression_test" in row)
    for path in scripts:
        run(path)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        raise SystemExit(single(Path(sys.argv[1])))
    from cases import load_cases
    run_registered(load_cases())
