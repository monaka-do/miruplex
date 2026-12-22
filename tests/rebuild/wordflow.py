"""CT-213. Check real report inputs and the effects of measured lines on Word pagination."""
import argparse
from base64 import b64encode
from copy import deepcopy
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from threading import Thread

from playwright.sync_api import sync_playwright

from advance_observe import OBS, WORD
from candidate_browser import CandidateHandler, ROOT, WASM, browser_font, ensure, vertical
from formats import BIN, digest, run, unpack
from rich import pack
import rich_screen as rc

E = ROOT/'tests/fixtures'
D = E/'advance-office'
T = ROOT/'target/wordflow'
FIVE = '1/body/p5'
STOPS = {'longword'}
# 37 full-width glyphs fit the first measure (554 2/3 px) in the fixed CJK font.
TOKENS = {'apostrophe':"can't", 'decimal':'3.25', 'thousands':'10,000'}
CONTROLS = {
    'plan': {}, 'zero': dict(indent=0), 'center': dict(align='center'), 'right': dict(align='right'),
    'opening': dict(text='行'*36+'「試験」の後に続く文字を残す。'),
    'closing': dict(text='行'*37+'、続きの文字を残す。'),
    'cluster': dict(text='か\u3099'*47+'終'),
    'english': dict(text='Open review cycle  '*5+'Final review cycle.'),
    **{k:dict(text='行'*36+v+'を単語の途中で分割しない。') for k,v in TOKENS.items()},
    'three-lines': dict(text='文字幅の検証'*15),
    # With three extra advances on page 1, the bottom of p9 is exactly 519 CSS px.
    'exact': dict(bottom=8055), 'overflow': dict(bottom=8056),
    'longword': dict(text='W'*105), 'recovery': {},
}


def close(a,b,tol=.05):
    return len(a)==len(b) and all(abs(x-y)<=tol for x,y in zip(a,b))


def sample(data, pages, *, indent=320, align='left', text=None, bottom=1440):
    """Change p5 only (or the bottom margin). Do not replace sibling properties."""
    archive = unpack(data)
    xml = archive['word/document.xml'].decode()
    parts = xml.split('<w:p>')
    ensure(len(parts)==17 and pages[0][4][0]==FIVE,'plan paragraphs')
    old = parts[5]
    p5 = pages[0][4][1]
    ensure(old.count(p5['text'])==1 and 'w:firstLine="320"' in old and
           '<w:jc w:val="left"/>' in old and xml.count('w:bottom="1440"')==1,'plan p5')
    parts[5] = old.replace('w:firstLine="320"',f'w:firstLine="{indent}"').replace(
        '<w:jc w:val="left"/>',f'<w:jc w:val="{align}"/>')
    if text is not None:
        parts[5] = parts[5].replace(p5['text'],text)
        p5['text'] = text
    archive['word/document.xml'] = '<w:p>'.join(parts).replace(
        'w:bottom="1440"',f'w:bottom="{bottom}"').encode()
    return pack(archive)


def cases():
    frozen,truth = rc.controls()
    data,pages = frozen[WORD]
    source = (D/'source.json').read_bytes()
    ensure(digest(source)=='2333d5f41eed10dcc50f88ae8871ca9ba1707ebf5ab1e4f35d9ef660f8254494',
           'office report sources changed')
    docs = {}
    for ext,record in json.loads(source).items():
        key = record['file']
        raw = (D/'files'/key).read_bytes()
        ensure(digest(raw)==record['sha256'],key)
        docs[key] = raw,record['pages'],rc.KINDS[ext]
    ensure(len(docs)==3 and sum(len(pages) for _,pages,_ in docs.values())==9,'report corpus')
    for key,attrs in CONTROLS.items():
        expected = deepcopy(pages if key=='plan' else pages[:1])
        raw = sample(data,expected,**attrs) if attrs else data
        docs[key] = raw,expected,'word'
    return docs,truth,digest(source)


