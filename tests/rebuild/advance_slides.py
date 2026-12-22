"""P1–P6: source -> host -> Worker -> SVG -> shadow pixels, using fixed OOXML expectations."""
from base64 import b64encode
from copy import deepcopy
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
import re
import subprocess
import sys
from threading import Thread

from PIL import Image, ImageChops, ImageDraw, ImageStat
from playwright.sync_api import sync_playwright

from advance_observe import OBS, OLD, SLIDE
from candidate_browser import CandidateHandler, ROOT, WASM, browser_font, ensure, vertical
from format_screen import rgb
from formats import BIN, digest, unpack
from rich import pack
from rich_screen import controls, OPEN, AUDIT, RECOVERY

EVIDENCE = ROOT/'tests/fixtures/advance'
REPORT = ROOT/'target/advance/slides.json'
PART = 'ppt/slides/slide1.xml'
LAYOUT = 'ppt/slideLayouts/slideLayout1.xml'
MASTER = 'ppt/slideMasters/slideMaster1.xml'
THEME = 'ppt/theme/theme1.xml'
FIELDS = ('rect','text','ink','px','bold','align','fill','insets','anchor','shadow')
REF = 'd108295f752ae469e9eee6519a1657f8f6a25209303dbe8327379dc6d58e4615'


def change(raw, old, new, shape=None, path=PART):
    parts = unpack(raw)
    xml = parts[path]
    start, end = 0, len(xml)
    if shape:
        start, end = span(xml, shape)
    block = xml[start:end]
    ensure(old.encode() in block, (path, shape, old))
    parts[path] = xml[:start]+block.replace(old.encode(), new.encode(), 1)+xml[end:]
    return pack(parts)


def span(xml, shape):
    matches = [m.span() for m in re.finditer(b'<p:sp>.*?</p:sp>', xml, re.S)
               if f'<p:cNvPr id="{shape}" '.encode() in m.group()]
    ensure(len(matches)==1, shape)
    return matches[0]


