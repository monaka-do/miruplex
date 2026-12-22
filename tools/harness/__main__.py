"""Standalone adapter. Run python -m harness from a trusted project root."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from . import core, output, proposals
from .memory import needs_attention, validate_guidance
from .metrics import metrics, outcome_command, record_ci, status_rows
from .probes import evaluate


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def strings(values):
    return isinstance(values, list) and all(isinstance(x, str) and x.strip() for x in values)


def local(name):
    path = Path(name)
    return (bool(path.parts) and not path.is_absolute() and ".." not in path.parts
            and path.as_posix() == name and path.parts[0] not in {"target", ".git", "harness"}
            and "__pycache__" not in path.parts and name != "harness.json")


def validate_subtasks(task):
    parts = task["subtasks"]
    if not isinstance(parts, list) or not parts:
        raise ValueError("expected nonempty subtasks")
    for part in parts:
        if (not isinstance(part, dict) or set(part) != {"id", "dev", "reviewer", "files"}
                or not strings([part["id"], part["dev"], part["reviewer"]])
                or any(part[k] != part[k].strip() for k in ("id", "dev", "reviewer"))
                or part["dev"] == part["reviewer"]):
            raise ValueError("invalid subtask")
        proposals.scope_files(task, part["id"])


class Project:
    def __init__(self, root):
        self.root = root
        path = root/"harness.json"
        if path.is_symlink():
            raise ValueError("configuration must be local")
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        if not isinstance(data, dict) or set(data) != {"watch", "checks", "tasks", "hints"}:
            raise ValueError("expected watch, checks, tasks, hints")
        self.watch = data["watch"]
        self.commands = data["checks"]
        self.guidance = data["hints"]
        if not strings(self.watch) or not self.watch or not all(map(local, self.watch)):
            raise ValueError("invalid watch paths")
        if not isinstance(self.commands, dict) or not self.commands:
            raise ValueError("at least one mandatory check is required")
        for key, args in self.commands.items():
            if not re.fullmatch("[a-z][a-z0-9_-]*", key) or not strings(args) or not args:
                raise ValueError("invalid check")
        self.tasks = {}
        if not isinstance(data["tasks"], list):
            raise ValueError("expected a task list")
        for item in data["tasks"]:
            if not isinstance(item, dict) or set(item) - {"subtasks"} != {"id", "files", "cases", "priority", "goal", "acceptance"}:
                raise ValueError("invalid task fields")
            key = item["id"]
            if (not strings([key, item["goal"], item["acceptance"]])
                    or not re.fullmatch("[a-z][a-z0-9-]*", key) or key in self.tasks
                    or type(item["priority"]) is not int or item["priority"] < 0
                    or not strings(item["cases"]) or len(set(item["cases"])) != len(item["cases"])
                    or not strings(item["files"]) or not item["files"]):
                raise ValueError("invalid task or duplicate id")
            for name in item["files"]:
                if not local(name) or not any(Path(name).is_relative_to(w) for w in self.watch):
                    raise ValueError(f"{key}: unwatched task file")
            if "subtasks" in item:
                validate_subtasks(item)
            self.tasks[key] = dict(item, checks=list(self.commands))
        validate_guidance(self.guidance, {c for t in self.tasks.values() for c in t["cases"]})

    def manifest(self, root):
        files = {}
        for name in dict.fromkeys([*self.watch, "harness", "harness.json", "tests"]):
            base = root/name
            if base.resolve() != base:
                raise ValueError("symlink in watched paths")
            for p in (base.rglob("*") if base.is_dir() else [base]):
                if p.is_symlink():
                    raise ValueError("symlink in watched paths")
                relative = p.relative_to(root)
                if "__pycache__" not in relative.parts and p.is_file():
                    files[str(relative)] = hashlib.sha256(p.read_bytes()).hexdigest()
        return files

    def run(self, root, checks):
        for name in checks:
            command = list(self.commands[name])
            if command[0] == "{python}":
                command[0] = sys.executable
            try:
                result = subprocess.run(command, cwd=root, text=True, errors="replace",
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return subprocess.CompletedProcess(command, 1, f"{name}: {exc}")
            if result.returncode:
                return result
        return subprocess.CompletedProcess(checks, 0, "PASS " + ", ".join(checks))

    def dispatch(self, args, state):
        action = args.action
        if action == "status":
            return dict(active_and_done=status_rows(state), pending=[k for k, t in self.tasks.items() if core.eligible(state, t)])
        if action == "outcome":
            return record_ci(state, args)
        if action == "metrics":
            return metrics(state)
        if action == "plan":
            return sorted((t for t in self.tasks.values() if core.eligible(state, t)),
                          key=lambda t: t["priority"])
        if action == "cycle":
            for row in state.values():
                if row["stage"] in core.TERMINAL:
                    continue
                if [row["dev"], row["reviewer"]] == args.agents:
                    if args.reopen is not None:
                        raise ValueError("agent already assigned")
                    if row["task"] != self.tasks.get(row["task"]["id"]):
                        return {"next": "escalate", "reason": "task changed"}
                    if needs_attention(row):
                        return core.handoff(row)
                    if row["stage"] == "review" and row["inputs"] != core.digest(self.manifest(self.root)):
                        if core.exhausted(row):
                            return core.handoff(core.block(row))
                        return {"next": "recheck", "task": row["task"], "agent": row["dev"]}
                    return core.handoff(row)
            try:
                row = core.assign(self.root, self.tasks, state, args.agents,
                                  manifest=self.manifest, guidance=self.guidance,
                                  max_attempts=args.max_attempts, reopen=args.reopen, task_id=args.task)
            except core.NoTask as exc:
                return exc.idle()
            return core.handoff(row)
        if args.task not in state or args.task.startswith("archive/"):
            raise ValueError("unknown assignment")
        if action == "cancel":
            return core.handoff(core.cancel(state, args.task, args.note))
        row = state[args.task]
        if row["task"] != self.tasks.get(args.task):
            raise ValueError("assignment changed, cancel and replan")
        if row["stage"] in core.TERMINAL:
            raise ValueError("assignment is closed")
        if action in ("submit", "recheck") and (
                self.manifest(self.root)["harness.json"] != row["baseline"].get("harness.json")):
            raise ValueError("verification configuration changed; cancel and replan")
        return core.handoff(core.advance(
            self.root, row, action, args.actor, args.note, manifest=self.manifest,
            allow_protected=getattr(args, "allow_protected", None),
            override=getattr(args, "override", None),
            select_checks=lambda *_: [], run_checks=self.run, cases=getattr(args, "case", [])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    output.options(parser, sub)
    outcome_command(sub)
    proposals.commands(sub, sub.add_parser("plan"))
    for name in ("metrics", "verify", "probe"):
        sub.add_parser(name)
    cycle = sub.add_parser("cycle")
    cycle.add_argument("agents", nargs=2)
    core.retry_options(cycle)
    for action in ("submit", "approve", "recheck", "changes", "cancel"):
        cmd = sub.add_parser(action, allow_abbrev=False)
        if action in ("submit", "recheck"):
            core.check_options(cmd)
        if action == "submit":
            proposals.feedback_option(cmd)
        cmd.add_argument("task")
        if action != "cancel":
            cmd.add_argument("actor")
            proposals.option(cmd)
        proposals.note_option(cmd)
        if action == "changes":
            cmd.add_argument("--case", action="append", default=[])
    args = parser.parse_args()
    proposals.read_note(args)
    project = Project(Path.cwd())
    if args.action == "probe":
        spec = project.root/"probes.json"
        if spec.is_symlink():
            raise ValueError("probe definition must be local")
        report = evaluate(project, json.loads(spec.read_text(encoding="utf-8"), object_pairs_hook=unique))
        print(output.dumps(report, pretty=args.pretty))
        return int(report["detected"] != report["total"])
    if args.action == "verify":
        result = project.run(project.root, list(project.commands))
        print(result.stdout[-1000:])
        return result.returncode
    error = None
    with core.locked(project.root/"target/work") as state:
        path = project.root/"harness-proposals.json"
        if any(Path(w).parts[0] == path.name for w in project.watch):
            raise ValueError("proposal ledger cannot be a watched input")
        board = proposals.Board(path)
        board.capture(args, state)
        try:
            with board.submission(args, state):
                result = (board.dispatch(args) if args.action in proposals.ACTIONS
                          else project.dispatch(args, state))
            result = board.present(args, result, state)
        except core.CheckFailed as exc:
            error = exc
        if board.added and args.action != "propose":
            board.save()
    if error:
        raise error
    if args.action == "status":
        result = output.status(result, brief=args.brief, task=args.task)
    print(output.dumps(result, pretty=args.pretty))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
