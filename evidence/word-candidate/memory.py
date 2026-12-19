"""Linux diagnostic. Run with PYTHONPATH=tests/word after the word build."""
from functools import partial
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
from threading import Thread
from check import Quiet, SITE, docx, sample, sync_playwright, expect


def high_water(session):
    values = []
    for process in session.send("SystemInfo.getProcessInfo")["processInfo"]:
        if process["type"] == "renderer":
            status = Path("/proc", str(process["id"]), "status").read_text()
            values.append(int(status.split("VmHWM:")[1].split()[0]))
    return max(values)


with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as http, sync_playwright() as pw:
    Thread(target=http.serve_forever, daemon=True).start()
    for name, blob, count in [
        ("sample", sample(), 5),
        ("paragraphs", docx(
                           ("<w:p><w:r><w:t>" + "a"*200 + "</w:t></w:r></w:p>")*5000), 5000),
    ]:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        session = browser.new_browser_cdp_session()
        page = browser.new_page(viewport={"width": 390, "height": 880})
        page.goto(f"http://127.0.0.1:{http.server_port}/")
        before = high_water(session)
        page.locator("input").set_input_files(dict(name="check.docx", mimeType="application/octet-stream", buffer=blob))
        expect(page.locator("output")).to_contain_text("簡易表示")
        expect(page.locator("article > *")).to_have_count(count)
        page.evaluate("document.body.offsetHeight")
        print(browser.version, name, "max renderer VmHWM KiB", before, high_water(session))
        browser.close()
    http.shutdown()
