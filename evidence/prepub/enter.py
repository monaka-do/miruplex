"""Recheck native chooser Enter with continuous Playwright interception."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from threading import Thread
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path("tests/ooxml").resolve()))
from word_images import WATCH, SITE, Handler, open_page, fixture, hashes, timed, cleared, released

OUT = Path(__file__).resolve().parent

def check(browser, origin, width, case, pages):
    errors = []
    page = open_page(browser, origin, width, WATCH, errors)
    page.on("filechooser", lambda _: None)
    page.locator("#file:enabled").wait_for(state="attached")
    page.keyboard.press("Tab")
    for i in (1,2):
        assert page.evaluate("document.activeElement.id")== "file"
        with page.expect_file_chooser(timeout=5000) as selected:
            page.keyboard.press("Enter")
        selected.value.set_files(dict(name="sample.docx",mimeType="application/octet-stream",buffer=fixture(False,case)))
        timed(page,i,pages)
        if i==2:
            released(old)
        old = page.evaluate_handle("Array.from(document.querySelectorAll('#preview canvas'))")
        assert old.evaluate("(xs,n)=>xs.length === n",pages*2)
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id")=="clear"
    page.keyboard.press("Enter")
    cleared(page)
    released(old)
    assert not errors
    result=dict(width=width, pages=pages, enter_count=2, audit=page.evaluate("audit"))
    page.close()
    return result

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    assets = json.loads((OUT/"manifest.json").read_text())
    assets.pop("preview.zip")
    assert hashes()==assets
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        runs=[check(browser,f"http://127.0.0.1:{server.server_port}/",w,c,n)
              for w in (390,1100) for c,n in (("media",1),("at-budget",8))]
        result=dict(assets=assets,browser=browser.version,runs=runs)
        browser.close()
    assert hashes()==assets
    (OUT/"enter.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS Enter",len(runs),"contexts, 2 opens per context")
