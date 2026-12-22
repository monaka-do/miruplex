"""P1/X1/D1 reference packages. Frozen controls and additional mutations stay separate."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rebuild'))
from fixture_layout import fixture_dir
ENTRY = fixture_dir('entry')
sys.path.insert(0, str(ENTRY))
import p
import x
import extra_slides
BIN = ROOT/'target/rebuild-vertical/debug/examples/office'
REPORT = ROOT/'target/pxd/native.json'
PROFILES = ('Strict', 'Transitional')


def digest(data):
    return sha256(data).hexdigest()


def require(condition, *key):
    if not condition:
        raise AssertionError(key)


def table(name):
    return json.loads((ENTRY/(name+'.json')).read_text())


def archive(files):
    return p.pack({k:v.encode() for k,v in files.items()})


def word(profile, record):
    parts = record['parts']
    ns = x.NS[profile].format('officeDocument')+'relationships'
    types = f'<Types xmlns="{x.OPC}content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    def rel(name, target):
        return f'<Relationship Id="{name}" Type="{ns}/{name}" Target="{target}"/>'
    def links(body):
        return f'<Relationships xmlns="{x.OPC}relationships">{body}</Relationships>'
    files = {'_rels/.rels':links(rel('officeDocument','word/document.xml'))}
    rows = ''
    for path, part in parts.items():
        require(digest(part['xml'].encode())==part['sha256'],profile,path)
        tag = Path(path).stem
        suffix = 'document.main' if tag=='document' else tag
        types += f'<Override PartName="/{path}" ContentType="{p.MIME}wordprocessingml.{suffix}+xml"/>'
        if tag!='document':
            rows += rel(tag,Path(path).name)
        files[path] = part['xml']
    if rows:
        files['word/_rels/document.xml.rels'] = links(rows)
    files['[Content_Types].xml'] = types+'</Types>'
    return archive(files)


def trials():
    geometry = table('geometry')['expectations']
    def items(key):
        return [dict(v,id=uid) for uid,v in geometry.items() if uid.startswith(key+'/')]
    for name,ref in table('p').items():
        key = 'P1/'+name
        data = p.pack(p.package(*name.split('/')))
        require(digest(data)==ref['sha256'],key)
        status = {'reject':'invalid','stop':'unsupported'}.get(ref['load'],ref['load'])
        pages = [[v for v in items(key) if v['position']==i] for i in (1,2)] if status=='strict' else []
        if name.endswith('/hide-slide'):
            pages[1] = None
        if name=='Strict/base':
            base = pages
        yield key,data,status,pages
    excel = table('x')
    for profile in PROFILES:
        for name,files,_ in x.trials(profile):
            key = 'X1/'+profile+'/'+name
            ref = excel[profile+'/'+name]
            require(digest(json.dumps(files,sort_keys=True).encode())==ref['partsHash'],key)
            status = {None:'strict','unsupported':'unsupported'}.get(ref['stop'],'invalid')
            pages = [[v for v in items(key) if '/'+s+'/' in v['id']] for s in ('Main','Other')] if status=='strict' else []
            if name in ('hidden','veryHidden'):
                pages[1]=None
            yield key,archive(files),status,pages
    for profile,cases in table('d').items():
        for name,ref in cases.items():
            key = 'D1/'+profile+'/'+name
            status = {None:'strict','unsupported':'unsupported','XSD':'invalid'}[ref['expected']['stop']]
            yield key,word(profile,ref),status,[items(key)] if status=='strict' else []
    yield from extra_slides.groups(base)


def display_mutations():
    for profile in PROFILES:
        for enabled in (False,True):
            key='D1/'+profile+'/toggle-'+str(enabled)
            row=dict(id=key+'/word/document.xml/tbl1/row1/cell1',rect=[0,0,2000/15,32],
                     text='前' if enabled else '前検体',bold=False,px=16,fill=None,
                     ink='000000',font=['Noto Sans CJK JP','Noto Color Emoji'])
            yield key,table_switch(profile,enabled),'strict',[[row]]
        docs=table('d')[profile]
        parts=unpack(word(profile,docs['levels']))
        parts['word/styles.xml']=parts['word/styles.xml'].replace(b'Base',b'')
        key='D1/'+profile+'/empty-parent'
        row=dict(id=key+'/word/document.xml/p1',rect=[0,0,960,24],text='前',bold=False,px=16,
                 fill=None,ink='000000',font=['Noto Sans CJK JP','Noto Color Emoji'])
        yield key,p.pack(parts),'strict',[[row]]
        parts=unpack(word(profile,docs['cell']))
        parts['word/document.xml']=parts['word/document.xml'].replace(b'1000',b'100')
        yield 'D1/'+profile+'/overflow',p.pack(parts),'unsupported',[]
        parts=x.package(profile)
        for name,files in [
            ('overflow',x.edit(parts,x.OTHER,'731','1234567890')),
            ('same-view',x.edit(parts,x.DATA,'</sheetViews>','<sheetView workbookViewId="0"/></sheetViews>')),
            ('tiny',x.edit(x.edit(parts,x.DATA,'<v>0','<v>1e-400'),x.DATA,'workbookViewId="0"',
                           'workbookViewId="0" showZeros="0"'))]:
            yield 'X1/'+profile+'/'+name,archive(files),'unsupported',[]


def run(data):
    return json.loads(subprocess.run([BIN],input=data,stdout=subprocess.PIPE,check=True,timeout=8).stdout)


def unpack(data):
    with ZipFile(BytesIO(data)) as z:
        return {name:z.read(name) for name in z.namelist()}


def model(data,actual,profile):
    import posixpath
    from xml.etree.ElementTree import fromstring
    files = unpack(data)
    ids = {name:i for i,name in enumerate(files,1)}
    types = {child.get('PartName')[1:]:child.get('ContentType')
             for child in fromstring(files['[Content_Types].xml']) if child.get('PartName')}
    parts,links = {},[]
    for path,content in files.items():
        if path.endswith('.rels'):
            parent = '' if path=='_rels/.rels' else path.replace('_rels/','')[:-5]
            for row in fromstring(content):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(parent),row.get('Target'))).lstrip('/')
                links.append([ids.get(parent,0),row.get('Id'),row.get('Type'),ids[target]])
                if not parent:
                    main = ids[target]
        elif path!='[Content_Types].xml':
            ns,local = fromstring(content).tag[1:].split('}')
            prefix = next(k for k,n in [('x','spreadsheetml'),('w','wordprocessingml'),
                           ('p','presentationml'),('a','drawingml')] if '/'+n+'/' in ns)
            parts[str(ids[path])] = [prefix+':'+local,0,types[path]]
    require(actual['profile']==profile and actual['parts']==parts and actual['main']==main
            and sorted(actual['links'])==sorted(links),'retained model',profile)
    return files,ids


def compare(key, data, status, pages):
    out = run(data)
    group,profile,case = key.split('/')
    want = 'unsupported' if status=='hold' else status
    require(out['status']==want,key,'status',out['status'])
    record = dict(sha256=digest(data),status=status,observed=out['status'],
                  load=out.get('load','rejected'),stage=out.get('stage'))
    if status!='strict':
        require(not out.get('pages') and 'text' not in out,key,'exposed')
        if case=='group-cross':
            require(out['load']=='strict' and out['stage']=='Layout' and out['retained'],key)
            model(data,out['model'],profile)
        else:
            require(set(out)=={'status','stage','part','byte'},key,'diagnostic')
        return record
    require(out['retained'] and out['load']=='strict' and out['kind']==
            dict(P1='pptx',X1='excel',D1='word')[group],key,'retention')
    files,ids = model(data,out['model'],profile)
    roots = dict(P1=['s2.xml','s1.xml'],X1=[x.DATA,x.OTHER],D1=['word/document.xml'])[group]
    origins = {}
    for got,expected,path in zip(out['pages'],pages,roots,strict=True):
        require(got['part']==ids[path] and got['hidden']==(expected is None),key,path)
        for a,e in zip(got['items'],expected or [],strict=True):
            uid = e['id']
            require(uid not in origins and all(a[k]==e[k] for k in ('text','fill','ink','bold'))
                    and a['turn']==e.get('turn',0) and abs(a['px']-e['px'])<1e-7
                    and all(abs(b-c)<1e-7 for b,c in zip(a['rect'],e['rect'],strict=True)),uid,'item')
            sources = [ids[path]]
            origin = a['origin']
            addr = (0,0,0)
            if group=='P1':
                sources += [ids[e[k]] for k in ('layout','fillPart','fontPart')]
                require(origin['off'][0]==ids[e['layout']] and origin['fill'][0]==ids[e['fillPart']]
                        and origin['size'][0]==ids[e['fontPart']],uid,'inherited')
            elif group=='X1':
                sources.append(ids[x.BOOK])
                coord = uid.split('/')[-1]
                addr = int(coord[1:]),ord(coord[0])-64,0
                explicit = (coord=='D7' or coord=='A8' and case in ('explicit-row','height-explicit'),
                            coord=='D7' and case=='explicit-cell',
                            path==x.DATA and case in ('explicit-zero','no-zero'))
                for name,flag in zip(('row','cell','showZeros'),explicit,strict=True):
                    part,at,provided = origin[name]
                    require(part==ids[path] and provided==flag and files[path][at:].startswith(
                            (b'showZeros=' if name=='showZeros' else b'r=') if flag else b'<'),uid,name)
                require(files[path][origin['value'][1]:].startswith(b'<v>'),uid,'value')
            else:
                if 'word/styles.xml' in ids:
                    sources.append(ids['word/styles.xml'])
                if '/cell' in uid.rsplit('/row',1)[-1] and '/tbl1/' in uid:
                    addr = (1,int(uid[-1]),1)
                    require(files[path][origin['cell'][1]:].startswith(b'<w:tc>'),uid)
                require(files[path][origin['paragraph'][1]:].startswith(b'<w:p'),uid)
                if case=='fallback':
                    offset = origin['directVanish2'][1]
                    require(files[path].index(b'<mc:Fallback>')<offset<files[path].index(b'</mc:Fallback>'),uid)
            require(a['sources']==sources and (a['row'],a['col'],a['span'])==addr,uid,'source')
            origins[uid] = dict(parts=sources,origin=origin)
    return dict(record,origins=origins,model=out['model'])


def table_switch(profile,enabled):
    import d
    st,doc='word/styles.xml','word/document.xml'
    docs=table('d')[profile]
    parts=unpack(word(profile,docs['levels']))
    parts[st]=parts[st].replace(b'</w:styles>',(d.style('T',d.HIDE,kind='table')+'</w:styles>').encode())
    values=parts.copy()
    style='<w:tblStyle w:val="T"/>' if enabled else ''
    head=f'<w:tbl><w:tblPr>{style}</w:tblPr><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid><w:tr><w:tc>'
    values[doc]=parts[doc].replace(b'<w:body>',b'<w:body>'+head.encode()).replace(
        b'</w:body>',b'</w:tc></w:tr></w:tbl></w:body>')
    return p.pack(values)


def mutations():
    outcomes = {}
    for profile in PROFILES:
        key = profile+'/'
        files = x.package(profile)
        base = run(archive(files))
        def check(name,data,status,loaded=False):
            got = run(data)
            require(got['status']==status and not got.get('pages') and
                    (got.get('load')=='strict')==loaded and run(archive(files))==base,
                    profile,name,got['status'])
            outcomes[key+name] = [status,got.get('stage'),'recovered']
        for stem in ('workbook','WORKBOOK'):
            parts=files.copy()
            b='xl/'+stem+'.xml/nested.xml'
            parts[b]=parts.pop(x.DATA)
            parts['[Content_Types].xml']=parts['[Content_Types].xml'].replace(x.DATA,b)
            parts[x.RELS]=parts[x.RELS].replace(x.DATA[3:],b[3:])
            for order in ('forward','reverse'):
                check(stem+'-'+order,archive(parts),'invalid')
                parts=dict(reversed(parts.items()))
        for name,path,old,new,loaded in [
                ('view',x.DATA,'</sheetViews>','<sheetView workbookViewId="0"/></sheetViews>',False),
                ('width',x.OTHER,'731','1234567890',True),
                ('tiny',x.DATA,'<v>0','<v>1e-400',False)]:
            changed=x.edit(files,path,old,new)
            if name=='tiny':
                changed=x.edit(changed,path,'workbookViewId="0"','workbookViewId="0" showZeros="0"')
            check(name,archive(changed),'unsupported',loaded)
        docs=table('d')[profile]
        for name,path,old,new,expected in [
                ('revision','document','w:delText','w:t','invalid'),
                ('cell','document','</w:sdtContent>','<w:tc><w:p/></w:tc></w:sdtContent>','unsupported'),
                ('comment','document','w:id="1"','w:id="2"','invalid')]:
            parts=unpack(word(profile,docs[name]))
            dest='word/'+path+'.xml'
            require(old.encode() in parts[dest],name)
            parts[dest]=parts[dest].replace(old.encode(),new.encode())
            check(name,p.pack(parts),expected)
        parts=unpack(word(profile,docs['levels']))
        st,doc='word/styles.xml','word/document.xml'
        parts[st]=parts[st].replace(b'Base',b'')
        got=run(p.pack(parts))
        require(got['pages'][0]['items'][0]['text']=='前',profile,'empty parent')
        outcomes[key+'emptyParent']='suppressed'
        for enabled in (False,True):
            item=run(table_switch(profile,enabled))['pages'][0]['items'][0]
            require(item['text']==('前' if enabled else '前検体') and
                    ('tableVanish' in item['origin'])==enabled,profile,'toggle')
            outcomes[key+'table-'+str(enabled)]=len(item['text'])
    return outcomes


def selected_content(key, data):
    """D1: ISO 29500-3 AlternateContent and Part 1 workbook/presentation references."""
    group, profile, case = key.split('/')
    selected = {
        ('D1', 'field'): ('word/document.xml', b'w:p', [['前保存後']]),
        ('X1', 'sparse'): ('xl/workbook.xml', b'sheets', [['0', '9'], ['731']]),
        ('P1', 'base'): ('p.xml', b'p:sldIdLst', [['HEAD2', 'SUB2'], ['HEAD1', 'SUB1']]),
    }
    if (group, case) not in selected:
        return 0
    path, tag, expected = selected[group, case]
    files = unpack(data)
    xml = files[path]
    start, end = b'<' + tag + b'>', b'</' + tag + b'>'
    require(xml.count(start) == xml.count(end) == 1, key, 'D1 fixture')
    body = xml[xml.index(start):xml.index(end) + len(end)]
    skipped = (body.replace('保存'.encode(), b'ignored') if group == 'D1'
               else body.replace(b'r:id="', b'r:id="missing-'))
    require(body != skipped, key, 'D1 inactive branch')
    alternate = (b'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
                 b'xmlns:u="urn:unsupported"><mc:Choice Requires="u">' + skipped +
                 b'</mc:Choice><mc:Fallback>' + body + b'</mc:Fallback></mc:AlternateContent>')
    files[path] = xml.replace(body, alternate)
    result = run(p.pack(files))
    require(result['status'] == 'strict' and result['model']['profile'] == profile and
            [[item['text'] for item in page['items']] for page in result['pages']] == expected,
            key, 'D1 selected content')
    if group == 'D1':
        return 1
    rels, kind = ('xl/_rels/workbook.xml.rels', b'worksheet') if group == 'X1' else ('_rels/p.xml.rels', b'slide')
    before = b'/' + kind + b'"'
    require(before in files[rels], key, 'D1 relationship')
    files[rels] = files[rels].replace(before, b'/image"', 1)
    rejected = run(p.pack(files))
    require(rejected['status'] == 'invalid' and not rejected.get('pages'), key, 'D1 wrong relationship', rejected.get('status'))
    return 2


def main():
    import extra_colors
    subprocess.run(['cargo','build','--offline','--locked','--manifest-path','src/rebuild/Cargo.toml',
                    '--target-dir','target/rebuild-vertical','--example','office'],check=True,cwd=ROOT)
    docs={}
    transferred = 0
    for key,data,status,pages in trials():
        transferred += selected_content(key, data)
        require(key not in docs,key)
        docs[key]=compare(key,data,status,pages)
    require(transferred == 10, 'D1 expected both profiles for all three formats')
    print('D1 selected content and relationship checks:', transferred)
    extra={}
    for key,data,status,pages in display_mutations():
        got=run(data)
        require(got['status']==status and (status=='strict' or not got.get('pages')),key)
        if pages:
            require(got['pages'][0]['items'][0]['text']==pages[0][0]['text'],key)
        extra[key]=dict(status=status,sha256=digest(data),load=got.get('load','rejected'))
    report=dict(extra=extra,binary=digest(BIN.read_bytes()),documents=docs,slides=extra_slides.check(run),
                colors=extra_colors.check(run),boundaries=mutations())
    require(len(docs)==143 and len(report['colors'])==18 and len(report['boundaries'])==26,'inventory')
    REPORT.parent.mkdir(exist_ok=True,parents=True)
    REPORT.write_text(json.dumps(report,indent=2)+'\n')
    print('Native input, model, placement and origins checked:',len(docs))


if __name__=='__main__':
    main()
