"""Add a reviewer finding under work.py's exclusive coordinator lock."""
import hashlib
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
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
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


def register(root, data):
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
    row = dict(id=case, **row, tags=data.get("tags", []), status="identified",
               targets=[data["target"]], fixtures=[data["fixture"]],
               regression_test=data["test"],
               resolution=dict(policy="proposed", criterion=data["expected"]),
               verification={k: dict(required=True, status="pending")
                             for k in ("lean", "unit_test", "integration_test", "benchmark")},
               history=[{"from": "identified", "to": "identified", "version": data["target_version"],
                         "reason": "レビュー指摘から登録。採否と各検証の要否は未確認"}])
    ledger.check_classification(row, ledger.taxonomy())
    test_path = root/data["test"]
    if not test_path.is_file() or not test_path.stat().st_size:
        raise ValueError("missing or empty regression test")
    row["regression_digest"] = hashlib.sha256(
        test_path.read_bytes() + b"\0" + row["resolution"]["criterion"].encode()).hexdigest()
    line = (f"- {case}　{_line(data['title'])}。再現手順 {_line(data['reproduce'])}。"
            f"期待 {_line(data['expected'])}。実際 {_line(data['actual'])}。\n")
    addition = yaml.safe_dump([row], allow_unicode=True, sort_keys=False).encode()
    new_yaml = old_yaml + (b"" if old_yaml.endswith(b"\n") else b"\n") + addition
    next_doc = yaml.load(new_yaml.decode(), Loader=ledger.LedgerLoader)
    if next_doc != dict(doc, cases=cases+[row]):
        raise ValueError("finding cannot be appended safely")
    _replace(markdown, old_md + (b"" if old_md.endswith(b"\n") else b"\n") + line.encode())
    try:
        ledger.check(next_doc)
        _replace(path, new_yaml)
    except BaseException:
        _replace(markdown, old_md)
        raise
    return case
