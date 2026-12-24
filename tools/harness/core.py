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
from .metrics import finish, new_outcome


DEFAULT_MAX_ATTEMPTS = 5
TERMINAL = ("done", "cancelled", "blocked")


def attempt_key(task):
    # The auto task ID also hashes version and verification metadata.
    return task.get("auto_case", task["id"])


def previous(state, task):
    """Last assignment in this task's series, including archived cancellations."""
    key = attempt_key(task)
    for row in reversed(state.values()):
        if attempt_key(row["task"]) == key:
            return row
    return {}


def load_attempts(state):
    """Upgrade pre-H1 histories once, in insertion order, without losing retries."""
    totals = {}
    for row in state.values():
        task = row["task"]
        if row.get("automatic") and "auto_case" not in task:
            task["auto_case"] = task["cases"][0]
            criterion, sep, _ = task["acceptance"].partition(" 対象版 ")
            if sep:
                task["criteria"] = {task["auto_case"]: criterion}
        key = attempt_key(task)
        if "attempts" not in row:
            actions = ("submit", "recheck", "check_failed", "check_interrupted", "cancel")
            count = sum(e["action"] in actions for e in row["history"])
            row["attempts"] = totals.get(key, 0) + count
            row["max_attempts"] = DEFAULT_MAX_ATTEMPTS
            pending_review = (row["stage"] == "review" and row["history"]
                              and row["history"][-1]["action"] in ("submit", "recheck"))
            if row["stage"] != "done" and not pending_review and exhausted(row):
                block(row)
        totals[key] = 0 if row["stage"] == "done" else row["attempts"]


def eligible(state, task, *, reopen=False):
    current = state.get(task["id"])
    if current and current["stage"] != "blocked":
        return False
    last = previous(state, task)
    blocked = last.get("stage") == "blocked"
    if reopen:
        return blocked
    if not blocked:
        return True
    before = last["task"].get("criteria", {})
    after = task.get("criteria", {})
    return any(before[k] != after[k] for k in before.keys() & after.keys())


def exhausted(row):
    return row["attempts"] >= row["max_attempts"]


def block(row):
    row["stage"] = "blocked"
    row.pop("baseline", None)
    return row


def retry_options(parser):
    parser.add_argument("--max-attempts", type=int, help="新規作業・再開時の試行上限")
    parser.add_argument("--reopen", metavar="REASON", help="理由を記録して blocked を再開")
    parser.add_argument("--task", help="再開する作業IDまたは自動作業の反例ID")


def save_state(folder, state):
    """Atomic checkpoint; the caller must hold the coordinator lock."""
    with NamedTemporaryFile("w", dir=folder, delete=False) as tmp:
        json.dump(state, tmp, ensure_ascii=False, indent=2)
    Path(tmp.name).replace(folder/"state.json")


