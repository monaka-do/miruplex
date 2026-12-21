"""W-DRAW-ID-01/0.2 opt-in tests. R0 expectations and the archive remain unchanged."""
import argparse
from base64 import b64encode
from collections import Counter
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
import re
import subprocess
from threading import Thread

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, WASM, browser_font, ensure, vertical
from format_screen import AUDIT
from formats import BIN, digest, run, unpack
from rich import check_graph, pack
import rich_screen as rc

RULE = 'W-DRAW-ID-01/0.2'
NOTICE = '描画番号の重複を閲覧中だけ調整しました。原本は変更していません'
MAIN, HEADER, FOOTER = ('word/'+part+'.xml' for part in ('document','header1','footer1'))
REPORT = ROOT/'target/advance/word.json'
SHOTS = REPORT.parent/'word'


def trial(data):
    return json.loads(subprocess.run([BIN,'--trial'],input=data,stdout=subprocess.PIPE,
                                     check=True,timeout=15).stdout)


def mapping(parts):
    """Independent oracle, in document order even when the ZIP directory is reversed."""
    slots = []
    for path in (MAIN,HEADER,FOOTER):
        for tag in ('wp:docPr','pic:cNvPr'):
            m, = re.finditer(rb'<'+tag.encode()+rb' (id="([0-9]+)")',parts[path])
            slots.append((path,tag.split(':')[1],int(m[2]),m.start(1),*m.span(2)))
    occupied = {s[2] for s in slots}
    seen,changes,fixed = {},[],parts.copy()
    for path,kind,old,byte,start,end in slots:
        part = list(parts).index(path)+1
        if (kind,old) in seen:
            new = min(set(range(1,11))-occupied)
            occupied.add(new)
            prior,origin = seen[kind,old]
            changes.append(dict(part=part,byte=byte,start=start,end=end,kind=kind,
                                old=old,new=new,prior=prior,priorByte=origin))
        else:
            seen[kind,old] = part,byte
    # This comparison is only an independent synthetic control. The candidate
    # must retain every original byte and the original XML source positions.
    for row in reversed(changes):
        path = list(parts)[row['part']-1]
        raw = fixed[path]
        fixed[path] = raw[:row['start']]+str(row['new']).encode()+raw[row['end']:]
    return changes,fixed


def assignment(key,data,ref=None):
    files = unpack(data)
    changes,fixed = mapping(files)
    first = changes[0]
    strict = dict(status='invalid',stage='Structure',part=first['part'],byte=first['byte'])
    expected = dict(rule=RULE,changes=changes,part=first['part'],byte=first['byte'])
    ensure(run(data)==strict,(key,'strict collision not at expected position'))
    got = trial(data)
    ensure(got.get('status')==got.get('load')=='trial' and got.get('retained') is True and
           got.get('trial')==expected,(key,'incorrect trial diagnosis or change set',got.get('status')))
    control = run(pack(fixed))
    ensure(control['status']==control['load']=='strict' and 'trial' not in control and
           got['model']==control['model'],(key,'model mismatch'))
    if ref:
        check_graph(ref,files,got['model'],{k:i for i,k in enumerate(files,1)})
    for p,c in zip(got['pages'],control['pages'],strict=True):
        for item,other in zip(p['items'],c['items'],strict=True):
            # An overlay never shifts origin. The concrete comparison can shift
            # byte offsets only when a later, multi-digit duplicate is shortened.
            for name,(part,off,_) in item['origin'].items():
                orig = list(files.values())[part-1]
                ensure(0<=off<len(orig),(key,name,'origin out of bounds'))
                delta = sum(len(str(a['new']))-len(str(a['old'])) for a in changes
                            if a['part']==part and a['end']<=off)
                ensure(other['origin'][name][1]==off+delta,(key,name,'origin not anchored to source'))
                other['origin'][name][1] = off
    ensure(got['pages']==control['pages'] and [len(p['items']) for p in got['pages']]==[36,33],
           (key,'layout or provenance drift'))
    ensure(run(data)==strict,(key,'strict after opt-in'))
    return dict(sha256=digest(data),strict=strict,rule=RULE,count=len(changes),retained=True,
                match=True,changesSha256=digest(json.dumps(expected,sort_keys=True).encode()))


