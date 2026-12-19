"""Product-independent assignment, verification and review transitions."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, mkdtemp
from uuid import uuid4

from .memory import needs_attention, review_hints


@contextmanager
def locked(folder):
    if folder.resolve() != folder or any((folder/f).is_symlink() for f in ("state.json", "lock")):
        raise ValueError("invalid state directory")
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


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def cancel(state, key, note):
    row = state[key]
    if row["stage"] == "done" or not note.strip():
        raise ValueError("only cancel unfinished work with a reason")
    row.pop("baseline", None)
    row["stage"] = "cancelled"
    row["history"].append(dict(action="cancel", actor="coordinator", note=note))
    state["archive/" + uuid4().hex] = state.pop(key)
    return row


class NoTask(ValueError):
    """No eligible assignment is currently available."""


def assign(root, tasks, state, agents, *, manifest, guidance=()):
    dev, reviewer = agents
    if dev == reviewer or not all(re.fullmatch("[a-z][a-z0-9_-]*", a) for a in agents):
        raise ValueError("two distinct agent names required")
    active = [row for row in state.values() if row["stage"] not in ("done", "cancelled")]
    if any({dev, reviewer} & {r["dev"], r["reviewer"]} for r in active):
        raise ValueError("agent already assigned")
    busy = {case for row in active for case in row["task"].get("cases", []) + row.get("findings", [])}
    for task in sorted(tasks.values(), key=lambda t: t["priority"]):
        if not busy.isdisjoint(task.get("cases", [])):
            continue
        if task["id"] in state or any(set(task["files"]) & set(r["task"]["files"]) for r in active):
            continue
        if not re.fullmatch("[a-z][a-z0-9-]*", task["id"]):
            raise ValueError("invalid task id")
        if any(not (root/name).is_relative_to(root) or (root/name).resolve() != root/name
               or Path(name).is_absolute() or Path(name).as_posix() != name
               for name in task["files"]):
            raise ValueError("unexpected symlink in assigned path")
        base = root/"target/work"
        if base.resolve() != base:
            raise ValueError("invalid snapshot directory")
        base.mkdir(parents=True, exist_ok=True)
        snapshot = Path(mkdtemp(dir=base, prefix=task["id"]+"-"))
        for name in task["files"]:
            if (root/name).is_file():
                dst = snapshot/name
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes((root/name).read_bytes())
        row = dict(task=task, dev=dev, reviewer=reviewer, stage="develop",
                   snapshot=str(snapshot.relative_to(root)),
                   initial=fingerprint(snapshot, task), baseline=manifest(root), history=[])
        row.update(telemetry=1, hints=review_hints(task, state, guidance))
        state[task["id"]] = row
        return row
    raise NoTask("no unassigned task with available files")


class CheckFailed(ValueError):
    """A failed submission must be persisted, not rolled back with CLI mistakes."""


def advance(root, row, action, actor, note, *, manifest, select_checks, run_checks, cases=(), finding=False):
    if action not in {"approve", "changes", "submit", "recheck"}:
        raise ValueError("unknown transition")
    if action == "changes" and len(row["task"].get("cases", [])) > 1 and not cases and not finding:
        raise ValueError("specify --case or a new finding for a multi-case review")
    if cases and (action != "changes" or len(set(cases)) != len(cases)
                  or not set(cases) <= set(row["task"].get("cases", []) + row.get("findings", []))):
        raise ValueError("review must target distinct assigned cases")
    if not note.strip():
        raise ValueError("record evidence or findings")
    stage = row["stage"]
    if action in ("submit", "recheck"):
        allowed = ("review",) if action == "recheck" else ("develop", "revise")
        if actor != row["dev"] or stage not in allowed:
            raise ValueError("not the current developer")
        task = row["task"]
        version = fingerprint(root, task)
        if "baseline" not in row:
            raise ValueError("legacy assignment lacks baseline; cancel and reassign")
        current = manifest(root)
        context = digest(current)
        base = row["baseline"]
        changes = sorted(k for k in base.keys() | current.keys() if base.get(k) != current.get(k))
        checks = list(dict.fromkeys(task["checks"] + select_checks(root, row, changes)))
        if not checks:
            raise ValueError("empty verification plan")
        if version == row["initial"] or (action == "submit" and version == row.get("submitted")):
            raise ValueError("no revision in assigned files")
        test = run_checks(root, checks)
        if test.returncode or version != fingerprint(root, task) or context != digest(manifest(root)):
            row["history"].append(dict(action="check_failed", actor=actor, suites=checks,
                                       reason="failed" if test.returncode else "inputs_changed"))
            raise CheckFailed("checks failed or files changed during checks: " + test.stdout[-500:])
        row.update(stage="review", submitted=version, inputs=context, changed=changes, executed=checks, checks=test.stdout.strip()[-500:])
    else:
        if stage != "review" or actor != row["reviewer"]:
            raise ValueError("not the current reviewer")
        if action == "approve" and row["history"][-1]["action"] == "check_failed":
            raise ValueError("failed recheck; review a successful recheck first")
        if action == "approve" and (row["submitted"] != fingerprint(root, row["task"])
                                    or row["inputs"] != digest(manifest(root))):
            raise ValueError("inputs changed; recheck and review again")
        row["stage"] = "done" if action == "approve" else "revise"
        if action == "approve":
            row.pop("baseline", None)
    event = dict(action=action, actor=actor, note=note)
    if cases:
        event["cases"] = list(cases)
    row["history"].append(event)
    return row


def handoff(row):
    stage = row["stage"]
    if stage in ("done", "cancelled"):
        return {"stage": stage, "task": row["task"]["id"], "next": "assign"}
    if needs_attention(row):
        return dict(stage=stage, task=row["task"], next="escalate", last=row["history"][-1],
                    instruction="自動反復を停止。失敗の原因と修正範囲を親が再評価する。")
    if stage == "review" and row["history"] and row["history"][-1]["action"] == "check_failed":
        return dict(stage=stage, task=row["task"], agent=row["dev"], next="recheck")
    review = stage == "review"
    return dict(stage=stage, snapshot=row.get("snapshot"), agent=row["reviewer" if review else "dev"], task=row["task"],
                instruction=("編集せず根拠・回帰・セキュリティを確認し、approve または changes と理由を返す。"
                             if review else "担当範囲を調査・修正し、検証方法と残る差を返す。"),
                last=row["history"][-1] if row["history"] else None,
                hints=row.get("hints", []), findings=row.get("findings", []),
                changed=row.get("changed") if review else None,
                executed=row.get("executed") if review else None,
                checks=row.get("checks") if review else None)
