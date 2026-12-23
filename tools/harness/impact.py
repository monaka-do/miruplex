"""H16 local impact policy. Never a submission suite or a release oracle."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT/'src/rebuild/src/package/office'
STATE = ROOT/'target/impact'
MAP = ROOT/'docs/rebuild/h16-map.json'
LEDGER = ROOT/'docs/office-variations'
CT = 'tests/regressions/test_a10_word.py'
# Explicit caller -> callee edges. Propagate changes towards the caller.
EDGES = [('merge', k) for k in ('table', 'height', 'cell', 'paragraphs')] + [
    ('cell', 'edges'), ('edges', 'shared'), ('table', 'shared')]
# Match the entire old and new line. Never infer safety from a path alone.
SHAPES = {
    'indent': r'if let Some\(n\) = (?:hanging\.map\(\|h\| -?h\)\.or\(first\)|first\.or\(hanging\.map\(\|h\| -?h\)\)) \{',
    'table': r'Some\("right"\) => Ok\((?:true|false)\),',
    'height': r'min: f64::from\(value\) / [0-9]+\.[0-9]*,',
    'cell': r'"center" => (?:true|false),',
    'edges': r'border\(b\.one\("w:(?:top|bottom|left|right)"\)\?\)\?,',
    'paragraphs': r"p\.text\.push\('(?:\\n| |\\t)'\);",
    'merge': r'cols\.push\(f64::from\(w\)(?: [+-] [0-9]+\.[0-9]*)?\);',
    'shared': r'"single" => Ok\(size as i32(?: [+-] [0-9]+)?\),',
    'scale': r'let scale = w\.min\(width\) / w / [0-9]+\.[0-9]*;',
    'width': r'\(\(w \* 256\. \+ 18\.\) \* [0-9]+\.[0-9]* / 256\.\)\.floor\(\)',
    'inset': r'insets\[i\] = value as f64 / EMU(?: [+-] [0-9]+\.[0-9]*)?;',
    'shadow': r'(?:0|5400000|10800000|16200000) => \((?:-?dist|0\.0*), (?:-?dist|0\.0*)\),',
}


def rules():
    return {r['id']: r for r in json.loads((ROOT/'docs/rebuild/word-rules.json').read_text())['rules']}


def functions():
    result = {k: ('story/'+r['file'], r['fn']) for k, r in rules().items()}
    result.update(shared=('story/table/direct.rs', 'border'), scale=('story/table.rs', 'draw'),
                  width=('book/grid.rs', 'columns'), inset=('deck/effects.rs', 'text_frame'),
                  shadow=('deck/effects.rs', 'offset'))
    return result


def entry(text, fn):
    match, = re.finditer(r'(?m)^([ \t]*)(?:pub\(super\) )?fn '+fn+r'\s*\(', text)
    start = text.index('{', match.end()) + 1
    return start, text.index('\n'+match[1]+'}', start)


# Coarser coverage for reviewed placement expressions outside H16's probes.
# Only these assignment shapes may use the format-level suite.
FORMAT_LINES = {
    'excel': [('book/grid.rs', 'place', r'(let (?:x = xs\[j - 1\]|y = ys\[i - 1\]))(?: [+-] [0-9]+\.[0-9]*)?;'),
              ('book/grid.rs', 'parse', r'(default_width = f64::from\(base\)) \* [0-9]+\.[0-9]* \+ [0-9]+\.[0-9]*;')],
    'pptx': [('deck/effects.rs', 'outer_shadow',
              r'(let radius = value\("blurRad"\)\? as f64 / EMU)(?: [+-] [0-9]+\.[0-9]*)?;')],
    'word': [('story/table/direct.rs', 'cell_format',
              r'(let get = \|side\| Ok::<_, Error>\(f64::from\(styles::dxa\(mar.one\(side\)\?\)\?\)) / [0-9]+\.[0-9]*\);')],
}


def change(path, old, new):
    left, right = old.split('\n'), new.split('\n')
    if len(left) != len(right):
        return None
    candidates = [(k, fn, SHAPES[k]) for k, (file, fn) in functions().items() if file == path]
    candidates += [('format_'+fmt+'_'+fn, fn, pattern) for fmt, lines in FORMAT_LINES.items()
                   for file, fn, pattern in lines if file == path]
    keys = set()
    for pos, (before, after) in enumerate(zip(left, right)):
        if before == after:
            continue
        for key, fn, pattern in candidates:
            a, b = (re.fullmatch(pattern, line.strip(' \t')) for line in (before, after))
            if not a or not b or a.groups() != b.groups():
                continue
            if key == 'shadow' and before.split('=>')[0] != after.split('=>')[0]:
                return None
            start, end = entry(old, fn)
            if old.count('\n', 0, start) < pos <= old.count('\n', 0, end):
                keys.add(key)
                break
        else:
            return None
    return '+'.join(sorted(keys)) or None


def snapshot():
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.DEVNULL)
    try:
        head = git('rev-parse', '--verify', 'HEAD').decode().strip()
        raw = git('status', '--porcelain=v1', '-z', '--untracked-files=all',
                  '--no-renames', '--ignore-submodules=none')
        keys, stamp = set(), sha256()
        for record in sorted(raw.rstrip(b'\0').split(b'\0'), key=lambda row: row[3:]):
            name = record[3:].decode('ascii')
            file = ROOT/name
            if file.resolve() != file or not file.is_file():
                return None
            if name != 'tracking/work.yaml' and (record[:3] not in (b' M ', b'M  ') or not file.is_relative_to(BASE)):
                return None
            new = file.read_bytes()
            stamp.update(record[3:] + b'\0' + sha256(new).digest())
            # Administrative assignment is fingerprinted, never executed.
            if name == 'tracking/work.yaml':
                continue
            old = git('show', head+':'+name).decode()
            key = change(file.relative_to(BASE).as_posix(), old, new.decode())
            if not key:
                return None
            keys.update(key.split('+'))
        if keys:
            return head, '+'.join(sorted(keys)), stamp.hexdigest()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        return None


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
        json.dump(obj, stream, sort_keys=True)
    Path(stream.name).replace(path)


def marker(task):
    return STATE/task[0]/task[1]


def blocked(task):
    return any((STATE/task[0]/key).with_suffix('.blocked').exists() for key in task[1].split('+'))


def remember(task):
    save(marker(task)/task[2], list(task))


def feedback(task, code):
    if not task:
        return
    path = marker(task)/task[2]
    if path.is_file():
        if code:
            for key in task[1].split('+'):
                save((STATE/task[0]/key).with_suffix('.blocked'), dict(task=task, status='suspected miss'))
        path.unlink(missing_ok=True)


def read_map():
    return json.loads(MAP.read_text())['coverage']


def validate(hits):
    if hits != read_map() or set().union(*hits.values()) != set(SHAPES):
        raise ValueError('missing or changed coverage')


def table(name):
    with (LEDGER/name).open(encoding='utf8') as stream:
        return list(csv.DictReader(stream, delimiter='\t'))


def plan(key, hits, *, ledger=None):
    from check_tracking import load
    from regressions import validate as binding
    validate(hits)
    word = rules()
    dependencies = {key}
    for _ in EDGES:
        dependencies |= {caller for caller, callee in EDGES if callee in dependencies}
    static = {word[k][polarity] for k in dependencies & word.keys() for polarity in ('positive','negative')}
    dynamic = {test for test, keys in hits.items() if key in keys}
    if not dynamic:
        raise ValueError('unobserved change')
    cases = []
    if functions()[key][0].startswith('story/'):
        for row in (ledger if ledger is not None else load('tracking/cases.yaml')['cases']):
            if row.get('regression_test') == CT:
                binding(row)
                cases.append(row['id'])
        if set(cases) != {f'CT-{n}' for n in range(296,301)}:
            raise ValueError('regression drift')
        static.update(n for n in hits if '::a10_' in n)
    notes = {r['note']:r['iso'] for r in table('register.tsv')}
    iso = {'width':'18.3.1.13', 'inset':'21.1.2.1.1'}.get(key)
    linked = {r['id'] for r in table('a13-inputs.tsv') if iso and
              notes.get(r['clause'], r['clause']) == iso}
    selected = static | dynamic | linked
    if not selected <= hits.keys():
        raise ValueError('unknown test binding')
    return dict(key=key, cases=sorted(cases), static=sorted(static), dynamic=sorted(dynamic),
                linked=sorted(linked), rust=sorted(n for n in selected if '::' in n),
                native=sorted(n for n in selected if '/' in n))


def check_tests(output, names):
    passed = re.findall(r'^test (\S+) \.\.\. ok$', output, re.M)
    if not names or sorted(passed) != sorted(names):
        raise ValueError('test selection incomplete')


def formats(keys):
    files = functions()
    roots = {'story':'word', 'book':'excel', 'deck':'pptx'}
    return sorted({key.split('_', 2)[1] if key.startswith('format_') else
                   roots[files[key][0].split('/')[0]] for key in keys.split('+')})


def combine(keys, hits):
    """Join reviewed traces and specification ledgers. Never update an oracle."""
    selected = keys.split('+')
    from check_tracking import load
    ledger = load('tracking/cases.yaml')['cases'] if 'word' in formats(keys) else None
    parts = {key: plan(key, hits, ledger=ledger) for key in selected}
    clauses = {r['id']:r['clause'] for r in table('a13-inputs.tsv')}
    notes = {r['note']:r['iso'] for r in table('register.tsv')}
    sources = json.loads((ROOT/'docs/rebuild/word-rules.json').read_text())['sources']
    word = rules()
    bindings = {}
    for key, part in parts.items():
        file, fn = functions()[key]
        specs = {n:dict(clause=clauses[n], iso=notes.get(clauses[n], clauses[n]))
                 for n in part['native']}
        for rule, entry in word.items():
            if entry['positive'] in part['static']:
                specs[rule] = [sources[name]['iso'] for name in entry['sources']]
        bindings[key] = dict(file=file, function=fn, specs=specs, **part)
    return dict(key=keys, formats=formats(keys), bindings=bindings,
                **{field: sorted({n for p in parts.values() for n in p[field]})
                   for field in ('static','dynamic','linked','rust','native','cases')})
