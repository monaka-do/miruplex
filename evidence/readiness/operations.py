"""Additional local-only delivery rehearsal and malformed Worker responses."""
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json, os
from playwright.sync_api import sync_playwright,expect
from preview import Handler,SITE,COOKIE,ASSETS,check_anonymous
from readiness import document,illustrated,cross_part
from fixtures import slides

if not __debug__:
    raise SystemExit('Assertions required')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def invalid(page):
    # Mutate only test doubles. A malformed response must never commit a partial fragment.
    page.evaluate("""() => {
      const original = Worker;
      window.Worker=class {
        postMessage() {queueMicrotask(()=>this.onmessage({data:window.nextReply}))}
        terminate() {}
      };
      window.restore=()=>{window.Worker=original;};
    }""")
    bad = [
        {"text":"📖","marks":[[0,1,1]]},
        {"text":"abc","marks":[[0,3,1],[2,3,2]]},
        {"text":"abc","marks":[[0,9,3]]},
        {"text":"abc","marks":[[1,2,4]]},
        {"text":"abc","outline":9},
        {"text":[]},
        {"rows":[[{"text":"a","colspan":1,"rowspan":2}]]},
    ]
    prefix={"text":"REJECTED_SENTINEL"}
    cases=[dict(kind=1,blocks=[prefix,b]) for b in bad]
    cases+=[dict(kind=1,blocks=[prefix],omissions=entries) for entries in [
            [{"kind":"footer","block":1}],[{"kind":"image","block":2}],
            [{"kind":"image","block":1}]*2,[{"kind":"UNKNOWN","block":1}]]]
    for case in cases:
        page.evaluate("reply=>window.nextReply=reply",case)
        choose(page,b"abc")
        expect(page.locator("#status")).to_have_attribute("data-state","error")
        assert not page.locator("#preview").text_content() and not page.locator("#omissions").count()
        assert "_SENTINEL" not in page.content()
    page.evaluate("restore()")
    return len(cases)


def choose(page,blob,name="trial.docx"):
    page.locator("#file").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=blob))


def trial():
    manifest=json.loads((SITE.parent/"manifest.json").read_text())
    files=list(manifest.keys())
    files.remove('preview.zip')
    with ZipFile(SITE.parent/'preview.zip') as z:
        assert set(z.namelist())==set(files)
        assert all(z.read(name)==(SITE/name).read_bytes() for name in files)
    assert digest(SITE.parent/'preview.zip')==manifest['preview.zip']
    assert all(digest(SITE/name)==manifest[name] for name in files)
    # This verifier is local test infrastructure. The static zip has no authentication.
    current = {name:manifest[name] for name in files}
    class Local(Handler):
        def do_GET(self):
            if current is None or any(current.get(n)!=manifest[n] for n in files):
                self.send_response(503)
                self.send_header('Content-Length','0')
                self.end_headers()
            else:
                super().do_GET()
    summary=dict(wasm=manifest['engine.wasm'])
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Local,directory=str(SITE))) as server,sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            origin=f"http://127.0.0.1:{server.server_port}/"
            summary['anonymous']=check_anonymous(server)
            browser=pw.chromium.launch(executable_path=os.environ['CHROME_BIN'])
            ctx=browser.new_context(viewport={'width':390,'height':840},service_workers='block')
            ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin,httpOnly=True)])
            for asset in ASSETS:
                reply=ctx.request.get(origin+asset)
                assert reply.status==200 and reply.body()==(SITE/(asset or 'index.html')).read_bytes()
                assert reply.headers['cache-control']=='no-store'
                assert reply.headers['x-frame-options']=='DENY'
                assert reply.headers['x-content-type-options']=='nosniff'
                assert "frame-ancestors 'none'" in reply.headers['content-security-policy']
                if asset.endswith('wasm'):
                    assert reply.headers['content-type']=='application/wasm'
            page=ctx.new_page()
            alerts=[]
            page.on('console',lambda msg: alerts.append('console') if '_SENTINEL' in msg.text else None)
            page.on('pageerror',lambda _: alerts.append('pageerror'))
            ctx.route('**/*',lambda r:r.continue_() if r.request.url in [origin+n for n in ASSETS] and
                      r.request.method=='GET' and r.request.post_data is None else (alerts.append('network'),r.abort()))
            page.goto(origin)
            root=page.locator('#preview')
            choose(page,illustrated())
            expect(root.get_by_role('heading',level=1)).to_be_visible()
            summary['malformed_rejections']=invalid(page)
            choose(page,cross_part())
            expect(page.locator('#status')).to_have_attribute('data-state','error')
            choose(page,document('<w:p><w:r><w:t>読書会</w:t></w:r></w:p>'*90+
                    '<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="1800"/></w:tblGrid>'
                    '<w:tr><w:tc><w:p><w:r><w:t>最終セル</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'))
            expect(root.locator("td")).to_have_text("最終セル")
            page.locator('#file').focus()
            page.keyboard.press('Tab')
            expect(page.locator('#clear')).to_be_focused()
            page.keyboard.press('Tab')
            expect(root).to_be_focused()
            page.keyboard.press('End')
            expect(root.locator('td')).to_be_in_viewport()
            assert page.evaluate("!localStorage.length && !sessionStorage.length")
            assert not page.evaluate("async()=> (await indexedDB.databases()).length || (await caches.keys()).length")
            assert not alerts
            summary['keyboard_table_end']=True
            summary['browser_storage_empty']=True
            valid=current
            current={**current,'engine.wasm':'mismatched-generation'}
            for asset in ASSETS:
                assert ctx.request.get(origin+asset).status==503
            current=None
            assert ctx.request.get(origin).status==503
            current=valid
            page.reload()
            choose(page,slides(),'trial.pptx')
            expect(root.locator('svg polygon')).to_have_count(3)
            choose(page,illustrated())
            expect(root.locator('td i')).to_have_text('土曜日')
            assert not alerts
            summary.update(mixed_and_stopped='503',restored=['pptx','word'],console_marker_or_network_errors=alerts)
            browser.close()
        finally:
            server.shutdown()
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    trial()
