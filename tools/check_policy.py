"""Minimum local check suites. Additional checks from the task are additive."""
from pathlib import PurePosixPath

from verify import BROWSER


RUST_INPUTS = {"Cargo.toml", "Cargo.lock", "build.rs", "rust-toolchain.toml"}
PPTX = {"build", "pptx_browser"}
ALL_FORMATS = PPTX | {"word", "excel"}
REBUILD_INPUTS = {
    "rust-toolchain.toml", "package.json", "package-lock.json", "tsconfig.json",
    "tools/verify.py", "tools/check_policy.py", "tools/test_check_policy.py",
    "tools/work.py", "tools/harness/core.py",
}
TEXT = {"paragraph_layout_browser", "wrap_browser", "vertical_columns_browser"}
CHARTS = {"plots_browser", "charts_browser", "projection_browser"}


def required_checks(files, rows) -> list[str]:
    """Combine dependency and case requirements without reading the workspace."""
    checks = set()
    for row in rows:
        scope = row.get("scope")
        if scope == "word":
            checks.add("word")
        elif scope == "excel":
            checks.add("excel")
        elif scope == "pptx":
            checks.update(PPTX)
            if row.get("category") == "typography":
                checks.update(TEXT)
            elif row.get("category") == "charts":
                checks.update(CHARTS)
        elif scope == "shared":
            checks.update(ALL_FORMATS | {"spec", "rust"})
        else:
            raise ValueError(f"no check policy for scope {scope!r}")

    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError("invalid check policy path")
        name = str(path)
        group = path.parts[0]
        # The isolated crate and its test assets are not exercised by the root build.
        if (name.startswith(("src/rebuild/", "web/rebuild/", "tools/rebuild/", "tests/rebuild/"))
                or (name.startswith("docs/rebuild/") and path.suffix.lower() != ".md")
                or name in REBUILD_INPUTS):
            checks.update(ALL_FORMATS | {"rebuild", "preview", "rust"})
        if name.startswith(("src/ooxml/", "web/ooxml/", "tests/ooxml/", "tools/ooxml/")):
            checks.update({"preview","rust"})
        if (name.startswith("docs/semantics/") or name in RUST_INPUTS or name in {
                "assets/brand/miruplex-full.png","src/opc.rs","src/package.rs","src/error.rs","src/lib.rs",
                "tools/verify.py","tools/check_policy.py","tools/prototype_checks.py","tools/word_contract.py",
                "tools/harness/semantics.py","tools/test_semantics.py","tools/semantic_inventory.py"}):
            checks.update(ALL_FORMATS | {"preview","rust","work"})
        # New engine modules default to shared unless explicitly format-specific.
        if group == "src" or name in RUST_INPUTS:
            module = path.parts[1] if group == "src" and len(path.parts) > 1 else ""
            if module in {"excel", "excel.rs", "sheet", "sheet.rs"}:
                checks.update({"excel", "rust"})
                continue
            if module in {"word", "word.rs"}:
                checks.update({"word", "rust"})
                continue
            if module not in {"pptx", "pptx.rs"}:
                checks.update(ALL_FORMATS)
        if (name.startswith(("tests/shared/", "tests/ooxml/", "tools/ooxml/", "spec/ooxml/"))
                or name in {"web/protocol.ts", "web/engine.ts", "web/budget.ts",
                            "web/images.ts", "web/probe.worker.ts", "web/main.ts",
                            "package.json", "package-lock.json", "tsconfig.json"}
                or name.startswith(("web/shared/", "web/ooxml/"))):
            checks.update(ALL_FORMATS)
        if name.startswith("tests/regressions/") or name == "tools/regressions.py":
            checks.add("regressions")
        elif name.startswith("tests/excel/"):
            checks.add("excel")
        elif name.startswith("tests/word/"):
            checks.add("word")
            if path.name in {"timing.py", "test_timing.py"}:
                checks.add("word_timing")
        elif group == "src" or name in RUST_INPUTS:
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
        elif group == "docs" or name in ("tools/check_design.py", "tools/test_design.py"):
            checks.update({"work", "design"})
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
