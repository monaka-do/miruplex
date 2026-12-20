"""Two viewport smoke tests against the actual release WASM and Worker."""
from collections import Counter
from functools import partial
import hashlib
from http.client import HTTPConnection
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from fixtures import excel, slides, word

OUT = Path(__file__).resolve().parents[2] / "target/ooxml-release"
SITE = OUT / "site"
PROOF = OUT / "proof"
ASSETS = ("", "view.css", "app.js", "worker.js", "engine.wasm")
MARKER = "_SENTINEL"
# Test-only marker, never a credential for a real deployment.
COOKIE = "preview_test", "loopback-only"


class Handler(SimpleHTTPRequestHandler):
    def send_head(self):
        if self.headers.get("Cookie") != "=".join(COOKIE):
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        if self.path not in {"/" + name for name in ASSETS}:
            self.send_error(404)
            return None
        return super().send_head()

    def end_headers(self):
        for line in (SITE / "_headers").read_text().splitlines()[1:]:
            key, value = line.strip().split(": ", 1)
            self.send_header(key, value)
        super().end_headers()

    def log_message(self, *args):
        pass


def check_anonymous(server):
    statuses = {}
    for name in ASSETS:
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            connection.request("GET", "/" + name)
            response = connection.getresponse()
            assert response.status == 401 and response.read() == b"", name
            statuses["/" + name] = response.status
        finally:
            connection.close()
    return statuses


# Observe the native Worker's public response without recording document text.
OBSERVE = """
window.audit = {responses: [], leaks: 0, violations: 0, starts: 0, terminated: 0};
document.addEventListener('securitypolicyviolation', () => audit.violations++);
function inspect(s) { if(s.includes('_SENTINEL') || s.includes('987654321')) audit.leaks++; }
new MutationObserver(records => {
  for(const r of records) {
    for(const n of r.addedNodes) inspect(n.outerHTML || n.textContent || '');
    inspect(r.oldValue || '');
  }
}).observe(document,{subtree:true,childList:true,characterDataOldValue:true,attributeOldValue:true});
window.Worker = class extends Worker {
  constructor(...args) {
    const started = performance.now();
    super(...args);
    this.started = started;
    this.jobId = ++audit.starts;
    this.addEventListener('message', ({data}) => {
      inspect(JSON.stringify(data));
      audit.responses.push(data.kind || data.error || 'unknown');
    });
  }
  terminate() {
    super.terminate();
    audit.terminated++;
    audit.lastStop = {id:this.jobId, elapsedMs:performance.now()-this.started};
  }
};
"""


