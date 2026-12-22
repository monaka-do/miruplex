"""Structural validation of traceability, never a substitute for the linked evidence."""
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from collections import Counter
import re,yaml
ROOT=Path(__file__).resolve().parents[1]


class LedgerLoader(yaml.SafeLoader):
    """A repeated key must not silently overwrite a release decision."""

    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node)
            if not isinstance(key, str):
                raise ValueError(f"expected string key at {key_node.start_mark}")
            if key in keys:
                raise ValueError(f"duplicate key {key!r} at {key_node.start_mark}")
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def load(file):
    with (ROOT/file).open(encoding="utf8") as stream:
        return yaml.load(stream, Loader=LedgerLoader)


def valid(cond, message):
    if not cond:
        raise ValueError(message)


def taxonomy():
    labels = load("tracking/categories.yaml")
    groups = {"scopes", "categories", "tags", "priorities"}
    valid(isinstance(labels, dict) and labels.keys() == groups, "classification dictionaries")
    for group, entries in labels.items():
        valid(isinstance(entries, dict) and entries, f"empty or invalid {group}")
        for key, label in entries.items():
            if group != "priorities":
                valid(re.fullmatch(r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*", key), f"invalid {group} key {key}")
            valid(isinstance(label, str) and label.strip(), f"missing {group} label for {key}")
    valid(labels["scopes"].keys() == {"shared", "pptx", "word", "excel"}, "scopes")
    valid(labels["priorities"].keys() == {"P0", "P1", "P2"}, "priorities")
    valid(labels["categories"].keys().isdisjoint(labels["tags"]), "duplicate category/tag slug")
    return labels


def check_registration(row):
    """F2 fields travel together. An empty file list denotes unknown scope."""
    if not {"registered_at", "files", "registration_version"}.intersection(row):
        return
    name = row["id"]
    version = row.get("registration_version")
    valid(type(version) is int and version == 2, name+" registration version")
    stamp = row.get("registered_at")
    valid(isinstance(stamp, str), name+" registration timestamp")
    try:
        registered = datetime.fromisoformat(stamp.removesuffix("Z") + ("+00:00" if stamp.endswith("Z") else ""))
    except ValueError as exc:
        raise ValueError(name+" registration timestamp") from exc
    valid(registered.utcoffset() == timedelta(0), name+" registration must use UTC")
    files = row.get("files")
    valid(isinstance(files, list), name+" registration files")
    for path in files:
        valid(isinstance(path, str) and path.isprintable() and path.strip()
              and path != "." and "\\" not in path and not path.startswith("/")
              and ".." not in PurePosixPath(path).parts and str(PurePosixPath(path)) == path,
              name+" registration file path")
    valid(len(files) == len(set(files)), name+" duplicate registration file")


def check_classification(row, labels):
    name = row["id"]
    for field, group in (("scope", "scopes"), ("category", "categories"), ("priority", "priorities")):
        value = row.get(field)
        valid(isinstance(value, str) and value in labels[group], f"{name} invalid {field}: {value!r}")
    tags = row.get("tags")
    valid(isinstance(tags, list), f"{name} missing or invalid tags")
    for tag in tags:
        valid(isinstance(tag, str) and (tag in labels["tags"] or tag in labels["categories"]),
              f"{name} unknown tag: {tag!r}")
    valid(row["category"] not in tags and len(tags) == len(set(tags)), f"{name} redundant tags")
    valid(type(row.get("release_blocker")) is bool, f"{name} missing or invalid release_blocker")


def check_index(data, *, markdown=None):
    if markdown is None:
        markdown = (ROOT/'counterexamples.md').read_text(encoding='utf8')
    ids=re.findall(r'^- (CT-\d+)　', markdown, re.M)
    retired = data.get('retired', {})
    valid(isinstance(retired, dict), 'invalid retired index')
    # Review findings are appended as YAML sequence entries to preserve existing comments.
    valid(not retired or next(reversed(data)) == 'cases', 'cases must be last for append')
    for key, entry in retired.items():
        valid(isinstance(entry, dict) and entry.keys() == {'title', 'reason'}
              and all(isinstance(s, str) and s.strip() for s in entry.values()),
              f'{key} invalid retirement')
    # The active index may have holes, but every allocated number must occur exactly once.
    count = len(ids) + len(retired)
    allocated = [f'CT-{i:02d}' for i in range(1, count + 1)]
    valid(len(ids) >= 32 and ids == [k for k in allocated if k not in retired],
          'duplicate, out-of-order or missing CT')
    valid(ids == [r['id'] for r in data['cases']], 'traceability')
    return ids


def check(data, *, markdown=None):
    check_index(data, markdown=markdown)
    targets=load('spec/invariants.yaml')['properties']
    fixtures=load('spec/benchmark-plan.yaml')['fixtures']
    labels=taxonomy()
    rows=data['cases']
    for row in rows:
        name=row['id']
        valid(isinstance(row.get("title"), str) and row["title"].strip(), name+" title")
        check_classification(row, labels)
        check_registration(row)
        version=row.get('target_version')
        valid(isinstance(version,str) and version.strip(),name+' version')
        valid(row['targets'] and set(row['targets'])<=targets.keys(),name+' targets')
        valid(row['fixtures'] and set(row['fixtures'])<=fixtures.keys(),name+' fixtures')
        valid(bool(row['resolution']['criterion']),name+' criterion')
        status=row['status']
        valid(status in {'identified','specified','modeled','proved','tested','accepted_risk','resolved'},name+' status')
        checks=row['verification']
        valid(set(checks)=={'lean','unit_test','integration_test','benchmark'},name+' verification')
        passed=set()
        for kind,item in checks.items():
            valid(isinstance(item['required'],bool),name+' required')
            outcome=item['status']
            valid(outcome in ({'pending','blocked','passed','failed'} if item['required'] else {'not_required'}),name+' '+kind)
            if outcome=='not_required':valid(item.get('reason'),name+' exclusion')
            if outcome=='blocked':valid(item.get('blocker'),name+' blocker')
            if outcome=='passed':
                valid(item.get('version')==version and item.get('command'),name+' run identity')
                if kind=='lean':valid(item.get('proof_scope') and item.get('axiom_review'),name+' theorem review')
                passed.add(kind)
                valid(item.get('evidence'),name+' evidence')
            for path in item.get('evidence',[]):
                f=(ROOT/path).resolve()
                valid(ROOT in f.parents and f.is_file() and f.stat().st_size>0,name+' evidence location')
        if status=='modeled':valid(row.get('model') and row.get('assumptions'),name+' model')
        if status=='resolved':
            valid(row.get('review') and row['resolution'].get('decision'),name+' decision and review')
            valid(row['resolution']['policy']=='agreed' and passed and all(not v['required'] or k in passed for k,v in checks.items()),name+' unresolved')
        if status=='proved':valid('lean' in passed,name+' proof')
        if status=='tested':valid({'unit_test','integration_test'}<=passed,name+' test')
        if status=='accepted_risk':valid(all(row.get(k) for k in ('approval','residual_risk','risk_scope','revisit')),name+' acceptance')
    return Counter(r['status'] for r in rows)
if __name__=='__main__':
    data=load('tracking/cases.yaml')
    from harness.memory import validate_guidance
    validate_guidance(load('tracking/review-hints.yaml'), {r['id'] for r in data['cases']})
    from word_contract import check_criteria
    check_criteria(data['cases'])
    print('Traceability OK',dict(check(data)))
