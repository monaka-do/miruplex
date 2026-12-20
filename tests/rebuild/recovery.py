"""R3 browser safety tests for the dedicated reader. Never read a user file."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from threading import Thread
from playwright.sync_api import sync_playwright

from candidate_browser import ROOT, CandidateHandler, WASM, ensure, vertical
from load import adversarial, fixed_controls, pack, WORKSHEET

OUT = ROOT/'target/rc3/recovery.json'
SECRET = '749256134'
START = """secret => {
    window.receipts = []; window.leak = false;
    window.Worker = class extends Worker {
        constructor(...args) {
            super(...args);
            this.addEventListener('message', ({data})=>{
                if (JSON.stringify(data).includes(secret)) window.leak=true;
                window.receipts.push([data.generation,data.load,data.capacity]);
            });
        }
    };
}"""
TRANSITIONS = """async ([a,b])=>{
    const normal=new Uint8Array(a), next=new Uint8Array(b);
    const state=()=>reader.snapshot(), page=document.querySelector('#page');
    const check=(c,m)=>{if(!c) throw Error(m)};
    reader.clear();
    const ok=await reader.open(normal,1,5);
    check(ok==='ok' && state().history===1 && state().position===5,'first');
    const first=page.firstChild;
    const failed=await reader.open(normal.slice(0,90),1,6);
    check(failed==='package:invalid' && state().position===5 && state().requested===6 &&
          state().history===1 && first===page.firstChild && state().load==='rejected','keep');
    const p6=reader.open(normal,1,6);
    const p7=reader.open(normal,1,7);
    const during=state();
    check(during.live===1 && during.queue===1 && during.reserved<=during.budget,'queue');
    check(await p6==='cancelled' && await p7==='ok' && state().position===7 &&
          state().history===2 && state().committed===state().generation,'latest');
    const sel=getSelection();sel.selectAllChildren(page);
    const p8=reader.open(normal,1,8);
    const replace=reader.open(next,2,1);
    check(!page.firstChild && !sel.toString() && !state().history,'replace');
    check(await p8==='cancelled' && await replace==='ok' &&
          page.textContent==='TITLE' && state().documentId===2,'next');
    const p=reader.open(normal,3,1);
    reader.clear();
    check(!page.firstChild && !sel.toString() && await p==='cancelled','clear');
    const last=state();
    check(!last.live && !last.queue && last.reserved===0 &&
          last.releases===last.executions && last.peak<=last.budget,'accounting');
    return {during,last,failed};
}"""


def verify(browser, server):
    page = browser.new_page(viewport={'width':1280,'height':880}, service_workers='block')
    origin = 'http://127.0.0.1:'+str(server.server_port)
    allowed = {origin+p for p in ('/', '/worker.js','/view.js','/wasm.wasm')}
    violations = []
    def route(r):
        if r.request.url in allowed and r.request.method == 'GET':
            r.continue_()
        else:
            violations.append('network')
            r.abort()
    page.context.route('**/*',route)
    page.on('pageerror',lambda e:violations.append('exception'))
    page.on('console',lambda msg:violations.append('console'))
    page.goto(origin + "/#reader")
    ensure(page.evaluate("typeof window.viewer === 'undefined'"), "legacy page active")
    page.wait_for_function('!!window.reader')
    session = page.context.new_cdp_session(page)
    page.evaluate(START, SECRET)
    samples,_ = fixed_controls()
    word,excel,ppt = [samples['early/'+k] for k in ('plan.docx','tracker.xlsx','meeting.pptx')]
    transitions=page.evaluate(TRANSITIONS,[list(pack(word)),list(pack(ppt))])
    ensure(not vertical.a11y(session), 'stale accessibility tree')

    def request(data, doc):
        return page.evaluate("""async ([bytes,id])=>{
            const status=await reader.open(new Uint8Array(bytes),id,1);
            const s=reader.snapshot();
            const [g,load,capacity]=receipts.at(-1);
            if(g!==s.generation || load!==s.load || capacity!==s.lastWasmBytes || s.live ||
               s.executions!==s.releases || s.documentId!==id) throw Error('receipt');
            return [status,s.load,document.querySelector('#page').textContent];
        }""",[list(pack(data)),doc])

    # CT-183/184/185 and remote references must stop before any screen is committed.
    cases = {}
    for base,label,expected,files in adversarial(samples):
        if label not in ('late-external','duplicate-shape-id','duplicate-cell','bad-jpeg-start'):
            continue
        status,load,text=request(files,10+len(cases))
        ensure(status.endswith(':'+expected) and load=='rejected' and not text and
               not vertical.a11y(session), label)
        cases[label]=status
    ensure(len(cases)==4,'missing negatives')

    sheet=excel[WORKSHEET].replace(b'<row r="7">',b'<row r="7" hidden="1">')
    sheet=sheet.replace(b'<v>0</v>', b'<v>'+SECRET.encode()+b'</v>')
    ensure(SECRET.encode() in sheet, 'hidden control')
    ensure(request({**excel,WORKSHEET:sheet},20)==['ok','strict','9'], 'mixed rows')
    ensure(vertical.a11y(session)==['9'],'mixed AX')
    sheet=sheet.replace(b'<row>',b'<row hidden="1">')
    ensure(request({**excel,WORKSHEET:sheet},21)==['meaning:suppressed','strict',''],
           'load without display')
    ensure(not vertical.a11y(session), 'suppressed AX')
    ensure(request(ppt,22)==['ok','strict','TITLE'],'recovery')
    page.evaluate('reader.clear()')
    page.wait_for_function('reader.snapshot().reserved===0')
    count=page.evaluate('receipts.length')
    ensure(not page.evaluate('window.leak') and not violations and count==14,'leak or retry')
    page.close()
    return dict(transitions=transitions, negative=cases, responses=count,
                hidden='suppressed', leaked=False, blocked=len(violations))


def main():
    OUT.parent.mkdir(parents=True,exist_ok=True)
    handler=partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        server.served=[]
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            browser=api.chromium.launch(args=['--no-sandbox'],executable_path=(
                None if os.environ.get('GITHUB_ACTIONS')=='true' else
                os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            report=verify(browser,server)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    report['wasm']=sha256(WASM.read_bytes()).hexdigest()
    ensure(len(server.served)==report['responses'] and set(server.served)=={report['wasm']},
           'WASM receipt mismatch')
    OUT.write_text(json.dumps(report,indent=2)+'\n')
    print('R3 recovery',report['responses'],'requests')


if __name__=='__main__':
    main()
