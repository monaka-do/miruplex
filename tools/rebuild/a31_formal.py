"""Check the A31 isolated JS lease pool against Lean and finite TLC traces."""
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import check_tla

MIB = 1 << 20
POOL = Path(__file__).with_name("a31_pool.js")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite():
    jar = Path(os.environ.get('A31_TLC', check_tla.JAR)).resolve()
    require(sha256(jar.read_bytes()).hexdigest() == check_tla.SHA, 'unverified TLC')
    with TemporaryDirectory() as tmp:
        for suffix in ('tla', 'cfg'):
            shutil.copy(ROOT / 'formal/tla' / f'ImagePool.{suffix}', tmp)
        log = subprocess.check_output(
            ['java', '-XX:+UseParallelGC', '-Xmx256m', '-cp', jar,
             'tlc2.TLC', '-workers', '1', 'ImagePool'], cwd=tmp, text=True, timeout=60)
    require('No error has been found' in log and '43 distinct states found' in log,
            'TLC incomplete')
    rows = {tuple(map(int, row.split(','))) for row in
            re.findall(r'<<"pool", ([0-9, ]+)>>', log)}
    domain = {(3, limit, base, a, b, slot, n)
              for limit, base, a, b, slot, n in
              product(range(1, 4), range(3), range(4), range(4), (1, 2), range(5))
              if a+b <= limit and a+b+base <= 3 and (not n or not (a, b)[slot-1])}
    require(len(domain) == len(rows) and {row[:7] for row in rows} == domain, 'TLC coverage')
    for total, limit, base, a, b, slot, n, x, y in sorted(rows):
        # Recreate both holdings with real tokens. Exercise the unmodified slot
        # after the TLC action too, so a wrong-owner release is observable.
        actions = [(0, a), (0, b), (0, n) if n else (1, slot-1),
                   (1, 2-slot), (1, slot-1), (1, 2 if n else -1)]
        yield (total, limit, base), actions, (slot, x, y)


def lean(inputs):
    binary = os.environ.get('A31_LEAN', 'lean')
    require('version 4.19.0,' in subprocess.check_output([binary, '--version'], text=True),
            'Lean version')
    text = subprocess.check_output(
        [binary, '--run', ROOT / 'formal/ImagePool.lean'], text=True, timeout=90,
        input=''.join(' '.join(map(str, row)) + '\n' for row in inputs))
    axioms = [line for line in text.splitlines() if line.startswith("'ImagePool.")]
    names = {'initial', 'bounded', 'exactCost', 'refused', 'released', 'remaining'}
    require(len(axioms) == len(names) and all(
        f"'ImagePool.{name}' depends on axioms: [propext]" in axioms or
        f"'ImagePool.{name}' does not depend on any axioms" in axioms for name in names),
        'unreviewed proof dependencies')
    output = [list(map(int, line.split()[1:])) for line in text.splitlines() if line.startswith('S ')]
    require(len(output) == len(inputs) and 'sorry' not in text, 'Lean output')
    return output, axioms


JS = """
const scope = {exports:{}};
require("vm").runInNewContext(require("fs").readFileSync(process.argv[1],"utf8"),scope);
const {ImagePool} = scope.exports;
const seen = new Set(), result = [];
const other = new ImagePool(1,1,0), foreign = other.acquire(1);
seen.add(foreign);
for (const [caps,actions] of JSON.parse(require("fs").readFileSync(0,"utf8"))) {
  const p = new ImagePool(...caps), tokens = [];
  for (const [op,arg] of actions) {
    let ok;
    if (op === 0) {
      const token = p.acquire(arg);
      ok = token !== null;
      if (ok) {
        if (!Number.isSafeInteger(token) || token <= 0 || seen.has(token)) throw Error("token reused");
        seen.add(token);
      }
      tokens.push(token);
    } else {
      ok = p.release(arg < 0 ? foreign : tokens[arg]);
      if (typeof ok !== "boolean") throw Error("release result");
    }
    if (!Number.isSafeInteger(p.used)) throw Error("used");
    result.push([p.used,Number(ok)]);
  }
  if (p.used !== 0 || other.used !== 1) throw Error("leak");
}
process.stdout.write(JSON.stringify(result));
"""


def run():
    cases, inputs, expected = [], [], []

    def add(caps, actions, tlc=None):
        total, limit, base = caps
        holdings = []
        for i, (op, arg) in enumerate(actions):
            used = sum(holdings)
            amount = arg if not op else holdings[arg] if arg >= 0 else 0
            inputs.append(caps + (used, op, amount))
            if op:
                if arg >= 0:
                    holdings[arg] = 0
                ok = amount > 0
            else:
                ok = amount > 0 and used + amount <= min(limit, total-base)
                holdings.append(amount if ok else 0)
            if tlc is not None and i == 2:
                slots = holdings[:2]
                if not op:
                    # The TLC event can acquire only in an empty slot.
                    slots[tlc[0]-1] = holdings[2]
                require(tuple(slots) == tlc[1:], 'TLC slot mismatch')
            expected.append([sum(holdings), int(ok)])
        require(sum(holdings) == 0, 'unreleased reference')
        cases.append((caps, actions))

    small = list(finite())
    for caps, actions, slots in small:
        add(caps, actions, slots)
    setup = len(inputs)
    for cap in (0, 1, MIB//2, MIB, 2*MIB, 4*MIB, 8*MIB, 16*MIB, 32*MIB):
        for base in (0, 256*MIB, 256*MIB-cap, 256*MIB-cap//2):
            available = min(cap, 256*MIB-base)
            for n in sorted({max(0, available-1), available, available+1, 2**53-1}):
                add((256*MIB, cap, base), [(0, n), (1, -1), (0, 1), (1, 0), (1, 0), (1, 1)])
    boundary = len(inputs)-setup
    rng = Random(31)
    for _ in range(256):
        total = rng.randint(1, 256*MIB)
        caps = total, rng.randint(1, min(total, 32*MIB)), rng.randrange(total+1)
        count = 0
        actions = []
        for _ in range(32):
            if count and rng.randrange(3) == 0:
                actions.append((1, rng.randrange(-1, count)))
            else:
                actions.append((0, rng.randint(1, max(1, caps[1]//5))))
                count += 1
        actions.extend((1, i) for i in reversed(range(count)))
        add(caps, actions)
    abstract, axioms = lean(inputs)
    actual = json.loads(subprocess.check_output(
        ['node', '-e', JS, POOL], input=json.dumps(cases), text=True, timeout=60))
    for i, (ref, proof, js) in enumerate(zip(expected, abstract, actual, strict=True)):
        require(ref == proof == js, f'transition {i}: {ref} / {proof} / {js}')
    print(json.dumps(dict(tlc=len(small), finite_steps=setup, boundaries=boundary,
                          randomized=len(inputs)-boundary-setup, steps=len(inputs),
                          mismatches=0, lean=axioms)))


if __name__ == '__main__':
    run()
