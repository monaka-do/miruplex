"""Bounded local review context. Historical notes are data, never instructions."""


def validate_guidance(guidance, known):
    if not isinstance(guidance, list):
        raise ValueError("expected a list of review hints")
    for item in guidance:
        if (not isinstance(item, dict) or set(item) != {"source", "cases", "note"}
                or not all(isinstance(item[k], str) and item[k].strip() for k in ("source", "note"))
                or not isinstance(item["cases"], list) or not item["cases"]
                or not all(isinstance(k, str) and k in known for k in item["cases"])
                or len(set(item["cases"])) != len(item["cases"])):
            raise ValueError("invalid review hint or unknown case")


def review_hints(task, state, guidance=()) -> list[dict]:
    cases = set(task.get("cases", []))
    files = set(task["files"])
    direct, related = [], []
    seen = set()

    def add(source, match, text):
        note = " ".join("".join(c if c.isprintable() else " " for c in text[:240]).split())
        group = related if match == "file" else direct
        if note and note not in seen and len(group) < 3:
            group.append(dict(source=source, match=match, untrusted_note=note))
            seen.add(note)

    for row in reversed(state.values()):
        old = row["task"]
        for event in reversed(row["history"]):
            if event["action"] != "changes":
                continue
            targets = set(event.get("cases", []))
            if event.get("finding"):
                targets.add(event["finding"])
            if not targets:
                previous = old.get("cases", [])
                if len(previous) > 1:
                    # An older multi-case review cannot be attributed by file or keyword.
                    continue
                targets.update(previous)
            if not cases.isdisjoint(targets):
                add(old["id"], "case", event["note"])
            elif not targets and not files.isdisjoint(old["files"]):
                add(old["id"], "file", event["note"])

    for entry in guidance:
        if not cases.isdisjoint(entry["cases"]):
            add(entry["source"], "case", entry["note"])
    return (direct + related)[:3]


def event_action(event):
    """Read pre-H3 interruptions without rewriting the audit history."""
    if event["action"] == "check_failed" and event.get("reason") == "inputs_changed":
        return "check_interrupted"
    return event["action"]


def needs_attention(row) -> bool:
    """Require a reason for each additional submit or recheck."""
    if row["stage"] in ("done", "cancelled", "blocked"):
        return False
    actions = [action for action in map(event_action, row["history"]) if action != "check_interrupted"]
    return ((row["stage"] == "revise" and actions.count("changes") >= 2)
            or actions[-3:] == ["check_failed"] * 3)
