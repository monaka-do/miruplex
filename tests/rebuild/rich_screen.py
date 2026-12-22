"""Replay the frozen RC0 corpus through Reader. D is observable content, not fidelity."""
from base64 import b64decode, b64encode
from collections import Counter
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from importlib.metadata import version
from io import BytesIO
import json
from math import ceil, floor
import os
import re
import runpy
from threading import Thread
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import zlib

from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, WASM, browser_font, ensure, vertical
from format_screen import AUDIT, OPEN, rgb
from screen import near

RC0 = ROOT / 'tests/fixtures/rc0'
REPORT = ROOT / 'target/rich/screen.json'
SHOTS = REPORT.parent / 'screen'
KINDS = {'pptx':'pptx', 'docx':'word', 'xlsx':'excel'}
RECOVERY = 'CT-176/title.pptx'
NOTICE = '数式は再計算していません。保存値の鮮度は不明です。未保存の計算結果は「未計算」と表示します。'
# Blank objects have no text or image to identify their visible content.
# Source checks: tracker style 15 fill 2; meeting slide1 spPr/solidFill.
PAINT = {('examples/tracker.xlsx','準備状況/'+c):'15344B' for c in ('D8','F8')}
PAINT.update({('examples/meeting.pptx','1/shape2'):'F0F6F6',
              ('examples/meeting.pptx','1/shape4'):'006E63'})

# Hash transferred RGB buffers in the browser, before Playwright serializes them.
READ = """async args=>{
    const reply=await (""" + OPEN + """)(args);
    for(const r of reply.receipts) if('pixels' in r) {
        r.pixels=await Promise.all(r.pixels.map(async p=>{
            if(!(p instanceof Uint8Array)) throw Error('pixel type');
            const h=await crypto.subtle.digest('SHA-256',p);
            return Array.from(new Uint8Array(h),b=>b.toString(16).padStart(2,'0')).join('');
        }));
    }
    return reply;
}"""

OBSERVE = """()=>{
    const host=document.getElementById('page'), svg=host.firstElementChild;
    const box=n=>{
        const b=n.getBoundingClientRect();
        return [b.x,b.y,b.width,b.height];
    };
    const selected=n=>{
        const s=getSelection();
        s.removeAllRanges(); s.selectAllChildren(n);
        const text=s.toString(); s.removeAllRanges(); return text;
    };
    const seg=new Intl.Segmenter('ja',{granularity:'grapheme'});
    const line=t=>{
        // Range geometry in Chromium ignores SVG textLength compression.
        const m=t.getScreenCTM();
        const chars=Array.from(seg.segment(t.textContent),({segment,index})=>{
            const b=t.getExtentOfChar(index);
            const a=new DOMPoint(b.x,b.y).matrixTransform(m);
            const z=new DOMPoint(b.x+b.width,b.y+b.height).matrixTransform(m);
            return [segment,[a.x,a.y,z.x-a.x,z.y-a.y]];
        });
        const s=getComputedStyle(t);
        const rect=box(t);
        const point=new DOMPoint(t.x.baseVal.getItem(0).value,t.y.baseVal.getItem(0).value).matrixTransform(m);
        return {text:t.textContent,selected:selected(t),chars,ink:s.fill,
                x:point.x,centerY:rect[1]+rect[3]/2,length:t.getComputedTextLength(),
                linear:[m.a,m.b,m.c,m.d],squeezed:t.hasAttribute('textLength')||t.hasAttribute('lengthAdjust'),
                px:parseFloat(s.fontSize),bold:s.fontWeight,italic:s.fontStyle,anchor:s.textAnchor};
    };
    const rows=svg?Array.from(svg.children,g=>{
        const [r,...rest]=g.children;
        const image=rest.length===1 && rest[0].matches('g[role=img][aria-label="画像"]')
            && !!rest[0].querySelector('path') && !rest[0].querySelector(':not(path)');
        if(g.localName!=='svg'||r.localName!=='rect'||(!image&&rest.some(t=>t.localName!=='text')))
            throw Error('unexpected drawing');
        const lines=image?[]:rest.map(line);
        const word=g.dataset.kind==='word';
        const clusters=word?Array.from(seg.segment(g.textContent),({segment})=>segment):null;
        return {data:{...g.dataset},box:box(r),frame:box(g),fill:getComputedStyle(r).fill,clusters,
                stroke:getComputedStyle(r).stroke,image,lines};
    }):[];
    return {rows,selection:selected(host),text:host.textContent,children:host.childNodes.length,
            notice:svg?.getAttribute('aria-description')??null,box:svg?box(svg):null,
            state:reader.snapshot()};
}"""


