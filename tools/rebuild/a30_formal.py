"""A30. Compare the standalone image ledger with Lean and finite TLC transitions."""
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from a30 import Budget, Image, step

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import check_tla

MIB = 1 << 20


def require(ok, why):
    if not ok:
        raise ValueError(why)


def tla():
    jar = Path(os.environ.get('A30_TLC', check_tla.JAR)).resolve()
    require(sha256(jar.read_bytes()).hexdigest() == check_tla.SHA, 'unverified TLC')
    with TemporaryDirectory() as tmp:
        for suffix in ('tla', 'cfg'):
            shutil.copy(ROOT / 'formal/tla' / f'ImageBudget.{suffix}', tmp)
        log = subprocess.check_output(
            ['java', '-XX:+UseParallelGC', '-Xmx256m', '-cp', jar,
             'tlc2.TLC', '-workers', '1', 'ImageBudget'], cwd=tmp, text=True, timeout=60)
    require('No error has been found' in log and '10 distinct states found' in log,
            'TLC did not complete')
    rows = {tuple(map(int, row.split(','))) for row in
            re.findall(r'<<"budget", ([0-9, ]+)>>', log)}
    states = list(product(range(2), repeat=3))
    states = [s + (0,) for s in states] + [(0, 0, pixels, 1) for pixels in range(2)]
    events = product(range(4), range(3), range(3), range(3))
    domain = {s + e for s, e in product(states, events)}
    require(len(rows) == len(domain) and {r[:8] for r in rows} == domain, 'TLC coverage')
    return [((1, 1, 1) + r[:8], r[8:]) for r in sorted(rows)]


def lean(inputs):
    binary = os.environ.get('A30_LEAN', 'lean')
    require('version 4.19.0,' in subprocess.check_output([binary, '--version'], text=True),
            'Lean version')
    text = subprocess.check_output(
        [binary, '--run', ROOT / 'formal/ImageBudget.lean'], text=True, timeout=90,
        input=''.join(' '.join(map(str, row)) + '\n' for row in inputs))
    axioms = re.findall(r"^'ImageBudget\.(\w+)' depends on axioms: \[([^\]]+)\]$", text, re.M)
    names = {'initial', 'invariant', 'reserved', 'overrun', 'release', 'terminated', 'cumulative', 'retained'}
    require(len(axioms) == len(names) and {k for k, v in axioms if v == 'propext'} == names
            and 'sorry' not in text, 'unexpected proof dependencies')
    output = [tuple(map(int, line.split()[1:])) for line in text.splitlines()
              if line.startswith('S ')]
    require(len(output) == len(inputs), 'Lean coverage')
    return output, dict(axioms)


def boundaries(caps):
    for i, cap in enumerate(caps):
        for used in (0, cap // 2, cap - 1, cap):
            for delta in (-1, 0, 1):
                charge = cap - used + delta
                if charge >= 0:
                    old = [1, 1, 1, 0]
                    add = [1, 1, 1]
                    old[i], add[i] = used, charge
                    yield caps + tuple(old) + (0,) + tuple(add)


def traces(rng, caps):
    # Chained inputs reflect the actual ledger state. Lean independently checks
    # every resulting transition, including attempts to reuse a closed ledger.
    for _ in range(64):
        state = (0, 0, 0, 0)
        for i in range(16):
            op = rng.choice((0, 0, 0, 1, 2) if i < 10 else (0, 0, 1, 2, 3))
            extra = tuple(rng.randrange(cap // 8 + 1) for cap in caps)
            if i >= 10 and op == 0:
                j = rng.randrange(3)
                extra = list(extra)
                extra[j] = rng.choice([caps[j] - state[j], caps[j] - state[j] + 1, 2**32])
                extra = tuple(extra)
            event = (op,) + extra
            yield caps + state + event
            state = step(caps, state, event)


def placements(limits, rows):
    # Keep source, geometry and count within their independent preconditions.
    # Compare the peak reservation to Lean and independently retain the payload
    # and one display plane. Five full screens also exercise document exhaustion.
    outputs = []
    for caps in limits:
        for side in (128, 256, 512):
            for codec in ('rgba', 'png'):
                budget = Budget(*caps[:2])
                require(budget.caps == caps, 'document cap changed')
                for _ in range(5):
                    for _ in range(4):
                        area = side * side
                        plane = area * 4
                        tx = plane if codec == 'rgba' else 128 * 1024
                        scratch = plane if codec == 'rgba' else plane * 2
                        event = (0, tx, tx + plane + scratch, area)
                        rows.append(caps + budget.state + event)
                        ok = budget.reserve(Image(1024, side, side), codec, png_bound=tx)
                        # An accepted, externally observable state omits scratch.
                        actual = budget.state
                        if ok:
                            actual = (actual[0], actual[1] + scratch, actual[2], actual[3])
                        require(ok == (not budget.closed), 'incorrect admission status')
                        outputs.append(actual)
                    rows.append(caps + budget.state + (2, 0, 0, 0))
                    budget.finish_screen()
                    outputs.append(budget.state)
    return outputs


def main():
    finite = tla()
    rng = Random(30)
    limits = [(cap, live, 4 * MIB) for cap in (MIB // 2, MIB, 2*MIB, 4*MIB, 8*MIB)
              for live in (4*MIB, 16*MIB)]
    edges = [row for caps in limits for row in boundaries(caps)]
    paths = [row for caps in limits for row in traces(rng, caps)]
    inputs = [row for row, _ in finite] + edges + paths
    combined = placements(limits, inputs)
    expected, axioms = lean(inputs)
    require(combined == expected[-len(combined):], 'placement integration mismatch')
    require(expected[:len(finite)] == [out for _, out in finite], 'TLC and Lean disagree')
    for row, want in zip(inputs, expected, strict=True):
        actual = step(row[:3], row[3:7], row[7:])
        require(actual == want, f'ledger mismatch {row}: {actual} != {want}')
    print(json.dumps(dict(lean=axioms, tlc=len(finite), boundaries=len(edges),
                          sequence_steps=len(paths), placements_and_releases=len(combined),
                          total=len(inputs), mismatches=0)))


if __name__ == '__main__':
    main()
