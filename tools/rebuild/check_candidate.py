"""Candidate-only gate. No deployment and no user documents."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_timing import measure
from fixture_layout import fixture_dir
from release_baseline import check_xsd, digest, ensure, module_identity
import verify

ROOT = Path(__file__).resolve().parents[2]
RC = ROOT/'tests/fixtures/rc0'
SITE = ROOT/'target/rebuild-next/site'
CARGO = ROOT/'target/rebuild-vertical'
MANIFEST = 'src/rebuild/Cargo.toml'
REVISION = '6c1a7f9cac8d3ca0a1713dcfbcb59de2a82bb3aa'
PIN = ROOT/'tests/rebuild/inputs.json'
PY = [sys.executable, '-B']


def validate_pins():
    pins = json.loads(PIN.read_text())
    ensure(len(pins) >= 20 and 'tests/fixtures/rc0/controls.json' in pins, 'missing pins')
    for path, expected in pins.items():
        ensure(digest(ROOT/path) == expected, 'unreviewed input '+path)
    return digest(PIN)


TIMINGS = None
SERIAL = False


def pair(left, right):
    """Only for independent outputs. Join both workers before any consumer runs."""
    if SERIAL:
        return left(), right()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(left)
        second = pool.submit(right)
    # Observe both failures, preserving the original type for a single failure.
    errors = [f.exception() for f in (first, second) if f.exception() is not None]
    if len(errors) == 2:
        raise BaseExceptionGroup("independent checks failed", errors)
    return first.result(), second.result()


def invoke(*command, capture=False):
    with measure(TIMINGS, command):
        return subprocess.run(command, cwd=ROOT, check=True,
                              stdout=subprocess.PIPE if capture else None).stdout


def schemas(work):
    configured = os.environ.get('MIRUPLEX_XSD_ROOT')
    if configured:
        folder = Path(configured).resolve()
    elif os.environ.get('GITHUB_ACTIONS') == 'true':
        # Read only the pinned Git objects. Never execute a downloaded checkout.
        repo = work/'schema.git'
        invoke('git', 'init', '-q', '--bare', repo)
        git = ['git', '--git-dir', repo]
        invoke(*git, 'fetch', '-q', '--depth=1', '--no-tags',
               'https://github.com/QtExcel/ecma-376-5th.git', REVISION)
        folder = work/'xsd'
        for name in json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text()):
            out = folder/name
            ensure(out.resolve().is_relative_to(folder), 'schema path')
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(invoke(*git, 'show', f'{REVISION}:ECMA-376/{name}', capture=True))
    else:
        folder = Path('/workspace/scratch/ecma/ECMA-376')
    check_xsd(folder)
    return folder


def native(xsd, work):
    prior = fixture_dir('rebuild-next')
    # The immutable R0 verifier pins its historical build. This gate always builds
    # the candidate and independently checks current observations against contracts.
    cargo = ['--manifest-path', MANIFEST, '--target-dir', CARGO, '--locked', '--offline']
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        invoke('cargo', 'fetch', '--manifest-path', MANIFEST, '--locked')
    invoke('cargo', 'fmt', '--manifest-path', MANIFEST, '--check')
    invoke('cargo', 'test', *cargo, '--all-targets')
    invoke('cargo', 'clippy', *cargo, '--all-targets', '--', '-D', 'warnings')
    invoke('cargo', 'build', *cargo, '--lib', '--example', 'inspect', '--example', 'probe')
    invoke(*PY, 'tools/rebuild/verify.py')
    invoke(*PY, prior/'package_checks.py')
    for name in ['structure_types', 'mce-check']:
        invoke('rustc', '--edition=2021', '-L', f'dependency={CARGO}/debug/deps',
               '--extern', f'rebuild_xml={CARGO}/debug/librebuild_xml.rlib', prior/(name+'.rs'),
               '-o', work/name)
        invoke(work/name)
    ensure(invoke(*PY, 'tools/rebuild/schema.py', xsd, capture=True)
           == (ROOT/'src/rebuild/src/schema.rs').read_bytes(), 'generated schema drift')
    invoke(*PY, prior/'structure_checks.py', CARGO/'debug/examples/inspect', xsd)
    for name, args in [('foundation',[xsd]),('previous',[]),('semantics',[]),('outputs',[xsd])]:
        invoke(*PY, fixture_dir('heritage')/(name+'.py'), *args)
    invoke(*PY, prior/'layout_checks.py')


def site_manifest():
    actual = {p.name:digest(p) for p in SITE.iterdir() if p.is_file() and not p.is_symlink()}
    ensure(set(actual)=={'view.js','worker.js','wasm.wasm','index.html'}
           and len(list(SITE.iterdir()))==4, 'unexpected isolated site assets')
    return actual


def check_output(build, assets, browser):
    ensure(build==assets['wasm.wasm']==browser['wasm'], 'candidate WASM mismatch')
    for name, total, displayed in [('vertical', 34, 18), ('inheritance', 70, 44)]:
        group = browser['groups'][name]
        ensure((group['total'], group['displayed']) == (total, displayed)
               and group['responses'] > 0, 'browser incomplete')


def controls(xsd):
    (ROOT/'target/rc0').mkdir(parents=True, exist_ok=True)
    for name in ['controls', 'truth']:
        args = [xsd] if name=='controls' else []
        data = json.loads(invoke(*PY, fixture_dir('rc0')/(name+'.py'), *args, capture=True))
        ensure(data==json.loads((RC/(name+'.json')).read_text()), name+' expectations changed')


def reading(build, work):
    folder = ROOT/'target/rc2'
    for name in ('load', 'limits'):
        saved = folder/(name+'.json')
        if saved.exists():
            saved.rename(work/saved.name)
        invoke(*PY, 'tests/rebuild/'+name+'.py')
        ensure(saved.is_file() and not saved.is_symlink(), 'missing '+name+' controls')
    data = json.loads((folder/'load.json').read_bytes())
    ensure(data['loader']==digest(CARGO/'debug/examples/load')
           and [data[k] for k in ('early','compact','mce','selected','negative','recovered')]
           == [3,6,6,2,83,83] and len(data['measurements'])==193, 'incomplete read controls')
    limits = json.loads((folder/'limits.json').read_bytes())
    ensure(limits['wasm']==build and len(limits['cases'])==22 and
           limits['summary']==dict(strict=14,rejected=7,cancelled=1,exited=22),
           'incomplete WASM read controls')
    return {p:digest(folder/(p+'.json')) for p in ('load','limits')}


def correlate(measurements, documents):
    for key, observation in documents.items():
        source = measurements[key]
        commands = source['commands']
        rows = observation['observed']['rows']
        ensure(source['sha256']==observation['sha256'] and source['drawing']=='ok'
               and len(rows)==len(commands)>0, 'document mismatch '+key)
        for cmd,row in zip(commands,rows):
            ensure(cmd['order']==row['order'] and cmd['text']==row['text'] and
                   row['fill']==('#'+cmd['fill'] if cmd['fill'] else 'none'), 'command mismatch '+key)
            for prop,target in [('bounds','box'),('clip','frame')]:
                ensure(len(cmd[prop])==len(row[target])==4 and
                       all(abs(a-b)<=.5 for a,b in zip(cmd[prop],row[target])), 'box mismatch '+key)


def screen_controls(build, work):
    folder = ROOT/'target/rc3'
    folder.mkdir(exist_ok=True)
    invoke('node', 'tests/rebuild/requests.mjs')
    reports = {}
    for name in ('origins','screen','recovery'):
        file = folder/(name+'.json')
        if file.exists():
            file.rename(work/file.name)
        if name=='screen' and (folder/'screen').exists():
            (folder/'screen').rename(work/'previous-screens')
        invoke(*PY, 'tests/rebuild/'+name+'.py')
        ensure(file.is_file() and not file.is_symlink(), 'missing '+name)
        reports[name] = json.loads(file.read_bytes())
    origins, screen, recovery = (reports[k] for k in ('origins','screen','recovery'))
    ensure(origins['loader']==digest(CARGO/'debug/examples/load') and
           [origins[k] for k in ('controls','reversed','layouts','rejected')]==[9,9,11,2]
           and len(origins['measurements'])==31, 'missing origins')
    ensure(screen['wasm']==recovery['wasm']==build and
           screen['requests']['responses']==189 and screen['requests']['blocked']==0 and
           recovery['responses']==14 and recovery['blocked']==0 and not recovery['leaked'],
           'wrong read/display proof')
    ensure(len(screen['documents'])==9 and len(screen['timing'])==3 and
           all(len(item[k]['ms'])==30 for item in screen['timing'].values() for k in ('first','repeat')),
           'missing performance observations')
    for group,n in [('early',5),('compact',10)]:
        ensure(all(screen[group][k]==n for k in 'NDSVQ'), 'missing screen observations')
    correlate(origins['measurements'], screen['documents'])
    for row in screen['documents'].values():
        ensure(digest(folder/'screen'/row['png'])==row['pngSha256'], 'replaced screenshot')
    return {name:digest(folder/(name+'.json')) for name in reports}


def validate_formats():
    pin = ROOT/'tests/rebuild/format-pins.json'
    expected = json.loads(pin.read_bytes())
    paths = {f'tests/fixtures/entry/{name}.{suffix}' for name in ('p','x','d','geometry')
             for suffix in ('py','md','json')}
    ensure(set(expected)==paths|{'tests/fixtures/entry/pins.sha256'}, 'missing entry controls')
    for path,sha in expected.items():
        ensure(digest(ROOT/path)==sha, 'entry control changed '+path)
    return digest(pin)


def format_results(folder, build):
    native = json.loads((folder/'native.json').read_bytes())
    ui = json.loads((folder/'screen.json').read_bytes())
    ensure(native['binary']==digest(CARGO/'debug/examples/office') and ui['wasm']==build,
           'format executable mismatch')
    ensure(len(native['colors'])==18 and len(native['slides'])==48 and len(native['boundaries'])==26,
           'missing boundary controls')
    docs = native['documents'] | native['extra']
    ensure(len(docs)==157 and docs.keys()==ui['documents'].keys(), 'format document identity')
    ids, shots = set(),set()
    for key,doc in docs.items():
        row = ui['documents'][key]
        ensure(doc['sha256']==row['sha256'] and doc['status']==row['status'] and row['pages']
               and all(page['state']['load']==doc['load'] for page in row['pages']),key)
        seen = set()
        for page in row['pages']:
            for element in page['elements']:
                uid = element['id']
                ensure(element['Q'] and uid not in ids, 'missing or duplicated element '+uid)
                ids.add(uid)
                seen.add(uid)
        if key in native['documents']:
            expected = set(doc.get('origins',{}))
            empty = {uid for uid in expected if uid.endswith('/space/word/document.xml/p2')}
            ensure(seen==expected-empty, 'wrong source '+key)
        for page in row['pages']+([row['recovery']] if 'recovery' in row else []):
            name = page['png']
            ensure(Path(name).name==name and name not in shots and
                   digest(folder/'screen'/name)==page['pngSha256'], 'wrong screenshot '+key)
            shots.add(name)
    ensure(len(shots)==ui['network']['responses']==276 and not ui['network']['blocked'] and
           len(ids)==193, 'incomplete screen proof')
    for group,n,accepted in [('P1',64,18),('X1',70,28),('D1',46,38)]:
        row=ui['groups'][group]
        ensure(all(row[k]==n for k in 'NDSVQ') and row['loads']['strict']==accepted and
               all(ui['profiles'][group+'/'+name]['N']==n//2 for name in ('Strict','Transitional')),
               'incomplete '+group)
    return {name:digest(folder/(name+'.json')) for name in ('native','screen')}


def format_and_rich_controls(xsd, build, work):
    pins = validate_formats()
    for name in ('p','x','d'):
        base = ROOT/'tests/fixtures/entry'
        ensure(invoke(*PY,fixture_dir('entry')/(name+'.py'),xsd,capture=True)==(base/(name+'.json')).read_bytes(),
               'control generation changed '+name)
    folder = ROOT/'target/pxd'
    folder.mkdir(parents=True,exist_ok=True)
    for name in ('native.json','screen.json','screen'):
        path=folder/name
        ensure(not path.is_symlink(),'redirected format proof')
        if path.exists():
            path.rename(work/('pxd-'+name))
    invoke(*PY, 'tests/rebuild/formats.py')

    # formats.py builds the native office reader needed by both branches.
    def screen():
        invoke(*PY, 'tests/rebuild/format_screen.py')
        result = format_results(folder,build)
        ensure(validate_formats()==pins,'inputs changed during format checks')
        return dict(result,pins=pins)

    return pair(screen, lambda: rich_controls(build, work))


def rich_results(folder, build):
    truth = RC/'truth.json'
    refs = {d['id']:d for d in json.loads(truth.read_bytes())}
    native = json.loads((folder/'native.json').read_bytes())
    ui = json.loads((folder/'screen.json').read_bytes())
    ensure(native['binary']==digest(CARGO/'debug/examples/office') and ui['wasm']==build
           and native['truth']==ui['truth']==digest(truth),'different rich input or executable')
    duplicates = {'quarter/sample.docx','quarter/variant.docx'}
    ensure(len(refs)==10 and refs.keys()==native['documents'].keys()==ui['documents'].keys()
           and duplicates==native['distinct'].keys()==ui['distinct'].keys(),'rich document identity')
    for suite,minimum in [('boundaries',19),('slides',32),('excel',32),('word',29)]:
        ensure(len(native['checks'][suite])>=minimum,'missing rich controls '+suite)
    shots = set()
    def correlate(key,row,doc,expected):
        ensure(row['sha256']==doc['sha256'] and row['load']==
               ('strict' if doc['status']=='strict' else 'rejected') and
               (row['load']=='rejected')==('recovery' in row), 'rich status '+key)
        pages = row['pages']
        seen = []
        for page in pages:
            ensure(page['state']['load']==row['load'] and all(e['D'] for e in page['elements']),key)
            seen.extend(e['id'] for e in page['elements'])
        ensure(seen==list(expected) and set(doc['origins'])==set(expected),'rich source order '+key)
        for page in pages+([row['recovery']] if 'recovery' in row else []):
            name = page['png']
            ensure(Path(name).name==name and name not in shots and
                   digest(folder/'screen'/name)==page['pngSha256'],'rich screenshot '+key)
            shots.add(name)
    for key,ref in refs.items():
        doc = native['documents'][key]
        ensure(ref['sha256']==doc['sha256'],key)
        if key in duplicates:
            ensure(doc['status']=='invalid' and doc['missing']==ref['N']==69,key)
            other = native['distinct'][key]
            ensure(other['sha256']!=doc['sha256'] and len(other['mixedRuns'])==2,key)
            correlate(key,ui['distinct'][key],other,ref['visible'])
        correlate(key,ui['documents'][key],doc,{} if key in duplicates else ref['visible'])
    correlate('bad-filter',ui['controls']['bad-filter'],
              dict(sha256=native['badFilter'],status='invalid',origins={}),{})
    ensure(len(shots)==ui['network']['responses']==24 and not ui['network']['blocked'] and
           ui['total']['loads']=={'strict':6,'rejected':4},'incomplete rich proof')
    for row,n,d in [(ui['total'],577,439),(ui['comparison'],138,138),
                    (ui['groups']['word'],154,16),(ui['groups']['excel'],407,407),
                    (ui['groups']['pptx'],16,16)]:
        ensure(row['N']==n and row['D']==d and row['F'] is None and row['Q'] is None,'rich denominator')
    return {name:digest(folder/(name+'.json')) for name in ('native','screen')}


def rich_controls(build,work):
    ensure(invoke(*PY,RC/'truth.py',capture=True)==(RC/'truth.json').read_bytes(),'RC0 source drift')
    folder = ROOT/'target/rich'
    folder.mkdir(parents=True,exist_ok=True)
    for name in ('native.json','screen.json','screen'):
        path = folder/name
        ensure(not path.is_symlink(),'redirected rich proof')
        if path.exists():
            path.rename(work/('rich-'+name))
    invoke(*PY,'tests/rebuild/rich.py')
    invoke(*PY,'tests/rebuild/rich_screen.py')
    return rich_results(folder,build)


def advance_controls(build, work):
    """Bind the source reference, browser controls and quantitative comparison to one build."""
    e = ROOT/'tests/fixtures/advance'
    pins = dict(line.split('  ')[::-1] for line in (e/'pre.sha256').read_text().splitlines())
    ensure(set(pins)=={'evidence/advance/'+f for f in (
        'protocol.md','reference.json','before/observations.json')}
        and all(digest(e/Path(k).relative_to("evidence/advance"))==v for k,v in pins.items()),'changed baseline')
    controls = dict(line.split('  ')[::-1] for line in (e/'control.sha256').read_text().splitlines())
    ensure(set(controls)=={'evidence/advance/'+f+'.json' for f in (
        'old-native','slide-before','excel-before','before-controls/observations')}
        and all(digest(e/Path(k).relative_to("evidence/advance"))==v for k,v in controls.items()),'changed baseline controls')
    ensure(invoke(*PY,e/'reference.py',capture=True)==(e/'reference.json').read_bytes(),'reference differs')
    folder = ROOT/'target/advance'
    folder.mkdir(parents=True,exist_ok=True)
    limits = {'word':(55,19,19),'slides':(23,23,14),'excel':(21,21,18)}
    files = [f for name in limits for f in (name,name+'.json')]+['current','fidelity.json']
    for name in files:
        path = folder/name
        ensure(not path.is_symlink(),'redirected advance proof')
        if path.exists():
            path.rename(work/('advance-'+name))
    result = {}
    browsers = set()
    for name,(checks,requests,pages) in limits.items():
        invoke(*PY,'tests/rebuild/advance_'+name+'.py')
        path = folder/(name+'.json')
        data = json.loads(path.read_bytes())
        browsers.add(data['browser'])
        ensure(data['wasm']==build and data['binary']==digest(CARGO/'debug/examples/office')
               and data['truth']==digest(RC/'truth.json') and len(data['checks'])>=checks
               and data['network']['responses']>=requests and data['network']['blocked']==0,name+' controls')
        if name=='word':
            shots = [p for d in data['documents'].values() for p in d['pages']]+list(data['samples'].values())
            ensure(set(data['documents'])=={'quarter/sample.docx','quarter/variant.docx'},name)
        else:
            shots = data['pages']
        names = set()
        for row in shots:
            image = folder/name/Path(row['png']).name
            ensure(image.suffix=='.png' and not image.is_symlink() and digest(image)==row['pngSha256'],name)
            names.add(image)
        ensure(len(names)==len(shots)>=pages and names==set((folder/name).glob('*.png')),name+' PNG count')
        result[name] = digest(path)
    invoke(*PY,'tests/rebuild/advance_observe.py')
    for tag,dirname in [('before',e/'before'),('current',folder/'current')]:
        path = dirname/'observations.json'
        data = json.loads(path.read_bytes())
        if tag=='current':
            ensure(data['assets']['wasm.wasm']==build and browsers=={data['browser']},tag+' build')
        ensure(data['requests']==len(data['pages'])==6,tag+' observations')
        for label,row in data['pages'].items():
            if tag=='before' and label=='narrow.xlsx-1':
                continue
            ensure(digest(dirname/(label+'.png'))==row['screenshot'],label+' screenshot')
        result[tag] = digest(path)
    invoke(*PY,'tests/rebuild/advance_fidelity.py')
    result['fidelity'] = digest(folder/'fidelity.json')
    return result


def wordflow_results(folder, build):
    path = folder/'result.json'
    data = json.loads(path.read_bytes())
    ui = json.loads((ROOT/'target/rich/screen.json').read_bytes())
    source = ROOT/'tests/fixtures/advance-office/source.json'
    docs = data['documents']
    refs = json.loads(source.read_bytes())
    ensure(data['wasm']==build==ui['wasm'] and data['browser']==ui['browser']
           and data['binary']==digest(CARGO/'debug/examples/office')
           and data['truth']==digest(RC/'truth.json') and data['source']==digest(source)
           and data['network']=={'responses':27,'blocked':0},'wordflow run identity')
    ensure(len(docs)==len(refs)==3,'report originals')
    for ext,expected in {'docx':63,'xlsx':490,'pptx':54}.items():
        ref = refs[ext]
        doc = docs[ref['file']]
        ensure(doc['load']=='strict' and doc['sha256']==ref['sha256']
               and sum(len(p['elements']) for p in doc['pages'])==expected,ext+' report identity')
        for page,rows in zip(doc['pages'],ref['pages'],strict=True):
            ensure([row['id'] for row in page['elements'] if row['D']]==[row[0] for row in rows]
                   and page['selectionAndAX'] and not page['compressed'],ext+' report display')
    ensure(sum(p['bodyCount'] for p in docs[refs['docx']['file']]['pages'])==34,'report body')
    checks = data['checks']
    stops = {'longword'}
    ensure(set(checks)==stops|set(('plan overflow zero center right opening closing cluster english '
           'apostrophe decimal thousands three-lines exact recovery').split()),'wordflow probes')
    for key,doc in checks.items():
        ensure(doc['load']=='strict' and doc['result']==('viewer:invalid' if key in stops else 'ok')
               and len(doc['pages'])==(2 if key in ('plan','overflow') else 1),key)
    a,b = checks['overflow']['pages']
    ensure([p['state']['fragment'] for p in (a,b)]==[1,2]
           and all(p['state']['fragments']==2 and p['position']==1 and p['selectionAndAX'] for p in (a,b))
           and [v['id'] for p in (a,b) for v in p['elements']]==[f'1/body/p{n}' for n in range(1,10)]
           and len(b['elements'])==1,'one twip automatic page')
    for a,b in zip(checks['plan']['pages'],ui['documents']['examples/plan.docx']['pages'],strict=True):
        ensure(a['pngSha256']==b['pngSha256'],'plan confirmation')
    names = set()
    for group in (checks,docs):
        for doc in group.values():
            for page in doc['pages']:
                name = page['png']
                png = folder/'screen'/name
                ensure(Path(name).name==name and name not in names and not png.is_symlink()
                       and digest(png)==page['pngSha256'],'wordflow evidence')
                names.add(name)
    ensure(len(names)==27 and names=={p.name for p in (folder/'screen').glob('*.png')},'wordflow captures')
    return digest(path)


def wordflow_controls(build,work):
    folder = ROOT/'target/wordflow'
    folder.mkdir(parents=True,exist_ok=True)
    for name in ('result.json','screen'):
        path = folder/name
        ensure(not path.is_symlink(),'redirected wordflow evidence')
        if path.exists():
            path.rename(work/('wordflow-'+name))
    invoke(*PY,'tests/rebuild/wordflow.py')
    return wordflow_results(folder,build)


def pagination_results(folder, build):
    path = folder/'result.json'
    data = json.loads(path.read_bytes())
    original = ROOT/'tests/fixtures/wordflow/report/Miruplex-Wordflow.docx'
    ensure(data['source']==digest(original) and data['binary']==digest(CARGO/'debug/examples/office')
           and data['wasm']==build and data['network']=={'responses':28,'blocked':0},'pagination build')
    checks = data['checks']
    sizes = dict(original=2, widow=3, off=3, keepLines=4, keepNext=3, loose=3, table=3, many=3)
    ensure(set(checks)==set(sizes) and checks['original']['sha256']==data['source']
           and checks['widow']['sha256']==digest(folder/'Miruplex-Pagination.docx')
           and checks['widow']['navigation']==['back','out-of-range rejected','first','next'],
           'pagination controls')
    names=set()
    for key,count in sizes.items():
        pages=checks[key]['pages']
        ensure([(p['position'],p['fragment'],p['fragments']) for p in pages]==
               [(1,n,count-1) for n in range(1,count)]+[(2,1,1)],key+' physical page sequence')
        for page in pages:
            name=page['png']
            image=folder/'screen'/name
            ensure(Path(name).name==name and name not in names and image.suffix=='.png' and
                   not image.is_symlink() and page['selectionAndAX'] and page['actualFonts']
                   and all(e['D'] for e in page['elements']) and digest(image)==page['pngSha256'],
                   key+' pagination image')
            names.add(name)
    ensure(len(names)==24 and names=={p.name for p in (folder/'screen').iterdir()},'page captures')
    for key,expected in [('widow',[35,2]),('off',[36,1])]:
        ensure([len(e['lines']) for pg in checks[key]['pages'][:-1] for e in pg['elements']
                if e['order']==4]==expected,'widow control')
    shots=folder/'ui/shots'
    summary=shots/'candidate.json'
    ui=json.loads(summary.read_bytes())
    ensure(ui['browser']==data['browser'] and set(ui['screens'])=={'390','1100'},'paging UI browser')
    for width,records in ui['screens'].items():
        ensure(len(records)==11 and all('auto-'+str(n) in records for n in (1,2,3))
               and all(name.isascii() and name.replace('-','').isalnum() and
                       digest(shots/f'candidate-{width}-{name}.png')==value for name,value in records.items()),
               'paging UI checks')
    return digest(path),digest(summary)


def pagination_controls(build,work):
    folder=ROOT/'target/paginate'
    folder.mkdir(exist_ok=True)
    for name in ['screen','result.json','Miruplex-Pagination.docx','ui']:
        path=folder/name
        ensure(not path.is_symlink(),'redirected pagination evidence')
        if path.exists():
            path.rename(work/('paginate-'+name))
    invoke(*PY,'tests/rebuild/paginate.py')
    invoke(*PY,'tests/rebuild/paginate_ui.py')
    return pagination_results(folder,build)


def extension_controls():
    # A13 builds isolated readers. The second branch reads the existing candidate.
    def measurement_and_images():
        invoke(*PY, 'tools/rebuild/measure_office.py', '--task', 'A13')
        invoke(*PY, 'tests/rebuild/a5.py')
        invoke(*PY, 'tests/rebuild/image_controls.py', CARGO/'debug/examples/office')
        invoke(*PY, 'tests/rebuild/images.py')

    def formats_and_compatibility():
        for name in ('e5', 'a18_2_browser', 'a17_1_browser', 'a17_3_browser',
                     'a18_3_browser', 'a18_1_browser', 'a18_4_browser', 'a17_2_browser', 'a2', 'a4', 'a6', 'a21', 'a22', 'a29'):
            invoke(*PY, f'tests/rebuild/{name}.py')

    pair(measurement_and_images, formats_and_compatibility)


def flow_and_pagination(build, work):
    # paginate_ui reads the wordflow report as well as the format screen report.
    flow = wordflow_controls(build, work)
    return flow, *pagination_controls(build, work)


def verify_candidate(proof, work):
    import a19
    (ROOT/'target/a19/result.json').unlink(missing_ok=True)
    module_identity(Path(verify.__file__))
    before = validate_pins()
    xsd = schemas(work)
    (ROOT/'target/heritage').mkdir(exist_ok=True)
    invoke(*PY, 'tests/rebuild/test_candidate.py')
    native(xsd, work)
    # No build may inherit a successful previous site's files or browser stamp.
    ticket = SITE.parent/'candidate-browser.json'
    if ticket.exists():
        ticket.rename(work/'previous.json')
    if SITE.exists():
        ensure(SITE.resolve()==SITE, 'symlinked site')
        SITE.rename(work/'previous-site')
    invoke('sh', 'tools/rebuild/build.sh')
    build = digest(CARGO/'wasm32-unknown-unknown/release/examples/wasm.wasm')
    assets = site_manifest()
    ensure(build==assets['wasm.wasm'], 'stale build')
    controls(xsd)
    invoke(*PY, fixture_dir('rebuild-next')/'wasm_review.py')
    invoke('node', fixture_dir('rebuild-next')/'viewer_review.mjs')
    for path in (SITE.parent/'browser.json', ROOT/'target/heritage/display.json'):
        if path.exists():
            path.rename(work/path.name)
    invoke(*PY, 'tests/rebuild/candidate_browser.py')
    invoke(*PY, 'tests/rebuild/e1.py')
    invoke(*PY, 'tests/rebuild/e6.py')
    reports = reading(build, work)
    display = screen_controls(build, work)
    formats, rich = format_and_rich_controls(xsd, build, work)
    invoke(*PY, 'tests/rebuild/test_word_rules.py')
    invoke(*PY, 'tools/rebuild/word_rules.py', '--xsd', xsd/'OfficeOpenXML-XMLSchema-Transitional/wml.xsd')
    invoke(*PY, 'tests/rebuild/a10.py', work/'a10-word')
    invoke(*PY, 'tests/rebuild/test_zip_budget.py')
    invoke(*PY, 'tests/rebuild/a20.py')
    invoke(*PY, 'tests/rebuild/a20_browser.py')
    invoke(*PY, 'tests/rebuild/test_load_summary.py')
    invoke(*PY, 'tests/rebuild/test_audit_stops.py')
    invoke(*PY, 'tests/rebuild/test_a8_scan.py')
    invoke(*PY, '-m', 'unittest', 'discover', '-s', 'tests/rebuild', '-p', 'test_measure_*.py')
    for control in ('a24','a24_style','a24_chart'):
        invoke(*PY, f'tests/rebuild/{control}.py')
    invoke('node', 'tests/rebuild/a24_web.mjs')
    prior_screens = a19.folders()
    invoke(*PY, 'tests/rebuild/a24_browser.py')
    invoke(*PY, "tests/rebuild/a23.py")
    invoke(*PY, "tests/rebuild/a28.py")
    invoke(*PY, "tests/rebuild/a289.py")
    invoke(*PY, "tests/rebuild/a2810.py")
    invoke(*PY, "tests/rebuild/a2811.py")
    invoke(*PY, "tests/rebuild/a2812.py")
    invoke(*PY, "tests/rebuild/a2813.py")
    invoke(*PY, "tests/rebuild/a2814.py")
    invoke(*PY, "tests/rebuild/a2815.py")
    invoke(*PY, "tests/rebuild/a2816.py")
    invoke(*PY, "tests/rebuild/a2826.py")
    invoke(*PY, "tests/rebuild/a2826_browser.py")
    invoke(*PY, "tests/rebuild/a2827.py")
    invoke(*PY, "tests/rebuild/a2827_browser.py")
    invoke(*PY, "tests/rebuild/a28_background.py")
    invoke(*PY, "tests/rebuild/a28_background_browser.py")
    invoke(*PY, "tests/rebuild/a28_stream.py")
    invoke(*PY, "tests/rebuild/a28_foreground_text.py")
    invoke(*PY, "tests/rebuild/a28_overlay.py")
    invoke(*PY, "tests/rebuild/a28_stream_browser.py")
    invoke(*PY, "tests/rebuild/a28_fg_browser.py")
    invoke(*PY, "tests/rebuild/a2824.py")
    invoke(*PY, "tests/rebuild/a2824_browser.py")
    invoke(*PY, "tests/rebuild/a2825.py")
    invoke(*PY, "tests/rebuild/a2825_browser.py")
    invoke(*PY, "tests/rebuild/a28_browser.py")
    extension_controls()
    advance, (wordflow, paginate, ui) = pair(
        lambda: advance_controls(build, work), lambda: flow_and_pagination(build, work))
    browser = json.loads(ticket.read_text())
    check_output(build, assets, browser)
    for group, path in [('vertical', SITE.parent/'browser.json'),
                        ('inheritance', ROOT/'target/heritage/display.json')]:
        ensure(browser['groups'][group]['sha256']==digest(path), 'browser results changed')
    ensure(assets==site_manifest() and before==validate_pins(), 'inputs changed during run')
    check_xsd(xsd)
    result = dict(status='pass', proof=str(proof), wasm=build, assets=assets, pins=before,
                  groups=[34,70], reading=reports, display=display, formats=formats, rich=rich, advance=advance, wordflow=wordflow, paginate=paginate, paginationUI=ui, browser=browser, xsd=47)
    a19.finish(prior_screens,build)
    proof.write_text(json.dumps(result, indent=2)+'\n')
    print('rebuild passed',build, 'XSD 47, browser 34 + 70')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--proof', required=True, type=Path)
    target = parser.parse_args().proof.resolve()
    ensure(not target.exists() and target.parent.is_dir(), 'proof must be fresh')
    SERIAL = os.environ.get('MIRUPLEX_REBUILD_SERIAL') == '1'
    TIMINGS = target.with_suffix('.timings.jsonl')
    TIMINGS.touch(exist_ok=False)
    with TemporaryDirectory(dir=target.parent) as folder:
        verify_candidate(target, Path(folder))