def cases():
    corpus, truth = controls()
    raw = corpus[SLIDE][0]
    data = (EVIDENCE/'reference.json').read_bytes()
    ensure(digest(data)==REF, 'P1–P6 reference changed')
    rows = json.loads(data)['documents'][SLIDE]['visible']
    base = {}
    for n in range(2,14):
        r = rows[f'1/shape{n}']
        base[n] = dict(rect=r['rect'], text=r['text'], fill=r['fill'], insets=r['insets'],
                       anchor={'t':0,'ctr':1,'b':2}[r['anchor']], effect=r['shadow']['idx'],
                       shadow=[r['shadow'][k] for k in ('dx','dy','blurRadius','color','opacity')])
        if r['text']:
            base[n].update(px=r['px'],ink=r['ink'],bold=r['bold'],align={'left':0}[r['align']])
    result = {'meeting':(raw,base)}

    def variant(name, pptx, **changes):
        expected = deepcopy(base)
        expected[6].update(changes)
        result[name] = pptx,expected

    def body(attrs):
        return change(raw,'anchor="ctr" lIns="203200"',attrs,6)

    variant('defaults',body(''),insets=[9.6,4.8,9.6,4.8],anchor=0)
    variant('zero',body('lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"'),
            insets=[0,0,0,0],anchor=0)
    edges = 'lIns="190500" tIns="95250" rIns="381000" bIns="190500"'
    for name,anchor,alignment,align in [('center','ctr','ctr',1),('bottom','b','r',2)]:
        variant(name,change(body(edges+f' anchor="{anchor}"'),'algn="l"',f'algn="{alignment}"',6),
                insets=[20,10,40,20],anchor=align,align=align)
    idx = '<a:effectRef idx="2"'
    variant('first',change(raw,idx,'<a:effectRef idx="1"',6),
            effect=1,shadow=[0,20000/9525,40000/9525,'000000',.38])
    # idx=0 as no effect is a scoped interpretation, not a normative claim.
    variant('index-zero',change(raw,idx,'<a:effectRef idx="0"',6),effect=0,shadow=None)

    def direct(effect):
        return change(raw,'</p:spPr>',effect+'</p:spPr>',6)

    variant('empty',direct('<a:effectLst/>'),effect=None,shadow=None)
    variant('direct',direct('<a:effectLst><a:outerShdw blurRad="19050" dist="114300" dir="0">'
                            '<a:srgbClr val="C02040"><a:alpha val="60000"/></a:srgbClr>'
                            '</a:outerShdw></a:effectLst>'),effect=None,shadow=[12,0,2,'C02040',.6])
    shifted = change(raw,'dist="23000" dir="5400000"','dist="114300" dir="0"',path=THEME)
    horizontal = deepcopy(base)
    for row in horizontal.values():
        row['shadow'][:2] = [12,0]
    result['horizontal'] = shifted,horizontal
    for name,invalid in [
            ('inset-unit',body('lIns="1cm"')),
            ('alpha-unit',change(raw,'val="35000"','val="35%"',path=THEME)),
            ('direct-alpha-unit',change(result['direct'][0],'val="60000"','val="60%"',6)),
            ('bad-index',change(raw,idx,'<a:effectRef idx="99"',6)),
            ('negative',body('lIns="-9525"')),
            ('no-width',body('lIns="3556000" rIns="0"')),
            ('no-height',body('tIns="952500"')),
            ('distance',change(raw,'dist="23000"','dist="3000000"',path=THEME)),
            ('blur',change(raw,'blurRad="40000" dist="23000"','blurRad="700000" dist="23000"',path=THEME))]:
        result[name] = invalid,None
    title = corpus[RECOVERY][0]
    master = change(title,'lIns="91440"','lIns="285750"',path=MASTER)
    layout = change(master,'<a:bodyPr/>','<a:bodyPr lIns="190500" anchor="b"/>',path=LAYOUT)
    slide = change(layout,'<a:bodyPr/>','<a:bodyPr lIns="0"/>')
    for name,doc,left,anchor,lpart,apart in [
            ('master',master,30,1,MASTER,MASTER), ('layout',layout,20,2,LAYOUT,LAYOUT),
            ('slide',slide,0,2,PART,LAYOUT), ('title',title,9.6,1,MASTER,MASTER)]:
        result[name] = doc,{2:dict(text='月次報告',insets=[left,4.8,9.6,4.8],anchor=anchor,
                                   align=1,px=44*96/72,rect=[72,223+2/3,816,154+1/3],
                                   shadow=None,lpart=lpart,apart=apart)}
    return result,truth


def read(binary, data):
    return json.loads(subprocess.check_output([binary],input=data,timeout=8))


def before():
    """One-time observation on the pinned earlier executable. No conformance score."""
    binary = OLD.parent/'office'
    sha = digest(binary.read_bytes())
    ensure(sha=='46e965a2a33772e639a1110d0e9b436f896e3328012845a5fdbd36601051104c','wrong baseline')
    docs = {}
    for key,(data,_) in cases()[0].items():
        result = read(binary,data)
        items = result['pages'][0]['items'] if result.get('pages') else []
        selected = items[4 if len(items)==12 else 0] if items else {}
        docs[key] = dict(sha256=digest(data),status=result['status'],count=len(items),
                         sample={k:selected[k] for k in FIELDS if k in selected})
    for doc in docs.values():
        ref = 'meeting' if doc['count']==12 else 'title'
        doc['sameSampleAsOriginal'] = bool(doc['sample']) and doc['sample']==docs[ref]['sample']
    path = EVIDENCE/'slide-before.json'
    if path.exists():
        earlier = json.loads(path.read_text())
        ensure(earlier['binary']==sha and all(docs[k]==value for k,value in earlier['documents'].items()),
               'baseline drift')
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with (REPORT.parent/'slide-before.json').open('w') as f:
        json.dump(dict(binary=sha,documents=docs),f,ensure_ascii=False,indent=2)
        f.write('\n')


