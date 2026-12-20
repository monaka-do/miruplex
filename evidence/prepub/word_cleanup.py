"""Synthetic supplement. Observe detached canvases outside performance trials."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from threading import Thread
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path("tests/ooxml").resolve()))
from word_images import WATCH, SITE, Handler, open_page, choose, fixture, hashes, cleared

OUT = Path(__file__).resolve().parent
SCRIPT = WATCH + """
window.drawn = [];
const create = document.createElement.bind(document);
document.createElement = (tag, ...args) => {
  const node = create(tag, ...args);
  if (tag === "canvas") drawn.push(node);
  return node;
};
// The change handler has already posted the real Worker job when this runs.
window.addEventListener('change', () => {
  if (window.cancelNext) {
    window.cancelNext = false;
    audit.cancelState = [audit.live, document.querySelector('#status').dataset.state];
    document.querySelector('#clear').click();
  }
});
"""


def exercise(browser, origin, strict, width):
    errors = []
    page = open_page(browser, origin, width, SCRIPT, errors)
    page.locator("#file:enabled").wait_for(state="attached")
    page.evaluate("window.cancelNext = true")
    choose(page, fixture(strict, "at-budget"))
    cleared(page)
    assert page.evaluate("audit.cancelState")==[1,"loading"]
    choose(page, fixture(strict, "over-budget"))
    page.locator('#status[data-state=error]').wait_for()
    assert page.evaluate("""drawn.length===16 && drawn.every(c=>!c.isConnected && !c.width && !c.height)
        && !document.querySelector('#preview').childNodes.length""")
    choose(page, fixture(strict, "media"))
    page.locator('#status[data-state=ready]').wait_for()
    assert page.locator('#preview canvas').count()==2
    page.locator("#clear").click()
    cleared(page)
    assert page.evaluate("drawn.length===18 && drawn.every(c=>!c.isConnected && !c.width && !c.height)")
    audit = page.evaluate("audit")
    assert audit["starts"]==audit["stops"]==3 and audit["peak"]==1 and audit["replies"]==[1,1]
    assert audit["received"]==audit["closed"]==4 and not errors
    assert audit["watchdogs"]==dict(registered=3, cleared=3, pending=0)
    page.close()
    return dict(strict=strict, width=width, failed_draws_released=16, recovery_released=2, audit=audit)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    assets = json.loads((OUT/"manifest.json").read_text())
    assets.pop("preview.zip")
    assert hashes()==assets
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        runs = [exercise(browser,f"http://127.0.0.1:{server.server_port}/",s,w)
                for s in (False,True) for w in (390,1100)]
        result = dict(assets=assets,browser=browser.version,runs=runs)
        browser.close()
    assert hashes()==assets
    (OUT/"word_cleanup.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS Word cancel, failed draw disposal, recovery and clear",len(runs))
