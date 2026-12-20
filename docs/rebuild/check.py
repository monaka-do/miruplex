"""Compare the normalized observations of a future implementation with the fixed cases."""
import json
import sys
from copy import deepcopy
from pathlib import Path


def mismatches(ref, actual):
    errors = []
    if not isinstance(actual, dict) or actual.keys() != ref.keys():
        return ['case set']
    for key, expected in ref.items():
        observed = actual[key]
        if not isinstance(observed, dict) or observed.keys() != expected.keys():
            errors.append(key + '/stages')
            continue
        for stage, value in expected.items():
            if json.dumps(value, sort_keys=True) != json.dumps(observed[stage], sort_keys=True):
                errors.append(key + '/' + stage)
    return errors


def self_check(ref):
    if mismatches(ref, deepcopy(ref)):
        raise ValueError('identity')
    mutations = [
        ('p/inherit', 'meaning', 'source', 'slide'),
        ('p/changed-parent', 'drawing', 'fill', 'CC0000'),
        ('p/hidden', 'drawing', 'text', ['SECRET']),
        ('p/overridden', 'drawing', 'text', ['GUIDE', 'TITLE']),
        ('w/double', 'layout', 'rightColumn', 2),
        ('s/implicit', 'drawing', 'textAt', {'A8': '9'}),
    ]
    count = 0
    for profile in ('Strict', 'Transitional'):
        for case, stage, name, value in mutations:
            key = profile + '/' + case
            changed = deepcopy(ref)
            changed[key].setdefault(stage, {})[name] = value
            if mismatches(ref, changed) != [key + '/' + (stage if stage in ref[key] else 'stages')]:
                raise ValueError(key)
            count += 1
    print('comparator mutations detected:', count)


if __name__ == '__main__':
    corpus = json.loads(Path(__file__).with_name('fixtures.json').read_text(encoding='utf-8'))
    reference = {k: v['expected'] for k, v in corpus.items()}
    if len(sys.argv) != 2:
        sys.exit('check.py --self-check | normalized-observations.json')
    if sys.argv[1] == '--self-check':
        self_check(reference)
    else:
        failed = mismatches(reference, json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
        if failed:
            sys.exit('Mismatch: ' + ', '.join(failed))
        print('observations matched:', len(reference))
