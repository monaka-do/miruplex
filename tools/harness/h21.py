"""Explicit H21 candidates. The coordinator runs these in a trusted checkout."""
import hashlib
import json
import re
import subprocess
import sys
from zipfile import ZipFile

from .core import digest
from .h21_office import office
from .h21_fidelity import fidelity
from .observations import unique

PREFIX = 'docs/h21/'
PIN = '6875b1047d670902470878404008fe2f22925376610e9ce358d34597a486b0d1'
BEFORE = 'adabae3b103312f0967491da5a4ddd94f3f82c13040956b4e96a26fa56dafc7f'
MEASURE = 'tools/rebuild/measure_stops.py'
TESTS = ['tests/rebuild/'+p+'.py' for p in ('a21','a28','a29','test_measure_stops')]


def require(condition, why):
    if not condition:
        raise ValueError('H21: '+why)


def move(before, measured, claim):
    require(len(before) == 12 and PIN in before, 'originals')
    row = before[PIN]
    old = row['primary']
    require(row['issues'] == [old] and row['load'] == 'rejected' and not row['fatal']
            and not row['truncated'] and old['stage'] == 'Structure' and old['status'] == 'unsupported',
            'not a single structural stop')
    require(type(claim['part']) is int and type(claim['byte']) is int and claim != old
            and claim == dict(old, part=claim['part'], byte=claim['byte']), 'location only')
    expected = dict(before, **{PIN: dict(row, primary=claim, issues=[claim])})
    require(digest(expected) == digest(measured), 'unrelated or unmeasured difference')
    return True


def location(root, pos):
    files = (root/'tests/fixtures/office-testset').rglob('*.pptx')
    path, = [p for p in files if hashlib.sha256(p.read_bytes()).hexdigest() == PIN]
    with ZipFile(path) as z:
        info = z.infolist()[20]
        require(info.filename == 'ppt/slides/slide2.xml' and info.file_size == 9257, 'part')
        raw = z.read(info)
    require(type(pos) is int and 0 <= pos < len(raw), 'byte')
    tag = re.match(rb'<([ap]:[A-Za-z0-9]+)(?=[\s/>])', raw[pos:])
    require(tag is not None, 'not a tag')
    return tag[1].decode()


def stop(root, data, changed):
    # A28-8. This is an opt-in registration, not an inference from increasing offsets.
    require(set(data) == {'kind','byte','spec','reason'} and data['spec'] == '20.1.9.18'
            and isinstance(data['reason'], str) and data['reason'].strip(), 'stop evidence')
    pos = data['byte']
    tag = location(root, pos)
    require(location(root, 1467) == 'a:gd' and tag != 'c:plotArea' and pos != 1114, 'controls')
    require({MEASURE,*TESTS} <= set(changed), 'missing expectations')
    # The separately reviewed controls must survive verbatim, including the negative cases.
    for test, sha in [(TESTS[1], 'bbedf1ebb441d2414d2fd8a29a4789918db3bfc2170c1f090037a65f7fe8fffb'),
                      ('tests/rebuild/a28_browser.py', '7bf367719b9bb012ae99f85f9d6fcf8f372c8fe607cf0dcca769c760fd50bdcc')]:
        content = (root/test).read_bytes()
        if test == TESTS[1]:
            content = content.replace(f'[(21,{pos})]'.encode(), b'[(21,1467)]', 1)
        require(hashlib.sha256(content).hexdigest() == sha, 'changed regression controls')
    for path in [MEASURE,*TESTS]:
        old = subprocess.check_output(['git','show','HEAD:'+path], cwd=root).decode()
        expected = old.replace('1467',str(pos))
        if path in (MEASURE,TESTS[-1]):
            expected = expected.replace("'a:gd'",repr(tag))
        actual = (root/path).read_text()
        if path == TESTS[1]:
            prefix, end = expected.rsplit("if __name__ == '__main__':",1)
            require(actual.startswith(prefix.rstrip()) and actual.endswith("if __name__ == '__main__':"+end)
                    and 'class RoundRect(' in actual, 'preserve A28 tests')
        else:
            require(actual == expected, 'only registered expectation fields')
    subprocess.run(['cargo','build','--offline','--locked','--manifest-path','src/rebuild/Cargo.toml',
                    '--target-dir','target/rebuild-vertical','--example','office'], cwd=root, check=True)
    raw = subprocess.check_output([sys.executable,'tools/rebuild/diagnose.py','--fixtures',
                                   '--compatible','--json'], cwd=root)
    measured = json.loads(raw, object_pairs_hook=unique)['documents']
    row = measured[PIN]
    old = dict(row['primary'], part=21, byte=1467)
    before = dict(measured, **{PIN: dict(row,primary=old,issues=[old])})
    require(digest(before) == BEFORE, 'baseline drift')
    move(before, measured, dict(old, byte=pos))
    subprocess.run([sys.executable,TESTS[1],'RoundRect'], cwd=root, check=True)


