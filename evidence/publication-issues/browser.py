"""Recheck the focused synthetic cases on the local candidate, with no remote origins."""
import os, json
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from playwright.sync_api import sync_playwright
from probe import cases, SITE, root, sha256
from preview import Handler, ASSETS, COOKIE

assets={p.name:sha256(p.read_bytes()).hexdigest() for p in SITE.iterdir() if p.is_file()}
assert assets==json.loads((root/'evidence/word-hf/replay.json').read_text())['assets']
out=dict(assets=assets,results=[])
with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(SITE))) as server, sync_playwright() as pw:
    Thread(target=server.serve_forever,daemon=True).start()
    origin=f'http://127.0.0.1:{server.server_port}/'
    allowed={origin+p for p in ASSETS}
    browser=pw.chromium.launch(executable_path=os.environ['CHROME_BIN'])
    out['chromium']=browser.version
    errors=[]
    for width in (390,1100):
        page=browser.new_page(viewport=dict(width=width,height=840),service_workers="block")
        page.context.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
        page.context.route('**/*',lambda r:r.continue_() if r.request.url in allowed and r.request.method=='GET' else (errors.append('request'),r.abort()))
        page.on('pageerror',lambda _:errors.append('pageerror'))
        page.add_init_script("""window.Worker=class extends Worker{constructor(...args){super(...args);
        this.addEventListener('message',({data})=>window.reply=data)}}""")
        page.goto(origin)
        for k,n,blob,token in cases():
            page.evaluate('window.reply=null')
            name='sample.xlsx' if n==166 else 'sample.pptx'
            page.locator('#file').set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=blob))
            page.locator('#status[data-state="ready"],#status[data-state="error"]').wait_for(timeout=15000)
            assert page.evaluate("reply!==null")
            box=page.locator('#preview')
            channels=[json.dumps(page.evaluate('reply')),box.inner_text(),box.evaluate("""e=>{let s=getSelection();s.selectAllChildren(e);let t=s.toString();s.removeAllRanges();return t}"""),box.aria_snapshot()]
            out['results'].append(dict(width=width,case=k,status=page.locator('#status').get_attribute('data-state'),
                token=[token in v for v in channels],chart=[('-2.5' in v) for v in channels]))
        page.close()
    browser.close()
    assert not errors
out['channels']=['worker','visible','selection','aria_snapshot']
print(json.dumps(out,indent=2))
