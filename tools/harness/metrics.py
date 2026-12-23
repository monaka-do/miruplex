"""Local event counts. A review finding is observable, an undiscovered bug is not."""
from collections import Counter
from statistics import median
from datetime import datetime, timezone
import re

from .memory import event_action


OUTCOME_FIELDS = ("ci_failed", "related_cases", "rechecks", "returns", "elapsed_seconds")


def now():
    return datetime.now(timezone.utc).isoformat()


def new_outcome():
    return dict(version=2, assigned_at=now(), approved_at=None, ci_run_id=None,
                **dict.fromkeys(OUTCOME_FIELDS))


def finish(row):
    """Finalize observable counts only for assignments tracked from the start."""
    data = row.get("outcome")
    if not data:
        return
    data["approved_at"] = now()
    elapsed = (datetime.fromisoformat(data["approved_at"]) -
               datetime.fromisoformat(data["assigned_at"])).total_seconds()
    data["elapsed_seconds"] = elapsed if elapsed >= 0 else None
    data["rechecks"] = sum(e.get("attempt", e["action"]) == "recheck" for e in row["history"])
    data["returns"] = sum(e["action"] == "changes" for e in row["history"])


def outcome_command(commands):
    parser = commands.add_parser("outcome", allow_abbrev=False, help="承認後最初のCI結果を1回だけ記録")
    parser.add_argument("task")
    result = parser.add_mutually_exclusive_group(required=True)
    result.add_argument("--ci-failed", metavar="RUN_ID")
    result.add_argument("--ci-passed", metavar="RUN_ID")


def record_ci(state, args):
    row = state.get(args.task, {})
    data = row.get("outcome")
    if row.get("stage") != "done" or not data or not data["approved_at"]:
        raise ValueError("requires an approved assignment tracked from the start")
    if data["ci_failed"] is not None:
        raise ValueError("first CI result already recorded")
    failed = args.ci_failed is not None
    run = args.ci_failed if failed else args.ci_passed
    if not re.fullmatch("[1-9][0-9]*", run):
        raise ValueError("expected a positive CI run ID")
    data.update(ci_run_id=run, ci_failed=int(failed))
    return dict(task=args.task, outcome=data)


def status_rows(state):
    # Display unknown fields for old assignments without migrating stored history.
    return {key: row if "outcome" in row else dict(row, outcome=dict.fromkeys(OUTCOME_FIELDS))
            for key, row in state.items()}


def outcome_totals(state):
    approved = [row.get("outcome", {}) for row in state.values() if row.get("stage") == "done"]
    report = {}
    for key in OUTCOME_FIELDS:
        values = [data[key] for data in approved if data.get(key) is not None]
        report[key] = dict(known=len(values), unknown=len(approved)-len(values),
                           total=sum(values) if values else None,
                           mean=sum(values)/len(values) if values else None)
    return report


def ratio(count, total):
    return dict(count=count, total=total, rate=count / total if total else None)


def approval_times(state):
    """Wall time includes development, verification, review and waits."""
    groups = dict(all=[], single_attempt=[], multiple_attempts=[])
    missing = 0
    for row in state.values():
        if row.get("stage") != "done":
            continue
        seconds = row.get("outcome", {}).get("elapsed_seconds")
        if seconds is None:
            missing += 1
            continue
        groups["all"].append(seconds)
        attempts = sum(event_action(event) in ("submit", "recheck", "check_failed", "check_interrupted")
                       for event in row["history"])
        if attempts:
            groups["single_attempt" if attempts == 1 else "multiple_attempts"].append(seconds)
    return dict(missing=missing, **{key:dict(count=len(values), median=median(values) if values else None)
                                    for key, values in groups.items()})


def metrics(state):
    """Count attempts including cancelled assignments, without consuming free text.

    A review decision follows a successful submit or recheck. Rechecks refresh
    the same submission. Only a new successful submit counts as a resubmission.
    """
    current, legacy = Counter(), Counter()
    assignments = resubmits = findings = 0
    for row in state.values():
        tracked = row.get("telemetry") == 1
        counts = current if tracked else legacy
        assignments += tracked
        submitted = False
        for event in row["history"]:
            action = event_action(event)
            counts[action] += 1
            if tracked and action == "submit":
                resubmits += submitted
                submitted = True
            if tracked and action == "changes" and event.get("finding"):
                findings += 1

    decisions = current["approve"] + current["changes"]
    attempts = current["submit"] + current["recheck"] + current["check_failed"] + current["check_interrupted"]
    return dict(
        assignments=assignments,
        check_failure=ratio(current["check_failed"], attempts),
        resubmission=ratio(resubmits, current["submit"]),
        review_return=ratio(current["changes"], decisions),
        review_with_finding=ratio(findings, decisions),
        true_miss_rate=None,
        outcomes=outcome_totals(state),
        approval_seconds=approval_times(state),
        legacy=dict(assignments=len(state) - assignments,
                    review_return=ratio(legacy["changes"], legacy["approve"] + legacy["changes"]),
                    check_failure=None, review_with_finding=None),
    )