def check_position(parts, n, item, want, key):
    xml = parts[PART]
    start,end = span(xml,n)

    def check(name, part, pos, explicit=True):
        num = list(parts).index(part)+1
        ensure(item['origin'][name]==[num,pos,explicit] and num in item['sources'],
               (key,n,name,item['origin'][name],num,pos,explicit))

    check('element',PART,start)
    for name in ('lIns','tIns','rIns','bIns','anchor'):
        part = PART
        if 'lpart' in want:
            part = {'lIns':want['lpart'],'anchor':want['apart']}.get(name,MASTER)
        source = parts[part]
        body = source.index(b'<a:bodyPr',start if part==PART else 0)
        pos = source.find(name.encode()+b'=',body,source.index(b'>',body))
        check(name,part,body if pos<0 else pos,pos>=0)
    if 'effect' not in want:
        return
    idx = want['effect']
    if idx is None:
        ensure('effectRef' not in item['origin'],(key,n,'direct'))
        part,from_byte = PART,start
    else:
        check('effectRef',PART,xml.index(b'idx=',xml.index(b'<a:effectRef ',start,end),end))
        part = THEME
        styles = list(re.finditer(b'<a:effectStyle>',parts[THEME]))
        from_byte = styles[idx-1].start() if idx else None
    if from_byte is not None:
        check('effectLst',part,parts[part].index(b'<a:effectLst',from_byte))
    if want['shadow'] is None:
        ensure('shadow' not in item['origin'],(key,n,'no shadow'))
        return
    origin = parts[part].index(b'<a:outerShdw',from_byte)
    check('shadow',part,origin)
    for name in ('blurRad','dir','dist'):
        check(name,part,parts[part].index(name.encode()+b'=',origin))
    check('shadowColor',part,parts[part].index(b'val=',origin))
    check('shadowAlpha',part,parts[part].index(b'val=',parts[part].index(b'<a:alpha',origin)))


def equal(a,b,eps=1e-6):
    if isinstance(b,list):
        return isinstance(a,list) and len(a)==len(b) and all(equal(i,j,eps) for i,j in zip(a,b))
    if type(b) in (int,float):
        return type(a) in (int,float) and abs(a-b)<=eps
    return a==b


REJECTIONS = {'bad-index':'structure:invalid','negative':'layout:unsupported',
              'no-width':'layout:unsupported','no-height':'layout:unsupported',
              'distance':'layout:limit','blur':'layout:limit',
              'inset-unit':'structure:unsupported','alpha-unit':'structure:unsupported',
              'direct-alpha-unit':'structure:unsupported'}


def native(docs):
    results = {}
    for key,(raw,want) in docs.items():
        result = read(BIN,raw)
        if want is None:
            stage = result['stage'].lower()
            # mp_loaded reports successful read() even when section() later fails.
            load = 'strict' if REJECTIONS[key].startswith('layout:') else 'rejected'
            ensure(result.get('load','rejected')==load,(key,'CLI load',load))
            # The Reader groups the XSD and structural stages into 'structure'.
            ensure(('structure' if stage=='xsd' else stage)+':'+result['status']==REJECTIONS[key]
                   and not result.get('pages'),key)
            results[key] = dict(result=REJECTIONS[key],load=load,stage=stage,sha256=digest(raw))
            continue
        ensure(result['status']==result['load']=='strict',(key,result['status']))
        items = result['pages'][0]['items']
        ensure(len(items)==(12 if len(want)==12 else 2),key)
        parts = unpack(raw)
        for n,expected in want.items():
            item = items[n-2]
            for field in FIELDS:
                if field in expected:
                    ensure(equal(item[field],expected[field]),(key,n,field,item[field],expected[field]))
            check_position(parts,n,item,expected,key)
        results[key] = dict(result='strict',load='strict',sha256=digest(raw),
                            items=[{k:i[k] for k in FIELDS} for i in items])
    return results


