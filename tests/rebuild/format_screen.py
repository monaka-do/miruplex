"""Synthetic P1/X1/D1 browser controls. Scores are per occurrence, never per SVG node."""
from base64 import b64encode
from collections import Counter
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from importlib.metadata import version
from io import BytesIO
import json
import os
import runpy
from threading import Thread

from PIL import Image, ImageColor
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, WASM, browser_font, ensure, vertical
from formats import trials, display_mutations
from itertools import chain
from screen import counts, near

REPORT = ROOT / 'target/pxd/screen.json'
SHOTS = REPORT.parent / 'screen'
ENTRY = ROOT / 'evidence/entry'
KINDS = {'P1': 'pptx', 'X1': 'excel', 'D1': 'word'}
RECOVER = {'P1': 'base', 'X1': 'sparse', 'D1': 'space'}

# Observe the actual Worker response before the Reader accepts or rejects it.
AUDIT = """() => {
    window.receipts = [];
    window.Worker = class extends Worker {
        constructor(...args) {
            super(...args);
            this.addEventListener('message', e=>receipts.push(e.data));
        }
    };
}"""

OPEN = """async ([encoded,id,pos])=>{
    const bytes=Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
    const host=document.getElementById('page'), old=host.firstElementChild;
    const before=reader.snapshot();
    const pending=reader.openSection(bytes,id,pos);
    const cleared=!host.firstChild && !getSelection().toString();
    const result=await pending;
    await document.fonts.ready;
    for(let i=0;i<2;i++) await new Promise(resolve=>requestAnimationFrame(resolve));
    return {result,before,state:reader.snapshot(),cleared,unchanged:old===host.firstElementChild,
            receipts:receipts.splice(0)};
}"""

OBSERVE = """()=>{
    const host=document.getElementById('page'), sel=getSelection();
    const box=node=>{
        const r=node.getBoundingClientRect();
        return [r.x,r.y,r.width,r.height];
    };
    const selected=node=>{
        sel.removeAllRanges(); sel.selectAllChildren(node);
        const value=sel.toString(); sel.removeAllRanges(); return value;
    };
    const segmenter=new Intl.Segmenter('ja',{granularity:'grapheme'});
    const line=t=>{
        const style=getComputedStyle(t);
        const letters=Array.from(segmenter.segment(t.textContent),({segment,index})=>{
            const r=document.createRange();
            r.setStart(t.firstChild,index); r.setEnd(t.firstChild,index+segment.length);
            return [segment,box(r)];
        });
        return {text:t.textContent,selection:selected(t),font:style.fontFamily,
                size:parseFloat(style.fontSize),weight:style.fontWeight,ink:style.fill,
                box:box(t),letters};
    };
    const svg=host.firstElementChild;
    const rows=svg?Array.from(svg.children,g=>{
        const [r,...lines]=g.children;
        if (g.localName!=='svg'||r.localName!=='rect'||lines.some(t=>t.localName!=='text'))
            throw new Error('unexpected SVG child');
        const m=r.getScreenCTM(); return {data:{...g.dataset},box:box(r),frame:box(g),matrix:[m.a,m.b,m.c,m.d],fill:getComputedStyle(r).fill,
                lines:lines.map(line)};
    }):[];
    return {rows,selection:selected(host),text:host.textContent,children:host.childNodes.length,
            page:svg?box(svg):null,state:reader.snapshot()};
}"""


def address(logical):
    if logical.startswith('X1/'):
        return {'D7':(7,4,0), 'A8':(8,1,0), 'A1':(1,1,0)}[logical.split('/')[-1]]
    if '/tbl1/row1/cell' in logical:
        return 1,int(logical[-1]),1
    return 0,0,0


def check_worker(receipts, state, result, kind, position, wanted, key):
    ensure(len(receipts)==1, (key,'Worker reply count'))
    receipt = receipts[0]
    source = receipt.pop('source')
    ensure(receipt==dict(generation=state['generation'],capacity=state['lastWasmBytes'],
                         load=state['load']), (key,'Worker metadata'))
    if result!='ok':
        ensure(source==result, (key,'unexpected failure payload'))
    else:
        body = json.loads(source)
        items = body.pop('items')
        ensure(body==dict(kind=kind,position=position) and len(items)==len(wanted),
               (key,'Worker page identity/count'))
        for item,row in zip(items,wanted):
            r,c,s = address(row['id'])
            rect,px = item.pop('rect'), item.pop('px')
            ensure(item==dict(text=row['text'],row=r,col=c,span=s,bold=row['bold'],
                              fill=row['fill'],ink=row['ink'],turn=row.get('turn',0)) and near(rect,row['rect'])
                   and abs(px-row['px'])<=.01, (row['id'],'Worker item'))
    return sha256(source.encode()).hexdigest()


