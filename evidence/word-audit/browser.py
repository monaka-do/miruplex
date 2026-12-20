"""Local synthetic Worker checks. Use the same inputs on both shipped test builds."""
from functools import partial
from http.server import ThreadingHTTPServer
import json, os, sys
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from compare import DST, cases, ROOT, SITE
from check import Quiet
sys.path.append(str(ROOT/'tests/ooxml'))
from preview import SITE as COMMON, Handler, COOKIE
AUDIT = """window.replies=[]; window.Worker=class extends Worker{
 constructor(...a){super(...a);this.addEventListener('message',e=>{window.replies.push(e.data);document.body.dataset.probed='yes'})}}"""
def check(browser,legacy):
    site,handler=(SITE,Quiet) if legacy else (COMMON,Handler)
    rows=[]
    with ThreadingHTTPServer(('127.0.0.1',0),partial(handler,directory=str(site))) as srv:
        Thread(target=srv.serve_forever,daemon=True).start()
        origin=f'http://127.0.0.1:{srv.server_port}/'
        ctx=browser.new_context(viewport={'width':1100,'height':840},service_workers='block')
        if not legacy:
            ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin) else r.abort())
        ctx.add_init_script(AUDIT)
        try:
            for key,blob,want in cases():
                if key not in ('inherit','both_true','child_false','default_true','cell_sdt_1','outline_9','vertical'):
                    continue
                p=ctx.new_page()
                p.goto(origin)
                p.locator('input[type=file]').set_input_files(dict(name='probe.docx',mimeType='application/octet-stream',buffer=blob))
                p.locator('body[data-probed=yes]').wait_for(timeout=15000)
                if legacy:
                    expect(p.locator('output')).not_to_contain_text('読み込み中')
                else:
                    p.locator('#status[data-state="ready"],#status[data-state="error"]').wait_for()
                root=p.locator('article' if legacy else '#preview')
                sel=root.evaluate('''e=>{let s=getSelection();s.selectAllChildren(e);return s.toString()}''')
                replies=p.evaluate('replies')
                channels=dict(worker=json.dumps(replies),visible=root.inner_text(),selection=sel,accessibility=p.locator('body').aria_snapshot())
                rows.append(dict(case=key,visible=channels['visible'],selection=sel,notice=p.locator('output' if legacy else '#status').inner_text(),
                                 marker={k:'MASK' in v for k,v in channels.items()},heading=root.locator('h1').count(),
                                 rowspan=root.locator('td').evaluate_all('cells=>cells.map(c=>c.rowSpan)')))
                p.close()
        finally:
            ctx.close()
            srv.shutdown()
    return rows

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'))
    data=dict(chromium=browser.version,legacy=check(browser,True),common=check(browser,False))
    browser.close()
(DST/'browser.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
for k in ['legacy','common']:
    print(k,[(x['case'],x['visible'],sum(x['marker'].values()),x['heading'],x['rowspan']) for x in data[k]])
