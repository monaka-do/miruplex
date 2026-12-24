"""Local task dispatch for a trusted checkout. Only the coordinator writes state."""
import argparse
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from harness import core, h21, observations, output, proposals, read_gate
from tempfile import TemporaryDirectory
from harness.core import CheckFailed, cancel, digest, handoff, locked

import yaml
from cases import load_cases, select
from check_tracking import check_registration, load, taxonomy
from harness.memory import needs_attention, validate_guidance
from harness.metrics import metrics, outcome_command, record_ci, status_rows
from plan_work import plan, task_id
from regressions import record
from check_policy import RUST_INPUTS, check_evidence, required_checks
from verify import ROOT, SUITES, BROWSER, engine_checks


SOURCE_DIRS = ("src", "web", "assets", "tests", "tools", "formal", "demo", "docs")
BUILD_INPUTS = RUST_INPUTS | {"package.json", "package-lock.json", "tsconfig.json"}
LEDGER_FILES = ("tracking/cases.yaml", "tracking/categories.yaml", "tracking/review-hints.yaml")


# D1. SHA-256 of the sorted path -> content hash map at bfbc840 with the approved V3 test path change.
FROZEN_OOXML = "8dfc39bd87179ec0b16f388edb202d1d2888c076ca29315126be02626f98b2e3"


def frozen_path(name):
    return name in ("src/ooxml", "src/ooxml.rs") or name.startswith("src/ooxml/")


def require_editable(files):
    for name in files:
        if frozen_path(name):
            raise ValueError(f"D1: {name} は凍結済み。共通エンジンの開発先は src/rebuild/ です")


def verify_frozen_ooxml(root):
    """Check the checkout, including untracked files, without relying on Git history."""
    directory = root / "src/ooxml"
    alternate = root / "src/ooxml.rs"
    if directory.resolve() != directory or alternate.is_symlink() or alternate.exists():
        raise ValueError("D1: src/ooxml の参照先が変わっています")
    files = {}
    for path in directory.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"D1: unexpected file in frozen source: {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest(files) != FROZEN_OOXML:
        raise ValueError("D1: src/ooxml が凍結時の内容と異なります。src/rebuild/ を使用してください")


