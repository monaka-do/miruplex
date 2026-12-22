"""Plan finite regression investigations from a validated ledger, without writes."""
import hashlib
import json

from check_policy import required_checks
from harness import core


# Only files executed by the associated suite. No path comes from ledger text.
ROUTES = {
    "excel": {None: "excel/contract.py"},
    "word": {None: "word/boundaries.py"},
    "shared": {
        "scheduling": "phase52-cancel.mjs", "resources": "budget.test.mjs",
        "deployment": "demo_browser.py", None: "build.test.mjs",
    },
    "pptx": {
        "charts": "charts_browser.py", "media": "image_batches.py",
        "drawing": "outline_browser.py", "typography": "paragraph_layout_browser.py",
        None: "pptx_browser.py",
    },
}


def task_id(row):
    # Cosmetic edits, reordering and priority changes must not restart completed work.
    basis = {k: row[k] for k in ("scope", "category", "resolution", "target_version",
                                 "status", "verification", "release_blocker", "fixtures", "targets")}
    key = hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()[:16]
    return f"auto-{row['id'].lower()}-{key}"


def plan(rows, state, manual, *, reopen=False, busy_cases=None):
    """Return next investigations. Completion never certifies product or release."""
    reserved = {case for task in manual.values() for case in task.get("cases", [])}
    for entry in state.values():
        if entry["stage"] not in core.TERMINAL:
            reserved.update(entry["task"].get("cases", []))
            reserved.update(entry.get("findings", []))

    tasks = []
    for row in rows:
        case = row["id"]
        missing = sorted(k for k, v in row["verification"].items()
                         if v["required"] and v["status"] != "passed")
        if not (missing or row["release_blocker"]):
            continue
        if case in reserved:
            if busy_cases is not None:
                busy_cases.add(case)
            continue
        key = task_id(row)
        identity = dict(id=key, auto_case=case, criteria={case: row["resolution"]["criterion"]})
        if key in manual or not core.eligible(state, identity, reopen=reopen):
            continue
        routes = ROUTES.get(row["scope"])
        if routes is None:
            raise ValueError(f"{case}: no automatic regression route for {row['scope']}")
        files = ["tests/" + routes.get(row["category"], routes[None])]
        tasks.append(dict(
            **identity, priority=int(row["priority"][1:]), cases=[case], files=files,
            checks=required_checks(files, [row]),
            goal=f"{case} の最小再現と回帰試験を追加する。{row['title']}",
            acceptance=(f"{row['resolution']['criterion']} 対象版 {row['target_version']}。"
                        f"未完了項目 {', '.join(missing) or 'なし'}。再現条件と残る差を報告。"
                        "試験追加だけで解決・公開承認としない。"),
        ))
        reserved.add(case)
    return sorted(tasks, key=lambda t: (t["priority"], int(t["cases"][0][3:])))
