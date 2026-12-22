"""Evidence gates for the common viewer. Nothing here loads user documents."""
import ast
from collections import Counter
import csv
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT/'docs/semantics'
FORMATS = {'word':'W','excel':'X','pptx':'P','shared':'C'}
AXES = {'S':'XSD構造','D':'既定・省略','I':'継承・上書き','R':'参照解決','V':'最終表示'}
FIELDS = 'id axis clause xml rule profile impl code test note'.split()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return sha256(data).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding='utf-8')


def probes():
    """Run fixed controls and the corresponding omitted/inherited cases on the actual WASM ABI."""
    sys.path.insert(0,str(ROOT/'tests/ooxml'))
    from fixtures import word, excel, slides
    def replace(data, name, replacement):
        result = BytesIO()
        with ZipFile(BytesIO(data)) as src, ZipFile(result,'w',ZIP_DEFLATED) as dst:
            require(name in src.namelist(),name)
            for path in src.namelist():
                xml = src.read(path)
                dst.writestr(path,replacement(xml.decode()).encode() if path==name else xml)
        return result.getvalue()

    def grid(cols, strict):
        def document(xml):
            row = '<tr><tc><tcPr><gridSpan w:val="2"/></tcPr><p><r><t>AB</t></r></p></tc></tr>'
            body = '<tbl><tblPr/><tblGrid>'+'<gridCol/>'*cols+'</tblGrid>'+row+'</tbl>'
            return re.sub(r'<body>.*?</body>', '<body>'+body+'</body>',xml,flags=re.S)
        data = replace(word(),'word/document.xml',document)
        if not strict:
            return data
        for part in ['word/document.xml','word/styles.xml','_rels/.rels','word/_rels/document.xml.rels']:
            data = replace(data,part,lambda xml:re.sub(
                r'http://schemas.openxmlformats.org/(wordprocessingml|officeDocument)/2006/',
                r'http://purl.oclc.org/ooxml/\1/',xml))
        return data

    def coords(explicit, strict):
        def sheet(xml):
            row = '<row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c></row>'
            if not explicit:
                row = re.sub(r' r="[AB]1"','',row)
            return re.sub(r'<sheetData>.*?</worksheet>','<sheetData>'+row+'</sheetData></worksheet>',xml,flags=re.S)
        return replace(excel(strict=strict),'xl/data.xml',sheet)

    wasm = ROOT/'target/ooxml-release/site/engine.wasm'
    node = """
    const fs = require('node:fs');
    const w = new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports;
    const range = process.argv[2]==='2' ? 'A1:B1' : '';
    const bytes = Buffer.concat([Buffer.from(range),fs.readFileSync(0)]);
    const p = w.oo_input(bytes.length);
    if(!p) throw Error('input');
    new Uint8Array(w.memory.buffer,p,bytes.length).set(bytes);
    const n = w.oo_read(+process.argv[2],0,range.length);
    process.stdout.write(Buffer.from(w.memory.buffer,w.oo_result(),n));
    """
    title = (ROOT/'tests/fixtures/ppt-compat/title.pptx').read_bytes()
    cases = [(3,'slide',slides()),(3,'CT-176',title)]
    for strict in (True,False):
        for cols in (1,2):
            cases.append((1,('strict' if strict else 'trans')+'-grid'+str(cols),grid(cols,strict)))
        for explicit in (True,False):
            cases.append((2,('strict' if strict else 'trans')+('-explicit' if explicit else '-omitted'),
                          coords(explicit,strict)))
    return {key:json.loads(subprocess.check_output(['node','-e',node,str(wasm),str(k)],input=data,timeout=20))
            for k,key,data in cases}


@lru_cache(None)
def assertions(filename):
    tree = ast.parse((ROOT/filename).read_text())
    return {node.lineno for node in ast.walk(tree)
            if isinstance(node,ast.Assert) or (isinstance(node,ast.Expr)
                and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Attribute)
                and node.value.func.attr.startswith(('to_', 'not_to_')))}


