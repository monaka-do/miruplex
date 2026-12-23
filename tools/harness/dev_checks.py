"""H15: optional local feedback. Never registered as a submission suite."""
from hashlib import sha256
import re
import subprocess
import sys

_PREFIX = "src/rebuild/src/package/office/"
_PATHS = {
    _PREFIX + "story/table.rs": "word",
    _PREFIX + "book/grid.rs": "excel",
    _PREFIX + "deck/effects.rs": "pptx",
}


# These modules also contain visibility and resource guards. A path alone
# is insufficient. Match both versions, including the same assignment/arm.
_GEOMETRY = {
    "word": rb"(let scale = w\.min\(width\) / w / )[0-9]+\.[0-9]*;",
    "excel": rb"(let (?:x = xs\[j - 1\]|y = ys\[i - 1\]))(?: [+-] [0-9]+\.[0-9]*)?;",
    "pptx": rb"((?:0|5400000|10800000|16200000) => )\((?:-?dist|0\.0*), (?:-?dist|0\.0*)\),",
}


def geometry_only(mode, old, new):
    left, right = old.split(b"\n"), new.split(b"\n")
    if len(left) != len(right) or left == right:
        return False
    for a, b in zip(left, right):
        if a == b:
            continue
        x, y = (re.fullmatch(_GEOMETRY[mode], line.strip(b" \t")) for line in (a, b))
        if not x or not y or x[1] != y[1]:
            return False
    return True


def select(root):
    """Only a tracked edit to one audited path is eligible. Unknown means full."""
    try:
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.DEVNULL)

        head = git("rev-parse", "--verify", "HEAD")
        raw = git("status", "--porcelain=v1", "-z", "--untracked-files=all",
                  "--no-renames", "--ignore-submodules=none")
        if not raw.endswith(b"\0") or raw.count(b"\0") != 1 or raw[:3] not in (b" M ", b"M  "):
            return None
        name = raw[3:-1].decode("ascii")
        path = root / name
        if name not in _PATHS or not path.is_file() or path.resolve() != path:
            return None
        original = git("show", head.strip().decode("ascii") + ":" + name)
        source = path.read_bytes()
        if not geometry_only(_PATHS[name], original, source):
            return None
        return _PATHS[name], sha256(head + raw + source).hexdigest()
    except (OSError, UnicodeError, subprocess.CalledProcessError):
        return None


def commands(mode):
    cargo = ["--locked", "--offline", "--manifest-path", "src/rebuild/Cargo.toml",
             "--target-dir", "target/rebuild-vertical"]
    python = [sys.executable, "-B"]
    checks = [["cargo", "test", *cargo, "--all-targets"]]
    if mode == "word":
        return checks + [[*python, "tests/rebuild/test_word_rules.py"],
                         [*python, "tools/rebuild/word_rules.py"]]
    binary = "target/rebuild-vertical/debug/examples/office"
    checks.append(["cargo", "build", *cargo, "--example", "office"])
    scripts = {
        "excel": [("a14.py",), ("a17_3.py",)],
        "pptx": [("test_a15.py", "--binary"), ("a18_2.py",)],
    }
    return checks + [[*python, "tests/rebuild/" + script, *flags, binary]
                     for script, *flags in scripts[mode]]