@contextmanager
def locked(folder, *, inspect=False):
    if folder.resolve() != folder or any((folder/f).is_symlink() for f in ("state.json", "lock")):
        raise ValueError("invalid state directory")
    path = folder/"state.json"
    if inspect and not path.exists():
        yield {}
        return
    if not inspect:
        folder.mkdir(parents=True, exist_ok=True)
    with (folder/"lock").open("r" if inspect else "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text()) if path.exists() else {}
        if inspect:
            # doctor must work even if the interrupted write broke ledger validation.
            yield state
            return
        if any("pending_finding" in row for row in state.values()):
            raise ValueError("pending finding; run work.py doctor before continuing")
        load_attempts(state)
        yield state
        save_state(folder, state)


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
    if row["stage"] in TERMINAL or not note.strip():
        raise ValueError("only cancel unfinished work with a reason")
    row.pop("baseline", None)
    row["stage"] = "cancelled"
    row["history"].append(dict(action="cancel", actor="coordinator", note=note))
    row["attempts"] = min(row["attempts"] + 1, row["max_attempts"])
    if exhausted(row):
        return block(row)
    state["archive/" + uuid4().hex] = state.pop(key)
    return row


class NoTask(ValueError):
    """No eligible assignment is currently available."""

    def __init__(self, message, *, agent_busy=0, case_busy=0, file_overlap=0):
        super().__init__(message)
        self.counts = dict(agent_busy=agent_busy, case_busy=case_busy, file_overlap=file_overlap)

    def idle(self, reserved=0):
        counts = self.counts.copy()
        counts["case_busy"] += reserved
        return dict(next="idle", reasons=dict(no_work=int(not any(counts.values())), **counts))


def assign(root, tasks, state, agents, *, manifest, guidance=(), max_attempts=None,
           reopen=None, task_id=None):
    dev, reviewer = agents
    if dev == reviewer or not all(re.fullmatch("[a-z][a-z0-9_-]*", a) for a in agents):
        raise ValueError("two distinct agent names required")
    if max_attempts is not None and (type(max_attempts) is not int or max_attempts < 1):
        raise ValueError("max-attempts must be positive")
    if task_id is not None and reopen is None:
        raise ValueError("--task requires --reopen")
    candidates = [t for t in tasks.values()
                  if (task_id is None or task_id in (t["id"], attempt_key(t)))
                  and eligible(state, t, reopen=reopen is not None)]
    if reopen is not None and (not reopen.strip() or len(candidates) != 1):
        raise ValueError("--reopen requires a reason and one blocked task (use --task)")
    active = [row for row in state.values() if row["stage"] not in TERMINAL]
    occupied = {row[k] for row in active for k in ("dev", "reviewer")}
    waiting = len(occupied.intersection(agents))
    case_busy = file_overlap = 0
    busy = {case for row in active for case in row["task"].get("cases", []) + row.get("findings", [])}
    for task in sorted(candidates, key=lambda t: t["priority"]):
        if not busy.isdisjoint(task.get("cases", [])):
            case_busy += 1
            continue
        if any(set(task["files"]) & set(r["task"]["files"]) for r in active):
            file_overlap += 1
            continue
        if waiting:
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
        last = previous(state, task)
        resume = last.get("stage") == "cancelled"
        row["attempts"] = last["attempts"] if resume else 0
        row["max_attempts"] = (last["max_attempts"] if resume else
                               max_attempts or DEFAULT_MAX_ATTEMPTS)
        if last.get("stage") == "blocked":
            reason = reopen if reopen is not None else "ledger criterion changed"
            row["history"].append(dict(action="reopen", actor="coordinator", note=reason))
            old_id = last["task"]["id"]
            if state.get(old_id) is last:
                state["archive/" + uuid4().hex] = state.pop(old_id)
        row.update(telemetry=1, outcome=new_outcome(), hints=review_hints(task, state, guidance))
        state[task["id"]] = row
        return row
    raise NoTask("agent already assigned" if waiting else "no unassigned task with available files",
                 agent_busy=waiting, case_busy=case_busy, file_overlap=file_overlap)


def needs_recheck(history):
    return bool(history) and history[-1]["action"] in ("check_failed", "check_interrupted")


class CheckFailed(ValueError):
    """A failed submission must be persisted, not rolled back with CLI mistakes."""


PROTECTED = {"tools/verify.py", "tools/check_policy.py", "tools/work.py", "tools/evidence_policy.json"}


def protected_changes(changes, baseline, assigned):
    return [name for name in changes
            if name not in assigned or name in PROTECTED
            or name.startswith(("tools/harness/", "harness/"))
            or (name.startswith("tests/") and name in baseline)]


def check_options(parser):
    parser.add_argument("--override", metavar="REASON",
                        help="要対応の作業を今回だけ再試行する理由")
    parser.add_argument("--allow-protected", metavar="REASON",
                        help="保護パスまたは担当外の差分を許可する理由")


def advance(root, row, action, actor, note, *, manifest, select_checks, run_checks,
            cases=(), finding=False, allow_protected=None, check_inputs=None, override=None, preflight=None):
    if action not in {"approve", "changes", "submit", "recheck"}:
        raise ValueError("unknown transition")
    if row["stage"] in TERMINAL:
        raise ValueError("assignment is closed")
    if action == "changes" and len(row["task"].get("cases", [])) > 1 and not cases and not finding:
        raise ValueError("specify --case or a new finding for a multi-case review")
    if cases and (action != "changes" or len(set(cases)) != len(cases)
                  or not set(cases) <= set(row["task"].get("cases", []) + row.get("findings", []))):
        raise ValueError("review must target distinct assigned cases")
    if not note.strip():
        raise ValueError("record evidence or findings")
    stage = row["stage"]
    permissions = {}
    if action in ("submit", "recheck"):
        allowed = ("review",) if action == "recheck" else ("develop", "revise")
        if actor != row["dev"] or stage not in allowed:
            raise ValueError("not the current developer")
        if needs_attention(row):
            if not override or not override.strip():
                raise ValueError("needs attention; --override REASON required")
            permissions["override"] = override
        elif override is not None:
            raise ValueError("--override requires a task needing attention")
        task = row["task"]
        version = fingerprint(root, task)
        if "baseline" not in row:
            raise ValueError("legacy assignment lacks baseline; cancel and reassign")
        current = manifest(root)
        context = digest(current)
        if exhausted(row):
            if row.get("submitted") != version or row.get("inputs") != context:
                return block(row)
            raise ValueError("attempt limit reached; review the current submission")
        base = row["baseline"]
        changes = sorted(k for k in base.keys() | current.keys() if base.get(k) != current.get(k))
        protected = protected_changes(changes, base, task["files"])
        if check_inputs is not None:
            changes = check_inputs(changes)
        if protected and not (allow_protected and allow_protected.strip()):
            raise ValueError("changes require --allow-protected REASON: " + ", ".join(protected))
        if allow_protected is not None:
            if not allow_protected.strip():
                raise ValueError("empty --allow-protected reason")
            permissions.update(allow_protected=allow_protected, protected_paths=protected)
        checks = list(dict.fromkeys(task["checks"] + select_checks(root, row, changes)))
        if not checks:
            raise ValueError("empty verification plan")
        if version == row["initial"] or (action == "submit" and version == row.get("submitted")):
            raise ValueError("no revision in assigned files")
        test = preflight(root, base, current) if preflight else None
        if test is None or not test.returncode:
            test = run_checks(root, checks)
        else:
            checks = test.args
        row["attempts"] += 1
        # No exit code is conclusive if the checks ran against changing inputs.
        try:
            changed = version != fingerprint(root, task) or context != digest(manifest(root))
            interruption = "inputs_changed" if changed else None
        except (OSError, ValueError):
            # Keep the attempt and invalidate any prior approval even if a
            # concurrent edit makes the post-check snapshot unreadable.
            interruption = "inputs_unreadable"
        if interruption or test.returncode:
            outcome = "check_interrupted" if interruption else "check_failed"
            row["history"].append(dict(action=outcome, attempt=action, actor=actor, suites=checks,
                                       reason=interruption or "failed", **permissions))
            if exhausted(row):
                block(row)
            message = f"checks interrupted ({interruption})" if interruption else "checks failed"
            raise CheckFailed(message + ": " + test.stdout[-500:])
        row.update(stage="review", submitted=version, inputs=context, changed=changes, executed=checks, checks=test.stdout.strip()[-500:])
    else:
        if stage != "review" or actor != row["reviewer"]:
            raise ValueError("not the current reviewer")
        if action == "approve" and needs_recheck(row["history"]):
            raise ValueError("failed recheck or interruption; review a successful recheck first")
        if action == "approve" and (row["submitted"] != fingerprint(root, row["task"])
                                    or row["inputs"] != digest(manifest(root))):
            raise ValueError("inputs changed; recheck and review again")
        row["stage"] = "done" if action == "approve" else "revise"
        if action == "approve":
            finish(row)
            row.pop("baseline", None)
    event = dict(action=action, actor=actor, note=note, **permissions)
    if cases:
        event["cases"] = list(cases)
    row["history"].append(event)
    if action == "changes" and exhausted(row):
        block(row)
    return row


def handoff(row):
    stage = row["stage"]
    if stage == "blocked":
        return dict(stage=stage, task=row["task"]["id"], next="assign",
                    attempts=row["attempts"], max_attempts=row["max_attempts"])
    if stage in TERMINAL:
        return {"stage": stage, "task": row["task"]["id"], "next": "assign"}
    if needs_attention(row):
        return dict(stage=stage, task=row["task"], next="escalate", last=row["history"][-1],
                    instruction="自動反復を停止。失敗の原因と修正範囲を親が再評価する。")
    if stage == "review" and needs_recheck(row["history"]):
        return dict(stage=stage, task=row["task"], agent=row["dev"], next="recheck")
    review = stage == "review"
    return dict(stage=stage, snapshot=row.get("snapshot"), agent=row["reviewer" if review else "dev"], task=row["task"],
                instruction=("編集せず根拠・回帰・セキュリティを確認し、approve または changes と理由を返す。"
                             if review else "担当範囲を調査・修正し、検証方法と残る差を返す。"),
                last=row["history"][-1] if row["history"] else None,
                hints=row.get("hints", []), findings=row.get("findings", []),
                changed=row.get("changed") if review else None,
                executed=row.get("executed") if review else None,
                checks=row.get("checks") if review else None,
                **({"new_reads":row["new_reads"]} if review and row.get("new_reads") else {}))
