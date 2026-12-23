"""Replay selected pinned A13 observations against the current native reader."""
from hashlib import sha256
import json
import re
import subprocess

import measure_excel as excel
import measure_pptx as pptx


def exercise(binary, ids, bindings, expected, trace=False):
    hits = {}
    failed = []
    slides = pptx.cases()
    for key in ids:
        path, axis, rule = key.split('/')
        marks = set()
        hashes = []
        observed = []

        def invoke(data, *flags):
            if not trace:
                return excel.run_cli(binary, data, *flags)
            result = subprocess.run([binary, *flags], input=data, check=True,
                                    capture_output=True, timeout=15)
            for line in result.stderr.decode().splitlines():
                match = re.fullmatch(r'H16=(\w+)', line)
                if not match:
                    raise ValueError('unexpected reader diagnostic')
                marks.add(match[1])
            return json.loads(result.stdout)

        if path == 'pptx':
            case, = [c for c in slides if c.axis == axis and c.rule == rule]
            data = pptx.package(case.parts)
            hashes.append(sha256(data).hexdigest())
            doc = invoke(data, *(['--compatible'] if axis == 'office' else []))
            observed.append(pptx.observe(case, doc))
        else:
            record, = [r for r in excel.RULES if r[0] == rule]
            for args, target, read in record[3 if axis == 'iso' else 4][2]:
                data = excel.book(path == 'excel-book', **args)
                hashes.append(sha256(data).hexdigest())
                strict = invoke(data)
                if strict != invoke(data, '--compatible'):
                    raise ValueError('Excel mode divergence')
                observed.append(excel._observe(strict, target, read)[0])
        if hashes != bindings[key]['inputs'].split(','):
            raise ValueError('A13 input drift')
        if ' → '.join(observed) != expected[key]:
            failed.append(key)
        hits[key] = sorted(marks)
    return hits, failed