def mutate(base,path,old,new):
    ensure(old in base[path],(path,old))
    return {**base,path:base[path].replace(old,new,1)}


def seeds(base):
    def ids(values):
        parts = base
        for path,pair in zip((MAIN,HEADER,FOOTER),values,strict=True):
            for tag,old,new in zip(('wp:docPr','pic:cNvPr'),(1,0),pair,strict=True):
                parts = mutate(parts,path,f'<{tag} id="{old}"'.encode(),f'<{tag} id="{new}"'.encode())
        return parts
    return {
        'reverse':dict(reversed(list(base.items()))),
        'frame-only':ids([(1,5),(1,6),(7,8)]),
        'picture-only':ids([(1,0),(3,0),(4,5)]),
        'reserve-later':ids([(1,0),(1,0),(2,0)]),
        'uint-max':ids([(4294967295,0),(4294967295,0),(1,0)]),
    }


def denied(data):
    base = unpack(data)
    prefix = b'<wp:docPr id="'
    for key,v in [('reference',b'&#49;'),('padded',b'01'),('plus',b'+1'),('space',b' 1 '),
                  ('out-of-range',b'4294967296'),('cross-kind',b'0')]:
        yield key,pack(mutate(base,HEADER,prefix+b'1"',prefix+v+b'"'))
    for key,path,old,new in [
        ('wrong-tab','word/settings.xml',b'w:defaultTabStop w:val="720"',b'w:defaultTabStop w:val="abc"'),
        ('two-tab','word/settings.xml',b'</w:settings>',b'<w:defaultTabStop w:val="720"/></w:settings>'),
        ('charset','word/fontTable.xml',b'w:val="00"',b'w:val="FF00"'),
        ('size','docProps/app.xml',b'size="2"',b'size="200"'),
        ('date','docProps/core.xml',b'2026-07-07T00:00:00Z',b'wrong'),
        ('hidden-frame',FOOTER,b'<wp:docPr ',b'<wp:docPr hidden="true" '),
        ('hidden-picture',HEADER,b'<pic:cNvPr ',b'<pic:cNvPr hidden="1" '),
        ('hidden-run',HEADER,b'<w:r><w:drawing>',b'<w:r><w:rPr><w:vanish/></w:rPr><w:drawing>'),
        ('late-reference',FOOTER,b'r:embed="rId1"',b'r:embed="rId999"'),
        ('late-field',FOOTER,b'</w:ftr>',b'<w:p><w:r><w:instrText>REF test</w:instrText></w:r></w:p></w:ftr>'),
        ('late-unknown',FOOTER,b'</w:ftr>',b'<w:unknown/></w:ftr>'),
        ('missing-id',FOOTER,b'<pic:cNvPr id="0"',b'<pic:cNvPr'),
        ('aux-id','word/numbering.xml',b'</w:numbering>',b'<w:pict w:id="1"/></w:numbering>'),
        ('unknown-reference','customXml/itemProps1.xml',b'2006/bibliography',b'2006/bibliography#1'),
        ('connection','word/settings.xml',b'</w:settings>',
         b'<a:stCxn xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" id="1" idx="0"/></w:settings>'),
        ('alternate','word/stylesWithEffects.xml',b'</w:styles>',
         b'<mc:AlternateContent><mc:Fallback/></mc:AlternateContent></w:styles>'),
        ('external','word/_rels/footer1.xml.rels',b'<Relationship ',b'<Relationship TargetMode="External" '),
    ]:
        yield key,pack(mutate(base,path,old,new))
    main = base[MAIN]
    pos = main.index(b'<w:drawing>')
    block = main[main.rindex(b'<w:p>',0,pos):main.index(b'</w:p>',pos)+6]
    yield 'same-owner',pack(mutate(base,MAIN,block,block*2))
    yield 'later-png',rc.bad_filter(data)
    yield 'over-budget',data+bytes((16<<20)+1-len(data))
    # Every XML member, including auxiliaries, must reject an unclassified
    # reference. The content-types manifest and relationship tables are OPC.
    members = [k for k in base if k.endswith('.xml') and k!='[Content_Types].xml']
    ensure(len(members)==14,'Word XML inventory changed')
    for path in members:
        raw,n = re.subn(rb'(<(?:[a-z]+:)?[a-zA-Z]+)(?= )',rb'\1 drawingId="1"',base[path],count=1)
        ensure(n==1,(path,'missing member root'))
        yield 'drawingId/'+path,pack({**base,path:raw})


