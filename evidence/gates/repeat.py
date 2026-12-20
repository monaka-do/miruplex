"""Observe repeated opens in one isolated browser. Forced GC is a separate diagnostic."""
import json
from threading import Thread
from http.server import ThreadingHTTPServer
from functools import partial
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect
import psutil
from resources import ASSETS, COOKIE, Handler, SITE, ROOT, paragraphs, hashes


def run(server, browser):
    report = dict(assets=hashes(),browser=browser.version,cycles=[])
    origin = f"http://127.0.0.1:{server.server_port}/"
    ctx=browser.new_context(viewport={"width":1100,"height":840},service_workers="block")
    ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
    ctx.route("**/*",lambda r:r.continue_() if r.request.url in {origin+n for n in ASSETS}
              and r.request.method=="GET" else r.abort())
    page = ctx.new_page()
    page.goto(origin)
    system=browser.new_browser_cdp_session()
    pid, = [p["id"] for p in system.send("SystemInfo.getProcessInfo")["processInfo"] if p["type"]=="browser"]
    root = psutil.Process(pid)
    assert "chrom" in root.name().lower()
    client = ctx.new_cdp_session(page)
    client.send("Performance.enable")

    def snapshot():
        for _ in range(3):
            try:
                pss=sum(p.memory_full_info().pss for p in [root,*root.children(recursive=True)])
                break
            except psutil.NoSuchProcess:
                pass
        else:
            raise RuntimeError("process churn")
        metrics=client.send("Performance.getMetrics")["metrics"]
        return dict(pss=pss,**{m["name"]:int(m["value"]) for m in metrics
                            if m["name"] in ("JSHeapUsedSize","Documents","Nodes")})

    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"input.docx"
        path.write_bytes(paragraphs(5000))
        page.wait_for_timeout(350)
        report["before"]=snapshot()
        for i in range(12):
            page.locator("#file").set_input_files(path)
            expect(page.locator("#status")).to_have_attribute("data-state","ready",timeout=12000)
            expect(page.locator("#preview > p")).to_have_count(5000)
            page.locator("#clear").click()
            expect(page.locator("#preview")).to_be_empty()
            page.wait_for_timeout(300)
            assert not page.workers and not page.locator("#file").input_value()
            report["cycles"].append(snapshot())
        page.wait_for_timeout(2200)
        report["idle"]=snapshot()
        client.send("HeapProfiler.collectGarbage")
        page.wait_for_timeout(450)
        report["forced_gc"]=snapshot()
    ctx.close()
    assert report["assets"]==hashes()
    return report


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        result=run(server,browser)
        browser.close()
        server.shutdown()
    (ROOT/"target/gates/repeat.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PSS MiB", [round(r["pss"]/1048576,1) for r in [result["before"],*result["cycles"],result["idle"],result["forced_gc"]]])