def dom(row, expected, context):
    x,y,w,h = expected['rect']
    ensure(equal(row['box'],[x,y,w,h],.05),(context,row['box']))
    if 'fill' in expected:
        ensure(row['fill']=='rgb'+str(rgb(expected['fill'])),(context,row['fill']))
    shadow = expected['shadow']
    css = row['filter']
    if shadow is None:
        ensure(css=='none',(context,css))
    else:
        dx,dy,blur,color,alpha = shadow
        numbers = [float(s) for s in re.findall(r'-?[0-9.]+',css)]
        ensure(css.startswith('drop-shadow(rgba(') and
               equal(numbers,[*rgb(color),alpha,dx,dy,blur/2],.003),(context,css,shadow))
    lines = expected['text'].split('\n') if expected['text'] else []
    ensure([line['text'] for line in row['lines']]==lines,context)
    centers = []
    for i,line in enumerate(row['lines']):
        left,top,right,bottom = expected['insets']
        align = expected['align']
        ax = x+[left,(w+left-right)/2,w-right][align]
        em = expected['px']
        line_height = em*1.25
        extra = h-top-bottom-len(lines)*line_height
        cy = y+top+extra*expected['anchor']/2+(i+.5)*line_height
        actual = [line['xy'][0],line['box'][1]+line['box'][3]/2]
        ensure(line['anchor']==['start','middle','end'][align] and
               abs(actual[0]-ax)<.05 and abs(actual[1]-cy)<1 and abs(line['px']-em)<.001,
               (context,actual,ax,cy,line))
        if 'ink' in expected:
            ensure(line['ink']=='rgb'+str(rgb(expected['ink'])) and line['bold']==expected['bold'],context)
        centers.append(actual)
    return dict(centers=centers,filter=css,rect=row['box'])


def pixels(data):
    # Regions outside shape 6. The background is flat 0xF0F6F6 away from all edges.
    img = Image.open(BytesIO(data)).convert('RGB')
    # The direct effect has sigma=1 px. Start 3 px beyond the bottom at y=352
    # to avoid the horizontal shadow's penumbra while retaining the vertical one.
    return {k:ImageStat.Stat(img.crop(box)).mean for k,box in [
        ('below',(160,355,200,357)), ('right',(431,280,435,320)), ('far',(160,373,200,377))]}


def compare(samples):
    bg = list(rgb('F0F6F6'))
    for key,sample in samples.items():
        ensure(equal(sample['far'],bg,1),(key,sample))
    for k in ('empty','index-zero'):
        ensure(all(equal(s,bg,1) for s in samples[k].values()),(k,samples[k]))
    for k,side in [('meeting','below'),('first','below'),('horizontal','right')]:
        ensure(all(c<plain-6 for c,plain in zip(samples[k][side],bg)),(k,samples[k]))
    for k in ('meeting','first'):
        ensure(equal(samples[k]['right'],bg,3) and
               all(v+6<h for v,h in zip(samples[k]['below'],samples['horizontal']['below'])),samples)
    # Opaque rectangle interior shifted right: fully covered probe, alpha .6.
    composite = [c*.6+plain*.4 for c,plain in zip(rgb('C02040'),bg)]
    ensure(equal(samples['direct']['right'],composite,3) and
           equal(samples['direct']['below'],bg,1),samples['direct'])


def isolated_pixels(page,raw,want):
    # Exclude all interior paint and the boundary pixel from the comparison.
    baseline = Image.open(BytesIO(raw)).convert('RGB')
    counts = {}
    for n,expected in want.items():
        muted = page.screenshot(full_page=True,style=(
            f'#page [data-order="{n-2}"] {{filter:none !important}}'))
        diff = ImageChops.difference(baseline,Image.open(BytesIO(muted)).convert('RGB')).convert('L')
        x,y,w,h = expected['rect']
        ImageDraw.Draw(diff).rectangle((int(x),int(y),int(x+w),int(y+h)),fill=0)
        counts[str(n)] = sum(diff.histogram()[4:])
        # The full bleed background, title and footer have no guaranteed free edge.
        if 4<=n<=12:
            ensure(counts[str(n)]>100,('missing visible shadow',n,counts))
    return counts


