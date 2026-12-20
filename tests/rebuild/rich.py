"""Fixed RC0 packages through the candidate's native Office entry point."""
from io import BytesIO
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from formats import ROOT, BIN, digest, require, run, trials, unpack
from rich_screen import RC0, DUPLICATES, distinct, address, bad_filter, controls

REPORT = ROOT/'target/rich/native.json'
Q = 'quarter/sample.docx'
P = 'quarter/sample.pptx'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def pack(files):
    buf = BytesIO()
    with ZipFile(buf,'w') as z:
        for path,data in files.items():
            z.writestr(ZipInfo(path),data,compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def check_graph(ref,files,model,ids):
    expected = ref['graph']
    require(model['profile']==ref['profile'] and model['main']==ids[expected['main']],ref['id'])
    links = [[ids.get(owner,0),rel,row['type'],ids[row['target']]]
             for owner,rels in expected['relationships'].items() for rel,row in rels.items()]
    require(sorted(model['links'])==sorted(links),'links')
    require({int(i) for i in model['parts']}=={ids[path] for path in expected['reachable']},'closure')
    for path,part in expected['parts'].items():
        require(digest(files[path])==part['sha256'],path)
        if path in expected['reachable']:
            name,off,mime = model['parts'][str(ids[path])]
            require(mime==part['mime'] and 0<=off<len(files[path]),path,name)


def check_document(data,ref,expected):
    files = unpack(data)
    ids = {path:i for i,path in enumerate(files,1)}
    key = ref['id']
    a = run(data)
    result = dict(sha256=digest(data),status=a['status'],origins={})
    if key in DUPLICATES and digest(data)==ref['sha256']:
        path = 'word/header1.xml'
        off = files[path].index(b'<wp:docPr id="1"') + len(b'<wp:docPr ')
        require(a['status']=='invalid' and a['stage']=='Structure' and a['part']==ids[path]
                and a['byte']==off and not a.get('pages') and not a.get('model'),key,str(a)[:148])
        return dict(result,part=path,byte=off,expected=ref['load'],missing=ref['N'])
    if ref['load']=='reject':
        path = 'ppt/charts/chart1.xml'
        off = files[path].index(b'<c:axId val="-')
        require(a['status']=='invalid' and a['stage']=='Structure' and a['part']==ids[path]
                and a['byte']==off and not a.get('pages') and not a.get('model'),key,a)
        return dict(result,part=path,byte=off)
    require(a['status']==a['load']=='strict',key)
    if key in DUPLICATES:
        original = unpack(cases_bytes := controls()[0][key][0])
        require(data==distinct(cases_bytes),'unexpected control')
        changed = {p for p in files if original[p]!=files[p]}
        require(changed=={'word/'+p+'.xml' for p in ('document','header1','footer1')},key,changed)
        for p in changed:
            ref['graph']['parts'][p]['sha256'] = digest(files[p])
    check_graph(ref,files,a['model'],ids)
    result['model'] = a['model']
    for i,(page,wanted) in enumerate(zip(a['pages'],expected,strict=True),1):
        part = dict(word='word/document.xml',pptx=f'ppt/slides/slide{i}.xml',
                    excel=f'xl/worksheets/sheet{i}.xml')[a['kind']]
        require(page['part']==ids[part] and not page['hidden'] and page['size'],key,i)
        for (uid,row),item in zip(wanted,page['items'],strict=True):
            origin = item['origin']
            role = row['kind']
            path = row.get('source',part)
            if role=='image':
                for area in ['header','footer']:
                    if '/'+area+'/' in uid:
                        path = 'word/'+area+'1.xml'
            source,offset,explicit = origin['element']
            require(explicit and ids[path]==source==item['sources'][0],key,uid,path,source)
            tag = dict(paragraph=b'w:p',image=b'w:drawing',shape=b'p:sp',
                       cell=b'c' if a['kind']=='excel' else b'w:tc')[role]
            require(re.match(b'<'+tag+rb'[\s>]',files[path][offset:offset+28]),key,uid,offset)
            require(item['text']==row.get('text','') and
                    item['image']==ids.get(row.get('part')),key,uid,item['text'])
            require((item['row'],item['col'],item['span'],max(int(bool(item['row'])),item['rowSpan']))==address(uid,row),key,uid)
            if role=='image':
                require(item['image'] in item['sources'] and
                        any(x['target']==row['part'] for x in ref['graph']['relationships'][path].values()),key,uid)
            if role=='shape':
                require(all(abs(x*9525-y)<1e-4 for x,y in zip(item['rect'],row['emu'],strict=True))
                        and origin['off'][0]==origin['ext'][0]==ids[row['geometry_source']],key,uid)
            if a['kind']=='excel':
                require(('formula' in origin)==row['formula_present'] and
                        ('shared' in origin)==(row['type']=='s') and
                        ('merge' in origin)==bool(row['merge']),key,uid)
            if key.startswith('quarter/') and uid=='1/body/p1':
                require(item['px']==24 and item['bold'] and item['ink']==
                        ('13695C' if 'variant' in key else '15344B'),key,uid)
            result['origins'][uid] = origin
    require(set(result['origins'])==set(ref['visible']),key)
    result['mixedRuns'] = [k for k,v in result['origins'].items() if 'mixedRun' in v]
    return result


def boundaries(inputs):
    checked = {}
    def stop(label,data,status=None):
        a = run(data)
        require(a['status'] in ({status} if status else {'invalid','unsupported'}) and
                not a.get('pages') and not a.get('model'),label,a.get('status'))
        checked[label] = a['status']
        return a
    for key in [Q,'examples/tracker.xlsx','CT-176/title.pptx']:
        files = unpack(inputs[key])
        data = pack(dict(reversed(list(files.items()))))
        a = run(data)
        require(a['status']=='strict' and [[t['text'] for t in p['items']] for p in a['pages']]==
                [[t['text'] for t in p['items']] for p in run(inputs[key])['pages']],key)
        checked['reverse/'+key] = a['status']
    data = bad_filter(inputs[Q])
    a = stop('bad-filter',data,'invalid')
    require(a['part']==list(unpack(data)).index('word/media/image3.png')+1,'bad PNG diagnostic')
    for which,part,old,new in [
            ('MCE','word/stylesWithEffects.xml',b'<w:styles ',b'<w:styles mc:MustUnderstand="w14" '),
            ('settings','word/settings.xml',b'<w:settings ',b'<w:settings xmlns:u="urn:u" u:flag="1" '),
            ('metadata','docProps/core.xml',b'</cp:coreProperties>',b'<u:req xmlns:u="urn:u"/></cp:coreProperties>'),
            ('visibility','word/settings.xml',b'</w:settings>',b'<w:showHiddenText/></w:settings>'),
            ('theme-child','word/theme/theme1.xml',b'<a:solidFill>',b'<a:solidFill><a:unknown/>'),
            ('theme-color','word/theme/theme1.xml',b'val="phClr"',b'val="unknown"'),
            ('theme-percent','word/theme/theme1.xml',b'pos="0"',b'pos="-3"'),
            ('theme-angle','word/theme/theme1.xml',b'<a:lin ang="',b'<a:lin ang="XX'),
            ('missing-color','word/theme/theme1.xml',b'<a:accent2>',b'<a:accent3>'),
            ('image-kind','[Content_Types].xml',b'image/png',b'image/jpeg')]:
        files = unpack(inputs[Q])
        require(old in files[part],which)
        files[part] = files[part].replace(old,new,1)
        stop(which,pack(files))
    chart = 'ppt/charts/chart1.xml'
    files = unpack(inputs[P])
    files[chart],n = re.subn(rb'(<c:(?:axId|crossAx) val=")-',rb'\1',files[chart])
    require(n==6,n)
    stop('positive-axis',pack(files),'unsupported')
    files[chart] = files[chart].replace(b'r:id="rId1"',b'r:id="missing"')
    stop('externalData',pack(files),'invalid')
    d1 = next(d for name,d,*_ in trials() if name=='D1/Transitional/levels')
    for d,tag,role in [(d1,'hdr','header'),(inputs[Q],'comments','comments'),
                       (inputs['examples/meeting.pptx'],None,'image')]:
        files = unpack(d)
        if tag:
            p = 'word/_rels/document.xml.rels'
            target = 'other.xml'
            path = 'word/'+target
            mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.'+role+'+xml'
            inner = '<w:p><w:hyperlink r:id="missing"/></w:p>'
            if role=='comments':
                inner = '<w:comment w:id="7" w:author="x">'+inner+'</w:comment>'
            files[path] = f'<w:{tag} xmlns:w="{W}" xmlns:r="{R}">{inner}</w:{tag}>'.encode()
        else:
            p = 'ppt/slides/_rels/slide1.xml.rels'
            target = '../media/extra.png'
            path = 'ppt/media/extra.png'
            mime = 'image/png'
            files[path] = unpack(inputs[Q])['word/media/image2.png']
        files[p] = files[p].replace(b'</Relationships>',f'<Relationship Id="audit" Type="{R}/{role}" Target="{target}"/></Relationships>'.encode())
        ct = '[Content_Types].xml'
        files[ct] = files[ct].replace(b'</Types>',f'<Override PartName="/{path}" ContentType="{mime}"/></Types>'.encode())
        stop('unused-'+role,pack(files),'unsupported')
    return checked


def main():
    from rich_excel import excel
    from rich_word import word
    from rich_slides import slides
    cases,truth = controls()
    inputs = {key:data for key,(data,_) in cases.items()}
    docs = {ref['id']:check_document(cases[ref['id']][0],ref,cases[ref['id']][1])
            for ref in json.loads((RC0/'truth.json').read_bytes())}
    additional = {}
    for ref in json.loads((RC0/'truth.json').read_bytes()):
        key = ref['id']
        if key in DUPLICATES:
            inputs[key] = distinct(inputs[key])
            additional[key] = check_document(inputs[key],ref,cases[key][1])
    checks = {fn.__name__:fn(inputs) for fn in [boundaries,excel,word,slides]}
    result = dict(binary=digest(BIN.read_bytes()),truth=truth,documents=docs,checks=checks,distinct=additional,
                  badFilter=digest(bad_filter(inputs[Q])))
    REPORT.parent.mkdir(exist_ok=True,parents=True)
    REPORT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('RC0 native documents',len(docs),'additional checks',{k:len(v) for k,v in checks.items()})


if __name__=='__main__':
    main()
