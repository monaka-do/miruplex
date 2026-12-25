"""A28-17. Offline product-adoption experiment. No input or mode for user files."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from io import BytesIO
from zipfile import ZipFile

import a28_raster_probe as host

ROOT = host.ROOT
HERE = Path(__file__).resolve().parent


def libraries():
    flags = '-C link-arg=--max-memory=67108864'
    cmd = ['cargo', 'build', '--offline', '--locked', '--release', '--target',
           'wasm32-unknown-unknown', '--manifest-path', 'src/rebuild/Cargo.toml',
           '--target-dir', str(host.TARGET), '--example', 'wasm', '--message-format=json']
    result = {}
    for line in subprocess.check_output(cmd, cwd=ROOT, env=dict(os.environ, RUSTFLAGS=flags)).splitlines():
        artifact = json.loads(line)
        if artifact['reason'] == 'compiler-artifact':
            for file in artifact['filenames']:
                if file.endswith('.rlib'):
                    result[artifact['target']['name']] = Path(file)
    return result


def trial(browser_probe=None):
    libs = libraries()
    docs = host.pinned(host.inputs())
    previous = json.loads(subprocess.check_output(
        ['python', '-B', str(HERE/'a28_raster_probe.py')], cwd=ROOT, timeout=180))
    observations = {}
    with TemporaryDirectory(dir=ROOT/'target') as folder:
        tmp = Path(folder)
        subprocess.run([os.environ.get('TSC', 'node_modules/.bin/tsc'), '--target', 'es2022',
                        '--module', 'es2022', '--strict', '--lib', 'es2022,dom',
                        '--outDir', str(tmp), 'web/rebuild/view.ts'], cwd=ROOT, check=True)
        view = (tmp/'view.js').rename(tmp/'view.mjs')
        for prefix, (index, size, pin) in host.PINS.items():
            png = index == 33
            raw, = [v for k, v in docs.items() if k.startswith(prefix)]
            with ZipFile(BytesIO(raw)) as z:
                host.placements(z, png)
                entry = z.infolist()[index-1]
                host.check(entry.file_size == size)
                b = z.read(entry)
                host.admit(b, png, pin)
            part = tmp/'payload'
            part.write_bytes(b)
            module = tmp/'trial.wasm'
            subprocess.run([
                'rustc', '--edition=2021', '--target', 'wasm32-unknown-unknown', '-O',
                '--crate-type=cdylib', '-C', 'link-arg=--max-memory=67108864',
                '-L', f'dependency={libs["png"].parent}', '--extern', f'png={libs["png"]}',
                '--extern', f'jpeg_decoder={libs["jpeg_decoder"]}',
                str(HERE/'a2817.rs'), '-o', str(module),
            ], check=True, env=dict(os.environ, A28_PINNED_PART=str(part)))
            metrics = json.loads(subprocess.check_output([
                'node', str(HERE/'a2817.mjs'), str(module), str(view), 'png' if png else 'jpeg'
            ], timeout=60))
            for mode, record in metrics['observations'].items():
                name = {'1':'background', '2':'photo', '3':'squares'}[mode]
                host.check(record['hash'] == previous[name]['rgb_sha256'])
            if browser_probe is not None:
                metrics["canvas"] = browser_probe(module, metrics["observations"])
            observations[prefix] = metrics
    print(json.dumps(observations, indent=2))


if __name__ == '__main__':
    trial()