def native(docs):
    results = {}
    for key,(raw,pages,kind) in docs.items():
        host = run(raw)
        ensure(host['kind']==kind and host['status']==host['load']=='strict'
               and len(host['pages'])==(2 if key in CONTROLS else len(pages)),key)
        for want,pg in zip(pages,host['pages']):
            for (uid,r),item in zip(want,pg['items'],strict=True):
                ensure(item['text']==r['text'],(key,uid,'text'))
                if kind=='pptx':
                    ensure(r['fill']==item['fill'],(key,uid,'paint'))
                    if not r['text']:
                        rc.PAINT[key,uid] = r['fill']
                if kind=='word':
                    role,indent,limit = item['flow']
                    if key in CONTROLS:
                        cfg = CONTROLS[key]
                        left = cfg.get('indent',320)/15 if uid==FIVE else (
                            320/15 if uid in ['1/body/p7','1/body/p9','2/body/p12','2/body/p14','2/body/p16'] else 0)
                        ensure(role==1 and close([indent,limit],[left,(15840-cfg.get('bottom',1440))/15],1e-6)
                               and close([item['rect'][0],item['rect'][2]],[120+left,576-left],1e-6),
                               (key,uid,'story interval'))
                    else:
                        ensure(role==({'header':0,'footer':3}.get(uid,2 if r['kind']=='cell' else 1))
                               and indent==0,(key,uid,'report role'))
        results[key] = host['pages']
    return results


def check_report(key, pos, ev, obs, baseline, comparable):
    old = baseline['documents'][key]['pages'][pos-1]
    if not key.endswith('.docx'):
        if comparable:
            ensure(old['pngSha256']==ev['pngSha256'],(key,pos,'non-Word pixels changed'))
        return
    # ISO/IEC 29500-1 §§17.6.11,17.3.1.12,17.3.1.13. No indentation in this report.
    count = 0
    for det,measured,saved in zip(ev['elements'],obs,old['elements'],strict=True):
        uid = det['id']
        ensure(uid==saved['id'] and close(det['box'],saved['box']), (key,pos,uid,'report frame'))
        if det['kind']=='cell':
            ensure(len(measured['lines'])==len(saved['lines'])==1 and
                   close([measured['lines'][0]['xy'][0]],[saved['lines'][0]['x']]),(key,uid,'cell padding'))
            continue
        x = (11906-1247)/15 if uid=='footer' else 1247/15
        ensure(len(measured['lines'])==1 and close([measured['lines'][0]['xy'][0]],[x]),
               (key,pos,uid,'paragraph anchor'))
        det['expectedX'] = x
        if uid.startswith('p'):
            count += 1
            ensure(abs(saved['anchorOffset']-4)<.05,(key,uid,'old 4 px offset'))
    ensure(count==(15 if pos==1 else 19),(key,pos,count))
    ev['bodyCount'] = count


def check_plan(key,pos,ev,obs,reference):
    """Use the frozen OOXML paragraph metrics, not the viewer's shifted coordinates."""
    cfg = CONTROLS[key]
    y = 96.
    after = 0.
    for det,measured in zip(ev['elements'],obs,strict=True):
        uid = det['id']
        ref = reference[uid]
        indent = cfg.get('indent',320)/15 if uid==FIVE else ref['firstLine']
        align = cfg.get('align','left') if uid==FIVE else ref['align']
        lines = measured['lines']
        n = (3 if key=='three-lines' else 2) if uid==FIVE else 1+int(uid in ('1/body/p7','1/body/p9'))
        pitch = ref['px']*1.25*ref['lineFactor']
        y += max(after,ref['before'])
        after = ref['after']
        first = 0 if n>1 else indent
        ensure(len(lines)==n and close(det['box'],[120+first,y,576-first,n*pitch]),
               (key,uid,'reflow',len(lines),det['box'],y))
        for j,line in enumerate(lines):
            x = 120+(0 if j else indent)
            expected = {'left':x,'center':(x+696)/2,'right':696.}[align]
            ensure(abs(line['xy'][0]-expected)<.05 and line['anchor']==dict(
                   left='start',right='end',center='middle')[align], (key,uid,j,line['xy']))
            ensure(abs(line['box'][1]+line['box'][3]/2-y-(j+.5)*pitch)<1,
                   (key,uid,j,'line center'))
            ensure(line['box'][0]>=x-1 and line['box'][0]+line['box'][2]<=697,
                   (key,uid,j,'line outside frame',line['box']))
        if uid==FIVE:
            text = [l['text'] for l in lines]
            ensure(''.join(text)==cfg.get('text',ref['text']), (key,'content'))
            if key in TOKENS:
                ensure(text[0]=='行'*36 and text[1].startswith(TOKENS[key]),(key,'broken token',text))
            for a,b in zip(text,text[1:]):
                ensure(a and b and a[-1] not in '「（『' and b[0] not in '、。，」）』\u3099',
                       (key,'break boundary',a[-1:],b[:1]))
                if key=='english':
                    ensure(a.endswith(' ') or b.startswith(' '),(key,'split Latin word'))
            ev['p5'] = dict(lines=text,anchors=[l['xy'][0] for l in lines],pitch=pitch)
        y += pitch*n
    if pos==1:
        ev['bottom'] = y
        if key=='exact':
            ensure(abs(y-519)<1e-5,'exact fit')
    else:
        ensure(abs(ev['elements'][0]['box'][1]-104)<.05,'advance leaked into next page')