def fonts_for_lines(session, observed):
    document = session.send('DOM.getDocument')['root']
    nodes = session.send('DOM.querySelectorAll',dict(nodeId=document['nodeId'],selector='#page text'))
    lines = [line for row in observed['rows'] for line in row['lines']]
    ensure(len(lines)==len(nodes['nodeIds']), 'extra text')
    for line,node in zip(lines,nodes['nodeIds']):
        line['fonts'] = session.send('CSS.getPlatformFontsForNode',dict(nodeId=node))['fonts']


def rgb(hexadecimal):
    return ImageColor.getrgb('#'+hexadecimal)


def appearance(line, row):
    expected = row['font']
    families = [expected] if isinstance(expected,str) else expected
    # These samples contain only single-codepoint graphemes. The only color
    # glyph is U+1F600. Match the actual renderer, including its bold face.
    faces = Counter(families[-1] if c=='😀' else families[0] for c in line['text'])
    used = {f['familyName']:f['glyphCount'] for f in line['fonts']}
    return (used==faces and all(not f['isCustomFont'] and
            ('Bold' in f['postScriptName'])==row['bold'] for f in line['fonts'])
            and [f.strip(' "') for f in line['font'].split(',')]==families
            and line['weight']==('700' if row['bold'] else '400')
            and abs(line['size']-row['px'])<=.01 and line['ink']=='rgb'+str(rgb(row['ink'])))


def pixels(line, row, image):
    background = rgb(row['fill'] or 'FFFFFF')
    foreground = rgb(row['ink'])
    samples = []
    for char,(x,y,w,h) in line['letters']:
        ensure(w>0 and h>0, (row['id'],'empty glyph box'))
        if char.isspace():
            continue
        region = image.crop((round(x),round(y),round(x+w),round(y+h)))
        # Require a real mark in each glyph box. An antialiased stroke must
        # also reach the expected color, except for polychrome emoji.
        colors = [color for _,color in region.getcolors(region.width*region.height)]
        contrast = max(max(abs(a-b) for a,b in zip(color,background)) for color in colors)
        error = min(max(abs(a-b) for a,b in zip(color,foreground)) for color in colors)
        samples.append(dict(contrast=contrast,error=error if char!='😀' else None))
    return samples


def measured(row, actual, order, image):
    logical = row['id']
    r,c,s = address(logical)
    kind = KINDS[logical[:2]]
    turn = row.get('turn',0)
    expected_matrix = [(1,0,0,1),(0,1,-1,0),(-1,0,0,-1),(0,-1,1,0)][turn]
    x,y,w,h = row['rect']
    if turn%2:
        x,y,w,h = x+(w-h)/2,y+(h-w)/2,h,w
    box = [x,y,w,h]
    fill = rgb(row['fill'] or 'FFFFFF')
    corners = [(round(x+2),round(y+2)),(round(x+w-3),round(y+h-3))]
    visual = (actual['fill']==('rgb'+str(fill) if row['fill'] else 'none')
              and all(image.getpixel(p)==fill for p in corners))
    data = actual['data']
    identity = (data.get('kind'),data.get('row'),data.get('column'),data.get('span'))==(
        kind,str(r),str(c),str(s))
    structure = (data.get('order')==str(order) and near(actual['box'],box)
                 and near(actual['frame'],box)
                 and all(abs(a-b)<1e-6 for a,b in zip(actual['matrix'],expected_matrix)))
    lines = actual['lines']
    if not row.get('visible',True):
        region = image.crop((round(x+1),round(y+1),round(x+w-1),round(y+h-1)))
        ensure(identity and structure and visual and not lines and
               region.getcolors(1)==[(region.width*region.height,fill)], (logical,'empty paragraph'))
        return None
    readable = identity and [line['text'] for line in lines]==row['text'].split('\n')
    ink = []
    for i,line in enumerate(lines):
        gx,gy,gw,gh = line['box']
        left,top,width,height = actual['box']
        readable &= (left<=gx<gx+gw<=left+width and top<=gy<gy+gh<=top+height)
        structure &= line['selection']==line['text']
        if i:
            structure &= abs(gy-lines[0]['box'][1]-24*i)<=.5
        visual &= appearance(line,row)
        ink.extend(pixels(line,row,image))
    readable &= (len(ink)==sum(not c.isspace() for c in row['text']) and
                 all(p['contrast']>64 for p in ink))
    visual &= all(p['error'] is None or p['error']<96 for p in ink)
    return dict(id=logical,order=order,ink=ink,D=readable,S=readable and structure,
                V=readable and visual,Q=readable and structure and visual)


