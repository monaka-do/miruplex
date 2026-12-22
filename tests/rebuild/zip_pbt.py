"""Compare the executable Lean ZIP ledger with the production Rust transitions."""
import argparse
from pathlib import Path
import random
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
MAX = 2**64 - 1
EDGE = (0, 1, 2, 47, 48, 49, 191, 192, 193, 65535, 2**32 - 1, 2**32,
        2**63 - 1, 2**63, MAX - 1, MAX)
RUST = ('cargo', 'run', '--locked', '--quiet', '--manifest-path', 'src/rebuild/Cargo.toml',
        '--target-dir', 'target/rebuild-vertical', '--example', 'zip_ledger')
ROW = re.compile(r'Z [01] (0|[1-9][0-9]{0,19}) [01]')


def generate(seed):
    # Include a rejection after a successful debit, exact fit, zero charge,
    # close, double close, and a post-close debit for every edge capacity.
    for cap in EDGE:
        first = cap // 2
        yield [f'new {cap}', f'{first} 0 0 0', f'1 1 0 {cap}', f'0 0 0 {cap-first}',
               '0 0 0 0', '1 0 0 0', 'close', 'close', '0 0 0 0']
    yield [f'new {MAX}', f'0 {MAX} 2 0', f'1 1 {MAX} 0', f'{MAX} 0 0 1',
           f'0 {MAX} 1 0', '0 0 0 1']
    rng = random.Random(seed)

    def number():
        return rng.choice(EDGE) if rng.randrange(2) else rng.getrandbits(64)

    for _ in range(256):
        cap = rng.choice((number(), rng.randrange(1 << 24)))
        trace = [f'new {cap}']
        for _ in range(rng.randint(4, 48)):
            kind = rng.randrange(16)
            if kind == 0:
                trace.append('close')
            elif kind <= 3:
                trace.append(' '.join(str(number()) for _ in range(4)))
            else:
                amounts = (rng.randrange(4097), rng.randrange(193),
                           rng.randrange(17), rng.randrange(cap // 16 + 1))
                trace.append(' '.join(map(str, amounts)))
        yield trace


def encode(traces):
    return ''.join(line + '\n' for trace in traces for line in trace)


def compare(lean, rust, expected):
    for source, rows in (('Lean', lean), ('Rust', rust)):
        if not rows or len(rows) != expected:
            return f'{source} emitted {len(rows)} rows, expected {expected}'
        for i, row in enumerate(rows):
            match = ROW.fullmatch(row)
            if not match or int(match[1]) > MAX:
                return f'{source} invalid row at step {i + 1}'
    for i, (a, b) in enumerate(zip(lean, rust)):
        if a != b:
            return f'step {i + 1}: Lean {a}, Rust {b}'
    return None


def check(traces):
    data = encode(traces)
    # elan selects formal/lean-toolchain from the working directory.
    def run(cmd, cwd):
        return subprocess.run(cmd, cwd=cwd, text=True, input=data, check=True,
                              timeout=180, stdout=subprocess.PIPE).stdout.splitlines()
    lean = [s for s in run(('lean', '--run', 'ZipBudget.lean'), ROOT/'formal')
            if s.startswith('Z ')]
    rust = run(RUST, ROOT)
    return compare(lean, rust, sum(len(t) - 1 for t in traces))


def shrink(items, fails):
    # Keep at least one operation. A rejected debit or close may need a prefix.
    width = len(items) // 2
    while width:
        i = 0
        while i < len(items):
            smaller = items[:i] + items[i + width:]
            if smaller and fails(smaller):
                items = smaller
            else:
                i += width
        width //= 2
    return items


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=110048)
    seed = parser.parse_args().seed
    traces = list(generate(seed))
    error = check(traces)
    if error:
        target = ROOT/'target'/'zip-pbt'
        target.mkdir(parents=True, exist_ok=True)
        path = target/f'{seed}.txt'
        path.write_text(encode(traces))
        traces = shrink(traces, check)
        for i, trace in enumerate(traces):
            def fails(ops):
                return check(traces[:i] + [[trace[0], *ops]] + traces[i+1:])
            traces[i] = [trace[0], *shrink(trace[1:], fails)]
        reduced = check(traces)
        if reduced:
            path.write_text(encode(traces))
        raise SystemExit(f'ZIP PBT seed {seed}: {error}; reduced: {reduced}; stdin: {path}')
    print(f'ZIP PBT seed {seed}: {len(traces)} traces, {sum(len(t)-1 for t in traces)} steps matched')


if __name__ == '__main__':
    main()