def digest(raw):
    return sha256(raw).hexdigest()


DUPLICATES = ('quarter/sample.docx','quarter/variant.docx')


def distinct(data):
    """Separate synthetic control only. Do not modify the fixed corpus or reader."""
    paths = ['word/document.xml','word/header1.xml','word/footer1.xml']
    output = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(output,'w') as dest:
        for entry in src.infolist():
            raw = src.read(entry)
            if entry.filename in paths:
                j = paths.index(entry.filename)+1
                for name,old,new in [('wp:docPr',1,j),('pic:cNvPr',0,j+3)]:
                    part = f'<{name} id="{old}"'.encode()
                    ensure(raw.count(part)==1,'drawing ID drift')
                    raw = raw.replace(part,f'<{name} id="{new}"'.encode())
            dest.writestr(entry,raw)
    return output.getvalue()


def bad_filter(data: bytes) -> bytes:
    """Change only the last picture's first filter, preserving PNG and ZIP checksums."""
    output = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(output,'w') as dest:
        last = [n for n in src.namelist() if n.startswith('word/media/') and n.endswith('.png')][-1]
        ensure(last=='word/media/image3.png','expected page 2 picture')
        for entry in src.infolist():
            raw = src.read(entry)
            if entry.filename==last:
                # Frozen RGB8 fixture contains IHDR, a single IDAT and IEND.
                end = 41+int.from_bytes(raw[33:37],'big')
                ensure(raw[37:41]==b'IDAT' and raw[end+8:end+12]==b'IEND','PNG fixture drift')
                rows = zlib.decompress(raw[41:end])
                ensure(rows[0]<=4,'unexpected original filter')
                body = b'IDAT'+zlib.compress(b'\x05'+rows[1:])
                raw = (raw[:33]+(len(body)-4).to_bytes(4,'big')+body+
                       zlib.crc32(body).to_bytes(4,'big')+raw[end+4:])
            dest.writestr(entry,raw)
    return output.getvalue()


def controls():
    frozen = (RC0/'truth.json').read_bytes()
    ensure(digest(frozen)=='036a2cb7e1533b6a77d7ee67cdd401fb4459413672d2bb2e0caa0a1231888863',
           'RC0 reference changed')
    inputs = runpy.run_path(str(RC0/'truth.py'))['inputs']
    cases = {}
    for ref in json.loads(frozen):
        key = ref['id']
        data = inputs[key]
        ensure(key not in cases and digest(data)==ref['sha256'] and
               len(ref['visible'])==ref['N'], (key,'input or population drift'))
        positions = {}
        for name,row in ref['visible'].items():
            positions.setdefault(name.split('/')[0],[]).append((name,row))
        ensure(ref['load']==('strict' if positions else 'reject'), key)
        cases[key] = (data,list(positions.values()) or [None])
    ensure(set(cases)==set(inputs) and len(cases)==10,'incomplete RC0')
    return cases,digest(frozen)


def address(name, row):
    if row['kind']!='cell':
        return 0,0,0,0
    cell = name.split('/')[-1]
    if 'columns' in row:
        y,x = re.fullmatch(r'r(\d+)c(\d+)',cell).groups()
        return int(y),int(x),row['columns'],row['rows']
    # The frozen Excel corpus uses only single-letter columns.
    end = (row['merge'] or cell).split(':')[-1]
    y,x = int(cell[1:]),ord(cell[0])-64
    return y,x,ord(end[0])-63-x,int(end[1:])-y+1


