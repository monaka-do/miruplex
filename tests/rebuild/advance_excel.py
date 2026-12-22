"""X1-X5. Evidence from workbook, CLI, Worker, SVG, AX and pixels; no recalculation."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
import subprocess
import sys
from threading import Thread

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

from advance_observe import OBS, OLD, EXCEL, PART
from candidate_browser import CandidateHandler, ROOT, ensure, browser_font, vertical
from formats import BIN, digest, unpack
from rich import pack
from rich_screen import controls, OPEN, AUDIT
from screen import near

EVIDENCE = ROOT/'tests/fixtures/advance'
REPORT = ROOT/'target/advance/excel.json'
STYLES = 'xl/styles.xml'
SST = 'xl/sharedStrings.xml'
CALC = '<f>SUM(E3:E7)</f>'
CACHE = CALC+'<v>18</v>'
MARK = '未計算'
NOTICE = '数式は再計算していません。保存値の鮮度は不明です。未保存の計算結果は「未計算」と表示します。'
REFERENCE = 'd108295f752ae469e9eee6519a1657f8f6a25209303dbe8327379dc6d58e4615'
WRAP = 'wrapText="1"'
FIRST = '受取口の仮設と足元の安全点検'
BREAK = '先頭行\n 後半部分の確認'
CLUSTER = '設備の位置確認と事前か\u3099済み'
TOO_SMALL = {'short','tiny','tiny-missing'}


def edit(raw,*edits):
    parts = unpack(raw)
    for part,a,b,n in edits:
        ensure(parts[part].count(a.encode())==n,(part,a))
        parts[part] = parts[part].replace(a.encode(),b.encode())
    return pack(parts)


def cases():
    cases,truth = controls()
    raw = cases[EXCEL][0]
    ref = (EVIDENCE/'reference.json').read_bytes()
    ensure(digest(ref)==REFERENCE,'Excel reference')
    ref = json.loads(ref)['documents'][EXCEL]
    ensure(digest(raw)==ref['sha256'],'Excel source')
    parent = '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"'
    inactive = 'applyAlignment="1"><alignment vertical="center" '+WRAP
    inherited = (STYLES,inactive,'applyAlignment="0"><alignment vertical="center" wrapText="0"',2)
    parent_on = (STYLES,parent+'/>',parent+'><alignment vertical="center" '+WRAP+'/></xf>',1)
    off = (STYLES,WRAP,'wrapText="0"',2)
    missing = (PART,CACHE,CALC,1)
    empty = 'r="E8" s="1">'+CACHE
    string = 'r="E8" s="1" t="str">'+CALC
    count = (SST,'count="28"','count="29"',1)
    row = '<row r="3" spans="1:6" ht="43"'
    docs = {
        'tracker':raw,
        'nowrap':edit(raw,off),
        'narrow':edit(raw,(PART,'min="2" max="2" width="24.7109375"','min="2" max="2" width="14.7109375"',1)),
        'missing':edit(raw,missing),
        'empty-number':edit(raw,(PART,CACHE,CALC+'<v/>',1)),
        'empty-string':edit(raw,count,(PART,empty,string+'<v/>',1)),
        'empty-pair':edit(raw,count,(PART,empty,string+'<v></v>',1)),
        'literal':edit(raw,count,(PART,empty,string+'<v>'+MARK+'</v>',1)),
        'zero':edit(raw,(PART,CACHE,CALC+'<v>0</v>',1)),
        'suppressed':edit(raw,(PART,CACHE,CALC+'<v>0</v>',1),
                          (PART,'workbookViewId="0"','workbookViewId="0" showZeros="0"',1)),
        'merge':edit(raw,(PART,'<c r="B8" s="1"/>','<c r="B8" s="1">'+CALC+'</c>',1)),
        'hidden':edit(raw,missing,(PART,'<row r="8"','<row r="8" hidden="1"',1)),
        'inherit':edit(raw,parent_on,inherited),
        'override':edit(raw,off,parent_on),
        'absent':edit(raw,(STYLES,' '+WRAP,'',2)),
        'break':edit(raw,(SST,'<t>'+FIRST+'</t>','<t xml:space="preserve">'+BREAK+'</t>',1)),
        'cluster':edit(raw,(SST,FIRST,CLUSTER,1)),
        'short':edit(raw,(PART,row,row.replace('43','15'),1)),
        'tiny':edit(raw,(PART,'min="2" max="2" width="24.7109375"','min="2" max="2" width="2.7109375"',1)),
        'tiny-missing':edit(raw,missing,(PART,'min="5" max="5" width="14.7109375"',
                                      'min="5" max="5" width="6.7109375"',1)),
        'recovery':raw,
    }
    return docs,truth,ref['visible']


def native(binary,docs,ref,before):
    results = {}
    for key,raw in docs.items():
        data = subprocess.run([binary],input=raw,stdout=subprocess.PIPE,check=True,timeout=8).stdout
        doc = json.loads(data)
        ensure(doc['status']==doc.get("load")=='strict' and len(doc['pages'])==1,(key,doc.get('status')))
        ensure(b'SUM(E3:E7)' not in data,key)
        items = doc['pages'][0]['items']
        rows = {(x['row'],x['col']):x for x in items}
        ensure(len(rows)==len(items) and (8,2) not in rows,key)
        wrapped = key not in ('nowrap','override','absent')
        missing = key in ('missing','empty-number','tiny-missing')
        for (r,c),item in rows.items():
            if not before:
                ensure(item['missing'] is (missing and (r,c)==(8,5)),(key,r,c,'missing'))
                ensure(item['wrap'] is (wrapped and c==2 and 3<=r<=7),(key,r,c,'wrap'))
            if c==2 and 3<=r<=7:
                expected = ref['準備状況/B'+str(r)]
                value = expected['text']
                if r==3:
                    value = {'break':BREAK,'cluster':CLUSTER}.get(key,value)
                ensure(item['text']==value and item['fill']==expected['fill'],(key,r,'text'))
                if key not in ('narrow','tiny','short'):
                    ensure(near(item['rect'],expected['rect']),(key,r,'rect'))
                if not before:
                    origin = item['origin']['wrapText']
                    ensure(origin[2] is (key!='absent'),(key,r,origin))
                    if key!='absent':
                        styles = unpack(raw)[STYLES]
                        literal = b'wrapText="1"' if wrapped else b'wrapText="0"'
                        ensure(styles[origin[1]:].startswith(literal),(key,r,origin))
                        ensure((origin[1]<styles.index(b'<cellXfs'))==(key=='inherit'),(key,r))
        if key=='hidden':
            ensure(not any(r==8 for r,c in rows),key)
        else:
            cell = rows[8,5]
            text = {'empty-string':'','empty-pair':'','literal':MARK,'zero':'0','suppressed':''}.get(key,'18')
            ensure(cell['text']==('' if missing else text) and cell['fill']=='15344B' and not cell['border'],key)
            origin = cell['origin']
            ensure(origin['formula'][2] and ('missingCache' in origin)==missing and
                   ('value' in origin)!=missing,key)
            if key not in ('tiny','narrow','short','tiny-missing'):
                ensure(near(cell['rect'],ref['準備状況/E8']['rect']),key)
        results[key] = dict(sha256=digest(raw),items=items)
    return results


def display(page,session,key,items):
    rows = page.evaluate(OBS.replace('box:box(g)','box:box(r)').replace(
        'notice:g.getAttribute',"""marker:g.dataset.missing??null,underline:g.querySelector('text')?.getAttribute('text-decoration')??null,
        notice:g.getAttribute"""))
    screen = page.evaluate("""()=>{
        const host=document.querySelector('#page');
        const s=getSelection(); s.removeAllRanges(); s.selectAllChildren(host);
        const selection=s.toString(); s.removeAllRanges();
        return {selection, text:host.textContent,notice:host.firstElementChild?.getAttribute('aria-description')};
    }""")
    ax = session.send('Accessibility.getFullAXTree')['nodes']
    def names(role):
        return [n['name']['value'] for n in ax if not n['ignored'] and n['role']['value']==role]
    ensure(len(rows)==len(items) and screen['notice']==NOTICE,(key,'notice'))
    lines = [line['text'] for row in rows for line in row['lines']]
    ensure(screen['selection'].replace('\n','')==screen['text']==''.join(lines),(key,'selection'))
    ensure(names('StaticText')==lines,(key,'accessibility',names('StaticText')[:10],lines[:10]))
    ensure(names('group').count('未計算（保存値なし）')==sum(x['missing'] for x in items), (key,'AX marker'))
    raw = page.screenshot(full_page=True)
    plain = page.screenshot(full_page=True,style='#page text {visibility:hidden !important}')
    pixels = ImageChops.difference(*[Image.open(BytesIO(b)).convert('RGB') for b in (raw,plain)])
    cells = {}
    for i,(row,item) in enumerate(zip(rows,items)):
        r,c = item['row'],item['col']
        name = chr(64+c)+str(r)
        marker = item['missing']
        ensure((row['order'],row['row'],row['col'])==(i,r,c) and near(row['box'],item['rect']),(key,name,'box'))
        label = (row['marker'],row['notice'],row['underline'])
        ensure(label==(('true','未計算（保存値なし）','underline') if marker else (None,None,None)),(key,name,label))
        value = MARK if marker else item['text']
        strings = [line['text'] for line in row['lines']]
        ensure(''.join(strings)==value.replace('\n','') and all(strings),(key,name,strings))
        x,y,w,h = row['box']
        if (c==2 and 3<=r<=7):
            if not item['wrap']:
                ensure(strings==[value],(key,name,'no wrap'))
            elif key=='narrow':
                ensure(len(strings)==(3 if r==7 else 2 if r==5 else 3),(key,name,strings))
            elif r==3 and key=='break':
                ensure(strings==BREAK.split('\n'),(key,name,strings))
            else:
                ensure(len(strings)==2 and not strings[1].startswith('\u3099'),(key,name,strings))
        elif not item['wrap']:
            ensure(strings==([value] if value else []),(key,name,strings))
        if item['wrap'] or marker:
            for j,line in enumerate(row['lines']):
                x0,y0,width,height = line['box']
                cy = y+h/2+item['px']*1.25*(j-(len(strings)-1)/2)
                ensure(not line['compressed'] and abs(y0+height/2-cy)<1 and
                       x0>=x+3 and x0+width<=x+w-3 and y0>=y-1 and y0+height<=y+h+1,
                       (key,name,line['box'],row['box']))
                diff = pixels.crop((round(x0),round(y0),round(x0+width),round(y0+height)))
                ensure(max(high for _,high in diff.getextrema())>12,(key,name,'invisible'))
        if name in ('E8','D8') or (c==2 and 3<=r<=7):
            if name in ('E8','D8'):
                ensure(row['fill']=='rgb(21, 52, 75)' and row['stroke']=='none',(key,name,'paint'))
                if not strings:
                    ensure(pixels.crop((x+2,y+2,x+w-2,y+h-2)).getbbox() is None,(key,name,'blank'))
            cells[name] = row
    path = REPORT.with_suffix('')/(key+'.png')
    path.write_bytes(raw)
    return dict(case=key,png=str(path.relative_to(ROOT)),pngSha256=digest(raw),cells=cells,selectionAndAX=True)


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
    report.update(browser=browser.version,font=browser_font(page,session),pages=[])
    page.evaluate(AUDIT)
    folder = REPORT.with_suffix('')
    folder.mkdir(parents=True,exist_ok=True)
    for num,(key,data) in enumerate(docs.items(),1):
        reply = page.evaluate(OPEN,[b64encode(data).decode(),num,1])
        state = reply['state']
        ensure(reply['cleared'] and state['live']==state['queue']==0 and
               state['executions']==state['releases']==len(server.served)==num and
               state['load']=='strict' and len(reply['receipts'])==1,(key,state))
        receipt = reply['receipts'][0]
        source = receipt.pop('source')
        ensure(receipt==dict(generation=state['generation'],capacity=state['lastWasmBytes'],
                             load='strict') and 'SUM(E3:E7)' not in source,(key,receipt))
        items = json.loads(source)['items']
        check = report['checks'][key]
        check['reader'] = reply['result']
        ensure(len(items)==len(check['items']),key)
        for item,cli in zip(items,check['items']):
            ensure(set(item)==set(cli)-{'origin','sources'} and
                   all(near(item[k],cli[k]) if k=='rect' else item[k]==cli[k] for k in item),
                   (key,item.keys(),cli.keys()))
        if key in TOO_SMALL:
            ensure(reply['result']=='viewer:invalid' and state['position'] is None and
                   state['history']==state['reserved']==state['committed']==0 and
                   page.evaluate("()=>!document.querySelector('#page').hasChildNodes()"),(key,reply['result'],state))
            continue
        ensure(reply['result']=='ok' and state['history']==state['position']==1
               and state['committed']==state['generation'] and 0<state['reserved']<=state['budget']
               and state['notice']=='cached-values',(key,reply['result'],state))
        report['pages'].append(display(page,session,key,items))
    ensure(not errors and len(server.served)==len(docs) and set(server.served)=={report['wasm']},errors)
    report['network'] = dict(responses=len(server.served),blocked=0)


def main():
    ensure(sys.argv[1:] in ([],['--native']),'usage: advance_excel.py [--native]')
    docs,truth,ref = cases()
    binary = digest(BIN.read_bytes())
    checks = native(BIN,docs,ref,False)
    ensure(digest(BIN.read_bytes())==binary,'CLI changed')
    print('Excel native',len(checks),'cases')
    if sys.argv[1:]:
        return
    report = dict(wasm=digest((vertical.SITE/'wasm.wasm').read_bytes()),binary=binary,
                  reference=REFERENCE,truth=truth,checks=checks)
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
    ensure(digest((vertical.SITE/'wasm.wasm').read_bytes())==report['wasm'],'WASM changed')
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('Excel reader',len(report['pages']),'pages,',len(TOO_SMALL),'safe stops')


if __name__=='__main__':
    main()
