"""H17 format-level checks for local development only."""
import subprocess
import sys

from . import dev_checks, impact


def _commands(formats):
    # Include the shared Rust targets once, even for a multi-format change.
    seen = set()
    for fmt in sorted(set(formats)):
        for cmd in dev_checks.commands(fmt):
            if 'tests/rebuild/test_word_rules.py' in cmd:
                continue  # The intact CT-296..300 regression runs this test.
            if tuple(cmd) not in seen:
                seen.add(tuple(cmd))
                yield cmd
        binary = 'target/rebuild-vertical/debug/examples/office'
        if fmt == 'word':
            yield [sys.executable, '-B', impact.CT]
        for script in {'word': (), 'excel': ('a17_1', 'a17_2'), 'pptx': ('a18_1', 'a18_3')}[fmt]:
            yield [sys.executable, '-B', 'tests/rebuild/'+script+'.py', binary]


def commands(formats):
    return list(_commands(formats))


def plan(keys, hits):
    """Expand all monitored dependencies for each affected format."""
    formats = impact.formats(keys)
    all_keys = '+'.join(k for k in impact.functions() if impact.formats(k)[0] in formats)
    result = impact.combine(all_keys, hits)
    ids = sorted(n for n in hits if '/' in n and n.split('/')[0].split('-')[0] in formats)
    # Keep cross-format dependencies from the fine plan as well.
    result.update(key=keys, native=sorted(set(ids) | set(result['native'])),
                  commands=commands(formats), scope='format')
    for key in keys.split('+'):
        if key.startswith('format_'):
            _, fmt, function = key.split('_', 2)
            path, = [path for path, fn, _ in impact.FORMAT_LINES[fmt] if fn == function]
            result['bindings'][key] = dict(
                file=path, function=function, scope='format', rust='all-targets',
                iso={'parse':'18.3.1.81', 'place':'18.3.1.13', 'outer_shadow':'20.1.8.45',
                     'cell_format':'17.4.68'}[function],
                native=[n for n in ids if n.startswith(fmt)], commands=commands([fmt]))
    return result


def run(plan, probes):
    for cmd in plan['commands']:
        subprocess.run(cmd, check=True, cwd=impact.ROOT)
    if plan['native']:
        _, failed = probes(impact.ROOT/'target/rebuild-vertical/debug/examples/office', plan['native'])
        if failed:
            raise ValueError('changed observations: '+', '.join(failed))