def word_wire(archive, size, items, wanted, context):
    """Independent checks for these one-section, horizontal synthetic documents."""
    w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    body = ET.fromstring(archive.read('word/document.xml')).find(w+'body')
    section = body.find(w+'sectPr')
    margins = section.find(w+'pgMar')
    width,height = [int(section.find(w+'pgSz').get(w+k))/15 for k in ('w','h')]
    top,right,bottom,left = [int(margins.get(w+k))/15 for k in ('top','right','bottom','left')]
    ensure(near(size,[width,height]),(context,'section size'))
    paras = body.findall(w+'p')
    for item,(uid,ref) in zip(items,wanted,strict=True):
        tags = uid.split('/')
        role = (0 if 'header' in tags else 3 if 'footer' in tags else
                2 if ref['kind'] in ('image','cell') else 1)
        paging = item['paging']
        ensure(type(paging)==list and len(paging)==6 and all(type(n) in (int,float) for n in paging)
               and abs(paging[0]-top)<1e-6,(context,uid,'paging'))
        if role in (0,3):
            ensure(paging[1:]==[0]*5,(context,uid,'margin block'))
        elif role==1:
            ensure(paging[1]>=1 and near(paging[2:4],[item['rect'][1],item['rect'][3]])
                   and paging[4] in range(8),(context,uid,'paragraph block'))
        flow = item['flow']
        ensure(type(flow)==list and len(flow)==3 and all(type(n) in (int,float) for n in flow)
               and flow[0]==role and abs(flow[2]-(height-bottom))<=1e-6,(context,uid,'flow',flow))
        x,y,width0,h = item['rect']
        if role in (1,2):
            ensure(top-1e-6<=y and y+h<=height-bottom+1e-6,(context,uid,'body limit'))
        else:
            ensure(y+h<=top+1e-6 if role==0 else y>=height-bottom-1e-6,(context,uid,'margin'))
        if role==1:
            ensure(item['line']==0 and near([x-flow[1],x+width0],[left,width-right]),
                   (context,uid,'body interval'))
            # RC0 paragraph indices include explicit page-break paragraphs.
            match = re.fullmatch(r'[0-9]+/body/p([0-9]+)',uid)
            if match:
                para = paras[int(match[1])-1]
                ind = para.find(w+'pPr/'+w+'ind')
                first = int(ind.get(w+'firstLine','0'))/15 if ind is not None else 0
                ensure(abs(flow[1]-first)<1e-6,(context,uid,'first line',flow[1],first))
        else:
            ensure(flow[1]==0,(context,uid,'unexpected indentation'))


def worker(reply, data, kind, pos, wanted, context):
    state = reply['state']
    ensure(len(reply['receipts'])==1,context)
    receipt = reply['receipts'][0]
    source = receipt.pop('source')
    pixels = receipt.pop('pixels',[])
    ensure(receipt==dict(generation=state['generation'],capacity=state['lastWasmBytes'],
                         load=state['load']),context)
    if not wanted:
        ensure(source=='structure:invalid' and not pixels,context)
        return None,[],digest(source.encode())
    body = json.loads(source)
    items,size = body.pop('items'),body.pop('size')
    ensure(body==dict(kind=kind,position=pos) and len(items)==len(wanted)
           and len(size)==2 and all(24<=v<=4096 for v in size) and size[0]*size[1]<=8_000_000,context)
    images = []
    with ZipFile(BytesIO(data)) as archive:
        for item,(name,row) in zip(items,wanted):
            fields = set('text rect px bold fill ink row col span turn align italic border rowSpan line image'.split())
            if kind=='word':
                fields.update(('flow','paging'))
            if kind=='pptx':
                fields.update(('insets','anchor','shadow'))
            if kind=='excel':
                fields.update(('wrap','missing'))
                ensure(type(item['wrap'])==bool and item['missing'] is False,(context,name,'stored'))
            ensure(set(item)==fields and item['text']==row.get('text','')
                   and item['turn']==0,(context,name,'unexpected Worker output'))
            if row['kind']=='image':
                raw = archive.read(row['part'])
                ensure(b64decode(item['image'],validate=True)==raw,(context,name,'PNG part'))
                picture = item['image'] = Image.open(BytesIO(raw)).convert('RGB')
                images.append(digest(picture.tobytes()))
            else:
                ensure(item['image'] is None,(context,name,'extra image'))
    if kind=='word':
        with ZipFile(BytesIO(data)) as archive:
            word_wire(archive,size,items,wanted,context)
    ensure(pixels==images,(context,'decoded image mismatch'))
    return size,items,digest(source.encode())