def check_page(page,session,server,num,key,data,kind,pos,want,host,baseline,comparable,ref):
    reply = page.evaluate(rc.READ,[b64encode(data).decode(),num,pos])
    state = reply['state']
    stop = key in STOPS
    expected = 'viewer:invalid' if stop else 'ok'
    ensure((pos!=1 or reply['cleared']) and reply['result']==expected and state['load']=='strict'
           and state['live']==state['queue']==0 and state['documentId']==num
           and state['generation']==reply['before']['generation']+1
           and state['executions']==state['releases']==len(server.served) and state['peak']<=state['budget']
           and 0<state['lastWasmBytes']<=64<<20,(key,pos,reply['result'],state))
    size,items,wire = rc.worker(reply,data,kind,pos,want,(key,pos))
    ensure(close(size,host['size']), (key,pos,'size'))
    for item,native_item in zip(items,host['items'],strict=True):
        ensure(item['text']==native_item['text'] and close(item['rect'],native_item['rect']) and
               (kind!='word' or (close(item['flow'],native_item['flow']) and close(item['paging'],native_item['paging']))),(key,pos,'native mismatch'))
    if stop:
        ensure(state['position'] is None and state['history']==state['reserved']==state['committed']==0,key)
        ev = rc.capture(page,session,key,kind,pos,None,state,size,[])
    else:
        ensure(not reply['unchanged'] and state['history']==state['position']==pos
               and state['committed']==state['generation'] and 0<state['reserved']<=state['budget'],key)
        obs = page.evaluate(OBS)
        # rc.capture reserves the name 'recovery' for a different quarterly input.
        label = 'plan-recovery' if key=='recovery' else key
        if key=='overflow':
            # 1 twip less than an exact fit. With default widow control the
            # final two-line paragraph moves intact to a new physical sheet.
            ensure((state['fragment'],state['fragments'])==(1,2) and
                   want[-1][0]=='1/body/p9' and len(obs)==8, 'overflow split')
            want,items = want[:-1],items[:-1]
        else:
            ensure((state['fragment'],state['fragments'])==(1,1), (key,'unexpected split'))
        ev = rc.capture(page,session,label,kind,pos,want,state,size,items)
        ev.update(compressed=[],wrapped=[])
        for (uid,_),det,row in zip(want,ev['elements'],obs,strict=True):
            if any(l['compressed'] or abs(l['scale'][0]-1)>.001 for l in row['lines']):
                ev['compressed'].append(uid)
            if len(row['lines'])>1 and kind!='pptx':
                ev['wrapped'].append(uid)
            det['lines'] = [dict(x=l['xy'][0],text=l['text']) for l in row['lines']]
        ensure(not ev['compressed'],(key,pos,ev['compressed']))
        if key in CONTROLS:
            check_plan(key,pos,ev,obs,ref)
        else:
            check_report(key,pos,ev,obs,baseline,comparable)
    ev.update(position=pos,result=expected,workerSha256=wire,state=state)
    return ev