def replay(browser,server,docs,report):
    page = browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,
                            service_workers='block')
    base = f'http://127.0.0.1:{server.server_port}'
    allowed = {base+p for p in ['/','/worker.js','/view.js','/wasm.wasm']}
    errors = []

    def route(r):
        if r.request.url in allowed and r.request.method=='GET':
            return r.continue_()
        errors.append('external')
        return r.abort()

    page.context.route('**/*',route)
    for event in ('pageerror','console','websocket','popup'):
        page.on(event,lambda *_:errors.append('page error'))
    page.goto(base+'/#reader')
    page.wait_for_function("typeof reader?.openSection==='function'")
    session = page.context.new_cdp_session(page)
    report.update(browser=browser.version,font=browser_font(page,session),pages=[],pixels={})
    page.evaluate(AUDIT)
    folder = REPORT.with_suffix('')
    folder.mkdir(parents=True,exist_ok=True)
    for num,(key,(data,want)) in enumerate(docs.items(),1):
        reply = page.evaluate(OPEN,[b64encode(data).decode(),num,1])
        state = reply['state']
        # The nested SVG's bounds include text ascent outside the viewport
        # for zero insets. P1 is the painted rect, not the child union.
        rows = page.evaluate(OBS.replace('box:box(g)','box:box(r)'))
        ensure(reply['cleared'] and state['live']==state['queue']==0 and
               state['executions']==state['releases']==len(server.served)==num,(key,state))
        load = report['checks'][key]['load']
        ensure(state['load']==load and len(reply['receipts'])==1 and
               state['documentId']==num and state['requested']==1,(key,reply['result'],state))
        receipt = reply['receipts'][0]
        source = receipt.pop('source')
        ensure(receipt==dict(generation=state['generation'],capacity=state['lastWasmBytes'],
                             load=load),(key,receipt))
        report['checks'][key]['reader'] = reply['result']
        if want is None:
            ensure(reply['result']==source==REJECTIONS[key] and not rows and state['position'] is None and
                   state['history']==state['reserved']==state['committed']==0,(key,reply['result'],state))
            continue
        ensure(reply['result']=='ok' and state['history']==state['position']==1 and
               state['committed']==state['generation'] and 0<state['reserved']<=state['budget'],
               (key,reply['result'],state))
        wire = json.loads(source)['items']
        expected = report['checks'][key]['items']
        ensure(len(wire)==len(rows)==len(expected),key)
        for i,(item,native_item,row) in enumerate(zip(wire,expected,rows)):
            ensure(row['order']==i and all(equal(item[f],native_item[f]) for f in FIELDS),
                   (key,i,'worker/native'))
        observations = {str(n):dom(rows[n-2],entry,(key,n)) for n,entry in want.items()}
        raw = page.screenshot(full_page=True)
        png = folder/(key+'.png')
        png.write_bytes(raw)
        report['pages'].append(dict(case=key,png=str(png.relative_to(ROOT)),pngSha256=digest(raw),
                                    shapes=observations))
        if key=='meeting':
            report['shadowPixels'] = isolated_pixels(page,raw,want)
        if key in ('meeting','first','empty','index-zero','direct','horizontal'):
            report['pixels'][key] = pixels(raw)
    compare(report['pixels'])
    ensure(not errors and len(server.served)==len(docs) and set(server.served)=={report['wasm']},errors)
    report['network'] = dict(responses=len(server.served),blocked=0)
    page.close()


def main():
    ensure(sys.argv[1:] in ([],['--native']),'usage: advance_slides.py [--native]')
    docs,truth = cases()
    binary = digest(BIN.read_bytes())
    checks = native(docs)
    ensure(digest(BIN.read_bytes())==binary,'CLI changed')
    print('PPTX native',len(checks),'cases,',len(REJECTIONS),'rejections')
    if sys.argv[1:]:
        return
    report = dict(wasm=digest(WASM.read_bytes()),binary=binary,reference=REF,truth=truth,checks=checks)
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as pw:
        server.served = []
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with pw.chromium.launch(args=['--no-sandbox'],executable_path=(
                    None if os.environ.get('GITHUB_ACTIONS')=='true' else os.environ.get('CHROME_BIN','/usr/bin/chromium'))) as browser:
                replay(browser,server,docs,report)
        finally:
            server.shutdown()
            thread.join()
    ensure(digest(WASM.read_bytes())==report['wasm'],'WASM changed')
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('PPTX reader',len(report['pages']),'pages, shadow pixels',len(report['pixels']))


if __name__=='__main__':
    main()
