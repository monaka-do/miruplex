"""Print a V1 capture manifest for one isolated run, without copying its data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def inventory(root, folder):
    if (folder.resolve() != folder or not folder.is_relative_to(root/'target')
            or folder == root/'target' or not folder.is_dir()):
        raise ValueError('select a run directory under target/')
    files = {}
    for path in sorted(folder.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'unexpected link: {path}')
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f'unexpected output: {path}')
        with path.open('rb') as data:
            digest = hashlib.sha256()
            for block in iter(lambda: data.read(1024 * 1024), b''):
                digest.update(block)
        files[path.relative_to(folder).as_posix()] = digest.hexdigest()
    if not files:
        raise ValueError('no outputs')
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--command', required=True)
    parser.add_argument('--viewport', required=True, action='append', help='WIDTHxHEIGHT@DPR')
    args = parser.parse_args()
    folder = ROOT/args.folder
    hashes = inventory(ROOT, folder)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as api:
        with api.chromium.launch(executable_path=os.getenv('CHROME_BIN')) as browser:
            version = browser.version
    fonts = subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines()
    fingerprint = hashlib.sha256(b'\n'.join(sorted(fonts)) + b'\n').hexdigest()

    def git(*argv):
        return subprocess.check_output(['git', *argv], cwd=ROOT, text=True).strip()

    print(json.dumps(dict(commit=git('rev-parse', 'HEAD'), dirty=bool(git('status', '--porcelain')),
                          command=args.command, chromium=version, fonts_sha256=fingerprint,
                          viewports=args.viewport, output=folder.relative_to(ROOT).as_posix(),
                          sha256=hashes), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