AXES = {'iso':'manual','office':'registered','safety':'fixed',
        'observation':'registered','fidelity':'fixed reference'}
POLICIES = {'stop': stop, 'office': office, 'fidelity': fidelity}
FILES = {'stop': {MEASURE,*TESTS,'tests/rebuild/a28_browser.py','web/rebuild/view.ts',
                  'src/rebuild/src/package/office/deck/grammar.rs',
                  'src/rebuild/src/package/office/deck/preset.rs'}}


FILES['office'] = {'src/rebuild/src/package/office/deck.rs',
                   'src/rebuild/src/package/office/deck/grammar.rs',
                   'src/rebuild/src/package/office/deck/rotation.rs'}


FILES['fidelity'] = {'web/rebuild/view.ts',
                                    'src/rebuild/src/package/office/deck/preset.rs',
                                    'src/rebuild/src/package/office/deck/effects.rs'}


def request(root, row, changed):
    names = [p for p in changed if p.startswith(PREFIX)]
    if not names:
        return False
    name = PREFIX+row['task']['id']+'.json'
    require(names == [name] and name in row['task']['files'] and name not in row['baseline'],
            'one new assigned record')
    data = json.loads((root/name).read_bytes(), object_pairs_hook=unique)
    require(isinstance(data,dict) and isinstance(data.get('kind'),str) and data['kind'] in POLICIES,
            'unregistered policy')
    for p in changed:
        if p == name or p in ('tracking/cases.yaml','counterexamples.md') or p.endswith('.md') and p.startswith('docs/'):
            continue
        require(p in FILES[data['kind']], 'mixed changes: '+p)
    require(any(p in FILES[data['kind']] and p.endswith(('.rs','.ts')) for p in changed), 'implementation')
    try:
        POLICIES[data['kind']](root,data,changed)
    except (KeyError, TypeError, IndexError, subprocess.CalledProcessError) as exc:
        raise ValueError('H21: invalid measurements') from exc
    return True


def publish(root, row, actor, note):
    name = PREFIX+row['task']['id']+'.json'
    path = root/name
    raw = path.read_bytes()
    require(row['stage']=='done' and actor == row['reviewer'] != row['dev'] and 'rebuild' in row['executed']
            and hashlib.sha256(raw).hexdigest() == row['submitted'][name], 'version or review')
    data = json.loads(raw,object_pairs_hook=unique)
    data['review'] = dict(inputs=row['inputs'], developer=row['dev'], reviewer=actor,
                          checks=row['executed'], safety=True, reason=note)
    require(not subprocess.check_output(['git','ls-files','--',name],cwd=root), 'already staged')
    try:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
        subprocess.run(['git','add','--',name],cwd=root,check=True)
    except (OSError,subprocess.CalledProcessError):
        path.write_bytes(raw)
        raise
