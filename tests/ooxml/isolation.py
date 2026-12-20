"""Synthetic, loopback-only release tests. Never takes a user document as input."""
from collections import Counter
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from threading import Thread
from zipfile import ZipFile, ZipInfo

from playwright.sync_api import expect, sync_playwright

from fixtures import excel, package, slides, word
from preview import ASSETS, COOKIE, Handler, SITE

REPORT = SITE.parents[1] / "gates/isolation.json"
LIMIT = 16 << 20


def hashes():
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(SITE.iterdir()) if p.is_file()}


def paragraphs(count):
    main = "word/document.xml"
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = f'<document xmlns="{ns}"><body>' + '<p><r><t>DOC_PROBE</t></r></p>' * count + '</body></document>'
    return package(main, {main: ("wordprocessingml.document.main", xml)}, {})


def sized(size):
    # Change only an unreferenced, stored ZIP entry, keeping a readable document.
    def build(n):
        out = BytesIO()
        with ZipFile(BytesIO(paragraphs(1))) as source, ZipFile(out, "w") as dest:
            for name in source.namelist():
                content = source.read(name)
                if name == "[Content_Types].xml":
                    content = content.replace(b'</Types>', b'<Default Extension="bin" ContentType="application/octet-stream"/></Types>')
                dest.writestr(ZipInfo(name), content)
            dest.writestr(ZipInfo("unused.bin"), bytes(n))
        return out.getvalue()
    payload = build(size - len(build(0)))
    assert len(payload) == size
    return payload


# Real workers are used except when injecting an invalid or delayed response.
MONITOR = """
window.audit = {starts:0, stops:0, live:0, peak:0, violations:0, replies:[], elapsed:[]};
// Count only the viewer's ten-second watchdogs, not Playwright polling.
const timers = new Set(), schedule = window.setTimeout, cancel = window.clearTimeout;
audit.watchdogs = {registered:0, cleared:0, pending:0};
window.setTimeout = (callback, ms, ...args) => {
  const id = schedule(callback, ms, ...args);
  if (ms === 10000) {
    timers.add(id);
    audit.watchdogs.registered++;
    audit.watchdogs.pending = timers.size;
  }
  return id;
};
window.clearTimeout = id => {
  if (timers.delete(id)) {
    audit.watchdogs.cleared++;
    audit.watchdogs.pending = timers.size;
  }
  cancel(id);
};
document.addEventListener("securitypolicyviolation",()=>audit.violations++);
window.Worker = class extends Worker {
  constructor(...args) {
    super(...args);
    this.start = performance.now();
    audit.starts++;
    audit.peak = Math.max(audit.peak, ++audit.live);
    this.addEventListener("message",({data})=>audit.replies.push(data?.error ?? data?.kind ?? null));
  }
  postMessage(data,...args) {
    const fault = window.fault;
    window.fault = null;
    if (!fault) return super.postMessage(data,...args);
    if (fault === "later") {window.late = this.onmessage; return;}
    queueMicrotask(()=>{
      if (fault === "messageerror") this.onmessageerror(new MessageEvent("messageerror"));
      else this.onmessage(new MessageEvent("message",{data:fault}));
    });
  }
  terminate() {
    audit.elapsed.push(Math.round(performance.now()-this.start));
    audit.stops++;
    audit.live--;
    super.terminate();
  }
};
"""