def exercise(browser, origin, width):
    ctx = browser.new_context(viewport={"width": width, "height": 840}, service_workers="block")
    ctx.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=origin, httpOnly=True, sameSite="Strict")])
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.add_init_script(OBSERVE)
    requests = Counter()
    unexpected = []
    screenshots = []
    cases = []
    worker_results = {}
    allowed = {origin + name for name in ASSETS}

    def guard(route):
        req = route.request
        if req.url not in allowed or req.method != "GET" or req.post_data_buffer is not None:
            unexpected.append("network")
            route.abort()
        else:
            requests[req.url[len(origin):]] += 1
            route.continue_()

    authenticated = {}

    def observe_response(response):
        if response.url not in allowed or response.status != 200:
            unexpected.append("unexpected status " + str(response.status))
        else:
            authenticated["/" + response.url[len(origin):]] = response.status

    ctx.on("response", observe_response)
    ctx.route("**/*", guard)
    ctx.route_web_socket("**/*", lambda sock: (unexpected.append("websocket"), sock.close()))
    page.on("pageerror", lambda _: unexpected.append("pageerror"))
    page.on("console", lambda msg: unexpected.append("console")
            if msg.type == "error" or MARKER in msg.text else None)
    page.on("dialog", lambda d: (unexpected.append("dialog"), d.dismiss()))
    response = page.goto(origin)
    assert response.ok and "worker-src 'self'" in response.headers["content-security-policy"]
    preview = page.locator("#preview")
    status = page.locator("#status")

    def state(value):
        expect(status).to_have_attribute("data-state", value, timeout=15000)
        assert not unexpected, unexpected
        markup = page.content()
        assert MARKER not in markup and "987654321" not in markup
        assert page.evaluate("audit.leaks") == 0, "hidden content escaped to Worker or DOM"
        expect(page.locator(".notice")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if value in ("error", "idle"):
            expect(preview).to_be_empty()
        elif value == "ready":
            expect(preview).to_be_visible()

    def shot(name):
        file = f"{name}-{width}.png"
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=PROOF / file, full_page=True)
        screenshots.append(file)

    def choose(name, data):
        page.locator("#file").set_input_files(dict(name=name, mimeType="application/octet-stream", buffer=data))

    def load(label, name, data, kind=None):
        before = page.evaluate("audit.responses.length")
        choose(name, data)
        state("ready" if kind else "error")
        replies = page.evaluate("audit.responses")[before:]
        if kind:
            assert replies == [kind], replies
        else:
            assert len(replies) == 1 and replies[0] in ("broken", "limit", "unsupported"), replies
        worker_results[label] = replies[0]
        cases.append(label)

    state("idle")
    good = word()
    load("word", "reading.docx", good, 1)
    expect(preview).to_contain_text("海辺の図書室　春の読書会")
    expect(preview).to_contain_text("小鳥のくらし")
    expect(preview.locator('[rowspan="2"][colspan="2"]')).to_have_text("今月のテーマ")
    shot("word")

    load("excel", "stats.xlsx", excel(), 2)
    expect(preview).not_to_contain_text("春の読書会")
    expect(preview).to_contain_text("図書室の利用状況")
    expect(preview).to_contain_text("未計算")
    expect(preview.locator("tbody tr")).to_have_count(20)
    expect(preview.locator('[rowspan="2"][colspan="3"]')).to_have_text("図書室の利用状況")
    page.locator("#range").fill("B2:C4")
    page.locator("#apply").click()
    state("ready")
    expect(preview.locator("tbody tr")).to_have_count(3)
    expect(preview.locator('[colspan="2"]')).to_have_text("図書室の利用状況")
    assert all(x in preview.inner_text() for x in ("48", "24", "12.5%", "未計算"))
    cases.append("clipped-merge")
    shot("excel")
    page.locator("#range").fill("A1:AY201")
    page.locator("#apply").click()
    state("error")
    cases.append("range-limit")

    def assert_caption():
        rows = preview.locator("p").all_text_contents()
        assert [r for r in rows if "来館状況" in r] == ["図形 2　来館状況"]
        assert preview.inner_text().count("来館状況") == 1

    title = "<a:r><a:t>来館状況</a:t></a:r>"
    load("slides", "results.pptx", slides(caption=title), 3)
    assert_caption()
    expect(preview).not_to_contain_text("図書室の利用状況")
    polygons = preview.locator("svg polygon")
    expect(polygons).to_have_count(3)
    colors = polygons.evaluate_all("els=>els.map(n=>getComputedStyle(n).fill)")
    assert colors[0] == "rgb(51, 102, 204)" and colors[2] == "rgb(34, 170, 102)", colors
    assert all(s in preview.inner_text() for s in ("12", "-2.5"))
    shot("slides")
    page.locator("#index").fill("2")
    page.locator("#apply").click()
    state("error")
    cases.append("missing-slide")

    for label, name, data in [
        ("unterminated-field", "bad.docx", word(True)),
        ("invalid-string-index", "bad.xlsx", excel(True)),
        ("external-chart", "bad.pptx", slides(True)),
        ("mismatched-extension", "bad.pptx", good),
        ("invalid-package", "bad.docx", b"invalid"),
    ]:
        load(label, name, data)
    for strict in (False, True):
        variant = "strict" if strict else "transitional"
        # Positive control: identical namespaces and relationships must work
        # before a hidden cell can be counted as successfully rejected.
        load(f"{variant}-visible", "visible.xlsx", excel(strict=strict), 2)
        expect(preview).to_contain_text("図書室の利用状況")
        for hidden in ("hidden", "veryHidden", "row", "column"):
            load(f"{variant}-{hidden}", "hidden.xlsx", excel(strict=strict, hidden=hidden))
        load(f"{variant}-visible-slide", "visible.pptx", slides(strict=strict), 3)
        expect(preview.locator("svg polygon")).to_have_count(3)
        expect(preview).not_to_contain_text("来館状況")
        load(f"{variant}-caption", "with-text.pptx",
             slides(strict=strict, caption=title), 3)
        assert_caption()
        # Keep source text away from executable HTML. Never expose field contents.
        encoded = '<a:r><a:t>&lt;img src="https://example.invalid/x"&gt;</a:t></a:r>'
        load(f"{variant}-literal", "literal.pptx", slides(strict=strict, caption=encoded), 3)
        expect(preview).to_contain_text('<img src="https://example.invalid/x">')
        expect(preview.locator("img")).to_have_count(0)
        field = '<a:fld id="1"><a:t>FIELD_SENTINEL</a:t></a:fld>'
        load(f"{variant}-field", "field.pptx", slides(strict=strict, caption=field))
        load(f"{variant}-hidden-slide", "hidden.pptx", slides(strict=strict, hidden=True))
    shot("error")
    page.locator("#clear").click()
    state("idle")
    previous = page.evaluate("audit.starts")
    page.locator("#file").evaluate("""input => {
        const dt = new DataTransfer();
        dt.items.add(new File([new Uint8Array(16*1024*1024+1)], "large.docx"));
        input.files = dt.files;
        input.dispatchEvent(new Event("change", {bubbles:true}));
    }""")
    state("error")
    assert page.evaluate("audit.starts") == previous
    cases.append("oversized-file")

    # Interrupt at the WASM request so the cancellation cannot race a fast load.
    def hold_load():
        held = []
        ctx.route(origin + "engine.wasm", lambda route: held.append(route), times=1)
        with ctx.expect_event("request", predicate=lambda req: req.url == origin + "engine.wasm"):
            choose("waiting.docx", good)
        state("loading")
        assert len(held) == 1
        return held[0]

    before_cancel = page.evaluate("audit")
    held = hold_load()
    page.locator("#clear").click()
    state("idle")
    after_cancel = page.evaluate("audit")
    assert after_cancel["starts"] == before_cancel["starts"] + 1
    assert after_cancel["terminated"] == before_cancel["terminated"] + 1
    assert after_cancel["responses"] == before_cancel["responses"]
    held.abort()
    load("reload-after-cancel", "reopen.xlsx", excel(), 2)
    expect(preview).not_to_contain_text("春の読書会")
    page.locator("#clear").click()
    state("idle")
    cases.extend(["cancel-pending", "clear-ready"])

    before = page.evaluate("audit")
    held = hold_load()
    load("replace-pending", "new.pptx", slides(), 3)
    expect(preview.locator("svg polygon")).to_have_count(3)
    after = page.evaluate("audit")
    assert after["starts"] == before["starts"] + 2
    assert after["terminated"] == before["terminated"] + 2
    assert after["responses"] == before["responses"] + [3]
    held.abort()

    before = page.evaluate("audit")
    held = hold_load()
    state("error")
    expect(status).to_contain_text("10 秒")
    after = page.evaluate("audit")
    assert after["lastStop"]["id"] == after["starts"] == before["starts"] + 1
    timeout_ms = after["lastStop"]["elapsedMs"]
    assert timeout_ms >= 9900, timeout_ms
    assert after["terminated"] == before["terminated"] + 1
    assert after["responses"] == before["responses"]
    held.abort()
    cases.append("timeout")
    page.locator("#clear").click()
    state("idle")
    audit = page.evaluate("audit")
    assert audit["leaks"] == audit["violations"] == 0, audit
    assert audit["starts"] >= 4 and audit["terminated"] >= 2, audit
    assert all(requests[k] for k in ASSETS), requests
    assert authenticated == {"/" + name: 200 for name in ASSETS}, authenticated
    ctx.close()
    assert not unexpected
    return dict(width=width, height=840, cases=cases, screenshots=screenshots,
                requests=dict(requests), unexpected=unexpected, worker_results=worker_results,
                authenticated=authenticated, timeout_ms=timeout_ms, audit=audit, cancel_before=before_cancel, cancel_after=after_cancel)


def main():
    if not __debug__:
        raise RuntimeError("preview tests require assertions")
    PROOF.mkdir(exist_ok=True, parents=True)
    report = PROOF / "preview.json"
    report.unlink(missing_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        try:
            origin = f"http://127.0.0.1:{server.server_port}/"
            anonymous = check_anonymous(server)
            runs = [exercise(browser, origin, width) for width in (1100, 390)]
            from headers import exercise_headers
            running = [exercise_headers(browser, origin, width) for width in (1100, 390)]
            result = dict(headers=running, browser=browser.version, loopback_anonymous=anonymous, runs=runs, wasm_sha256=hashlib.sha256((SITE/"engine.wasm").read_bytes()).hexdigest())
            report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            checks = sum(len(r["cases"]) for r in running)
            shots = sum(len(r["screenshots"]) for r in running)
            print(f"PASS widths=2 cases={sum(len(r['cases']) for r in runs)} png=8 headers={checks} header_png={shots}")
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