def overflow_continuation(page,session,num,data,wanted,prev):
    request = rc.READ.replace('reader.openSection(bytes,id,pos)', 'reader.openSection(bytes,id,pos,2)')
    reply = page.evaluate(request,[b64encode(data).decode(),num,1])
    state = reply['state']
    ensure(reply['result']=='ok' and state['load']=='strict' and not reply['unchanged']
           and (state['position'],state['fragment'],state['fragments'])==(1,2,2)
           and state['history']==2 and state['generation']==state['committed']
           and state['executions']==state['releases'] and state['live']==state['queue']==0, 'continuation')
    size,items,wire = rc.worker(reply,data,'word',1,wanted,'overflow part 2')
    ensure(wire==prev['workerSha256'],'logical page changed')
    measured = page.evaluate(rc.OBSERVE)
    ensure(len(measured['rows'])==1 and measured['rows'][0]['data']['order']=='8','orphaned paragraph')
    row=measured['rows'][0]
    uid,r=wanted[-1]
    item=items[-1]
    lines=row['lines']
    ensure(len(lines)==2 and ''.join(l['text'] for l in lines)==r['text']
           and measured['text']==measured['selection'].replace('\n','')==r['text']
           and close([l['x'] for l in lines],[120+320/15,120])
           and close(row['box'],[120,96,576,2*item['rect'][3]]),'orphaned line or wrong placement')
    tree=session.send('Accessibility.getFullAXTree')['nodes']
    ensure([n['name']['value'] for n in tree if not n['ignored'] and n['role']['value']=='StaticText']
           ==[l['text'] for l in lines], 'continuation AX')
    png=page.screenshot(full_page=True)
    name='overflow-continued.png'
    (rc.SHOTS/name).write_bytes(png)
    image=rc.Image.open(rc.BytesIO(png)).convert('RGB')
    blank=page.screenshot(full_page=True,style='#page text {visibility:hidden !important}')
    marks=rc.ImageChops.difference(image,rc.Image.open(rc.BytesIO(blank)).convert('RGB'))
    moved=dict(item,rect=[item['rect'][0],96,*item['rect'][2:]])
    placed,_,trace=rc.word_position('overflow',uid,moved,row,0,marks,0)
    result=rc.measured('overflow','word',8,(uid,r),placed,row,image,marks)
    result['word']=trace
    return dict(png=name,pngSha256=digest(png),position=1,workerSha256=wire,state=state,
                result='ok',elements=[result],selectionAndAX=True,compressed=[])


def browser_checks(browser,server,docs,host,report):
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
    report.update(browser=browser.version,font=browser_font(page,session),documents={},checks={})
    baseline = json.loads((D/'result.json').read_bytes())
    comparable = baseline['browser']==report['browser'] and baseline['font']==report['font']
    ensure(comparable or (os.environ.get('GITHUB_ACTIONS')=='true' and browser.version=='138.0.7204.23'),
           'unknown browser environment')
    report['comparable'] = comparable
    ref = json.loads((E/'advance/reference.json').read_bytes())['documents'][WORD]['visible']
    page.evaluate(rc.AUDIT)
    for num,(key,(data,wanted,kind)) in enumerate(docs.items(),1):
        pages = [check_page(page,session,server,num,key,data,kind,pos,want,host[key][pos-1],baseline,comparable,ref)
                 for pos,want in enumerate(wanted,1)]
        if key=='overflow':
            pages.append(overflow_continuation(page,session,num,data,wanted[0],pages[0]))
        report['checks' if key in CONTROLS else 'documents'][key] = dict(
            sha256=digest(data),load='strict',result=pages[0]['result'],pages=pages)
    old,new = [report['checks'][k]['pages'][0]['p5'] for k in ('zero','plan')]
    ensure(close([new['anchors'][0]-old['anchors'][0],new['anchors'][1]-old['anchors'][1]],[320/15,0]),
           'first-line indentation repeated')
    ensure(len(server.served)==27 and not errors and set(server.served)=={report['wasm']},errors)
    report['network'] = dict(responses=len(server.served),blocked=0)
    page.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--native',action='store_true')
    args = parser.parse_args()
    docs,truth,source = cases()
    binary = digest(BIN.read_bytes())
    host = native(docs)
    print('Word flow: three reports,',len(CONTROLS),'controls')
    if args.native:
        return
    rc.SHOTS = T/'screen'
    rc.SHOTS.mkdir(exist_ok=True,parents=True)
    target = T/'result.json'
    target.unlink(missing_ok=True)
    report = dict(binary=binary,wasm=digest(WASM.read_bytes()),truth=truth,source=source)
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as pw:
        server.served = []
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with pw.chromium.launch(args=['--no-sandbox'],executable_path=(
                    None if os.environ.get('GITHUB_ACTIONS')=='true' else os.environ.get('CHROME_BIN','/usr/bin/chromium'))) as browser:
                browser_checks(browser,server,docs,host,report)
        finally:
            server.shutdown()
            thread.join()
    ensure(report['binary']==digest(BIN.read_bytes()) and report['wasm']==digest(WASM.read_bytes()),'build drift')
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('Word flow: 9 report pages, 18 control screens (1 stop, 1 automatic break)')


if __name__=='__main__':
    main()