def run(browser, origin):
    ctx = browser.new_context(accept_downloads=False, service_workers="block")
    ctx.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=origin, httpOnly=True, sameSite="Strict")])
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.add_init_script(MONITOR)
    counts, alerts, live = Counter(), [], set()
    allowed = {origin + a for a in ASSETS}

    def guard(route):
        req = route.request
        if (req.url not in allowed or req.method != "GET" or req.post_data_buffer is not None
                or any(x in str(req.all_headers()) for x in ("DOC_PROBE", "SENTINEL", "example.invalid"))):
            alerts.append("network")
            route.abort()
        else:
            counts[req.url[len(origin):]] += 1
            route.continue_()

    def worker(w):
        live.add(w)
        w.on("close", lambda _: live.remove(w))

    ctx.route("**/*", guard)
    ctx.route_web_socket("**/*", lambda ws: (alerts.append("websocket"), ws.close()))
    ctx.on("console", lambda _: alerts.append("console"))
    page.on("pageerror", lambda _: alerts.append("exception"))
    page.on("download", lambda _: alerts.append("download"))
    page.on("dialog", lambda d: (alerts.append("dialog"), d.dismiss()))
    page.on("worker", worker)
    assert page.goto(origin).ok
    cookies = ctx.cookies()
    session = ctx.new_cdp_session(page)
    session.send("Performance.enable")
    selector, status, preview = (page.locator("#" + name) for name in ("file", "status", "preview"))
    cases, resources = [], {}

    def snapshot(label):
        metrics = session.send("Performance.getMetrics")["metrics"]
        resources[label] = {m["name"]: int(m["value"]) for m in metrics
                            if m["name"] in ("JSHeapUsedSize", "Nodes", "Documents")}
        assert "JSHeapUsedSize" in resources[label]

    def clean():
        assert not alerts, alerts
        assert ctx.cookies() == cookies
        assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
            !(await indexedDB.databases()).length && !(await caches.keys()).length &&
            !(await navigator.serviceWorker.getRegistrations()).length && !audit.violations""")

    def choose(data, ext="docx"):
        if len(data) >= LIMIT:
            # Avoid inflating renderer heap with Playwright's 16 MiB base64 transport.
            # The two ZIP fragments enclose only zero bytes in the padding entry.
            assert not any(data[2048:-2048]) and ext == "docx"
            selector.evaluate("""(el, [head,n,tail]) => {
                const files = new DataTransfer();
                files.items.add(new File([Uint8Array.from(head),new Uint8Array(n),Uint8Array.from(tail)],
                                         'DOC_PROBE.docx'));
                el.files = files.files;
                el.dispatchEvent(new Event("change", {bubbles:true}));
            }""", [list(data[:2048]), len(data)-4096, list(data[-2048:])])
        else:
            selector.set_input_files(dict(name="DOC_PROBE." + ext, mimeType="application/octet-stream", buffer=data))

    def state(name):
        expect(status).to_have_attribute("data-state", name)
        if name in ("idle", "error"):
            assert preview.is_hidden() and not preview.inner_html() and not page.locator("#omissions").count()
        active = int(name == "loading")
        current = page.evaluate("audit")
        assert current["live"] == active
        assert current["watchdogs"] == dict(registered=current["starts"], cleared=current["stops"],
                                             pending=active), "watchdog lifecycle"
        clean()

    def trial(label, data, name, reply, ext="docx"):
        before = page.evaluate("audit.starts")
        choose(data, ext)
        state(name)
        assert page.evaluate("audit.starts") == before + int(reply is not None), label
        if reply is not None:
            assert page.evaluate("audit.replies.at(-1)") == reply, label
        cases.append(label)

    snapshot("idle")
    trial("external-chart", slides(bad=True), "error", "unsupported", "pptx")
    trial("empty", b"", "error", None)
    trial("16MiB", sized(LIMIT), "ready", 1)
    expect(preview).to_have_text("DOC_PROBE")
    snapshot("16MiB")
    trial("16MiB+1", sized(LIMIT+1), "error", None)
    trial("5000", paragraphs(5000), "ready", 1)
    assert preview.locator("p").count() == 5000
    snapshot("5000")
    trial("5001", paragraphs(5001), "error", "limit")
    good = word()
    for label, fault in [
        ("messageerror", "messageerror"),
        ("wrong-kind", {"kind": 2, "cells": []}),
        ("extra-field", {"kind": 1, "blocks": [{"text": "FAULT_PROBE"}], "extra": 1}),
        ("split-utf16", {"kind": 1, "blocks": [{"text": "FAULT_PROBE😀", "marks": [[0, 12, 1]]}]}),
        ("mixed-error", {"error": "FAULT_PROBE", "blocks": []}),
    ]:
        page.evaluate("v => window.fault = v", fault)
        choose(good)
        state("error")
        assert "FAULT_PROBE" not in page.content()
        cases.append(label)
    trial("recovery", good, "ready", 1)
    page.evaluate("window.fault='later'")
    choose(good)
    state("loading")
    trial("replaced", excel(), "ready", 2, "xlsx")
    before = preview.inner_html()
    page.evaluate("""() => {late({data:{kind:1, blocks:[{text:'STALE_PROBE'}]}}); delete window.late}""")
    state("ready")
    assert preview.inner_html() == before
    cases.append("late-response")
    for i in range(3):
        trial(f"switch-{i}-pptx", slides(), "ready", 3, "pptx")
        trial(f"switch-{i}-word", good, "ready", 1)
        trial(f"switch-{i}-xlsx", excel(), "ready", 2, "xlsx")
    page.locator("#clear").click()
    state("idle")
    snapshot("cleared")
    session.send("HeapProfiler.collectGarbage")
    snapshot("after_forced_gc")

    def pending():
        held = []
        ctx.route(origin + "engine.wasm", lambda route: held.append(route), times=1)
        with ctx.expect_event("request", predicate=lambda r: r.url == origin + "engine.wasm"):
            choose(good)
        state("loading")
        assert len(held) == 1 and len(live) == 1
        return held[0]

    route = pending()
    page.locator("#clear").click()
    state("idle")
    route.abort()
    cases.append("cancel-while-loading")
    route = pending()
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}))")
    state("idle")
    assert "DOC_PROBE" not in page.content()
    route.abort()
    cases.append("simulated-pagehide")
    trial("after-pagehide", good, "ready", 1)
    audit = page.evaluate("audit")
    assert audit["starts"] == audit["stops"] and audit["peak"] == 1
    route = pending()
    page.close()
    route.abort()
    assert not live and not alerts
    cases.append("close-while-loading")
    ctx.close()
    assert not alerts and set(counts) == set(ASSETS)
    return dict(cases=cases, requests=dict(counts), alerts=alerts, audit_before_close=audit,
                live_after_close=len(live), renderer_samples=resources,
                scope="Chromium main renderer samples only, not peak, worker or device budget")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("requires assertions")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.unlink(missing_ok=True)
    assets = hashes()
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        try:
            report = dict(assets=assets, chromium=browser.version, **run(browser, f"http://127.0.0.1:{server.server_port}/"))
        finally:
            browser.close()
            server.shutdown()
    assert hashes() == assets
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print("isolation passed", len(report["cases"]))