def read_rows():
    sections = set(json.loads((DOC/'index.json').read_text())['sections'])
    rows = {}
    conditions = set()
    for form,prefix in FORMATS.items():
        with (DOC/(form+'.tsv')).open(encoding='utf-8') as stream:
            table = csv.DictReader(stream,delimiter='\t',quoting=csv.QUOTE_NONE)
            require(table.fieldnames==FIELDS,form+' columns')
            for row in table:
                key = row['id']
                require(set(row)==set(FIELDS) and all(v and v.strip() for v in row.values()),str(key)+' fields')
                require(re.fullmatch(prefix+r'\d{2,}',key) and key not in rows,key+' id')
                require(row['axis'] in AXES and row['profile'] in ('Strict','Transitional','Both','Other'),key+' axis/profile')
                require(set(row['clause'].split(','))<=sections,key+' section '+row['clause'])
                require(row['impl'] in ('full','partial','none','unknown'),key+' impl')
                require(row['note'].startswith(('ISO','XSD','製品')),key+' source of expectation')
                require((prefix,row['rule']) not in conditions,key+' duplicate rule')
                conditions.add((prefix,row['rule']))
                require(row['profile']!='Other' or row['impl']!='full',key+' unreviewed part')
                require(row['impl']!='full' or row['code']!='-',key+' missing code')
                if row['code']!='-':
                    for anchor in row['code'].split(','):
                        path,n = anchor.rsplit(':',1)
                        require(re.fullmatch(r'(?:src|web)/ooxml/(?:\w+/)*\w+\.(?:rs|js|css|html)',path)
                                and 0<int(n)<=len((ROOT/path).read_text().splitlines()),key+' code '+anchor)
                if row['test']!='-':
                    require(row['impl']=='full',key+' partial credit')
                    require(row['axis']!='V' or 'tests/ooxml/' in row['test'],key+' browser required')
                    for anchor in row['test'].split(','):
                        if re.fullmatch(r'rust:\w+',anchor):
                            continue
                        path,n = anchor.rsplit(':',1)
                        require(re.fullmatch(r'tests/ooxml/\w+\.py',path) and int(n) in assertions(path),
                                key+' not an assertion '+anchor)
                rows[key] = row
        if form!='shared':
            old = ROOT/'tests/fixtures/iso-refresh'/(form+'.tsv')
            with old.open() as f:
                require({r['id'] for r in csv.DictReader(f,delimiter='\t')}<=rows.keys(),form+' lost old conditions')
            axes = Counter(r['axis'] for k,r in rows.items() if k.startswith(prefix))
            require(all(axes[a]>=3 for a in AXES),form+' insufficient axes')
    return rows


def fingerprint(rows):
    files = ['tools/word_contract.py','build.rs','rust-toolchain.toml','tests/fixtures/office-fix/fixtures.zip',
             'tests/fixtures/business-samples/hashes.json','tests/fixtures/iso-refresh/red/result.json',
             'assets/brand/miruplex-full.png','Cargo.toml','Cargo.lock','tools/verify.py','tools/prototype_checks.py',
             'tools/check_policy.py','tools/semantic_inventory.py','tools/harness/semantics.py',
             'tools/test_semantics.py','docs/semantics/protocol.md','docs/semantics/index.json',
             'tests/fixtures/ppt-compat/title.pptx','tests/fixtures/semantic-fix/red/result.json']
    for folder in ('src/ooxml','tests/ooxml','web/ooxml','tools/ooxml'):
        files.extend(str(p.relative_to(ROOT)) for p in (ROOT/folder).rglob('*')
                     if p.is_file() and '__pycache__' not in p.parts)
    files.extend(['src/package.rs','src/opc.rs','src/lib.rs','src/error.rs'])
    return dict(inputs={f:digest((ROOT/f).read_bytes()) for f in sorted(files)},
                rules={key:digest(json.dumps(row,sort_keys=True).encode()) for key,row in rows.items()})


def check_snapshot(current, baseline):
    for group,values in current.items():
        before = baseline[group]
        changed = sorted(k for k in set(before)|set(values) if before.get(k)!=values.get(k))
        require(not changed, '再監査・独立レビューが必要 '+group+' '+','.join(changed[:10]))


def validate_probes(result,rows):
    control = result.get('slide',{})
    require(control.get('kind')==3 and control.get('items'),'PPTX control')
    slide = result.get('CT-176',{})
    require(slide.get('kind')==3 and slide.get('size')==[9144000,6858000]
            and len(slide.get('items',[]))==2,'CT-176 title and subtitle required')
    for item,(text,x,y,w,h,size,color,anchor) in zip(slide['items'],[
        ('月次報告',685800,2130425,7772400,1470025,4400,'000000','ctr'),
        ('営業チーム',1371600,3886200,6400800,1752600,3200,'898989','t')]):
        ink = item.get('ink',{})
        require(item.get('type')=='rect' and item.get('text')==text and 'color' in item
                and item['color'] is None and item.get('points')==[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]
                and all(ink.get(k)==v for k,v in dict(size=size,color=color,align='ctr',anchor=anchor,bold=False).items()),
                'CT-176 wrong content, position or formatting')
    table = dict(kind=1,blocks=[dict(rows=[[dict(text='AB',colspan=2,rowspan=1)]])])
    cells = dict(kind=2,bounds=[0,0,2,1],cells=[dict(rect=[i,0,i+1,1],text=str(i+1)) for i in (0,1)])
    for edition in ('strict','trans'):
        for key in ('-grid2','-grid1'):
            require(result.get(edition+key)==table,'CT-177 '+edition+key)
        for key in ('-explicit','-omitted'):
            require(result.get(edition+key)==cells,'CT-178 '+edition+key)
    for key in ('P36','P37','P38','P39','W42','X34','X35'):
        row = rows.get(key,{})
        require(row.get('impl')=='full' and 'tests/ooxml/semantic_fix.py:' in row.get('test',''),
                key+' requires reviewed browser assertions')


