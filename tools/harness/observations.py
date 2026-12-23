"""H7. Only registered E5 observations can advance without a user decision."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile

# No implicit classification of an entire mixed test file.
POLICY = {'iso': 'specification decision', 'office': 'compatibility decision',
          'observation': 'independent review', 'safety': 'non-negotiable'}
PREFIX = 'tests/rebuild/observations/'
DRAFT = 'MIRUPLEX_E5_CANDIDATE'
# E5: only Structure.unsupported for these simple, non-security probes.
CLAUSES = {'X3': '18.3.1.81', 'X4': '18.3.1.62', 'P1': '21.1.2.2.3', 'P2': '21.1.2.3.9',
           'W9': '17.6.17', 'W10': '17.6.17'}
SAFETY = {'external', 'scripts', 'privacy', 'resources'}


def require(ok, reason):
    if not ok:
        raise ValueError('observation: ' + reason)


def words(value):
    return isinstance(value, str) and bool(value.strip())


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), 'duplicate field')
    return dict(pairs)


def read(raw, *, draft):
    data = json.loads(raw, object_pairs_hook=unique)
    keys = {'kind', 'reason', 'changes', 'safety'}
    require(isinstance(data, dict) and set(data) == (keys if draft else keys | {'review'}), 'fields')
    kind = data['kind']
    require(words(kind) and kind in POLICY, 'unknown test kind')
    require(kind == 'observation', POLICY[kind])
    safety = data['safety']
    require(words(data['reason']) and isinstance(safety, dict) and set(safety) == SAFETY
            and all(map(words, safety.values())), 'missing rationale or safety evidence')
    require(isinstance(data['changes'], list) and data['changes'], 'no changes')
    seen = set()
    for item in data['changes']:
        require(isinstance(item, dict) and set(item) == {'case', 'spec', 'before', 'after'}
                and words(item['case']), 'change fields')
        route, _, case = item['case'].partition('/')
        require(route in ('Strict', 'Transitional') and case in CLAUSES
                and not (route == 'Transitional' and case in ('X3', 'X4'))
                and item['case'] not in seen, 'unregistered or repeated case')
        seen.add(item['case'])
        require(item['spec'] == 'ISO/IEC 29500-1 §' + CLAUSES[case], 'incorrect clause')
        require((item['before'], item['after']) == ('unsupported', 'strict'), 'no downgrade')
    if not draft:
        r = data['review']
        require(isinstance(r, dict) and r.get('decision') == 'approved' and r.get('safe') is True
                and all(words(r.get(k)) for k in ('task', 'developer', 'reviewer', 'reason', 'inputs'))
                and re.fullmatch('[0-9a-f]{64}', r['inputs'])
                and all(re.fullmatch('[a-z][a-z0-9_-]*', r[k]) for k in ('developer', 'reviewer'))
                and isinstance(r.get('returns'), list) and all(map(words, r['returns']))
                and r['developer'] != r['reviewer'] and isinstance(r.get('checks'), list)
                and all(map(words, r['checks']))
                and 'rebuild' in r['checks']
                and r.get('proposal') == proposal_id(data), 'missing or stale review')
    return data


def proposal_id(data):
    return hashlib.sha256(json.dumps({k: v for k, v in data.items() if k != 'review'},
                                     sort_keys=True).encode()).hexdigest()


def apply(root, expected):
    """Run unchanged E5 controls. Drafts are valid only in their own submit/recheck."""
    directory = root/PREFIX
    if not directory.exists():
        return
    require(directory.is_dir() and not directory.is_symlink(), 'invalid record directory')
    for path in sorted(directory.iterdir()):
        require(path.is_file() and not path.is_symlink() and path.suffix == '.json', 'unexpected file')
        raw = path.read_bytes()
        draft = os.environ.get(DRAFT) == hashlib.sha256(raw).hexdigest()
        data = read(raw, draft=draft)
        if not draft:
            require(data['review']['task'] == path.stem, 'wrong review task')
        for change in data['changes']:
            key = tuple(change['case'].split('/'))
            require(expected.get(key) == change['before'], 'wrong baseline or duplicate')
            expected[key] = change['after']


def candidate(root, row, changed):
    names = [p for p in changed if p.startswith(PREFIX)]
    if not names:
        return None
    name = PREFIX + row['task']['id'] + '.json'
    require(names == [name] and name in row['task']['files'] and name not in row['baseline']
            and (root/name).is_file(), 'one new assigned record required')
    require(any(p.startswith('src/rebuild/src/') and p.endswith('.rs')
                and (root/p).is_file() for p in changed), 'missing implementation')
    for p in changed:
        require(p == name or p.startswith(('src/rebuild/src/', 'docs/'))
                or (p.startswith('tests/') and p not in row['baseline'])
                or p in ('tracking/cases.yaml', 'counterexamples.md'), 'separate protected change: ' + p)
    raw = (root/name).read_bytes()
    read(raw, draft=True)
    return hashlib.sha256(raw).hexdigest()


def publish(root, row, reviewer, reason):
    """Stage only the review record. Leave product staging and commits to the coordinator."""
    name = PREFIX + row['task']['id'] + '.json'
    path = root/name
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == row['submitted'][name], 'changed draft')
    data = read(raw, draft=True)
    require(reviewer != row['dev'], 'independent reviewer required')
    data['review'] = dict(task=row['task']['id'], developer=row['dev'], reviewer=reviewer,
                          decision='approved', reason=reason, safe=True, inputs=row['inputs'],
                          proposal=proposal_id(data), checks=row['executed'],
                          returns=[e['note'] for e in row['history'] if e['action'] == 'changes'])
    reviewed = (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode()
    read(reviewed, draft=False)
    require(not subprocess.check_output(['git', 'ls-files', '--', name], cwd=root), 'already indexed')
    with NamedTemporaryFile(dir=root/'target', delete=False) as tmp:
        tmp.write(reviewed)
    Path(tmp.name).replace(path)
    try:
        subprocess.run(['git', 'add', '--', name], cwd=root, check=True)
    except (OSError, subprocess.CalledProcessError):
        path.write_bytes(raw)
        raise
