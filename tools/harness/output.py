"""CLI formatting only. The board and its on-disk representation stay intact."""
import json

from . import core, scoring
from .proposals import relevant, scope_info


def options(parser, commands):
    parser.add_argument("--pretty", action="store_true")
    view = commands.add_parser("status", allow_abbrev=False).add_mutually_exclusive_group()
    view.add_argument("--brief", action="store_true")
    view.add_argument("--task", metavar="KEY")


def dumps(result, pretty=False):
    if pretty:
        return json.dumps(result, ensure_ascii=False, indent=2)
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def _job(row):
    info = {k: row[k] for k in ("stage", "dev", "reviewer", "checks", "attempts", "max_attempts") if k in row}
    task = row["task"]
    info["id"] = task["id"]
    if task.get("subtasks"):
        info["subtasks"] = task["subtasks"]
    history = row["history"]
    if history and row["stage"] != "done":
        info["last"] = history[-1]
    if "checks" in info and (row["stage"] == "revise" or
                             (history and history[-1]["action"] == "check_failed")):
        info["last_successful_checks"] = info.pop("checks")
    failures = [e for e in history if e["action"] == "check_failed"]
    if failures:
        info["failed_checks"] = len(failures)
    if row["stage"] not in core.TERMINAL:
        handoff = core.handoff(row)
        info.update(next=handoff.get("next", row["stage"]), agent=handoff.get("agent"))
    return info


def _proposal(item):
    info = {k: item[k] for k in ("id", "task", "status", "category", "idea", "author") if k in item}
    info.update(scope_info(item))
    if item.get("history"):
        info["last"] = item["history"][-1]
    if item.get("scores"):
        info["assessment"] = scoring.summary(item)
        info["sources"] = {k: v["source"] for k, v in item["scores"].items() if "source" in v}
    return info


def status(result, *, brief=False, task=None):
    if task is None and not brief:
        return result
    jobs = result["active_and_done"]
    proposals = result["proposals"]
    if brief:
        return dict(result, active_and_done={k: _job(v) for k, v in jobs.items()},
                    proposals=[_proposal(p) for p in proposals])
    pending = task in result["pending"]
    if task not in jobs and not pending:
        raise ValueError(f"unknown task: {task}")
    selected = {}
    if task in jobs:
        row = selected[task] = dict(jobs[task])
        if "baseline" in row:
            row["baseline_files_omitted"] = len(row.pop("baseline"))
    target = selected.get(task, {}).get("task", {"id": task})
    related = [p for p in proposals if relevant(p, target)]
    return dict(active_and_done=selected,
                pending=[task] if pending else [], proposals=related)