def crop(image, box):
    x,y,w,h = box
    return image.crop((floor(x),floor(y),ceil(x+w),ceil(y+h)))


def measured(key, kind, order, expected, item, actual, screen, marks):
    name,row = expected
    box = actual['box']
    r,c,s,h = address(name,row)
    values = item['row'],item['col'],item['span'],item['rowSpan']
    ensure((r,c,s,h)==(*values[:3],max(int(bool(r)),values[3])) and
           actual['data']==dict(order=str(order),kind=kind,row=str(r),column=str(c),
                                span=str(s),rowSpan=str(values[3])), (key,name,'identity',actual['data']))
    ensure(near(box,item['rect']) and near(actual['frame'],box) and
           ('emu' not in row or near(box,[n/9525 for n in row['emu']])) and
           actual['fill']==('rgb'+str(rgb(item['fill'])) if item['fill'] else 'none') and
           actual['stroke']==('rgb'+str(rgb('64748B')) if item['border'] else 'none'),
           (key,name,'placement',box))
    result = dict(id=name,order=order,kind=row['kind'],box=box,D=True)
    text = row.get('text','')
    rendered_lines = [line['text'] for line in actual['lines']]
    expected_lines = text.split('\n') if text else []
    if (kind=='excel' and item['wrap']) or (kind=='word' and item['flow'][0]==1):
        # Preserve every explicit break, even when soft breaks add more lines.
        pos = 0
        for part in expected_lines:
            joined = ''
            while pos<len(rendered_lines) and len(joined)<len(part):
                joined += rendered_lines[pos]
                pos += 1
            ensure(joined==part,(key,name,'lost characters or explicit break'))
        ensure(pos==len(rendered_lines) and all(rendered_lines),(key,name,'extra line'))
    else:
        ensure(rendered_lines==expected_lines,(key,name,'DOM content'))
    ensure(actual['image']==(row['kind']=='image'),(key,name,'DOM image'))
    if actual['image']:
        source = item['image']
        rendered = crop(screen,box)
        reference = source.resize(rendered.size,Image.Resampling.BOX)
        error = max(ImageStat.Stat(ImageChops.difference(reference,rendered)).mean)
        ensure(error<24 and rendered.getcolors(2) is None,(key,name,'image content',error))
        result.update(rgbSha256=digest(source.tobytes()),maxChannelMeanError=error)
    elif not text:
        paint = PAINT[key,name]
        region = crop(screen,box)
        count = sum(n for n,color in region.getcolors(region.width*region.height) if color==rgb(paint))
        ensure(item['fill']==paint and count>region.width*region.height*.05,(key,name,'missing fill'))
        result.update(fill=paint,visiblePixels=count)
    else:
        contrasts = []
        for line in actual['lines']:
            ensure(line['selected']==line['text'] and line['ink']=='rgb'+str(rgb(item['ink']))
                   and line['anchor']==('start','middle','end')[item['align']]
                   and abs(line['px']-item['px'])<.01 and line['bold']==('700' if item['bold'] else '400')
                   and line['italic']==('italic' if item['italic'] else 'normal'),(key,name,'text style/selection'))
            for char,bounds in line['chars']:
                if char.isspace():
                    continue
                ensure(min(bounds[2:])>0,(key,name,'empty glyph'))
                contrast = max(high for _,high in crop(marks,bounds).getextrema())
                ensure(contrast>12,(key,name,'invisible glyph',char,bounds))
                contrasts.append(contrast)
        result.update(graphemes=len(contrasts),minContrast=min(contrasts))
    return result


