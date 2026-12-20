"""Independent controls and minimal deterministic OPC samples, no user documents."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/rebuild-next"
CARGO = ROOT / "target/rebuild-vertical"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
MIME = "application/vnd.openxmlformats-officedocument."
ROLES = {"w": "Document", "s": "Worksheet", "p": "Slide"}
MANIFEST = ROOT / 'src/rebuild/Cargo.toml'


def ensure(condition, reason):
    if not condition:
        raise AssertionError(reason)


def unique(items):
    result = {}
    for key, value in items:
        ensure(key not in result, "duplicate observation key")
        result[key] = value
    return result


def fixtures():
    data = (ROOT / "docs/rebuild/fixtures.json").read_bytes()
    ensure(hashlib.sha256(data).hexdigest() == "b5999ce991f065d52a67e8be7bb45fa4774b2a8902937b86318f1dcd860fdd0d",
           "unreviewed corpus")
    return json.loads(data, object_pairs_hook=unique)


def components(key, parts):
    profile, kind, _ = key.split('/')
    strict = profile == 'Strict'
    prefix = "http://purl.oclc.org/ooxml/" if strict else "http://schemas.openxmlformats.org/"
    def uri(name):
        return prefix + name + ('' if strict else '/2006')
    rid = uri("officeDocument") + '/relationships'
    types = {}
    files = {}

    def add(path, subtype, body):
        files[path] = body
        types[path] = MIME + subtype + '+xml'

    def rel(path, *items):
        rows = ''.join(f'<Relationship Id="rId{i}" Type="{rid}/{name}" Target="{target}"/>'
                       for i, (name, target) in enumerate(items, 1))
        files[path] = f'<Relationships xmlns="{REL}">{rows}</Relationships>'

    main = {'w':'word/document.xml','s':'xl/workbook.xml','p':'ppt/presentation.xml'}[kind]
    rel('_rels/.rels', ('officeDocument', main))
    if kind == 'w':
        add(main, 'wordprocessingml.document.main', parts[0])
    elif kind == 's':
        ns = uri('spreadsheetml') + '/main'
        add(main, 'spreadsheetml.sheet.main', f'<workbook xmlns="{ns}" xmlns:r="{rid}">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        add('xl/worksheets/sheet1.xml', 'spreadsheetml.worksheet', parts[0])
        rel('xl/_rels/workbook.xml.rels', ('worksheet','worksheets/sheet1.xml'))
    else:
        ns = uri('presentationml') + '/main'
        decl = f'xmlns:p="{ns}" xmlns:r="{rid}"'
        add(main, 'presentationml.presentation.main', f'<p:presentation {decl}>'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
            '<p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        rel('ppt/_rels/presentation.xml.rels', ('slideMaster','slideMasters/slideMaster1.xml'),
            ('slide','slides/slide1.xml'))
        add('ppt/slides/slide1.xml','presentationml.slide',parts[0])
        rel('ppt/slides/_rels/slide1.xml.rels', ('slideLayout','../slideLayouts/slideLayout1.xml'))
        add('ppt/slideLayouts/slideLayout1.xml','presentationml.slideLayout',parts[1])
        rel('ppt/slideLayouts/_rels/slideLayout1.xml.rels', ('slideMaster','../slideMasters/slideMaster1.xml'))
        add('ppt/slideMasters/slideMaster1.xml','presentationml.slideMaster', f'<p:sldMaster {decl}>'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
            '<p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
        rel('ppt/slideMasters/_rels/slideMaster1.xml.rels', ('slideLayout','../slideLayouts/slideLayout1.xml'))
    files['[Content_Types].xml'] = (f'<Types xmlns="{CT}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        + ''.join(f'<Override PartName="/{k}" ContentType="{v}"/>' for k,v in types.items()) + '</Types>')
    return files


def pack(files):
    buffer = BytesIO()
    with ZipFile(buffer,'w') as z:
        for name, body in files.items():
            z.writestr(ZipInfo(name), body, compress_type=ZIP_DEFLATED)
    return buffer.getvalue()


def build(*args):
    subprocess.run(['cargo', 'build', '--manifest-path', str(MANIFEST), '--offline', '--locked',
                    '--target-dir', str(CARGO), *args], check=True)


def inspect():
    build('--example','inspect','--example','probe')
    bins = CARGO/'debug/examples'
    def ask(argv, part):
        p = subprocess.run(argv, input=part.encode(), capture_output=True, timeout=4,check=True)
        ensure(not p.stderr and p.stdout in (b'ok\n',b'invalid\n'), "unexpected classification: "+str(p.stdout[:15]))
        return p.stdout.decode().strip()
    results = {}
    for key, case in fixtures().items():
        profile, kind, _ = key.split('/')
        outcome = {}
        for stage in ('xml','structure'):
            responses = []
            for part, role in zip(case['parts'], [ROLES[kind], 'Layout']):
                args = [bins/'probe'] if stage == 'xml' else [bins/'inspect',profile,role]
                responses.append(ask(args,part))
            ensure(responses[1:] in ([],['ok']),key)
            outcome[stage] = responses[0]
            if 'invalid' in responses:
                break
        expected = {k:v for k,v in case['expected'].items() if k in ('xml','structure')}
        ensure(outcome==expected,(key,outcome))
        results[key] = outcome
    (OUT/'structural.json').write_text(json.dumps(results,indent=2)+'\n')
    print(f'L1-L2 verified {len(results)} groups')


def package_run(data, mode='package'):
    p = subprocess.run([CARGO/'debug/examples/inspect', mode], input=data, timeout=5, capture_output=True, check=True)
    ensure(not p.stderr, 'unexpected stderr')
    return json.loads(p.stdout, object_pairs_hook=unique)


def same(a,b):
    encode = lambda x: json.dumps(x,sort_keys=True,allow_nan=False)
    return encode(a)==encode(b)


def comparison_controls():
    ensure(not same({"span":1}, {"span":True}),"bool vs integer")
    ensure(not same({"span":1}, {"span":1.0}),"decimal vs integer")
    try:
        json.loads('{"D7":"8","D7":"0"}',object_pairs_hook=unique)
    except AssertionError:
        pass
    else:
        raise AssertionError('duplicate JSON keys')
    print('comparison negative controls: 3')


def packaged(stages):
    comparison_controls()
    results = {}
    for key, case in fixtures().items():
        files = components(key,case["parts"])
        layout = stages[-1]=='layout'
        obs = package_run(pack(files),'layout' if layout else 'package')
        expected = {k:v for k,v in case["expected"].items() if k in stages}
        if layout and isinstance(expected.get('meaning'),dict):
            del expected['meaning']
            ensure(obs['observations']['resources']==[], key)
            if '/s/' in key:
                rows = [c for c in obs['observations']['commands'] if c['text']]
                ensure([(c['origin']['column'],c['origin']['row'],c['text']) for c in rows]
                       ==[(4,7,'0'),(1,8,'9')], key)
        main = {k:v for k,v in obs.items() if k not in ('diagnostic','observations')}
        ensure(same(main,expected),(key,obs))
        if 'diagnostic' in obs:
            diag = obs['diagnostic']
            ensure(set(diag)=={'part','byte','retryable'} and diag['retryable'] is False, key)
        if not layout and 'observations' in obs:
            ensure(isinstance(expected.get('meaning'),dict),key)
            if '/s/' in key:
                ensure(same(obs['observations']['numbers'],[0.0,9.0]),key)
        results[key] = obs
    (OUT/(stages[-1]+'.json')).write_text(json.dumps(results,indent=2)+'\n')
    print('ZIP verified through',stages[-1],len(results))


if __name__ == '__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    inspect()
    packaged(['xml','structure','meaning'])
    packaged(['xml','structure','meaning','layout'])
