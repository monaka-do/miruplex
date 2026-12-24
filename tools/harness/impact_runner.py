"""Isolated coverage collection and local-only H16 execution."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter

from harness import impact as policy, iteration

ROOT = policy.ROOT


def build(crate, out, example):
    args = ['cargo', *(['build', '--example', 'office'] if example else ['test', '--lib', '--no-run']),
            '--manifest-path', crate/'Cargo.toml', '--target-dir', out,
            '--offline', '--locked', '--message-format=json']
    result = subprocess.run(args, cwd=ROOT, check=True, stdout=subprocess.PIPE)
    name = 'office' if example else 'rebuild_xml'
    binary, = [Path(row['executable']) for row in map(json.loads, result.stdout.splitlines())
               if row.get('executable') and row.get('target', {}).get('name') == name]
    return binary


def tests(binary, names, trace=False):
    proc = subprocess.run([binary, '--test-threads=1', '--exact', *names,
                           *(['--nocapture'] if trace else [])],
                          cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode:
        print(proc.stdout[-1600:], file=sys.stderr)
        proc.check_returncode()
    policy.check_tests(proc.stdout, names)
    return sorted({s[4:] for s in proc.stderr.splitlines() if s.startswith('H16=')})


def probes(binary, names, trace=False):
    # Keep standalone rebuild imports away from the top-level verify module.
    folder = str(ROOT/'tools/rebuild')
    sys.path.insert(0, folder)
    try:
        from impact_probes import exercise
        expected = json.loads(policy.MAP.read_text())['observations']
        inputs = {r['id']: r for r in policy.table('a13-inputs.tsv')}
        return exercise(binary, names, inputs, expected, trace)
    finally:
        sys.path.remove(folder)


def collect(head):
    folder = policy.STATE/head
    path = folder/'coverage.json'
    if path.exists():
        record = json.loads(path.read_text())
        if record['head'] != head:
            raise ValueError('wrong coverage revision')
        policy.validate(record['hits'])
        return record['hits'], 'reuse'
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        crate = Path(tmp)
        archive = subprocess.check_output(['git', 'archive', head+':src/rebuild'], cwd=ROOT)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(crate, filter='data')
        for key, (file, fn) in policy.functions().items():
            source = crate/'src/package/office'/file
            text = source.read_text()
            start, _ = policy.entry(text, fn)
            source.write_text(text[:start] + f'\neprintln!("H16={key}");\n' + text[start:])
        binary = build(crate, policy.STATE/'build', False)
        manifest = subprocess.check_output([binary, '--list'], text=True)
        names = [line[:-6] for line in manifest.splitlines() if line.endswith(': test')]
        hits = {name: tests(binary, [name], trace=True) for name in names}
        reader = build(crate, policy.STATE/'build', True)
        ids = sorted(json.loads(policy.MAP.read_text())['observations'])
        native, failed = probes(reader, ids, trace=True)
        if failed:
            raise ValueError('reference observation drift')
        hits.update(native)
        policy.validate(hits)
    policy.save(path, dict(head=head, hits=hits))
    return hits, 'collected'


def run(task):
    start = perf_counter()
    broad = any(k.startswith('format_') for k in task[1].split('+'))
    try:
        hits, source = collect(task[0])
        plan = (iteration.plan if broad else policy.combine)(task[1], hits)
    except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError,
            tarfile.TarError, ImportError) as exc:
        print('H17 full verification, unusable mapping:', type(exc).__name__)
        return None
    charts = bool({'width', 'format_excel_parse'}.intersection(task[1].split('+')))
    if charts and not broad and not plan['native']:
        return None  # No current office example would be built. Require full verification.
    prepared = perf_counter()
    if broad:
        iteration.run(plan, probes)
    else:
        out = ROOT/'target/rebuild-vertical'
        crate = ROOT/'src/rebuild'
        # Independent of the coverage binary and the integration gate.
        rust = build(crate, out, False)
        tests(rust, plan['rust'])
        if plan['native']:
            reader = build(crate, out, True)
            _, failures = probes(reader, plan['native'])
            if failures:
                raise ValueError('changed A13 observations: ' + ', '.join(failures))
        if plan['cases']:
            subprocess.run([sys.executable, '-B', policy.CT], cwd=ROOT, check=True)
    # Both explicit and default column widths feed Sheet::place_charts.
    # Both branches above build the current office example for these probes.
    if charts:
        plan['chart_checks'] = ['tests/rebuild/test_measure_chart_impact.py', 'tests/rebuild/a24.py']
        for script in plan['chart_checks']:
            subprocess.run([sys.executable, '-B', script], cwd=ROOT, check=True)
    if task != policy.snapshot() or policy.blocked(task):
        raise ValueError('changed selection inputs')
    plan.update(task=task, coverage=source, preparation=prepared-start, total=perf_counter()-start)
    policy.save(policy.STATE/'last.json', plan)
    policy.remember(task)
    rust = 'all-targets' if broad else len(plan['rust'])
    print(f"PARTIAL {task[1]} Rust={rust} A13={len(plan['native'])} "
          f"CT={len(plan['cases'])} {source} {plan['total']:.2f}s (integration required)")
    return 0