def native(cases):
    refs = {row['id']:row for row in json.loads((rc.RC0/'truth.json').read_bytes())}
    by_key = {key:assignment(key,cases[key][0],refs[key]) for key in rc.DUPLICATES}
    data = cases[rc.DUPLICATES[0]][0]
    checks = {key:assignment(key,pack(parts)) for key,parts in seeds(unpack(data)).items()}
    for key,raw in denied(data):
        strict = run(raw)
        ensure(strict['status'] in ('invalid','unsupported','forbidden','limit') and
               not strict.get('pages') and 'model' not in strict and trial(raw)==strict,
               (key,'must preserve strict failure',strict.get('status')))
        checks[key] = dict(sha256=digest(raw),strict=strict)
    for key,(raw,_) in cases.items():
        if key in rc.DUPLICATES:
            raw = rc.distinct(raw)
            key = 'distinct/'+key
        strict = run(raw)
        ensure('trial' not in strict and trial(raw)==strict,(key,'unnecessary conversion'))
        checks['unchanged/'+key] = dict(sha256=digest(raw),status=strict['status'])
    return by_key,checks


# Observe each real message, replacing just the entry call. The banner is a
# sibling of the projected document rather than part of the original text.
OPEN_TRIAL = rc.READ.replace('reader.openSection(', 'reader.openTrial(')
OBSERVE_TRIAL = rc.OBSERVE.replace(
    "const host=document.getElementById('page'), svg=host.firstElementChild;",
    "const svg=document.querySelector('#page > svg'), host=svg;")
ensure(OPEN_TRIAL!=rc.READ and OBSERVE_TRIAL!=rc.OBSERVE,'measurement contract changed')


def svg_hash(png,top,size):
    image = Image.open(BytesIO(png)).convert('RGB')
    return digest(rc.crop(image,(0,top,*size)).tobytes())


def trial_shot(page,session,key,pos,wanted,state,size,items):
    obs = page.evaluate(OBSERVE_TRIAL)
    notice = page.locator('#page > div[role=status][aria-live=polite][aria-atomic=true]')
    ensure(notice.count()==1 and notice.is_visible() and notice.inner_text()==NOTICE,(key,pos,'notice'))
    box = notice.bounding_box()
    top = box['height']
    ensure(obs['state']==state and not obs['notice'] and top>=24 and box['x']==box['y']==0
           and rc.near(obs['box'],[0,top,*size]) and len(obs['rows'])==len(wanted)
           and page.locator('#page > *').count()==2,(key,pos,'layout'))
    lines = [line for _,e in wanted for line in e.get('text','').split('\n') if line]
    images = sum(e['kind']=='image' for _,e in wanted)
    ensure(obs['text']==obs['selection'].replace('\n','')==''.join(lines),(key,pos,'selection'))
    tree = session.send('Accessibility.getFullAXTree')['nodes']
    def names(role):
        return [n['name']['value'] for n in tree if not n['ignored'] and n['role']['value']==role]
    lines = [line['text'] for r in obs['rows'] for line in r['lines']]
    ensure(names('StaticText')==[NOTICE,*lines] and names('image')==['画像']*images
           and len(names('status'))==1,(key,pos,'AX notice or document'))
    png = page.screenshot(full_page=True)
    name = f"{key.replace('/','-')}-{pos}.png"
    (SHOTS/name).write_bytes(png)
    screen = Image.open(BytesIO(png)).convert('RGB')
    blank = page.screenshot(full_page=True,style='#page text {visibility:hidden !important}'
                            '#page > [role=status] {color:transparent !important}')
    marks = ImageChops.difference(screen,Image.open(BytesIO(blank)).convert('RGB'))
    painted = rc.crop(marks,[0,0,box['width'],top]).convert('L')
    visible = sum(painted.histogram()[32:])
    ensure(visible>200,(key,pos,'banner text has no contrast'))
    elements = rc.measure_page(key,'word',wanted,items,obs['rows'],screen,marks,top)
    return dict(png=name,pngSha256=digest(png),size=size,elements=elements,selectionAndAX=True,
                visibleNoticePixels=visible,notice=NOTICE,svgSha256=svg_hash(png,top,size))


