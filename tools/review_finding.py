"""Add a reviewer finding under work.py's exclusive coordinator lock."""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import unicodedata

import yaml

import check_tracking as ledger


TEXT = {"title", "scope", "category", "priority", "target_version", "target",
        "fixture", "reproduce", "expected", "actual", "test"}


def _validate(root, data):
    required = TEXT | {"release_blocker"}
    if not isinstance(data, dict) or not required <= data.keys() <= required | {"tags"}:
        raise ValueError("unexpected or missing finding fields")
    for field in TEXT:
        v = data[field]
        if (not isinstance(v, str) or not v.strip() or len(v) > 2000 or
                any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in v)):
            raise ValueError(f"expected a single line for {field}")
    if data["expected"].strip() == data["actual"].strip():
        raise ValueError("expected and actual must differ")
    test = data["test"]
    if not re.fullmatch(r"tests/regressions/test_[a-z0-9_]{1,100}\.py", test):
        raise ValueError("invalid regression test path")
    for name in (test, "counterexamples.md", "tracking/cases.yaml"):
        if (root/name).resolve() != root/name:
            raise ValueError("symlink in finding paths")


def _replace(path, content):
    # A process killed before replace must not leave a new H3 input.
    folder = ledger.ROOT/"target/work"
    if folder.resolve() != folder:
        raise ValueError("invalid finding workspace")
    folder.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=folder, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(content)
            out.close()
            tmp.chmod(path.stat().st_mode & 0o777)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def _line(text):
    # Escape punctuation, including raw HTML and Markdown link delimiters.
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", text)


def register(root, data, *, files=(), generated=None, checkpoint=None):
    """Register metadata only. Never load test code from the review message."""
    root = Path(root).resolve()
    if root != ledger.ROOT.resolve():
        raise ValueError("ledger root mismatch")
    _validate(root, data)
    markdown = root/"counterexamples.md"
    path = root/"tracking/cases.yaml"
    old_md, old_yaml = markdown.read_bytes(), path.read_bytes()
    doc = ledger.load(path)
    ledger.check(doc)
    cases = doc["cases"]
    retired = doc.get("retired", {})
    current = len(cases) + len(retired)
    for key, old in retired.items():
        if old["title"].strip().casefold() == data["title"].strip().casefold():
            raise ValueError(f"duplicate finding: reopen {key}")
    for row in cases:
        if (row["title"].strip().casefold() == data["title"].strip().casefold()
                or row.get("regression_test") == data["test"]
                or (row.get("reproduce") == data["reproduce"]
                    and row["resolution"]["criterion"] == data["expected"])):
            raise ValueError(f"duplicate finding: {row['id']}")
    case = f"CT-{current+1:02d}"
    # Until the reviewer narrows the scope, no verification is waived.
    row = {k: data[k] for k in ("scope", "category", "priority", "release_blocker",
                                 "title", "target_version", "reproduce", "actual")}
    row = dict(id=case, registration_version=2,
               registered_at=datetime.now(timezone.utc).isoformat(), files=list(dict.fromkeys(files)),
               **row, tags=data.get("tags", []), status="identified",
               targets=[data["target"]], fixtures=[data["fixture"]],
               regression_test=data["test"],
               resolution=dict(policy="proposed", criterion=data["expected"]),
               verification={k: dict(required=True, status="pending")
                             for k in ("lean", "unit_test", "integration_test", "benchmark")},
               history=[{"from": "identified", "to": "identified", "version": data["target_version"],
                         "reason": "レビュー指摘から登録。採否と各検証の要否は未確認"}])
    ledger.check_classification(row, ledger.taxonomy())
    test_path = root/data["test"]
    if generated is not None:
        if test_path.exists():
            raise ValueError("generated test already exists")
        test = generated
    else:
        if not test_path.is_file() or not test_path.stat().st_size:
            raise ValueError("missing or empty regression test")
        test = test_path.read_bytes()
    row["regression_digest"] = hashlib.sha256(
        test + b"\0" + row["resolution"]["criterion"].encode()).hexdigest()
    line = (f"- {case}　{_line(data['title'])}。再現手順 {_line(data['reproduce'])}。"
            f"期待 {_line(data['expected'])}。実際 {_line(data['actual'])}。\n")
    addition = yaml.safe_dump([row], allow_unicode=True, sort_keys=False).encode()
    new_yaml = old_yaml + (b"" if old_yaml.endswith(b"\n") else b"\n") + addition
    next_doc = yaml.load(new_yaml.decode(), Loader=ledger.LedgerLoader)
    if next_doc != dict(doc, cases=cases+[row]):
        raise ValueError("finding cannot be appended safely")
    new_md = old_md + (b"" if old_md.endswith(b"\n") else b"\n") + line.encode()
    ledger.check(next_doc, markdown=new_md.decode())
    if checkpoint is not None:
        device = (root/"target/work").stat().st_dev
        destinations = [markdown, path]
        if generated is not None:
            destinations.append(next(p for p in test_path.parents if p.exists()))
        if any(p.stat().st_dev != device for p in destinations):
            raise ValueError("finding and state must share a filesystem")
        # Before touching the checkout, persist hashes and the exact prefix to keep.
        checkpoint(dict(case=case, test=data["test"], files={
            "counterexamples.md": _intent(old_md, new_md),
            "tracking/cases.yaml": _intent(old_yaml, new_yaml),
            data["test"]: _intent(test if generated is None else None, test),
        }))
    if generated is not None:
        test_path.parent.mkdir(parents=True, exist_ok=True)
        # Publish a complete file without replacing an existing regression.
        with NamedTemporaryFile(dir=root/"target/work") as out:
            out.write(test)
            out.flush()
            os.link(out.name, test_path)
    _replace(markdown, new_md)
    try:
        _replace(path, new_yaml)
    except Exception:
        if checkpoint is None:
            _replace(markdown, old_md)
        raise
    return case


