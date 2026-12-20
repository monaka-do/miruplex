"""W7/S4–5, W8 local rehearsal. No real identity provider, CDN, or deployment."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.util import Inches
from fixtures import word

if not __debug__:
    raise SystemExit("Assertions required")

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/gates/delivery.json"
RELEASE = ROOT / "target/ooxml-release"
FILES = {"index.html", "view.css", "app.js", "worker.js", "engine.wasm", "_headers"}
PUBLIC = FILES - {"_headers"}
DIST = set("""budget.js engine.js images.js index.html linebreak.js main.js measurement.js
miruplex-full.png miruplex.wasm noto-emoji-LICENSE.txt noto-emoji.woff2 presentation.js
presets-LICENSE.txt probe.worker.js protocol.js stix-two-math-LICENSE.txt stix-two-math.woff2
typography.js view.js viewport.js""".split())
TYPES = {"html":"text/html", "css":"text/css", "js":"text/javascript", "wasm":"application/wasm",
         "png":"image/png", "woff2":"font/woff2", "txt":"text/plain"}
POLICY = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
        "style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Cache-Control":"no-store", "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
    "Cross-Origin-Resource-Policy":"same-origin", "X-Frame-Options":"DENY",
    "Permissions-Policy":"camera=(), microphone=(), geolocation=()",
}
COOKIE = "delivery=loopback-test"


def hashes(files):
    return {name: sha256(data).hexdigest() for name, data in sorted(files.items())}


def snapshot(directory, names):
    assert directory.resolve() == directory and {p.name for p in directory.iterdir()} == names
    for name in names:
        path = directory/name
        assert path.is_file() and not path.is_symlink() and path.stat().st_size
    return {n: (directory/n).read_bytes() for n in names}


def candidate():
    site = snapshot(RELEASE/"site", FILES)
    archive = (RELEASE/"preview.zip").read_bytes()
    manifest = json.loads((RELEASE/"manifest.json").read_bytes())
    assert hashes(dict(site, **{"preview.zip": archive})) == manifest
    with ZipFile(BytesIO(archive)) as z:
        assert len(z.namelist()) == len(FILES) and set(z.namelist()) == FILES
        assert all(z.read(n) == site[n] for n in FILES)
    lines = site["_headers"].decode().splitlines()
    assert lines[0] == "/*" and len(lines) == len(POLICY)+1
    assert dict(line.strip().split(": ", 1) for line in lines[1:]) == POLICY
    return site, manifest


@contextmanager
def serve(files, private):
    # Serve an immutable snapshot. Normal staging rejects any whole-set mismatch.
    # Fault injection explicitly models a stale intermediary AFTER that check.
    pinned = hashes(files)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = "index.html" if self.path == "/" else self.path[1:]
            srv = self.server
            body = b""
            headers = {"Cache-Control": "no-store"}
            if private and self.headers.get("Cookie") != COOKIE:
                status = 401
            elif name not in (PUBLIC if private else DIST):
                status = 404
            elif srv.mode == "stopped" or hashes(srv.staged) != pinned:
                status = 503
            else:
                status = 200
                body = srv.inject.get(name, srv.staged[name])
                if private:
                    headers.update(POLICY)
                headers["Content-Type"] = TYPES[name.split(".")[-1]]
                if srv.mode == "old":
                    headers.update({"Cache-Control":"private, max-age=0, must-revalidate",
                                    "ETag": '"old-' + name + '"'})
            srv.events.append((self.command, self.path, status, self.headers.get("If-None-Match")))
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_HEAD = do_GET

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
        srv.url = f"http://127.0.0.1:{srv.server_port}/"
        srv.mode, srv.staged, srv.inject, srv.events = "current", files, {}, []
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            thread.join()


def access(ctx, srv):
    ctx.add_cookies([dict(name="delivery", value="loopback-test", url=srv.url,
                          httpOnly=True, sameSite="Strict")])


def http_checks(ctx, srv, site):
    paths = sorted(PUBLIC | {""})
    for method in ("GET", "HEAD"):
        for path in paths:
            r = ctx.request.fetch(srv.url + path, method=method)
            assert r.status == 401 and not r.body() and r.headers["cache-control"] == "no-store"
    access(ctx, srv)
    for path in paths:
        r = ctx.request.get(srv.url + path)
        name = path or "index.html"
        assert r.status == 200 and r.body() == site[name]
        assert r.headers["content-type"] == TYPES[name.split(".")[-1]]
        for k, v in POLICY.items():
            assert r.headers[k.lower()] == v
    for path in ("_headers", "preview.zip", "manifest.json", "unknown"):
        assert ctx.request.get(srv.url + path).status == 404
    mutations = [dict(site, **{"extra.js":b"extra"})]
    for name in sorted(FILES):
        mutations.extend([{n:v for n,v in site.items() if n != name},
                          {**site, name: site[name]+b"!"}])
    for staged in mutations:
        srv.staged = staged
        for path in paths:
            r = ctx.request.get(srv.url + path)
            assert r.status == 503 and not r.body()
    srv.staged = site
    return dict(anonymous_denials=2*len(paths), header_checks=len(paths), mixed_sets=len(mutations))


def choose(page, name, data):
    page.locator("#file").set_input_files(dict(name=name, mimeType="application/octet-stream", buffer=data))


def open_word(page, srv):
    assert page.goto(srv.url).status == 200
    choose(page, "sample.docx", word())
    expect(page.locator('#status')).to_have_attribute("data-state", "ready")
    expect(page.locator('#preview')).to_contain_text("春の読書会")
    assert "_SENTINEL" not in page.content()


def pptx(browser, srv, private):
    deck = Presentation()
    for title in ("First", "Second"):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = title
    buf = BytesIO()
    deck.save(buf)
    start = len(private.events)
    ctx = browser.new_context(service_workers="block")
    urls = []
    ctx.on("request", lambda r: urls.append(r.url))
    page = ctx.new_page()
    assert page.goto(srv.url).status == 200
    expect(page.locator("output")).to_contain_text("接続成功")
    choose(page, "sample.pptx", buf.getvalue())
    expect(page.locator("#slide svg")).to_contain_text("First")
    page.locator("#next").click()
    expect(page.locator("#slide svg")).to_contain_text("Second")
    ctx.close()
    assert len(private.events) == start
    assert set(urls) <= {srv.url+n for n in DIST | {""}}, urls
    names = {path[1:] for _,path,status,_ in srv.events if status == 200}
    assert {"probe.worker.js", "miruplex.wasm"} <= names
    return dict(slides=2, private_requests=0, assets=sorted(names))


def cache_cycle(page, srv, site):
    # Do not enable Playwright routing here: routing disables the HTTP cache.
    srv.mode = "old"
    previous = OUT.parent/"previous/site"
    if previous.exists():
        old = snapshot(previous, FILES)
        pinned = json.loads((previous.parent/"manifest.json").read_bytes())
        assert hashes(old) == {n:pinned[n] for n in FILES}
        assert old["_headers"] == site["_headers"]
    else:
        old = dict(site)
    srv.inject = {**old, "index.html":old["index.html"].replace(b"<body>", b'<body data-old="yes">')}
    open_word(page, srv)
    assert page.locator("body").get_attribute("data-old") == "yes"
    # Prove the cache holds an older entry. Changing SRI metadata may
    # cause an unconditional fetch of every asset after the switch.
    srv.events.clear()
    open_word(page, srv)
    cached = sorted({path for _,path,status,tag in srv.events if status == 200 and tag})
    assert "/app.js" in cached, srv.events
    srv.mode, srv.inject = "current", {}
    srv.events.clear()
    open_word(page, srv)
    assert page.locator("body").get_attribute("data-old") is None
    current = {path for _,path,status,_ in srv.events if status == 200}
    assert current >= {"/", "/app.js", "/view.css", "/worker.js", "/engine.wasm"}, current
    revalidated = sorted({path for _,path,status,tag in srv.events if status == 200 and tag})
    return dict(old_conditional=cached, conditional=revalidated, refreshed=sorted(current), previous=hashes(old),
                source="previous" if previous.exists() else "synthetic")


def csp_checks(page, srv, normal):
    # CSP is exercised, not just compared as a response string.
    assert page.evaluate("""() => new Promise(resolve => {
      document.addEventListener('securitypolicyviolation', e=>resolve(
        e.disposition==='enforce' && e.blockedURI==='inline' && !window.inlineRan), {once:true});
      const probe=document.createElement('script');
      probe.textContent='window.inlineRan=true';
      document.body.append(probe);
      setTimeout(()=>resolve(false),2000);
    })""")
    # Serve a diagnostic worker under exactly the candidate Worker headers.
    srv.inject = {"worker.js": b"try{eval('1');postMessage('ran')}catch(e){postMessage(e.name)}"}
    assert page.evaluate("""() => new Promise(resolve => {
      const w=new Worker('./worker.js');
      w.onmessage=e=>{w.terminate();resolve(e.data)};
      setTimeout(()=>resolve('timeout'),2000);
    })""") == "EvalError"
    srv.inject = {}
    # A cross-origin child request must reach the server and fail frame-ancestors.
    frame_host = page.context.new_page()
    normal.inject = {"index.html": b"<!doctype html><body></body>"}
    frame_host.goto(normal.url)
    normal.inject = {}
    issues = []
    frame_host.on("console", lambda msg: issues.append(msg.text) if "frame-ancestors" in msg.text else None)
    srv.events.clear()
    assert frame_host.evaluate("""url => new Promise(resolve => {
      const f=document.createElement('iframe');
      f.onload=()=>resolve(!f.contentDocument?.querySelector('#file'));
      f.src=url; document.body.append(f);
      setTimeout(()=>resolve(false),2000);
    })""", srv.url)
    frame_host.close()
    assert issues and any(p == "/" and s == 200 for _,p,s,_ in srv.events)
    return ["inline-script", "worker-eval", "cross-origin-frame"]


def mixed(page, srv, site):
    # Valid custom section: a WASM loader without integrity checking could still render.
    generation = re.search(rb'"([0-9a-f]{64})"', site["worker.js"])[1]
    assert generation in site["app.js"]
    other = (b"0" if generation[:1] != b"0" else b"1") + generation[1:]
    results = {}
    for name, data in {
        "app.js":site["app.js"] + b"\nwindow.stale=true;",
        "view.css":site["view.css"] + b"\nbody{--stale:yes}",
        "worker.js":site["worker.js"].replace(generation, other),
        "engine.wasm":site["engine.wasm"] + b"\0\x02\x01x",
    }.items():
        srv.inject = {name:data}
        srv.events.clear()
        assert page.goto(srv.url).status == 200
        if name in ("app.js", "view.css"):
            expect(page.locator("#file")).to_be_disabled()
            assert page.evaluate("""name=>performance.getEntriesByType('resource')
              .some(r=>r.name.endsWith('/'+name))""", name)
            if name == "app.js":
                assert not page.evaluate("Boolean(window.stale)")
            else:
                assert not page.evaluate("getComputedStyle(document.body).getPropertyValue('--stale')")
            results[name] = "resource blocked"
        else:
            choose(page, "sample.docx", word())
            expect(page.locator("#status")).to_have_attribute("data-state", "error")
            assert not page.locator("#preview").text_content()
            assert (name == "engine.wasm") == any(p == "/engine.wasm" for _,p,_,_ in srv.events)
            results[name] = "no preview"
        assert any(p == "/"+name and s == 200 for _,p,s,_ in srv.events)
    srv.inject = {}
    return results


def trial():
    site, manifest = candidate()
    dist = snapshot(ROOT/"dist", DIST)
    report = dict(scope="synthetic loopback only; common preview disabled as a unit, independent dist stays up",
                  manifest=manifest, dist=hashes(dist))
    with serve(site, True) as private, serve(dist, False) as normal, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        report["chromium"] = browser.version
        ctx = browser.new_context(service_workers="block")
        report["local_http"] = http_checks(ctx, private, site)
        page = ctx.new_page()
        report["revalidated"] = cache_cycle(page, private, site)
        report["effective_csp_denials"] = csp_checks(page, private, normal)
        report["post_stage_mismatch"] = mixed(page, private, site)
        open_word(page, private)
        expect(page.locator("#file")).to_be_enabled()
        report["file_control"] = {"mixed_app":"disabled", "mixed_css":"disabled", "restored":"enabled"}
        private.mode = "stopped"
        for name in PUBLIC | {""}:
            assert ctx.request.get(private.url + name).status == 503
        # An already-open tab cannot start a fresh Worker while stopped.
        choose(page, "retry.docx", word())
        expect(page.locator("#status")).to_have_attribute("data-state", "error")
        assert not page.locator("#preview").text_content()
        assert page.evaluate("async () => (await fetch('./')).status") == 503
        normal.events.clear()
        report["dist_during_stop"] = pptx(browser, normal, private)
        private.mode = "current"
        open_word(page, private)
        expect(page.locator("#file")).to_be_enabled()
        report["restore"] = "ready"
        browser.close()
    assert candidate()[1] == manifest and hashes(snapshot(ROOT/"dist", DIST)) == report["dist"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print("PASS local delivery", manifest["preview.zip"])


if __name__ == "__main__":
    trial()
