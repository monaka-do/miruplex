"""R0 frozen observations and early package controls. Run from a trusted checkout only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from verify import components, ensure, fixtures, pack
import verify
from fixture_layout import fixture_dir
from inheritance import scheme, PALETTE

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'target/rc0'
EVIDENCE = ROOT / 'tests/fixtures/rc0'
WASM = ROOT / 'target/rebuild-next/site/wasm.wasm'
BASE = ROOT / 'tests/fixtures/release-plan'
EXAMPLES = ROOT / 'tests/fixtures/iso-refresh/examples'
SOURCES = {'w': 'plan.docx', 's': 'tracker.xlsx', 'p': 'meeting.pptx'}
CASES = {'w': 'implicit', 's': 'implicit', 'p': 'inherit'}
NAMESPACE = 'http://schemas.openxmlformats.org/'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def module_identity(path):
    ensure(path.resolve() == ROOT/'tools/rebuild/verify.py', 'wrong verification route')


def wasm_identity(data):
    expected = json.loads((BASE/'baseline.json').read_text())['wasm']
    ensure(sha256(data).hexdigest() == expected, 'unexpected R0 WASM')


def early(kind):
    """Retain part names, MIME table and all relationships from the synthetic originals."""
    with ZipFile(EXAMPLES/SOURCES[kind]) as z:
        entries = {name: z.read(name) for name in z.namelist()}
    key = 'Transitional/' + kind + '/' + CASES[kind]
    compact = components(key, fixtures()[key]['parts'])
    if kind == 'w':
        entries['word/document.xml'] = compact['word/document.xml']
        for name in ('styles', 'stylesWithEffects'):
            entries[f'word/{name}.xml'] = f'<w:styles xmlns:w="{NAMESPACE}wordprocessingml/2006/main"/>'
    if kind == 's':
        for name in ('xl/workbook.xml', 'xl/worksheets/sheet1.xml'):
            entries[name] = compact[name]
        ns = NAMESPACE + 'spreadsheetml/2006/main'
        entries['xl/sharedStrings.xml'] = f'<sst xmlns="{ns}" count="0" uniqueCount="0"/>'
        entries['xl/styles.xml'] = f'<styleSheet xmlns="{ns}"/>'
    if kind == 'p':
        main = 'ppt/presentation.xml'
        entries[main] = compact[main].replace('rId2','rId7')
        for name in list(entries):
            if name.startswith('ppt/slideLayouts/slideLayout'):
                entries[name] = compact['ppt/slideLayouts/slideLayout1.xml']
        entries['ppt/slides/slide1.xml'] = compact['ppt/slides/slide1.xml']
        master = 'ppt/slideMasters/slideMaster1.xml'
        original = '<p:sldLayoutId id="2147483649" r:id="rId1"/>'
        ids = ''.join(f'<p:sldLayoutId id="{2147483648+i}" r:id="rId{i}"/>' for i in range(1,12))
        entries[master] = compact[master].replace(original, ids)
        entries['ppt/theme/theme1.xml'] = scheme(NAMESPACE+'drawingml/2006/main', PALETTE)
    return {key: data if isinstance(data, bytes) else data.encode() for key,data in entries.items()}


def early_controls():
    result = {}
    for kind, source in SOURCES.items():
        files = early(kind)
        with ZipFile(EXAMPLES/source) as z:
            ensure(sorted(files) == sorted(z.namelist()), source)
            for name in files:
                if name.endswith('.rels') or name == '[Content_Types].xml':
                    ensure(files[name] == z.read(name), name)
        data = pack(files)
        (OUT/source).write_bytes(data)
        result[source] = dict(sha256=sha256(data).hexdigest(), entries=len(files),
                              size=len(data), expanded=sum(map(len,files.values())),
                              parts={k: sha256(b).hexdigest() for k,b in files.items()})
    return result


def verified_log(log):
    keys = ('verified 23 unchanged and 26 reviewed inputs', 'L1-L2 verified 34 groups',
            'ZIP verified through layout 34', '3456 cases passed', 'libxml2 ',
            'CLI matched', 'H1 OK Strict', 'H2/H3 Strict + Transitional', 'Host projections',
            'L4 checked 104', '15 ABI OK', 'Viewer mock: rejected 15',
            'Chromium synthetic ZIP: 34, displayed 18, unchanged 16',
            'Comparison: all 6 title crops pixel-identical', 'Chromium 70 displayed 44 retained 26')
    ensure('XSD originals omitted' not in log and 'FAILED' not in log, 'incomplete gate')
    for key in keys:
        ensure(key in log, 'missing '+key)


def check_xsd(folder):
    hashes = json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text())
    ensure(len(hashes)==47, 'XSD count')
    for name, expected in hashes.items():
        ensure(digest(folder/name)==expected, name)


def reject(fn, arg):
    try:
        fn(arg)
    except AssertionError:
        return
    raise AssertionError('mutation survived: '+fn.__name__)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('xsd', type=Path)
    args = cli.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    module_identity(Path(verify.__file__))
    reject(module_identity, ROOT/'tools/verify.py')
    check_xsd(args.xsd)
    path = OUT/'current.log'
    with path.open('wb') as f:
        script = fixture_dir('heritage')/'verify.sh'
        subprocess.run(['sh',script,str(args.xsd.resolve())],
                       cwd=script.parents[2],stdout=f,stderr=subprocess.STDOUT,check=True)
    log = path.read_text()
    verified_log(log)
    reject(verified_log,log.replace('H1 OK Strict',''))
    wasm_identity(WASM.read_bytes())
    reject(wasm_identity, WASM.read_bytes()+b'!')
    obs = subprocess.check_output([sys.executable,'-B',fixture_dir('release-plan')/'baseline.py'], cwd=ROOT)
    ensure(json.loads(obs)==json.loads((BASE/'baseline.json').read_text()), '13 inputs changed')
    ensure(early_controls()==json.loads((EVIDENCE/'early.json').read_text()), 'early fixture drift')
    for name, extra in [('controls', [str(args.xsd.resolve())]), ('truth', [])]:
        captured = subprocess.check_output([sys.executable,'-B',fixture_dir('rc0')/(name+'.py'), *extra], cwd=ROOT)
        ensure(json.loads(captured)==json.loads((EVIDENCE/(name+'.json')).read_text()),name+' changed')
    print('R0 OK: 47 XSD, 10+3 matched, 3 early packages, 3 mutations rejected')


if __name__ == '__main__':
    main()