def word_position(key, uid, item, actual, advance, marks, top):
    # Reconstruct final rectangles independently of the Reader layout. The
    # Worker carries a one-line rectangle with the first-line indent included.
    role,indent,limit = item['flow']
    x,y,w,h = item['rect']
    lines = actual['lines']
    count = len(lines)
    offset = advance if role in (1,2) else 0
    extra = h*(count-1) if role==1 else 0
    if role==1:
        ensure(count>0 and y+offset+h+extra<=limit+1e-6,(key,uid,'paragraph overflow'))
        if key=='examples/plan.docx':
            ensure(count==(2 if uid in ('1/body/p5','1/body/p7','1/body/p9') else 1),
                   (key,uid,'plan line count',count))
        if any(k in key for k in DUPLICATES) or key=='recovery':
            ensure(count==(2 if uid in ('1/body/p2','1/body/p5','1/body/p6','2/body/p13') else 1),
                   (key,uid,'quarter line count',count))
    elif role==2:
        ensure(y+offset+h<=limit+1e-6,(key,uid,'table or image overflow'))
    expand = indent if extra else 0
    final = [x-expand,top+y+offset,w+expand,h+extra]
    proof = dict(role=role,indent=indent,limit=limit,advance=offset,sourceRect=item['rect'],lines=[])
    ensure([c for line in lines for c,_ in line['chars']]==actual['clusters'],
           (key,uid,'grapheme split'))
    for i,line in enumerate(lines):
        a,b,c,d = line['linear']
        ensure(not line['squeezed'] and abs(a-1)<1e-3 and abs(b)+abs(c)<1e-5 and d>0,
               (key,uid,i,'horizontal scaling'))
        inset = 4 if item['row'] else 0
        start = x + inset - (indent if i else 0)
        end = x+w-inset
        anchor = [start,(start+end)/2,end][item['align']]
        ensure(abs(line['x']-anchor)<=.5 and line['length']<=end-start+.5,
               (key,uid,i,'text interval',line['x'],anchor,line['length'],end-start))
        if role==1:
            center = top+y+advance+(i+.5)*h
            ensure(abs(line['centerY']-center)<=1,(key,uid,i,'pitch',line['centerY'],center))
        ink = [max(hi for _,hi in crop(marks,box).getextrema()) for c,box in line['chars'] if not c.isspace()]
        proof['lines'].append(dict(text=line['text'],x=line['x'],centerY=line['centerY'],
                                   minContrast=min(ink,default=None)))
    return dict(item,rect=final),advance+extra,proof


def measure_page(key,kind,wanted,items,rows,screen,marks,top=0):
    elements = []
    advance = 0
    for order,(expected,item,actual) in enumerate(zip(wanted,items,rows,strict=True)):
        if kind=='word':
            item,advance,proof = word_position(key,expected[0],item,actual,advance,marks,top)
        result = measured(key,kind,order,expected,item,actual,screen,marks)
        if kind=='word':
            result['word'] = proof
        elements.append(result)
    return elements


