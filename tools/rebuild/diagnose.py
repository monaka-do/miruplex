"""Host-only A29. Compare only the same bytes, schema and reader mode."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from load_summary import OFFICE

LIMIT = 16 << 20
MESSAGES = {
    'extra-axis-reference': '棒グラフの2軸に未定義の軸参照が1個追加されている',
    'mixed-picture-chart': '画像とグラフが混在する文書の描画順に未対応',
    'plot-bar': '棒グラフを含む描画領域に未対応',
    'plot-doughnut': 'ドーナツグラフを含む描画領域に未対応',
    'plot-area': 'グラフの描画領域に未対応',
    'chart-axis': '軸 ID または交差軸 ID の検査で停止',
    'chart-reference': 'グラフの参照または構造の検査で停止',
    'chart-workbook': '埋め込みブックと系列の照合で停止',
    'chart-xml-limit': 'グラフの XML 上限に到達',
    'external-target': '外部参照を拒否',
    'override-without-part': '実体のない部品の型宣言',
    'part': '部品単位の検査で停止',
    'read': '読み込み中に停止。詳細規則は未特定',
    'placement': '配置処理で停止',
}


def scan(raw, compatible=False):
    if len(raw) > LIMIT:
        raise ValueError
    flag = '--diagnose-compatible' if compatible else '--diagnose'
    return json.loads(subprocess.check_output([OFFICE, flag], input=raw,
                                              stderr=subprocess.DEVNULL, timeout=60))


def compare(old, new):
    if (old['version'] != new['version'] or old['mode'] != new['mode']
            or old['documents'].keys() != new['documents'].keys()):
        raise ValueError

    def key(row):
        return (row.get('contextPart'), *(row[k] for k in ('stage', 'status', 'part', 'byte', 'rule', 'a0')))

    def finding(row):
        return tuple(row[k] for k in ('phase', 'part', 'byte', 'errorPart', 'errorByte', 'status'))

    result = {}
    for sha, doc in new['documents'].items():
        before = old['documents'][sha]
        if before['version'] != doc['version'] or before['truncated'] or doc['truncated']:
            raise ValueError
        previous, current = ({key(r) for r in d['issues']} for d in (before, doc))
        if before['coverage']['version'] != doc['coverage']['version']:
            raise ValueError
        past, present = ({finding(r) for r in d['findings']} for d in (before, doc))
        result[sha] = {
            'findingsAdded': [i for i, r in enumerate(doc['findings']) if finding(r) not in past],
            'findingsNotObserved': [i for i, r in enumerate(before['findings']) if finding(r) not in present],
            'coverageChanged': before['coverage'] != doc['coverage'],
            'newFatal': doc['fatal'] and not before['fatal'],
            'added': [i for i, row in enumerate(doc['issues'])
                      if key(row) not in previous],
            # An earlier stop can also make a later issue disappear.
            'notObserved': len(previous - current),
            'previousIndicesNotObserved': [i for i, row in enumerate(before['issues'])
                                           if key(row) not in current],
            'loadRegressed': before['load'] != 'rejected' and doc['load'] == 'rejected',
            'primaryChanged': before['primary'] != doc['primary'],
            'reasonChanged': [r.get('reason') for r in before['issues']] !=
                             [r.get('reason') for r in doc['issues']],
            'warningsChanged': before['warnings'] != doc['warnings'],
            'blockedChanged': before['blocked'] != doc['blocked'],
        }
    return result


def display(report):
    for sha, doc in report['documents'].items():
        print(sha, doc['load'], doc['visited'])
        for r in doc['issues']:
            marker = '*' if r == doc['primary'] else ' '
            message = MESSAGES.get(r.get('reason', r['rule']), '規則の検査で停止')
            code = r['a0'] or r['stage']
            print(f"{marker} {r['severity']}[{code}.{r['rule']}] {message}"
                  f"  --> {r['stage']} part {r['part'] or r.get('contextPart', '?')} +{r['byte']}")
        print('  PPTX coverage', doc['coverage'])
        print('  findings', len(doc['findings']))
        for r in doc['findings']:
            print(f"    {r['phase']} part {r['part']} +{r['byte']} {r['status']}"
                  f"  --> part {r['errorPart'] or '?'} +{r['errorByte']}")
        for warning in doc['warnings']:
            print('  warning', warning)
        for owner, cause in doc['referencesToFailedParts']:
            print(f'  reference  part {owner} -> part {cause}')
        for stage in doc['blocked']:
            print('  blocked', stage)
        if doc['truncated']:
            print('  truncated')
        if 'diff' in report:
            print('  diff', report['diff'][sha])
    print('total', dict(report['counts']))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('file', nargs='?', type=Path)
    source.add_argument('--fixtures', action='store_true')
    p.add_argument('--compatible', action='store_true')
    p.add_argument('--json', action='store_true')
    p.add_argument('--baseline', type=Path)
    args = p.parse_args()
    if args.fixtures:
        from audit_stops import pinned, inputs
        corpus = sorted(pinned(inputs()).items())
    else:
        if args.file.is_symlink() or not args.file.is_file():
            raise ValueError
        with args.file.open('rb') as f:
            raw = f.read(LIMIT + 1)
        corpus = [(sha256(raw).hexdigest(), raw)]
    docs = {sha: scan(raw, args.compatible) for sha, raw in corpus}
    counts = Counter(row['severity'] for d in docs.values() for row in d['issues'])
    counts.update(findings=sum(len(d['findings']) for d in docs.values()),
                  fatalDocuments=sum(d['fatal'] for d in docs.values()),
                  warning=sum(len(d['warnings']) for d in docs.values()),
                  blocked=sum(len(d['blocked']) for d in docs.values()),
                  truncated=sum(d['truncated'] for d in docs.values()))
    report = dict(version=1, mode='compatible' if args.compatible else 'strict',
                  documents=docs, counts=counts,
                  byRule=Counter(row['stage'] + '.' + row['rule']
                                 for doc in docs.values() for row in doc['issues']))
    failed = False
    if args.baseline:
        with args.baseline.open('rb') as f:
            data = f.read((2 << 20) + 1)
        if len(data) > 2 << 20:
            raise ValueError
        report['diff'] = diff = compare(json.loads(data), report)
        failed = any(row['added'] or row['findingsAdded'] or row['newFatal'] or row['loadRegressed'] or
                     (row['primaryChanged'] and not row['notObserved']) for row in diff.values())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        display(report)
    return int(failed)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
            subprocess.SubprocessError):
        print('診断失敗。入力上限・ビルド・比較対象の版、原本とモードを確認してください。', file=sys.stderr)
        sys.exit(2)
