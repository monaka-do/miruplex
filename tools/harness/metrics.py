"""Local event counts. A review finding is observable, an undiscovered bug is not."""
from collections import Counter

from .memory import event_action


def ratio(count, total):
    return dict(count=count, total=total, rate=count / total if total else None)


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
        legacy=dict(assignments=len(state) - assignments,
                    review_return=ratio(legacy["changes"], legacy["approve"] + legacy["changes"]),
                    check_failure=None, review_with_finding=None),
    )