def catalog(root, *, scope=None, category=None, blockers=False):
    tasks = {}
    ledger = None
    filtered = scope is not None or category is not None or blockers
    if filtered:
        labels = taxonomy()
        if scope is not None and scope not in labels["scopes"]:
            raise ValueError("unknown scope")
        if category is not None and category not in labels["categories"]:
            raise ValueError("unknown category")
    eligible = set()
    for task in load(root/"tracking/work.yaml"):
        key = task["id"]
        if key in tasks or not re.fullmatch("[a-z][a-z0-9-]*", key):
            raise ValueError("duplicate or invalid task id")
        rows = []
        checks = task.setdefault("checks", [])
        if not isinstance(checks, list) or not all(isinstance(v, str) for v in checks) or set(checks) - set(SUITES) - set(BROWSER):
            raise ValueError("unknown check")
        if "cases" in task:
            ids = task["cases"]
            if (not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError(f"{key}: expected a nonempty list of distinct case IDs")
            if ledger is None:
                ledger = {r["id"]: r for r in load_cases()}
            for case in ids:
                if case not in ledger:
                    raise ValueError(f"{key}: unknown case {case}")
            rows = [ledger[i] for i in ids]
            task["criteria"] = {r["id"]: r["resolution"]["criterion"] for r in rows if "resolution" in r}
            task.setdefault("priority", min(int(r["priority"][1:]) for r in rows))
            if filtered and select(rows, scope=scope, category=category, blockers=blockers):
                eligible.add(key)
        if type(task.get("priority")) is not int or task["priority"] < 0:
            raise ValueError("invalid priority")
        if not isinstance(task.get("files"), list) or not task["files"] or not task["goal"] or not task["acceptance"]:
            raise ValueError("incomplete task")
        for name in task["files"]:
            path = root/name
            if (path.resolve() != path or not path.is_relative_to(root)
                    or str(path.relative_to(root)) != name
                    or not (Path(name).parts[0] in SOURCE_DIRS or name in LEDGER_FILES
                            or name in BUILD_INPUTS or name.startswith("spec/ooxml/"))):
                raise ValueError("invalid file path")
        require_editable(task["files"])
        task["checks"] = engine_checks(checks + required_checks(task["files"], rows))
        if not task["checks"]:
            raise ValueError(f"{key}: missing checks")
        tasks[key] = task
    # Filter after validation so even hidden tasks cannot shadow a duplicate ID.
    return {k: t for k, t in tasks.items() if not filtered or k in eligible}


def build_input(name):
    """Keep the existing review field 'changed' scoped to build and check inputs."""
    path = Path(name)
    return (path.parts[0] in (*SOURCE_DIRS, "spec") or name in LEDGER_FILES
            or name in ("counterexamples.md", "build.rs")
            or (len(path.parts) == 1 and path.suffix in (".json", ".toml", ".lock")))


def manifest(root):
    """Include untracked project files. Exclude local inputs, outputs and live board data."""
    excluded = {".git", "target", "dist", "node_modules", "upload", "review", "result", "deliver"}
    files = {}

    def unreadable(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=unreadable):
        base = Path(folder)
        if not base.is_relative_to(root/"evidence"):
            dirs[:] = [d for d in dirs if d != "__pycache__" and not (base == root and d in excluded)]
        for name in dirs + names:
            path = base/name
            key = path.relative_to(root).as_posix()
            if key in (".git", "tracking/proposals.json"):
                continue
            if path.is_symlink():
                raise ValueError("unexpected symlink in build inputs")
            if path.is_file():
                files[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def inputs(root):
    return digest(manifest(root))


def assign(root, tasks, state, agents, **options):
    for task in tasks.values():
        require_editable(task["files"])
    path = root/"tracking/review-hints.yaml"
    guidance = load(path) if path.is_file() else []
    if path.is_file():
        known = {row["id"] for row in load_cases()}
        validate_guidance(guidance, known)
    return core.assign(root, tasks, state, agents, manifest=manifest, guidance=guidance, **options)


def check_inputs(changes):
    require_editable(changes)
    return [path for path in changes if build_input(path)]


def select_checks(root, row, changes):
    checks = required_checks(changes, [])
    if (root/"tests/regressions").is_dir() or row.get("findings"):
        checks.append("regressions")
    if row.get("findings"):
        ledger = {r["id"]: r for r in load_cases()}
        for case in row["findings"]:
            if case not in ledger or ledger[case].get("regression_digest") != row["digests"][case]:
                raise ValueError(f"{case}: missing or changed regression")
    return checks


def run_checks(root, checks, *, draft=None):
    if set(checks) != set(engine_checks(checks)):
        raise ValueError("legacy assignment: reassign before verification")
    env = dict(os.environ, MIRUPLEX_WORK_DEMO_SHOTS="1")
    env.pop(observations.DRAFT, None)
    if draft:
        env[observations.DRAFT] = draft
    env.pop(read_gate.RECEIPT, None)
    with TemporaryDirectory() as tmp:
        receipt = Path(tmp)/'a5.json'
        track = 'rebuild' in checks and (root/read_gate.LEDGER).is_file()
        if track:
            env[read_gate.RECEIPT] = str(receipt)
        result = subprocess.run([sys.executable, "tools/verify.py", *checks],
                                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                env=env)
        if track and not result.returncode:
            try:
                result.new_reads = read_gate.policy(root).check(json.loads(receipt.read_bytes()))['new']
            except (ValueError, OSError, TypeError, KeyError) as exc:
                return subprocess.CompletedProcess(result.args, 1, 'invalid current A5 measurement: '+str(exc))
        return result


def evidence_preflight(root, baseline, current):
    try:
        check_evidence(root, baseline, current)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(["evidence"], 1, f"evidence: {exc}")


def advance(root, row, action, actor, note, *, cases=(), finding=False, allow_protected=None,
            override=None, confirm_safety=False):
    draft = None
    additions = []

    def select(folder, assignment, changed):
        nonlocal draft
        read_gate.check_ledger(folder)
        draft = observations.candidate(folder, assignment, changed)
        extra = ['rebuild'] if h21.request(folder, assignment, changed) else []
        return select_checks(folder, assignment, changed) + extra

    def check(folder, checks):
        if draft and 'rebuild' not in checks:
            raise ValueError('observation requires rebuild')
        test = run_checks(folder, checks, draft=draft) if draft else run_checks(folder, checks)
        additions.extend(vars(test).get("new_reads", []))
        return test

    publish = action == 'approve' and any(
        name.startswith(observations.PREFIX) for name in row.get('changed', []))
    promote = action == 'approve' and bool(row.get('new_reads'))
    decision = action == 'approve' and any(
        name.startswith(h21.PREFIX) for name in row.get('changed', []))
    if (publish or promote or decision) and not confirm_safety:
        raise ValueError('review safety evidence and specify --confirm-safety')
    result = core.advance(root, deepcopy(row) if publish or promote or decision else row, action, actor, note,
                          cases=cases, finding=finding, manifest=manifest, select_checks=select,
                          run_checks=check, allow_protected=allow_protected, check_inputs=check_inputs,
                          override=override, preflight=evidence_preflight)
    if action in ('submit', 'recheck'):
        result.pop('new_reads', None)
        if additions:
            result['new_reads'] = additions
    if promote:
        prior = (root/read_gate.LEDGER).read_bytes()
        read_gate.publish(root, result, actor, note)
    if publish or decision:
        try:
            if decision:
                h21.publish(root, result, actor, note)
            else:
                observations.publish(root, result, actor, note)
        except Exception:
            if promote:
                (root/read_gate.LEDGER).write_bytes(prior)
            raise
    if publish or promote or decision:
        row.clear()
        row.update(result)
    return row


def cycle(state, agents, filters, **options):
    """Resume one pair in its authorized scope, or take the next available investigation."""
    rows = select(load_cases(), **filters)
    ids = {r["id"] for r in rows}
    for row in state.values():
        if row["stage"] in core.TERMINAL:
            continue
        if [row["dev"], row["reviewer"]] == agents:
            if options.get("reopen") is not None:
                raise ValueError("agent already assigned")
            if not row.get("automatic") or not ids.intersection(row["task"]["cases"]):
                raise ValueError("pair already assigned outside these filters")
            if not any(task_id(r) == row["task"]["id"] for r in rows):
                return dict(next="escalate", reason="ledger changed; replan")
            if row["stage"] == "review" and row["inputs"] != inputs(ROOT) and not needs_attention(row):
                if core.exhausted(row):
                    return handoff(core.block(row))
                return dict(next="recheck", agent=row["dev"], task=row["task"], reason="inputs changed")
            return handoff(row)
    selected = options.get("task_id")
    if selected is not None:
        rows = [r for r in rows if selected in (r["id"], task_id(r))]
    reserved = set()
    generated = plan(rows, state, catalog(ROOT), reopen=options.get("reopen") is not None,
                     busy_cases=reserved)
    tasks = {t["id"]: t for t in generated}
    try:
        row = assign(ROOT, tasks, state, agents, **options)
    except core.NoTask as exc:
        return dict(exc.idle(len(reserved)), reason="no available automatic investigation")
    row["automatic"] = True
    return handoff(row)


def registrations(root):
    """Read the ledger once per observation. Missing evidence never gates approval."""
    try:
        ledger = load(root/"tracking/cases.yaml")
        cases = ledger["cases"]
        retired = ledger.get("retired", {})
        if not isinstance(retired, dict) or not isinstance(cases, list):
            return None
        # Retired IDs still delimit the approval snapshot. A later retirement
        # has no registration metadata and makes subsequent coverage unknown.
        index = {}
        for case in cases + [{"id": key} for key in retired]:
            number = case["id"]
            if not re.fullmatch(r"CT-[0-9]+", number):
                return None
            check_registration(case)
            index[int(number[3:])] = case
        if len(index) != len(cases) + len(retired):
            return None
        return index
    except (KeyError, TypeError, ValueError, OSError, yaml.YAMLError):
        return None


def related_count(row, index):
    data = row["outcome"]
    first = data.get("case_watermark")
    if index is None or first is None or not row["task"]["files"]:
        return None
    latest = max(index, default=0)
    if latest < first:
        return None
    approved = datetime.fromisoformat(data["approved_at"])
    files = set(row["task"]["files"])
    count = observed = 0
    for number, case in index.items():
        if number <= first:
            continue
        observed += 1
        stamp = case.get("registered_at")
        if not stamp:
            return None
        if datetime.fromisoformat(stamp.replace("Z", "+00:00")) <= approved:
            continue
        if not case["files"]:
            return None
        count += bool(files.intersection(case["files"]))
    # A gap may be a retired case. Never claim zero without complete coverage.
    return count if observed == latest - first else None


def refresh_related(root, state):
    approved = [row for row in state.values()
                if row["stage"] == "done" and row.get("outcome", {}).get("case_watermark") is not None]
    if approved:
        index = registrations(root)
        for row in approved:
            row["outcome"]["related_cases"] = related_count(row, index)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    output.options(cli, commands)
    commands.add_parser("metrics")
    outcome_command(commands)
    inspect = commands.add_parser("doctor", allow_abbrev=False)
    inspect.add_argument("--fix", action="store_true", help="中断した反例の登録を取り消す")
    dispatch = commands.add_parser("assign", allow_abbrev=False)
    dispatch.add_argument("agents", nargs=2)
    dispatch.add_argument("--auto", action="store_true")
    preview = commands.add_parser("plan")
    proposals.commands(commands, preview)
    resume = commands.add_parser("cycle", allow_abbrev=False)
    resume.add_argument("agents", nargs=2)
    for parser in (dispatch, resume):
        core.retry_options(parser)
    for parser in (dispatch, preview, resume):
        parser.add_argument("--scope", required=parser is resume, help="関連反例の対象形式")
        parser.add_argument("--category", help="関連反例の主カテゴリ")
        parser.add_argument("--blockers", action="store_true", help="公開阻害の指定がある反例に限定")
    stop = commands.add_parser("cancel")
    stop.add_argument("task")
    proposals.note_option(stop)
    for name in ("submit", "recheck", "changes", "approve"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        if name in ("submit", "recheck"):
            core.check_options(cmd)
        if name == "submit":
            proposals.feedback_option(cmd)
        cmd.add_argument("task")
        cmd.add_argument("actor")
        proposals.note_option(cmd)
        proposals.option(cmd)
        if name == "approve":
            cmd.add_argument("--confirm-safety", action="store_true", help="現状記録の安全対照を独立確認済み")
        if name == "changes":
            cmd.add_argument("--finding", type=Path)
            cmd.add_argument("--case", action="append", default=[])
    args = cli.parse_args()
    if args.action == "doctor":
        from review_finding import doctor
        with locked(ROOT/"target/work", inspect=True) as state:
            print(output.dumps(doctor(ROOT, state, fix=args.fix), pretty=args.pretty))
        return
    proposals.read_note(args)
    if args.action in ("assign", "cycle", "submit", "recheck", "approve"):
        verify_frozen_ooxml(ROOT)
    failed = None
    with locked(ROOT/"target/work") as state:
        board = proposals.Board(ROOT/"tracking/proposals.json", root=ROOT, command=("python3", "tools/work.py"))
        board.capture(args, state)
        filters = dict(scope=args.scope, category=args.category, blockers=args.blockers) if args.action in ("assign", "plan", "cycle") else {}
        tasks = catalog(ROOT, **filters) if args.action not in ("cancel", "outcome", *proposals.ACTIONS) else {}
        automatic = args.action == "plan" or getattr(args, "auto", False)
        options = {}
        if args.action in ("assign", "cycle"):
            options = dict(max_attempts=args.max_attempts, reopen=args.reopen, task_id=args.task)
        if automatic:
            rows = select(load_cases(), **filters)
            generated = plan(rows, state, catalog(ROOT), reopen=options.get("reopen") is not None)
            tasks = {t["id"]: t for t in generated}
        if args.action in ("metrics", "status", "outcome"):
            refresh_related(ROOT, state)
        if args.action in proposals.ACTIONS:
            result = board.dispatch(args)
        elif args.action == "outcome":
            result = record_ci(state, args)
        elif args.action == "metrics":
            result = metrics(state)
        elif args.action == "cycle":
            result = cycle(state, args.agents, filters, **options)
        elif args.action == "plan":
            result = generated
        elif args.action == "assign":
            result = assign(ROOT, tasks, state, args.agents, **options)
            if automatic:
                result["automatic"] = True
        elif args.action == "cancel":
            if args.task not in state or args.task.startswith("archive/"):
                raise ValueError("no such assignment")
            result = cancel(state, args.task, args.note)
        elif args.action == "status":
            result = dict(active_and_done=status_rows(state), pending=[k for k, t in tasks.items() if core.eligible(state, t)])
        else:
            row = state.get(args.task)
            if row and row.get("automatic"):
                current = next((r for r in load_cases() if task_id(r) == args.task), None)
                if not current or plan([current], {}, {}) != [row["task"]]:
                    raise ValueError("automatic task changed; cancel and replan")
                tasks[args.task] = row["task"]
            # A pre-H1 manual assignment did not snapshot linked criteria.
            if row and args.task in tasks and "criteria" not in row["task"]:
                tasks[args.task].pop("criteria", None)
            if row is None or row["task"] != tasks.get(args.task):
                raise ValueError("missing assignment or task definition changed")
            baseline = row.get("baseline")
            try:
                with board.submission(args, state):
                    result = advance(ROOT, row, args.action, args.actor, args.note,
                                     confirm_safety=getattr(args, "confirm_safety", False),
                                     allow_protected=getattr(args, "allow_protected", None),
                                     override=getattr(args, "override", None),
                                     cases=getattr(args, "case", ()), finding=bool(getattr(args, "finding", None)))
                if args.action == "approve" and "outcome" in row:
                    index = registrations(ROOT)
                    if index is not None:
                        row["outcome"].update(case_watermark=max(index, default=0), related_cases=0)
            except CheckFailed as exc:
                failed = exc
            if getattr(args, "finding", None):
                data = load(args.finding.resolve())
                if not isinstance(data, dict):
                    raise ValueError("finding must be a mapping")
                current = manifest(ROOT)
                # A reviewer may supply one new failing test, never alter reviewed inputs.
                new_test = data.get("test")
                if (isinstance(new_test, str) and new_test.startswith("tests/regressions/")
                        and new_test not in baseline):
                    current.pop(new_test, None)
                if row["inputs"] not in (digest(current), inputs(ROOT)):
                    raise ValueError("inputs changed before finding; recheck")
                def checkpoint(plan):
                    # Keep the last committed review state on disk until both
                    # ledgers, the test and the new history can be committed.
                    folder = ROOT/"target/work"
                    previous = json.loads((folder/"state.json").read_text())
                    previous[args.task]["pending_finding"] = plan
                    core.save_state(folder, previous)

                record(data, row, checkpoint=checkpoint)
                case = row["findings"][-1]
                row.setdefault("digests", {})[case] = load_cases()[-1]["regression_digest"]
        if board.added and args.action != "propose":
            # An interrupted rename must not add an H3 input under tracking/.
            board.save(staging=ROOT/"target/work" if getattr(args, "finding", None) else None)
        if not failed:
            if args.action not in ("status", "plan", "metrics", "outcome", "cycle", *proposals.ACTIONS):
                result = handoff(result)
            result = board.present(args, result, state)
    if failed:
        raise failed
    if args.action == "status":
        result = output.status(result, brief=args.brief, task=args.task)
    print(output.dumps(result, pretty=args.pretty))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