def request(page,session,server,key,data,doc_id,pos,wanted,mode):
    count = len(server.served)
    reply = page.evaluate(OPEN_TRIAL if mode!='strict' else rc.READ,[b64encode(data).decode(),doc_id,pos])
    result,before,state = reply['result'],reply['before'],reply['state']
    ensure(state['documentId']==doc_id and state['requested']==pos and
           state['generation']==before['generation']+1 and state['peak']<=state['budget'] and
           state['executions']==state['releases']==len(server.served)==count+1 and
           state['live']==state['queue']==0 and 0<state['lastWasmBytes']<=64<<20 and
           len(reply['receipts'])==1,(key,pos,'lifecycle'))
    if before['documentId']!=doc_id or mode=='strict':
        ensure(reply['cleared'],(key,pos,'stale display'))
    receipt = reply['receipts'][0]
    source_hash = digest(receipt['source'].encode())
    if mode in ('trial','hidden-notice'):
        body = json.loads(receipt['source'])
        expected = dict(rule=RULE,count=4)
        ensure(body.pop('trial')==expected and receipt.pop('sourceSha256')==digest(data)
               and receipt['load']=='trial',(key,pos,'trial disclosure'))
        # Strip the tested metadata only. Check all remaining fields with
        # the strict oracle, including every PNG and every transferred pixel.
        receipt['source'] = json.dumps(body)
        reply['state'] = dict(state,load='trial')
        size,items,_ = rc.worker(reply,data,'word',pos,wanted,(key,pos))
    elif mode=='outside':
        ensure(receipt==dict(generation=state['generation'],capacity=state['lastWasmBytes'],
                             load='rejected',source='meaning:invalid-reference'),
               (key,'bad position allowed or disclosed a map'))
    else:
        size,items,_ = rc.worker(reply,data,'word',pos,wanted,(key,pos))
    if mode=='trial':
        ensure(state.get('trial')==dict(expected,sourceSha256=digest(data)),(key,pos,'trial binding'))
    else:
        ensure('trial' not in state and not page.locator('#page > [role=status]').count(),
               (key,pos,'unexpected trial disclosure'))
    if mode in ('trial','control'):
        ensure(state['load']==('trial' if mode=='trial' else 'strict') and result=='ok'
               and not reply['unchanged'] and state['committed']==state['generation']
               and state['position']==state['history']==pos and 0<state['reserved']<=state['budget'],
               (key,pos,'commit',result))
        if mode=='trial':
            shot = trial_shot(page,session,key,pos,wanted,state,size,items)
        else:
            shot = rc.capture(page,session,key,'word',pos,wanted,state,size,items)
            shot['svgSha256'] = svg_hash((SHOTS/shot['png']).read_bytes(),0,size)
    else:
        ensure(state['committed']==state['history']==state['reserved']==0 and state['position'] is None,
               (key,pos,'failure retained content'))
        if mode=='hidden-notice':
            ensure(result=='viewer:invalid' and state['load']=='rejected',(key,result))
        elif mode=='outside':
            ensure(result=='meaning:invalid-reference' and state['load']=='rejected',(key,result))
        else:
            ensure(result=='structure:invalid' and state['load']=='rejected',(key,result))
        shot = rc.capture(page,session,key,'word',pos,None,state,None,[])
    return dict(position=pos,mode=mode,result=result,state=state,workerSha256=source_hash,**shot)


