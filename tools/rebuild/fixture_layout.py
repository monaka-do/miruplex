"""Run byte-pinned scripts at their original depth without reading the record tree."""
import atexit
from functools import cache
from pathlib import Path
from shutil import copytree, ignore_patterns
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT/'tests/fixtures'


def temporary(parent=None):
    # Imported helpers may use __file__ until the calling process exits.
    folder = TemporaryDirectory(prefix='fixture-', dir=parent)
    atexit.register(folder.cleanup)
    return Path(folder.name)


@cache
def layout():
    root = temporary()
    for name in ('docs', 'tools', 'src', 'web', 'target', 'node_modules'):
        (root/name).symlink_to(ROOT/name, target_is_directory=True)
    inputs = root/'evidence'
    inputs.mkdir()
    # check.py resolves every release link against its own repository root.
    # Keep that exact boundary, even for symlink escapes and line anchors.
    (ROOT/'target').mkdir(exist_ok=True)
    links = temporary(ROOT/'target')
    if links.resolve().parents[1] != ROOT:
        raise ValueError('redirected release checker')
    (inputs/'load-plan').symlink_to(links, target_is_directory=True)
    for group in ('rebuild-next', 'heritage', 'rc0', 'release-plan', 'entry', 'load-plan'):
        folder = links if group == 'load-plan' else inputs/group
        copytree(FIXTURES/group, folder, dirs_exist_ok=True,
                 ignore=ignore_patterns('__pycache__', '*.pyc'))
    for group in ('render-plan', 'iso-refresh', 'ppt-compat', 'office-fix'):
        (inputs/group).symlink_to(FIXTURES/group, target_is_directory=True)
    return inputs


def fixture_dir(group):
    return layout()/group


if __name__ == '__main__':
    # Reproduce the documented checks with the same layout as the harness.
    import subprocess
    import sys

    script, *args = sys.argv[1:]
    if script not in {'entry/p.py', 'entry/x.py', 'entry/d.py', 'entry/geometry.py',
                      'heritage/foundation.py', 'heritage/semantics.py', 'heritage/verify.sh',
                      'rebuild-next/wasm_review.py', 'rebuild-next/browser.py',
                      'rebuild-next/viewer_review.mjs'}:
        sys.exit('unknown fixed check')
    path = layout()/script
    command = {'.sh': ['sh'], '.mjs': ['node'], '.py': [sys.executable, '-B']}[path.suffix]
    subprocess.run([*command, path, *args], cwd=layout().parent, check=True)
