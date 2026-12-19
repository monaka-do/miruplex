"""Check each modified build against the unchanged Word browser suites."""
from pathlib import Path
import subprocess
import sys
import shutil

from mutations import D, VARIANTS

for n in VARIANTS:
    site = D/str(n)
    for asset in Path('target/word/site').iterdir():
        if asset.name != 'word.wasm':
            shutil.copyfile(asset, site/asset.name)
    code = """
import sys
from pathlib import Path
sys.path.insert(0, "tests/word")
import build
build.SITE = Path(sys.argv.pop(1))
build.OUT = build.SITE.parent / (build.SITE.name + "-out")
build.OUT.mkdir(exist_ok=True)
import check, preflight
sys.path.insert(0, 'tools')
from word_contract import check_results
import json
check.check()
assert preflight.main() == 0
check_results(json.loads(Path(sys.argv[2]).read_text()))
"""
    with (D/f"{n}.browser.log").open("w") as out:
        subprocess.run([sys.executable, "-c", code, str(site), "--report", str(D/f"{n}.observed.json")],
                       stdout=out, stderr=subprocess.STDOUT, check=True, timeout=120)
    print(n, "control passed", flush=True)