def exercise(browser,server,report,cases):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p:p for p in ('/','/worker.js','/view.js','/wasm.wasm')}
    errors,calls = [],Counter()
    page = browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,service_workers='block')
    def route(r):
        if r.request.url not in allowed or r.request.method!='GET':
            errors.append('unexpected request')
            return r.abort()
        calls[allowed[r.request.url]] += 1
        r.continue_()
    page.context.route('**/*',route)
    for event in ('pageerror','websocket','console','popup'):
        page.on(event,lambda _,name=event:errors.append(name))
    page.goto(origin+'/#reader')
    page.wait_for_function("typeof reader?.openTrial==='function'",timeout=5000)
    ensure(page.evaluate("typeof window.viewer==='undefined' && devicePixelRatio===1 && "
                         "visualViewport.scale===1 && !scrollX && !scrollY"),'wrong reader or zoom')
    session = page.context.new_cdp_session(page)
    report['platformFont'] = browser_font(page,session)
    page.evaluate(AUDIT)
    send = partial(request,page,session,server)
    docs,other = report['documents'],report['samples']
    for i,key in enumerate(rc.DUPLICATES,1):
        data,wanted = cases[key]
        other['before/'+key] = send('before/'+key,data,i,1,None,'strict')
        pages = [send(key,data,i,p,rows,'trial') for p,rows in enumerate(wanted,1)]
        docs[key] = dict(sha256=digest(data),load='trial',pages=pages)
        # Reusing the exact document ID and position must not preserve
        # the experimental document on a subsequent strict rejection.
        other['after/'+key] = send('after/'+key,data,i,2,None,'strict')
        for p,rows in enumerate(wanted,1):
            label = 'control/'+key+'/'+str(p)
            shot = other[label] = send(label,rc.distinct(data),10+i,p,rows,'control')
            ensure(shot['svgSha256']==pages[p-1]['svgSha256'],(key,p,'changed painted pixels'))
    data,wanted = cases[rc.DUPLICATES[0]]
    negative = {'unknown-reference','late-reference','later-png'}
    for j,(key,raw) in enumerate(denied(data)):
        if key in negative:
            other[key] = send(key,raw,20+j,1,None,'denied')
            negative.remove(key)
            if not negative:
                break
    other['outside'] = send('outside',data,50,3,None,'outside')
    for i,suffix in enumerate(('',':first-child:not(:last-child)')):
        label = 'hidden-notice'+str(i)
        style = page.add_style_tag(content='#page > [role=status]'+suffix+' {display:none !important}')
        other[label] = send(label,data,51+i,1,wanted[0],'hidden-notice')
        style.evaluate('n=>n.remove()')
    other['recovery'] = send('recovery',rc.distinct(data),53,1,wanted[0],'control')
    ensure(other['recovery']['svgSha256']==docs[rc.DUPLICATES[0]]['pages'][0]['svgSha256'],'recovery')
    reset = page.evaluate('()=>{reader.clear();return reader.snapshot()}')
    ensure(reset['live']==reset['reserved']==reset['queue']==reset['history']==0 and 'trial' not in reset
           and page.evaluate("!document.getElementById('page').firstChild && !receipts.length")
           and not vertical.a11y(session),'uncleared Reader')
    page.close()
    ensure(not errors and len(server.served)==19 and set(server.served)=={report['wasm']},
           (errors,'unexpected WASM responses',len(server.served)))
    report['network'] = dict(responses=len(server.served),blocked=len(errors),paths=calls)
    total = report['total'] = rc.summarize(list(docs.values()))
    ensure(total['D']==total['N']==138 and total['images']==10 and total['visiblePages']==4
           and total['loads']=={'trial':2},total)


def main():
    parser = argparse.ArgumentParser()
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument('--native',action='store_true')
    flags.add_argument('--web-check',action='store_true',help='browser-only development run, no report')
    args = parser.parse_args()
    cases,truth = rc.controls()
    binary = digest(BIN.read_bytes())
    records,checks = {},{}
    if not args.web_check:
        records,checks = native(cases)
        print('Trial native',len(records),'originals and',len(checks),'controls')
    if args.native:
        return
    REPORT.unlink(missing_ok=True)
    SHOTS.mkdir(parents=True,exist_ok=True)
    rc.SHOTS = SHOTS
    ci = os.environ.get('GITHUB_ACTIONS')=='true'
    report = dict(wasm=digest(WASM.read_bytes()),binary=binary,truth=truth,rule=RULE,
                  native=records,checks=checks,documents={},samples={},scope='experimental only')
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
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
    ensure(digest(WASM.read_bytes())==report['wasm'] and digest(BIN.read_bytes())==binary,'changed build')
    if not args.web_check:
        REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('Trial browser',report['total'])


if __name__=='__main__':
    main()
