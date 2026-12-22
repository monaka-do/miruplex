"""MS-OI29500 §2.1 index. No downloads and no reproduction of source paragraphs."""
import argparse
import csv
from collections import Counter
from hashlib import sha256
import io
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import word_rules as wr
sys.path.insert(0, str(ROOT / 'tests'))
import office_probes as probes

DATA = ROOT / 'docs/office-variations'
REGISTER = DATA / 'register.tsv'
FIELDS = 'note part iso key primary other state rule basis digest'.split()
LABELS = dict(A='許容拡張', R='制限追加', M='意味変更', D='既定値補完', N='非対応')
COUNTS = {'1': 1748, '2': 4, '3': 1, '4': 141}
# Review register changes separately from regenerating the source keys.
PIN = '50d134b0860f55461552244a642857a08f3d3451448212a721ad99119a8f2131'


def require(ok, what):
    if not ok:
        raise ValueError(what)


def references():
    book = wr.load()
    wr.contract(book)
    joined = {}
    for rule in book['rules']:
        for name in rule['sources']:
            src = book['sources'][name]
            require(src['office'] not in joined, 'duplicate A10 source')
            joined[src['office']] = (rule['id'], name, src)
    return joined


def sections(text):
    require('[MS-OI29500] - v20260818' in text, 'edition')
    start = '\n2.1 Normative Variations\n'
    end = '\n3 Appendix A: Additional Information\n'
    require(text.count(start) == 1 and text.count(end) == 1, 'chapter markers')
    body = text.split(start)[1].split(end)[0]
    body = re.sub(r'\d+ / 936\n\[MS-OI29500\] - v20260818\nOffice Implementation Information [^\n]*\n'
                  r'Copyright [^\n]*\nRelease: August 18, 2026', '\n', body)
    heads = list(re.finditer(r'^(2\.1\.\d+) Part (\d) Section ([0-9.]+),?\s+(\S+)', body, re.M))
    require(len(heads) == 1894, 'missing or repeated section')
    refs = references()
    for i, m in enumerate(heads):
        note, part, iso, key = m.groups()
        require(note == f'2.1.{i+1}', 'section order')
        raw = body[m.start():heads[i + 1].start() if i+1 < len(heads) else None]
        digest = sha256(' '.join(raw.split()).encode()).hexdigest()
        if note in refs:
            _, name, src = refs[note]
            require(wr.office_section(text, note, iso, name) == src['office_sha256'], note)
        yield dict(note=note, part=part, iso=iso, key=key.rstrip(','), digest=digest)