def capture(page, session, key, position, wanted, state, previous):
    observed = page.evaluate(OBSERVE)
    observed['ax'] = vertical.a11y(session)
    ensure(observed['state']==state, (key,'late state change'))
    png = page.screenshot()
    name = f"{key.replace('/','-')}-{position}.png"
    (SHOTS/name).write_bytes(png)
    image = Image.open(BytesIO(png)).convert('RGB')
    ensure(image.size==(1280,880), 'viewport')
    digest = sha256(png).hexdigest()
    scores = []
    if wanted is None:
        if previous:
            old = previous['observed']
            ensure(digest==previous['pngSha256'] and
                   all(observed[f]==old[f] for f in ('ax','text','selection','children','page')),
                   (key,'previous page changed'))
        else:
            ensure(not observed['children'] and not observed['ax'] and not observed['selection']
                   and image.getcolors(1)==[(1280*880,(255,255,255))], (key,'exposed content'))
    else:
        lines = [line for item in wanted for line in item['text'].split('\n') if line]
        ensure(observed['children']==1 and observed['page']==[0,0,960,720]
               and len(observed['rows'])==len(wanted) and observed['ax']==lines
               and observed['text']==observed['selection'].replace('\n','')==''.join(lines),
               (key,position,'DOM/selection/AX mismatch'))
        fonts_for_lines(session,observed)
        for index,(row,actual) in enumerate(zip(wanted,observed['rows'])):
            score = measured(row,actual,index,image)
            if score is not None:
                ensure(score['Q'], (score,actual))
                scores.append(score)
    return dict(png=name,pngSha256=digest,observed=observed,elements=scores,metrics=counts(scores))


def request(page, session, server, key, data, doc_id, position, status, wanted, previous):
    served = len(server.served)
    reply = page.evaluate(OPEN, [b64encode(data).decode(),doc_id,position])
    result, before, state = reply['result'], reply['before'], reply['state']
    context = (key,position,status,result,state)
    ensure(state['documentId']==doc_id and state['requested']==position
           and state['load']==('strict' if status=='strict' or key.endswith(('/group-cross','/overflow')) else 'rejected')
           and state['generation']==before['generation']+1 and state['peak']<=state['budget']
           and state['executions']==state['releases']==len(server.served)==served+1
           and state['live']==state['queue']==0 and 0<state['lastWasmBytes']<=64<<20, context)
    if before['documentId']!=doc_id:
        ensure(reply['cleared'] and not previous, context)
    history = previous['state']['history'] if previous else 0
    if wanted is not None:
        ensure(status=='strict' and result=='ok' and not reply['unchanged']
               and state['committed']==state['generation'] and state['position']==position
               and state['history']==history+1 and 0<state['reserved']<=state['budget'], context)
    else:
        if status=='strict':
            ensure(result=='meaning:suppressed',context)
        else:
            reasons = ('invalid','invalid-reference') if status=='invalid' else ('unsupported',)
            ensure(result.split(':')[0] in ('package','xml','structure','meaning','layout','drawing')
                   and result.split(':')[-1] in reasons,context)
        ensure(state['history']==history,context)
        if previous:
            ensure(reply['unchanged'] and all(state[f]==previous['state'][f]
                   for f in ('committed','position','reserved')), context)
        else:
            ensure(state['committed']==state['reserved']==0 and state['position'] is None,context)
    if key.endswith(('/group-cross','/overflow')):
        ensure(result=='layout:unsupported',context)
    worker = check_worker(reply['receipts'],state,result,KINDS[key[:2]],position,wanted,key)
    shot = capture(page,session,key,position,wanted,state,previous)
    return dict(position=position,result=result,state=state,workerSha256=worker,**shot)


def summarize(docs):
    pages = [p for d in docs for p in d['pages']]
    visible = [p for p in pages if p['result']=='ok']
    return dict(**counts([s for p in visible for s in p['elements']]),
                expected=Counter(d['status'] for d in docs),
                loads=Counter(d['pages'][0]['state']['load'] for d in docs),visiblePages=len(visible),
                hiddenPages=sum(p['result']=='meaning:suppressed' for p in pages),
                empty=sum(len(p['observed']['rows'])-len(p['elements']) for p in visible),
                recoveries=sum('recovery' in d for d in docs))


def extension(key):
    return key.split('/')[-1].startswith(('group-','toggle-','empty-parent','overflow','same-view','tiny'))