def capture(page, session, key, kind, pos, wanted, state, size, items):
    obs = page.evaluate(OBSERVE)
    tree = session.send('Accessibility.getFullAXTree')['nodes']
    def names(role):
        return [n['name']['value'] for n in tree if not n['ignored'] and n['role']['value']==role]
    ensure(obs['state']==state,(key,pos,'late state change'))
    png = page.screenshot(full_page=True)
    name = f"{key.replace('/','-')}-{pos}.png"
    (SHOTS/name).write_bytes(png)
    screen = Image.open(BytesIO(png)).convert('RGB')
    result = dict(png=name,pngSha256=digest(png),elements=[],size=size)
    if not wanted:
        ensure(not obs['children'] and not obs['selection'] and not obs['text'] and
               not names('StaticText') and not names('image') and
               screen.getcolors(1)==[(screen.width*screen.height,(255,255,255))],(key,'leak'))
        return result
    lines = [line for _,e in wanted for line in e.get('text','').split('\n') if line]
    images = sum(e['kind']=='image' for _,e in wanted)
    ensure(obs['children']==1 and near(obs['box'],[0,0,*size]) and len(obs['rows'])==len(wanted)
           and obs['text']==obs['selection'].replace('\n','')==''.join(lines),(key,pos,'DOM/selection'))
    if kind in ('excel','word'):
        lines = [l['text'] for r in obs['rows'] for l in r['lines']]
    ensure(names('StaticText')==lines and names('image')==['画像']*images,(key,pos,'AX order or image'))
    ensure(obs['notice']==(NOTICE if kind=='excel' else None)
           and state.get('notice')==('cached-values' if kind=='excel' else None),(key,pos,'cache notice'))
    # Compare with the same rendered scene minus text. This prevents fills,
    # borders and underlying shapes from being mistaken for visible glyphs.
    blank = page.screenshot(full_page=True,style='#page text {visibility:hidden !important}')
    marks = ImageChops.difference(screen,Image.open(BytesIO(blank)).convert('RGB'))
    result['elements'] = measure_page(key,kind,wanted,items,obs['rows'],screen,marks)
    result.update(selectionAndAX=True,notice=obs['notice'])
    return result


def request(page, session, server, key, data, doc_id, pos, wanted):
    count = len(server.served)
    reply = page.evaluate(READ,[b64encode(data).decode(),doc_id,pos])
    result,before,state = reply['result'],reply['before'],reply['state']
    context = (key,pos,result,state)
    ensure(state['documentId']==doc_id and state['requested']==pos and
           state['generation']==before['generation']+1 and state['peak']<=state['budget'] and
           state['executions']==state['releases']==len(server.served)==count+1 and
           state['live']==state['queue']==0 and 0<state['lastWasmBytes']<=64<<20,context)
    if pos==1:
        ensure(before['documentId']!=doc_id and reply['cleared'],context)
    if wanted:
        ensure(state['load']=='strict' and result=='ok' and not reply['unchanged'] and
               state['committed']==state['generation'] and state['position']==state['history']==pos
               and 0<state['reserved']<=state['budget'],context)
    else:
        ensure(state['load']=='rejected' and result=='structure:invalid' and
               state['committed']==state['history']==state['reserved']==0 and state['position'] is None,context)
    kind = KINDS[key.split('.')[-1]]
    size,items,worker_hash = worker(reply,data,kind,pos,wanted,context)
    shot = capture(page,session,key,kind,pos,wanted,state,size,items)
    return dict(position=pos,result=result,state=state,workerSha256=worker_hash,**shot)


def summarize(docs,missing=0):
    pages = [p for d in docs for p in d['pages']]
    elements = [e for p in pages for e in p['elements']]
    n,d = len(elements)+missing,sum(e['D'] for e in elements)
    return dict(N=n,D=d,E=100*d/n,Q=None,F=None,S=None,V=None,fidelityUnchecked=n,
                images=sum(e['kind']=='image' for e in elements),loads=Counter(doc['load'] for doc in docs),
                visiblePages=sum(p['result']=='ok' for p in pages),recoveries=sum('recovery' in d for d in docs))


