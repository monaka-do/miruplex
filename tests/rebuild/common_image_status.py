"""Isolated exit-code controls for the synthetic supervisor. No external inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys

# Substitute fixed, tiny children at the build boundary only. The real monitor
# must discard even a success-looking output when the child exits abnormally.
CASES = (
    ('partial', 'probe', 'print(\'{"worker":1,"wasm":1}\');raise SystemExit(7)', 1, {'exit': 7}),
    ('signal', 'probe', 'import os;os.kill(os.getpid(),9)', 1, {'exit': -9}),
    ('held', 'probe', 'print(\'{"worker":1,"wasm":0}\')', 2, {'worker':1,'wasm':0}),
    ('ready', 'probe', 'print(\'{"worker":1,"wasm":1}\')', 0, {'worker':1,'wasm':1}),
    ('invalid', 'probe', 'print("{}")', 1, {}),
)
if __name__ == '__main__':
    if len(sys.argv) == 2:
        import common_image as monitor
        _, kind, source, _, _ = CASES[int(sys.argv[1])]
        monitor.prepare = lambda *_: [sys.executable, '-IBS', '-c', source]
        monitor.supervise(kind, os.getppid())
    else:
        errors = []
        for index, (name, _, _, status, expected) in enumerate(CASES):
            run = subprocess.run([sys.executable, '-B', str(Path(__file__)), str(index)],
                                 stdout=subprocess.PIPE, check=False)
            if run.returncode != status or json.loads(run.stdout) != expected:
                errors.append((name, run.returncode, status))
        if errors:
            sys.exit(str(errors))
        print(len(CASES))
