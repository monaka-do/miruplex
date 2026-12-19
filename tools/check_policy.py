"""Minimum local check suites. Additional checks from the task are additive."""
from pathlib import PurePosixPath

from verify import BROWSER


# Files copied into the isolated DOCX crate by tests/word/build.py.
WORD_INPUTS = {"src/error.rs", "src/opc.rs", "src/package.rs", "Cargo.toml", "Cargo.lock"}
PPTX = {"build", "pptx_browser"}
TEXT = {"paragraph_layout_browser", "wrap_browser", "vertical_columns_browser"}
CHARTS = {"plots_browser", "charts_browser", "projection_browser"}


def required_checks(files, rows) -> list[str]:
    """Combine dependency and case requirements without reading the workspace."""
    checks = set()
    for row in rows:
        scope = row.get("scope")
        if scope == "word":
            checks.add("word")
        elif scope == "pptx":
            checks.update(PPTX)
            if row.get("category") == "typography":
                checks.update(TEXT)
            elif row.get("category") == "charts":
                checks.update(CHARTS)
        elif scope == "shared":
            checks.add("spec")
        else:
            raise ValueError(f"no check policy for scope {scope!r}")

    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError("invalid check policy path")
        name = str(path)
        group = path.parts[0]
        if name in WORD_INPUTS:
            checks.add("word")
        if name.startswith("tests/regressions/") or name == "tools/regressions.py":
            checks.add("regressions")
        elif name.startswith("tests/word/"):
            checks.add("word")
            if path.name in {"timing.py", "test_timing.py"}:
                checks.add("word_timing")
        elif group == "src" or name in WORD_INPUTS or name == "build.rs":
            checks.update(PPTX, {"rust"})
            if path.name == "text.rs":
                checks.update(TEXT)
            if "charts" in path.parts or path.name == "charts.rs":
                checks.update(CHARTS)
            if path.name == "effects.rs":
                checks.update({"effects_browser", "links_browser", "depth_browser"})
        elif group in ("web", "assets") or name in ("tools/package.mjs", "package.json",
                                                   "package-lock.json", "tsconfig.json"):
            checks.update(PPTX, {"node"})
            if path.name in ("typography.ts", "linebreak.ts", "measurement.ts"):
                checks.update(TEXT)
            if path.name == "view.ts":
                checks.update({"effects_browser", "links_browser"})
        elif group == "demo" or name in ("tools/demo.py", "tests/demo_browser.py"):
            checks.update({"build", "demo"})
        elif group == "tools":
            if path.name.startswith(("word_", "test_word_")):
                checks.update({"word", "work"})
            elif path.name in ("investigate.py", "test_investigate.py"):
                checks.add("investigation")
            elif path.name in ("work.py", "test_work.py", "check_policy.py", "test_check_policy.py"):
                checks.add("work")
            else:
                checks.update({"spec", "work"})
        elif group in ("tracking", "spec", "formal") or name == "counterexamples.md":
            checks.add("spec")
        elif group == "tests":
            if path.stem in BROWSER:
                checks.update({"build", path.stem})
            elif path.suffix == ".mjs":
                checks.update({"build", "node"})
            elif path.name.startswith("tracking_"):
                checks.add("spec")
            else:
                checks.update(PPTX)
        else:
            raise ValueError(f"no check policy for {name}")
    return sorted(checks)
