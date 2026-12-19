"""Local task dispatch for a trusted checkout. Only the coordinator writes state."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, mkdtemp
from uuid import uuid4

import yaml
from verify import ROOT, SUITES, BROWSER


SOURCE_DIRS = ("src", "web", "assets", "tests", "tools", "formal", "demo")


def catalog(root):
    tasks = {}
    for task in yaml.safe_load((root/"tracking/work.yaml").read_text()):
        key = task["id"]
        if key in tasks or not re.fullmatch("[a-z][a-z0-9-]*", key):
            raise ValueError("duplicate or invalid task id")
        if not task["checks"] or set(task["checks"]) - set(SUITES) - set(BROWSER):
            raise ValueError("unknown check")
        if type(task["priority"]) is not int or task["priority"] < 0:
            raise ValueError("invalid priority")
        if not task["files"] or not task["goal"] or not task["acceptance"]:
            raise ValueError("incomplete task")
        for name in task["files"]:
            path = root/name
            if (path.resolve() != path or not path.is_relative_to(root)
                    or str(path.relative_to(root)) != name
                    or Path(name).parts[0] not in SOURCE_DIRS):
                raise ValueError("invalid file path")
        tasks[key] = task
    return tasks


@contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder/"state.json"
    with (folder/"lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text()) if path.exists() else {}
        yield state
        with NamedTemporaryFile("w", dir=folder, delete=False) as tmp:
            json.dump(state, tmp, ensure_ascii=False, indent=2)
        Path(tmp.name).replace(path)


def fingerprint(root, task):
    hashes = {}
    for name in task["files"]:
        file = root/name
        hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest() if file.exists() else None
    return hashes


def inputs(root):
    """Guard shared build inputs and check definitions, including untracked files."""
    digest = hashlib.sha256()
    paths = [p for p in root.iterdir() if p.name == "build.rs" or p.suffix in (".json", ".toml", ".lock")]
    for name in SOURCE_DIRS:
        paths.extend((root/name).rglob("*"))
    for p in sorted(paths):
        if "__pycache__" in p.parts or not p.is_file():
            continue
        if p.is_symlink():
            raise ValueError("unexpected symlink in build inputs")
        digest.update(str(p.relative_to(root)).encode() + b"\0")
        digest.update(hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()


def cancel(state, key, note):
    row = state[key]
    if row["stage"] == "done" or not note.strip():
        raise ValueError("only cancel unfinished work with a reason")
    row["stage"] = "cancelled"
    row["history"].append(dict(action="cancel", actor="coordinator", note=note))
    state["archive/" + uuid4().hex] = state.pop(key)
    return row


def assign(root, tasks, state, agents):
    dev, reviewer = agents
    if dev == reviewer or not all(re.fullmatch("[a-z][a-z0-9_-]*", a) for a in agents):
        raise ValueError("two distinct agent names required")
    active = [row for row in state.values() if row["stage"] not in ("done", "cancelled")]
    if any({dev, reviewer} & {r["dev"], r["reviewer"]} for r in active):
        raise ValueError("agent already assigned")
    for task in sorted(tasks.values(), key=lambda t: t["priority"]):
        if task["id"] in state or any(set(task["files"]) & set(r["task"]["files"]) for r in active):
            continue
        base = root/"target/work"
        base.mkdir(parents=True, exist_ok=True)
        snapshot = Path(mkdtemp(dir=base, prefix=task["id"]+"-"))
        for name in task["files"]:
            if (root/name).is_file():
                dst = snapshot/name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes((root/name).read_bytes())
        row = dict(task=task, dev=dev, reviewer=reviewer, stage="develop",
                   snapshot=str(snapshot.relative_to(root)),
                   initial=fingerprint(snapshot, task), history=[])
        state[task["id"]] = row
        return row
    raise ValueError("no unassigned task with available files")


def advance(root, row, action, actor, note):
    if not note.strip():
        raise ValueError("record evidence or findings")
    stage = row["stage"]
    if action in ("submit", "recheck"):
        allowed = ("review",) if action == "recheck" else ("develop", "revise")
        if actor != row["dev"] or stage not in allowed:
            raise ValueError("not the current developer")
        task = row["task"]
        version = fingerprint(root, task)
        context = inputs(root)
        if version == row["initial"] or (action == "submit" and version == row.get("submitted")):
            raise ValueError("no revision in assigned files")
        test = subprocess.run([sys.executable, "tools/verify.py", *task["checks"]],
                              cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if test.returncode or version != fingerprint(root, task) or context != inputs(root):
            raise ValueError("checks failed or files changed during checks: " + test.stdout[-500:])
        row.update(stage="review", submitted=version, inputs=context, checks=test.stdout.strip()[-500:])
    else:
        if stage != "review" or actor != row["reviewer"]:
            raise ValueError("not the current reviewer")
        if action == "approve" and (row["submitted"] != fingerprint(root, row["task"])
                                    or row["inputs"] != inputs(root)):
            raise ValueError("inputs changed; recheck and review again")
        row["stage"] = "done" if action == "approve" else "revise"
    row["history"].append(dict(action=action, actor=actor, note=note))
    return row


def handoff(row):
    stage = row["stage"]
    if stage in ("done", "cancelled"):
        return {"stage": stage, "task": row["task"]["id"], "next": "assign"}
    review = stage == "review"
    return dict(stage=stage, snapshot=row.get("snapshot"), agent=row["reviewer" if review else "dev"], task=row["task"],
                instruction=("編集せず根拠・回帰・セキュリティを確認し、approve または changes と理由を返す。"
                             if review else "担当範囲を調査・修正し、検証方法と残る差を返す。"),
                last=row["history"][-1] if row["history"] else None,
                checks=row.get("checks") if review else None)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    commands.add_parser("assign").add_argument("agents", nargs=2)
    stop = commands.add_parser("cancel")
    stop.add_argument("task")
    stop.add_argument("note")
    for name in ("submit", "recheck", "changes", "approve"):
        cmd = commands.add_parser(name)
        cmd.add_argument("task")
        cmd.add_argument("actor")
        cmd.add_argument("note")
    args = cli.parse_args()
    tasks = catalog(ROOT) if args.action != "cancel" else {}
    with locked(ROOT/"target/work") as state:
        if args.action == "assign":
            result = assign(ROOT, tasks, state, args.agents)
        elif args.action == "cancel":
            if args.task not in state or args.task.startswith("archive/"):
                raise ValueError("no such assignment")
            result = cancel(state, args.task, args.note)
        elif args.action == "status":
            result = dict(active_and_done=state, pending=[k for k in tasks if k not in state])
        else:
            if args.task not in state or state[args.task]["task"] != tasks.get(args.task):
                raise ValueError("missing assignment or task definition changed")
            result = advance(ROOT, state[args.task], args.action, args.actor, args.note)
    print(json.dumps(result if args.action == "status" else handoff(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