def _sha(content):
    return hashlib.sha256(content).hexdigest() if content is not None else None


def _intent(before, after):
    return dict(before=_sha(before), after=_sha(after), size=len(before) if before is not None else None)


def doctor(root, state, *, fix=False):
    """Roll back append-only writes. No test code or ledger text is executed."""
    from harness.core import save_state
    from regressions import test_path

    pending = [(key, row["pending_finding"]) for key, row in state.items() if "pending_finding" in row]
    if not pending:
        return dict(status="clean")
    if len(pending) != 1:
        raise ValueError("multiple pending findings; inspect manually")
    task, plan = pending[0]
    test_path(root, plan["test"])
    names = ("tracking/cases.yaml", "counterexamples.md", plan["test"])
    if set(plan["files"]) != set(names) or state[task]["stage"] != "review":
        raise ValueError("invalid pending finding")
    files = {}
    rollback = []
    for name in names:
        item = plan["files"][name]
        path = root/name
        if path.resolve() != path or (path.exists() and not path.is_file()):
            raise ValueError("invalid finding path")
        content = path.read_bytes() if path.exists() else None
        actual = _sha(content)
        files[name] = "conflict"
        if actual == item["before"]:
            files[name] = "original"
        elif content is not None and actual == item["after"]:
            # Only a newly generated test can be removed. Both ledgers must
            # still contain their complete original prefix.
            original = None if name == plan["test"] else content[:item["size"]]
            if _sha(original) == item["before"]:
                files[name] = "written"
                rollback.append((path, original))
    result = dict(task=task, case=plan["case"], files=files)
    if "conflict" in files.values():
        return dict(result, status="conflict")
    if not fix:
        return dict(result, status="pending")
    for path, original in rollback:
        if original is None:
            path.unlink()
        else:
            _replace(path, original)
    del state[task]["pending_finding"]
    save_state(root/"target/work", state)
    return dict(result, status="repaired")