def encode(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS, delimiter='\t', lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def read():
    with REGISTER.open(encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t')
        require(reader.fieldnames == FIELDS, 'header')
        return list(reader)


def audit(rows, text=None):
    require(len(rows) == 1894, 'section count')
    refs = references()
    seen = set()
    for i, row in enumerate(rows, 1):
        note = f'2.1.{i}'
        require(set(row) == set(FIELDS) and all(isinstance(v, str) for v in row.values()), note)
        require(row['note'] == note and row['state'] in {'ok', 'review'}, note)
        key = (row['part'], row['iso'])
        require(key not in seen and re.fullmatch(r'\d+(\.\d+)*', key[1]), note)
        seen.add(key)
        codes = row['primary'] + row['other']
        require(row['primary'] in LABELS and len(set(codes)) == len(codes)
                and set(codes) <= LABELS.keys(), note)
        require(row['basis'].strip() and row['key'] and re.fullmatch('[0-9a-f]{64}', row['digest']), note)
        if note in refs:
            rule, name, source = refs[note]
            require((row['rule'], row['key'], key) == (rule, name, ('1', source['iso'])), note)
        else:
            require(not row['rule'], note)
    require(Counter(r['part'] for r in rows) == COUNTS, 'part counts')
    if text is not None:
        for row, expected in zip(rows, sections(text), strict=True):
            require(expected.items() <= row.items(), row['note'] + ' source drift')
    require(sha256(encode(rows).encode()).hexdigest() == PIN, 'unreviewed register')
    return Counter(r['primary'] for r in rows)


def scores(cases, population):
    """One observation per axis and rule. None means unmeasured, never a success."""
    totals = {'iso': {}, 'office': {}}
    for axis, rule, want, got in cases:
        require(axis in totals and rule in population and rule not in totals[axis], 'unknown or repeated case')
        require(isinstance(want, str) and want and (got is None or isinstance(got, str) and got), 'missing outcome')
        totals[axis][rule] = None if got is None else got == want
    result = {}
    for axis, values in totals.items():
        observed = [ok for ok in values.values() if ok is not None]
        n, passed = len(observed), sum(observed)
        result[axis] = (passed, n, len(population), round(100 * passed / n, 2) if n else None)
    return result


def comparison(rows, actual):
    """Only A10-linked probes with a predeclared oracle are scored."""
    axes = {'iso': probes.ISO, 'office': probes.OFFICE}
    rules = wr.load()['rules']
    ids = {r['id'] for r in rules}
    require(set(actual) == set(axes), 'axis mismatch')
    results = []
    cases = []
    for axis, probes_by_rule in axes.items():
        require(set(probes_by_rule) == ids == set(actual[axis]), 'coverage mismatch')
        for rule in rules:
            key = rule['id']
            clause, subject, want = probes_by_rule[key]
            field = 'note' if axis == 'office' else 'iso'
            require(any(r['rule'] == key and r[field] == clause for r in rows), 'orphan probe')
            got = actual[axis][key]
            cases.append((axis, key, want, got))
            results.append(dict(axis=axis, rule=key, clause=clause, subject=subject,
                                expected=want, observed=got,
                                result='unknown' if got is None else 'pass' if got == want else 'gap'))
    return results, scores(cases, ids)


def render(results):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames='axis rule clause subject expected observed result'.split(),
                       delimiter='\t', lineterminator='\n')
    w.writeheader()
    w.writerows(results)
    return out.getvalue()


def snapshot(rows):
    path = DATA / 'a10-observations.tsv'
    text = path.read_text(encoding='utf-8')
    require(sha256(text.encode()).hexdigest() ==
            'ad8bd65372e5bf5f346010a524a4ddd34c2fa087123989143cfb7d8e3fe4babe',
            'unreviewed observation snapshot')
    actual = {'iso': {}, 'office': {}}
    for r in csv.DictReader(io.StringIO(text), delimiter='\t'):
        group = actual[r['axis']]
        require(r['rule'] not in group, 'duplicate observation')
        group[r['rule']] = r['observed'] or None
    data, stats = comparison(rows, actual)
    require(render(data) == text, 'observation, expectation or result drift')
    return stats


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, help='local v20260818 plain text in original extraction order')
    p.add_argument('--measure', action='store_true', help='execute A10 and collect separate Word probes')
    args = p.parse_args()
    rows = read()
    counts = audit(rows, args.source.read_text(encoding='utf-8') if args.source else None)
    print('Sections', len(rows), dict(counts), 'mixed', sum(bool(r['other']) for r in rows),
          'review', sum(r['state'] == 'review' for r in rows))
    stats = snapshot(rows)
    if args.measure:
        data, stats = comparison(rows, probes.measure())
        target = ROOT / 'target' / 'office-variations'
        target.mkdir(parents=True, exist_ok=True)
        report = target / 'current.tsv'
        report.write_text(render(data), encoding='utf-8')
        print('Current observations', report)
    for axis, (ok, measured, possible, rate) in stats.items():
        print('live' if args.measure else 'A10 snapshot', axis, f'{ok}/{measured}',
              'unmeasured' if rate is None else f'{rate}%', 'coverage', f'{measured}/{possible}')


if __name__ == '__main__':
    main()