def expected_output(name):
    ext,_,key=name.split('-',2)
    if ext=='pptx':
        return ['今後の計画','第 2 四半期'] if key=='second' else ['月次報告','営業チーム']
    if ext=='xlsx':
        return [['1','','','4','5'],['7','','','','']]
    if key=='later':
        return [[['A',1,1],['',1,1]],[['AB',2,1]],[['C',1,1],['D',1,1]]]
    if key in ('vertical','continue'):
        return [[['AB',2,2]],[]]
    return [[['A',1,1]]] if key in ('unit','default') else [[['AB',2,1]]]


def validate_matrix(matrix):
    # Reaching one assertion inside a loop cannot prove all inputs were run.
    red = json.loads((ROOT/'tests/fixtures/semantic-fix/red/result.json').read_text())
    require(set(matrix['runs'])=={'390','1100'} and matrix['runs']['390']==matrix['runs']['1100'],
            'both viewports must agree')
    site = ROOT/'target/ooxml-release/site'
    require(matrix['assets']=={p.name:digest(p.read_bytes()) for p in site.iterdir()},'stale viewer')
    reject = {'over','hidden','duplicate','unmatched','invisible','opacity',
              'wrong-slide','wrong-layout','wrong-master','wrong-theme'}
    for width,run in matrix['runs'].items():
        before = red['runs'][width]
        require(len(run)==54 and run.keys()==before.keys(),'incomplete browser matrix')
        for name,outcome in run.items():
            require(outcome['source']==before[name]['source'],'different fixture '+name)
            if name.split('-',2)[2] in reject:
                require(outcome['ok'] is False and outcome['error'] in ('unsupported','broken','limit')
                        and 'observed' not in outcome,'unsafe acceptance '+name)
            else:
                require(outcome['ok'] is True and outcome['error'] is None
                        and outcome.get('observed')==expected_output(name),
                        'missing output '+name)


# Applied only to the newly spawned tests/ooxml processes and their Python
# children. Capture executed line numbers, never document data or locals.
MONITOR = """
import sys, atexit, os, json
from pathlib import Path
def install():
    root = Path(__file__).resolve().parent
    folder = str(Path.cwd()/'tests/ooxml')+'/'
    hits = set()
    def line(code, lineno):
        if code.co_filename.startswith(folder):
            hits.add('tests/ooxml/'+Path(code.co_filename).name+':'+str(lineno))
        return sys.monitoring.DISABLE
    def finish():
        if hits:
            (root/(str(os.getpid())+'.hits')).write_text(json.dumps(sorted(hits)))
    m = sys.monitoring
    m.use_tool_id(m.COVERAGE_ID, 'ooxml-evidence')
    m.register_callback(m.COVERAGE_ID,m.events.LINE,line)
    m.set_events(m.COVERAGE_ID,m.events.LINE)
    atexit.register(finish)
if sys.version_info >= (3,12):
    install()
"""


def prepare(run):
    require(sys.version_info >= (3,12),'OOXML audit needs Python 3.12+ sys.monitoring')
    rows = read_rows()
    stamp = fingerprint(rows)
    check_snapshot(stamp,json.loads((DOC/'baseline.json').read_text()))
    (ROOT/'target/semantic-fix/green/result.json').unlink(missing_ok=True)
    (run/'sitecustomize.py').write_text(MONITOR)
    return stamp


def executed(run):
    hits = set()
    for path in run.glob('*.hits'):
        hits.update(json.loads(path.read_text()))
    log = (run/'checks.log').read_text(errors='replace')
    # Use only the feature-enabled, non-filtered common prototype run.
    chunks = [c for c in log.split('\n+ ') if 'tools/prototype_checks.py' in c.split('\n')[0]]
    require(len(chunks)==1 and 'OOXML executed' in chunks[0],'missing common Rust suite')
    names = Counter(re.findall(r'^test ooxml::[\w:]+::(\w+) \.\.\. ok$',chunks[0],re.M))
    hits.update('rust:'+name for name,n in names.items() if n==1)
    return hits


