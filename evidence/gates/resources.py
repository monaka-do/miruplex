"""W3 supplement. Sample only an isolated local Chromium process tree. No device verdict."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from threading import Event, Thread
from time import perf_counter_ns

from playwright.sync_api import sync_playwright, expect
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tests/ooxml"))
from isolation import LIMIT, paragraphs, sized, hashes
from preview import Handler, COOKIE, SITE, ASSETS


def sample(root, stop, rows):
    while not stop.is_set():
        start = perf_counter_ns()
        children = [root,*root.children(recursive=True)]
        pss = 0
        try:
            for child in children:
                pss += child.memory_full_info().pss
        except psutil.NoSuchProcess:
            continue
        rows.append((start,pss,len(children)))
        stop.wait(0.025)


def measure(browser, origin, label, data, count):
    ctx = browser.new_context(viewport={"width":1100,"height":840},service_workers="block")
    ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
    allowed = {origin+v for v in ASSETS}
    ctx.route("**/*", lambda r: r.continue_() if r.request.url in allowed and r.request.method=="GET" else r.abort())
    page = ctx.new_page()
    page.goto(origin)
    session = browser.new_browser_cdp_session()
    procs = session.send("SystemInfo.getProcessInfo")["processInfo"]
    pid, = [p["id"] for p in procs if p["type"]=="browser"]
    root = psutil.Process(pid)
    assert "chrom" in root.name().lower()
    # Transfer from a local path, avoiding a 16 MiB base64 copy in the renderer.
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"trial.docx"
        path.write_bytes(data)
        rows, stop = [], Event()
        thread = Thread(target=sample,args=(root,stop,rows),daemon=True)
        thread.start()
        try:
            page.wait_for_timeout(400)
            begin = perf_counter_ns()
            page.locator("#file").set_input_files(path)
            expect(page.locator("#status")).to_have_attribute("data-state","ready",timeout=12000)
            expect(page.locator("#preview > p")).to_have_count(count)
            page.wait_for_timeout(450)
            end = perf_counter_ns()
            page.locator("#clear").click()
            expect(page.locator("#preview")).to_be_empty()
            page.wait_for_timeout(400)
        finally:
            stop.set()
            thread.join()
    ctx.close()
    before = [v for t,v,_ in rows if t < begin]
    active = [v for t,v,_ in rows if begin <= t <= end]
    after = [v for t,v,_ in rows if t > end]
    assert len(before)>=2 and len(active)>=3 and len(after)>=2
    return dict(fixture=label,input_bytes=len(data),paragraphs=count,baseline_pss=before[-1],
                max_sampled_pss=max(active),after_clear_pss=after[-1],
                before_max_pss=max(before),after_clear_max_pss=max(after),
                all_samples_max_pss=max(before+active+after),
                sample_count=[len(before),len(active),len(after)],process_count=max(n for _,_,n in rows))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    report=dict(assets=hashes(),scope="sampled Linux Chromium browser process tree PSS in bytes, not a device limit or true peak",runs=[])
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        for key,blob,count in [("16MiB",sized(LIMIT),1),("5000",paragraphs(5000),5000)]:
            browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
            report["version"]=browser.version
            report["runs"].append(measure(browser,f"http://127.0.0.1:{server.server_port}/",key,blob,count))
            browser.close()
        server.shutdown()
    assert report["assets"]==hashes()
    (ROOT/"target/gates/resources.json").write_text(json.dumps(report,indent=2)+"\n")
    print("PASS process samples",[(r["fixture"],r["max_sampled_pss"]) for r in report["runs"]])
