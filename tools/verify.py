"""Keep detailed Miruplex check output on disk. Print one result or a short failure."""
import argparse
from rebuild.check_timing import measure
from hashlib import sha256
import json
import os
import re
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
BROWSER = ("build_browser", "pptx_browser", "typography_browser", "screenshots", "charts_browser",
           "phase4_browser", "image_batches", "solid_browser", "depth_browser", "paragraph_browser", "wrap_browser", "vertical_browser", "vertical_columns_browser", "picture_bullet_browser", "links_browser", "projection_browser", "metafile_browser", "map_browser", "gradient_browser", "template_browser", "outline_browser", "overflow_browser", "fidelity_browser", "presets_browser", "chart_columns_browser", "point_styles_browser", "budget_browser", "resources_browser",
           "challenge_browser", "diagnostics_browser", "quality_browser", "paint_browser", "plots_browser",
           "transform_browser", "effects_browser", "strokes_browser", "paragraph_layout_browser")
WORD_CRATE = ["--manifest-path", "target/word/Cargo.toml", "--locked", "--offline",
              "--target-dir", "target/word/build", "--lib"]
REBUILD = [PY, "-B", "tools/rebuild/check_candidate.py"]
SUITES = {
    "excel": [[PY, "tests/excel/contract.py"]],
    "design": [[PY, "tools/check_design.py"], [PY, "tools/test_design.py"]],
    "word": [
        [PY, "tests/word/build.py"],
        ["cargo", "test", *WORD_CRATE],
        ["cargo", "clippy", *WORD_CRATE, "--tests", "--", "-D", "warnings"],
        ["cargo", "clippy", *WORD_CRATE, "--target", "wasm32-unknown-unknown", "--release", "--", "-D", "warnings"],
        [PY, "tests/word/boundaries.py"],
        [PY, "tests/word/limits.py"],
        [PY, "tests/word/check.py"],
        [PY, "tests/word/acceptance.py"],
        [PY, "tests/word/access.py"],
        [PY, "tests/word/delivery.py"],
        [PY, "tests/word/corpus.py", "--self-test"],
        [PY, "tools/word_contract.py"],
    ],
    "word_timing": [[PY, "tests/word/test_timing.py"], [PY, "tests/word/timing.py"]],
    "spec": [[PY, "-B", "tests/rebuild/test_fixture_layout.py"], [PY, "-B", "tests/test_office_variations.py"]] + [[PY, "tools/"+name+".py"] for name in ("check_tracking", "test_tracking", "test_cases", "test_dashboard")],
    "investigation": [[PY, "tools/test_investigate.py"]],
    "work": [[PY, "tools/test_"+name+".py"] for name in ("work", "check_policy", "impact", "fixture_inputs", "evidence_record", "plan_work", "review_finding", "regressions", "review_memory", "work_metrics", "foundation")],
    "legacy_contracts": [[PY, "tools/check.py"], [PY, "tools/check_phase41.py"]] + [[PY, "tools/test_"+name+".py"] for name in ("semantics", "prototype_checks", "word_contract")],
    "rust": [["cargo", "fmt", "--check"], ["cargo", "test", "--locked"],
             [PY, "tools/prototype_checks.py"],
             ["cargo", "check", "--locked", "--target", "wasm32-unknown-unknown", "--features", "ooxml-prototype"]],
    "build": [["npm", "run", "build"]],
    "preview": [[PY, "tools/ooxml/release.py"], [PY, "tests/ooxml/preview.py"],
                [PY, "tests/ooxml/word_gate.py"]],
    "rebuild": [REBUILD],
    "demo": [[PY, "tools/demo.py"], [PY, "tests/demo_browser.py"]],
    "regressions": [[PY, "tools/regressions.py"]],
    "node": [["npm", "test"], ["node","tests/phase52-cancel.mjs","dist"]],
}


# Only these suites exercise the current engine or shared development controls.
# Keep the release set independent of the automatic development selection.
ENGINE_SUITES = frozenset({"spec", "design", "work", "rebuild", "regressions"})