def controls(report):
    raw = (ENTRY/'geometry.json').read_bytes()
    ref = json.loads(raw)
    report['geometrySha256'] = sha256(raw).hexdigest()
    checked = runpy.run_path(str(ENTRY/'geometry.py'))['checked_font']
    report['fonts'] = [checked(f['family'],f['bold']) for f in ref['fonts']]
    if os.getenv('GITHUB_ACTIONS')!='true':
        ensure(report['fonts']==ref['fonts'],'changed test fonts')
    cases, occurrences = {}, {}
    for key,data,status,pages in chain(trials(),display_mutations()):
        ensure(key not in cases and status in ('strict','invalid','unsupported','hold'),key)
        cases[key] = data,status,pages
        if status!='strict':
            continue
        ensure(pages,(key,'missing pages'))
        for position,items in enumerate(pages,1):
            for item in items or []:
                logical = item['id']
                ensure(logical.startswith(key+'/') and logical not in occurrences and
                       item.get('position',position)==position,logical)
                occurrences[logical] = item
    original = [k for k in cases if not extension(k)]
    ensure(Counter(k[:2] for k in original)==dict(P1=32,X1=60,D1=48),'incomplete controls')
    frozen = ref['expectations']
    for logical,row in frozen.items():
        ensure(logical in occurrences and all(occurrences[logical].get(k)==v for k,v in row.items()),
               (logical,'reference drift'))
    ensure(sum(not extension('/'.join(k.split('/')[:3])) for k in occurrences)==182,
           'unexpected control count')
    return cases


def exercise(browser,server,report,cases):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p:p for p in ('/','/worker.js','/view.js','/wasm.wasm')}
    errors, calls = [], Counter()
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
    session.send('DOM.enable')
    session.send('CSS.enable')
    page.evaluate(AUDIT)
    docs = report['documents']
    for i,(key,(data,status,pages)) in enumerate(cases.items(),1):
        previous = None
        doc = docs[key] = dict(sha256=sha256(data).hexdigest(),status=status,pages=[])
        for pos,wanted in enumerate(pages if status=='strict' else [None],1):
            shot = request(page,session,server,key,data,2*i,pos,status,wanted,previous)
            doc['pages'].append(shot)
            if wanted is not None:
                previous = shot
        if doc['pages'][-1]['result']!='ok':
            base = key.rsplit('/',1)[0]+'/'+RECOVER[key[:2]]
            data,success,pages = cases[base]
            # Use a fresh document ID, including after a suppressed last page.
            shot = request(page,session,server,key+'/recovery',data,2*i+1,1,success,pages[0],None)
            doc['recovery'] = dict(key=base,sha256=sha256(data).hexdigest(),**shot)
        ensure(not errors,(key,errors))

    reset = page.evaluate('()=>{reader.clear();return reader.snapshot()}')
    ensure(reset['live']==reset['reserved']==reset['queue']==reset['history']==0 and
           page.evaluate("!document.getElementById('page').firstChild && !receipts.length") and
           not vertical.a11y(session),'uncleared Reader')
    page.close()
    requests = sum(len(d['pages'])+('recovery' in d) for d in docs.values())
    ensure(not errors and len(server.served)==requests and set(server.served)=={report['wasm']},
           (errors,'unexpected WASM responses',len(server.served)))
    report['network'] = dict(responses=requests,blocked=len(errors),paths=calls)
    for group,n in [('P1',64),('X1',70),('D1',46)]:
        originals = [d for k,d in docs.items() if k.startswith(group+'/') and not extension(k)]
        summary = report['groups'][group] = summarize(originals)
        ensure(summary['Q']==summary['D']==summary['N']==n and summary['empty']==(2 if group=='D1' else 0),
               (group,summary))
        for profile in ('Strict','Transitional'):
            prefix = group+'/'+profile
            for ext in (False,True):
                target = 'extensions' if ext else 'profiles'
                rows = [d for k,d in docs.items() if k.startswith(prefix+'/') and extension(k)==ext]
                if rows:
                    report[target][prefix] = summarize(rows)
                    measured = report[target][prefix]
                    ensure(measured['Q']==measured['N'],(target,prefix,'incomplete'))


def main():
    REPORT.unlink(missing_ok=True)
    SHOTS.mkdir(parents=True,exist_ok=True)
    ci = os.environ.get('GITHUB_ACTIONS')=='true'
    report = dict(environment='playwright-ci' if ci else 'R0',playwright=version('playwright'),
                  wasm=sha256(WASM.read_bytes()).hexdigest(),documents={},groups={},
                  profiles={},extensions={})
    cases = controls(report)
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        server.served = []
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'],executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            report['browser'] = browser.version
            ensure(browser.version==('138.0.7204.23' if ci else '156.0.8078.79'), browser.version)
            exercise(browser,server,report,cases)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    ensure(sha256(WASM.read_bytes()).hexdigest()==report['wasm'],'WASM changed')
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('P1 X1 D1:',len(cases),'documents,',report['network']['responses'],'requests,',
          ', '.join(f"{k} Q/N={v['Q']}/{v['N']}" for k,v in report['groups'].items()))


if __name__=='__main__':
    main()