def exercise(browser, server, report, cases):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p:p for p in ('/','/worker.js','/view.js','/wasm.wasm')}
    errors,calls = [],Counter()
    page = browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,
                            service_workers='block')
    def route(r):
        if r.request.url not in allowed or r.request.method!='GET':
            errors.append('unexpected request')
            return r.abort()
        calls[allowed[r.request.url]] += 1
        r.continue_()
    page.context.route('**/*',route)
    for event in ('pageerror','websocket','console','popup'):
        page.on(event,lambda _,name=event: errors.append(name))
    page.goto(origin+'/#reader')
    page.wait_for_function("typeof reader?.openSection==='function'",timeout=5000)
    ensure(page.evaluate("typeof window.viewer==='undefined' && devicePixelRatio===1 && "
                         "visualViewport.scale===1 && !scrollX && !scrollY"),'wrong reader or zoom')
    session = page.context.new_cdp_session(page)
    report['platformFont'] = browser_font(page,session)
    page.evaluate(AUDIT)
    docs = report['documents']
    extra = 'bad-filter.docx'
    for key in DUPLICATES:
        data,wanted = cases[key]
        cases['distinct/'+key] = distinct(data),wanted
        cases[key] = data,[None]
    cases[extra] = bad_filter(cases['distinct/'+DUPLICATES[0]][0]),[None]
    for i,(key,(data,pages)) in enumerate(cases.items(),1):
        shots = [request(page,session,server,key,data,2*i,p,wanted) for p,wanted in enumerate(pages,1)]
        doc = docs[key] = dict(sha256=digest(data),load=shots[0]['state']['load'],pages=shots)
        if doc['load']=='rejected':
            title,controls = cases[RECOVERY]
            shot = request(page,session,server,key+'/recovery.pptx',title,2*i+1,1,controls[0])
            doc['recovery'] = dict(key=RECOVERY,sha256=digest(title),**shot)
        ensure(not errors,(key,errors))
    reset = page.evaluate('()=>{reader.clear();return reader.snapshot()}')
    ensure(reset['live']==reset['reserved']==reset['queue']==reset['history']==0 and
           page.evaluate("!document.getElementById('page').firstChild && !receipts.length") and
           not vertical.a11y(session),'uncleared Reader')
    page.close()
    ensure(not errors and len(server.served)==24 and set(server.served)=={report['wasm']},
           (errors,'unexpected WASM responses',len(server.served)))
    report['network'] = dict(responses=len(server.served),blocked=len(errors),paths=calls)
    for key,doc in docs.items():
        if 'recovery' in doc:
            ensure(all(doc['recovery'][k]==docs[RECOVERY]['pages'][0][k] for k in ('pngSha256','workerSha256')),
                   (key,'recovery differs'))
    report['controls'] = {'bad-filter':docs.pop(extra)}
    report['distinct'] = {k:docs.pop('distinct/'+k) for k in DUPLICATES}
    comparison = report['comparison'] = summarize(list(report['distinct'].values()))
    ensure(comparison['D']==comparison['N']==138 and comparison['images']==10,comparison)
    for suffix,kind in KINDS.items():
        report['groups'][kind] = summarize([d for k,d in docs.items() if k.endswith('.'+suffix)],138 if kind=='word' else 0)
    total = report['total'] = summarize(list(docs.values()),138)
    ensure(total['visiblePages']==10 and total['recoveries']==4 and total['images']==0
           and total['D']==439 and total['N']==577,total)


def main():
    REPORT.unlink(missing_ok=True)
    SHOTS.mkdir(parents=True,exist_ok=True)
    cases,truth = controls()
    ci = os.environ.get('GITHUB_ACTIONS')=='true'
    report = dict(playwright=version('playwright'),wasm=digest(WASM.read_bytes()),truth=truth,
                  documents={},groups={},scope='RC0 synthetic only; Office fidelity unassessed')
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        server.served = []
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with api.chromium.launch(args=['--no-sandbox'],executable_path=(
                    None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium'))) as browser:
                report['browser'] = browser.version
                exercise(browser,server,report,cases)
        finally:
            server.shutdown()
            thread.join()
    ensure(digest(WASM.read_bytes())==report['wasm'],'WASM changed')
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('RC0 synthetic Reader:',report['total'])


if __name__=='__main__':
    main()