def engine_checks(checks):
    unknown = set(checks).difference(SUITES, BROWSER)
    if unknown:
        raise ValueError(f"unknown checks: {sorted(unknown)}")
    return sorted({name if name in ENGINE_SUITES else "rebuild" for name in checks})


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def browser_tests(folder):
    if not (ROOT/"dist/index.html").is_file():
        raise OSError("dist missing. Run build first.")
    for name in ("tests", "assets/brand"):
        shutil.copytree(ROOT/name, folder/name, ignore=shutil.ignore_patterns("__pycache__"))
    (folder/"target/evidence/screenshots").mkdir(parents=True)
    handler = partial(Quiet, directory=str(ROOT/"dist"))
    with ThreadingHTTPServer(("127.0.0.1", 4173), handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield
        finally:
            server.shutdown()
            worker.join()


def failure_excerpt(log):
    # Launchers may append a long command line after the actual exception.
    with log.open("rb") as f:
        f.seek(max(0, log.stat().st_size - 65536))
        lines = f.read().decode(errors="replace").rsplit("\n+ ", 1)[-1].splitlines()
    marker = re.compile(r"error(?:\[.*?\])?:|panicked at|FAILED|AssertionError|Exception:", re.I)
    index = next((i for i, line in enumerate(lines) if marker.search(line)), None)
    if index is None:
        return "\n".join(lines[-10:])[-900:]
    return "\n".join(line[:300] for line in lines[index:index + 10])[:900]


def verify_rebuild(proof):
    """Require evidence from this invocation and the tested isolated WASM."""
    wasm = ROOT/"target/rebuild-next/site/wasm.wasm"
    if proof.is_symlink() or wasm.is_symlink() or not proof.is_file() or not wasm.is_file():
        raise ValueError("missing or redirected rebuild evidence")
    report = json.loads(proof.read_text(encoding="utf-8"))
    if (not isinstance(report, dict) or report.get("status") != "pass"
            or report.get("proof") != str(proof.resolve())
            or report.get("groups") != [34, 70]
            or report.get("wasm") != sha256(wasm.read_bytes()).hexdigest()):
        raise ValueError("incomplete or stale rebuild evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--impact", action="store_true", help="H17 multi-file impact analysis or full verification")
    parser.add_argument("--dev", action="store_true",
                        help="local partial checks for H15 edits, otherwise all")
    parser.add_argument("--legacy", action="store_true",
                        help="include archived engines in all (release verification)")
    parser.add_argument("suites", nargs="*", metavar="SUITE",
                        help="all (default), spec, rust, build, node, investigation, work, design, excel, preview, rebuild, word, word_timing, browser, visual, perf or a browser test name")
    parser.add_argument("--perf-base", type=Path, help="comparison dist directory for perf")
    parser.add_argument("--perf-browser", action="store_true", help="include paired Chromium runs")
    args = parser.parse_args()
    if args.impact:
        if args.dev or args.suites or args.legacy or args.perf_browser or args.perf_base:
            parser.error("--impact must be used alone")
        from harness import impact, impact_runner
        task = impact.snapshot()
        if task and not impact.blocked(task) and os.environ.get("GITHUB_ACTIONS") != "true":
            try:
                status = impact_runner.run(task)
                if status is not None:
                    return status
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                print("FAIL H17", str(error)[:300])
                return 1
        print("H17 full verification")
    focus = None
    if args.dev:
        from harness import dev_checks
        if args.suites or args.legacy or args.perf_browser or args.perf_base:
            parser.error("--dev must be used alone")
        if os.environ.get("GITHUB_ACTIONS") != "true":
            focus = dev_checks.select(ROOT)
        if not focus:
            print("H15 full verification (no eligible single-file edit)")
    names = set() if focus else set(args.suites or ["all"])
    if "perf" in names and not args.perf_base:
        parser.error("perf requires --perf-base PATH pointing to a built dist")
    if "perf" not in names and (args.perf_base or args.perf_browser):
        parser.error("use perf with --perf-base and --perf-browser")
    unknown = names.difference(SUITES, BROWSER, {"browser", "visual", "all", "perf"})
    if unknown:
        parser.error("unknown suite: " + ", ".join(sorted(unknown)))
    if "visual" in names:
        names.add("browser")
    if "all" in names:
        names.update(SUITES if args.legacy else ENGINE_SUITES)
        if args.legacy:
            names.add("browser")
    if "word_timing" in names:
        names.add("word")
    if "word" in names:
        names.add("regressions")
    if args.legacy and "regressions" in names:
        from check_tracking import load
        if any(r.get("regression_test") and r["scope"] == "word"
               for r in load("tracking/cases.yaml")["cases"]):
            names.add("word")
    from harness import impact
    task = impact.snapshot() if 'rebuild' in names and impact.STATE.is_dir() else None
    status = run_suites(args, names, focus)
    if task and impact.snapshot() == task:
        impact.feedback(task, status)
    return status


def run_suites(args, names, focus):
    from harness import dev_checks
    checks = [c for name, commands in SUITES.items() if name in names for c in commands]
    if focus:
        checks = dev_checks.commands(focus[0])
    # Requires all three outputs. Keep the standalone preview suite independent.
    if {"preview", "word", "build"} <= names:
        checks.append([PY, "tests/ooxml/candidate.py"])
    if "visual" in names:
        checks.append([PY, "tools/test_visual_diff.py"])
    selected = [n for n in BROWSER if "browser" in names or n in names]
    base = ROOT/"target/verify"
    base.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(dir=base))
    log = run/"checks.log"
    proof = run/"rebuild.json"
    if "perf" in names:
        checks.append([PY, "tests/test_perf.py"])
        checks.append([PY, "tests/test_perf_stages.py"])
        checks.append([PY, "tests/perf.py", str(args.perf_base.resolve()), str(run/"perf")]
                      + (["--browser"] if args.perf_browser else []))
    env = os.environ.copy()
    for key in ("MP_RSS_ONLY", "MP_BEFORE", "BASELINE", "BASELINE08", "BASELINE45", "OLD09", "MIRUPLEX_DEMO_PATH",
                "MIRUPLEX_3D_TIMINGS", "PYTHONOPTIMIZE"):
        env.pop(key, None)

    env.pop("MIRUPLEX_PROBE_DIR", None)
    compare = "rust" in names and "pptx_browser" in selected
    probe = run/"projection"
    if compare:
        probe.mkdir()

    audit = {"preview","rust","word","excel","build"} <= names and "pptx_browser" in selected
    if audit:
        from harness import semantics
        try:
            stamp = semantics.prepare(run)
        except (ValueError, OSError) as error:
            print(f"FAIL semantics: {error}")
            return 1

    def execute(command):
        with log.open("ab") as f, measure(run/"timings.jsonl", command):
            f.write(("\n+ "+" ".join(command)+"\n").encode())
            f.flush()
            current = env
            if compare and command == [PY, "tools/prototype_checks.py"]:
                current = dict(env, MIRUPLEX_PROBE_DIR=str(probe))
            if audit and command[0] == PY and command[1].startswith("tests/ooxml/"):
                current = dict(env, PYTHONPATH=os.pathsep.join(filter(None, (str(run), env.get("PYTHONPATH")))))
            subprocess.run(command, cwd=ROOT, env=current, stdout=f,
                           stderr=subprocess.STDOUT, check=True)

    try:
        for command in checks:
            if command == REBUILD:
                command = [*command, "--proof", str(proof.resolve())]
            execute(command)
        if focus:
            if dev_checks.select(ROOT) != focus:
                raise ValueError("development inputs changed, rerun verification")
            print(f"PARTIAL {focus[0]} checks={len(checks)} (integration still required) | {log.relative_to(ROOT)}")
            return 0
        if "rebuild" in names:
            verify_rebuild(proof)
        if selected:
            with browser_tests(run):
                if compare:
                    execute([PY, "tools/second_browser.py", str(probe)])
                for name in selected:
                    execute([PY, "-u", str(run/"tests"/(name+".py"))])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"FAIL {str(error)[:300]} | {log.relative_to(ROOT)}")
        if log.exists():
            print(failure_excerpt(log))
        return 1
    finally:
        summary = run/"perf/summary.md"
        if summary.is_file():
            print(summary.read_text())
    if "visual" in names:
        report = run/"visual"
        result = subprocess.run([PY, "tools/visual_diff.py", str(run/"target/evidence/screenshots"), str(report)])
        print(f"Visual report: {report.relative_to(ROOT)}/index.html")
        if result.returncode:
            return 1
    if audit:
        try:
            semantics.finish(run,stamp,names | set(selected))
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            print(f"FAIL semantics: {error} | {log.relative_to(ROOT)}")
            return 1
    count = len(list((run/"target/evidence/screenshots").rglob("*.png")))
    print(f"PASS checks={len(checks)} browser={len(selected) + int(compare)} png={count} | {log.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