def measure(rows,hits):
    claims = {k:set(r['test'].split(',')) for k,r in rows.items() if r['test']!='-'}
    missing = {k:sorted(v-hits) for k,v in claims.items() if not v<=hits}
    require(not missing,'検証根拠に未実行の試験 '+str(missing)[:700])
    return sorted(claims)


def summary(rows, verified):
    result = {}
    for name,prefix in [*FORMATS.items(),('all','')]:
        subset = [r for k,r in rows.items() if k.startswith(prefix)]
        groups = {a:[r for r in subset if r['axis']==a] for a in AXES}
        groups['all'] = subset
        groups['meaning'] = [r for r in subset if r['axis']!='S']
        groups['iso'] = [r for r in groups['meaning'] if r['note'].startswith('ISO') and r['profile']!='Other']
        groups['other'] = [r for r in subset if r['profile']=='Other']
        groups['part1_scope'] = [r for r in groups['meaning'] if r['profile']!='Other']
        result[name] = {key:dict(total=len(group),implemented=sum(r['impl']=='full' for r in group),
                                verified=sum(r['id'] in verified for r in group))
                        for key,group in groups.items()}
    return result


def evidence(path):
    rows = read_rows()
    baseline = DOC/'baseline.json'
    check_snapshot(fingerprint(rows),json.loads(baseline.read_text()))
    proof = json.loads(path.read_text())
    require(proof['baseline']==digest(baseline.read_bytes()),'stale baseline')
    require(proof['wasm']==digest((ROOT/'target/ooxml-release/site/engine.wasm').read_bytes()),'different WASM')
    require({'preview','rust','build','word','excel','pptx_browser'}<=set(proof['suites']),'incomplete suites')
    require(measure(rows,set(proof['reached']))==proof['verified'],'different verified conditions')
    validate_probes(proof['controls'],rows)
    validate_matrix(proof['matrix'])
    require(summary(rows,proof['verified'])==proof['summary'],'different totals')
    return rows,proof


def claim(rows,verified,ids):
    require(ids,'specify individual rule IDs')
    rejected = [key for key in ids if key not in rows or rows[key]['profile']=='Other'
                or rows[key]['impl']!='full' or key not in verified]
    require(not rejected,'未検証・未実装の条件 '+','.join(rejected))


def finish(run,stamp,names):
    rows = read_rows()
    check_snapshot(fingerprint(rows),stamp)
    check_snapshot(stamp,json.loads((DOC/'baseline.json').read_text()))
    hits = executed(run)
    checks = probes()
    validate_probes(checks,rows)
    verified = measure(rows,hits)
    matrix = json.loads((ROOT/'target/semantic-fix/green/result.json').read_text())
    validate_matrix(matrix)
    result = dict(matrix=matrix,verified=verified,suites=sorted(names),controls=checks,summary=summary(rows,verified),
                  wasm=digest((ROOT/'target/ooxml-release/site/engine.wasm').read_bytes()),
                  baseline=digest((DOC/'baseline.json').read_bytes()),
                  reached=sorted({a for k in verified for a in rows[k]['test'].split(',')}),
                  rules=len(rows),log=digest((run/'checks.log').read_bytes()))
    dump(run/'semantics.json',result)
    print('OOXML audit evidence',len(verified),'/',len(rows),'passed CT-176 CT-177 CT-178')


if __name__=='__main__':
    if sys.argv[1:]==['--candidate']:
        table = read_rows()
        baseline = DOC/'baseline.json'
        if baseline.is_file():
            previous = json.loads(baseline.read_text())
            require(previous['rules'].keys() <= table.keys(),'既存の監査条件は削除せず保持する')
            for name,now in fingerprint(table).items():
                before = previous[name]
                print(name,sorted(k for k in set(before)|set(now) if before.get(k)!=now.get(k)))
        out = ROOT/'target/semantic-baseline.json'
        dump(out,fingerprint(table))
        print('Review changes before replacing the baseline:',out)
    elif sys.argv[1:2]==['--claim']:
        try:
            rows,proof = evidence(Path(sys.argv[2]))
            claim(rows,proof['verified'],sys.argv[3:])
            print('Evidence for',*sys.argv[3:])
        except (IndexError, OSError, KeyError, ValueError) as error:
            sys.exit('FAIL '+str(error))
    else:
        check_snapshot(fingerprint(read_rows()),json.loads((DOC/'baseline.json').read_text()))
