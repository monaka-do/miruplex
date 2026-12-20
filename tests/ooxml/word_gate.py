"""Release Worker/DOM regression checks and a timing trial on the W5 fixtures."""
import argparse
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from threading import Thread
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import sync_playwright
import readiness
from preview import Handler, SITE, PROOF, ASSETS, COOKIE

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "word"))
import preflight
import timing

CASES = ("hidden", "styled", "revision", "numbering", "merge", "alternate", "deletedRow", "fieldCode", "controls", "styleBullet")
FORBIDDEN = ("非表示", "昨日", "SECRET", "DELETED", "HIDDEN", "_SENTINEL")
WIDTHS = (390, 1100)
AUDIT = """
window.replies = [];
window.Worker = class extends Worker {
  constructor(...args) {
    super(...args);
    this.addEventListener('message', event => replies.push(event.data));
  }
};
"""
# Capture before the application's change listener without replacing it.
MEASURE = """
document.addEventListener('change', event => {
  if (event.target.id !== 'file') return;
  const start = performance.now(), status = document.querySelector('#status');
  window.sampleTime = new Promise(resolve => {
    const timeout = setTimeout(() => resolve({error:'timeout'}), 12000);
    const observer = new MutationObserver(() => {
      if (status.dataset.state === 'loading') return;
      observer.disconnect();
      const dom = performance.now() - start;
      requestAnimationFrame(() => requestAnimationFrame(() => {
        clearTimeout(timeout);
        const frame = performance.now() - start;
        const root = document.querySelector('#preview');
        resolve({dom, frame, ready:status.dataset.state === 'ready' && !root.hidden,
                 blocks:root.children.length});
      }));
    });
    observer.observe(status, {attributes:true, attributeFilter:['data-state']});
  });
}, true);
"""


def deleted_number(blob):
    """Insert a third list item, deleted along with its row, between the two live items."""
    stream = BytesIO()
    with ZipFile(BytesIO(blob)) as src, ZipFile(stream, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "word/document.xml":
                xml = data.decode()
                start = xml.index("<w:p>")
                end = xml.index("</w:p>") + len("</w:p>")
                item = xml[start:end].replace("確認", "DELETED")
                assert "DELETED" in item and "numPr" in item
                table = ('<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:trPr>'
                         '<w:del w:id="1" w:author="A"/></w:trPr><w:tc>' + item +
                         '</w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>公開</w:t></w:r></w:p>'
                         '</w:tc></w:tr></w:tbl>')
                data = (xml[:end] + table + xml[end:]).encode()
            dst.writestr(name, data)
    return stream.getvalue()


def choose(page, blob):
    page.locator("#file").set_input_files(dict(name="trial.docx", mimeType="application/octet-stream", buffer=blob))


def observe(page, key, blob):
    page.evaluate("replies.length = 0")
    choose(page, blob)
    page.locator('#status[data-state="ready"],#status[data-state="error"]').wait_for(timeout=15000)
    root = page.locator("#preview")
    replies = page.evaluate("replies")
    state = page.locator("#status").get_attribute("data-state")
    selection = root.evaluate("""node => {
        const s = getSelection();
        s.selectAllChildren(node);
        const text = s.toString();
        s.removeAllRanges();
        return text;
    }""")
    aria = page.locator("body").aria_snapshot()
    channels = dict(worker=json.dumps(replies, ensure_ascii=False), dom=page.content(),
                    selection=selection, accessibility=aria)
    leaks = [k for k, value in channels.items() if any(token in value for token in FORBIDDEN)]
    text = "".join(root.inner_text().split())
    cells = root.locator("tr").evaluate_all(
        "rows=>rows.map(r=>Array.from(r.cells,c=>[c.innerText,c.colSpan,c.rowSpan]))")
    checks = {
        "controls": text == "企画読書会会場図書室" and cells == [[["会場", 1, 1], ["図書室", 1, 1]]],
        "styleBullet": text == "持ち物•筆記用具",
        "hidden": text == "公開", "styled": text == "公開", "fieldCode": text == "公開",
        "revision": text == "期限明日", "numbering": text == "3.確認4.承認",
        "merge": cells == [[["担当", 2, 1], ["金額", 1, 1]],
                           [["東", 1, 1], ["西", 1, 1], ["50円", 1, 1]]],
        "deletedRow": cells == [[["公開", 1, 1]]] and text == "公開",
        "deletedNumber": cells == [[["公開", 1, 1]]] and text == "3.確認公開4.承認",
    }
    response = replies[0] if len(replies) == 1 else {}
    ready = state == "ready" and response.get("kind") == 1 and root.is_visible()
    if key == "alternate":
        ok = ((ready and response.get("blocks") in ([], [{"text": ""}])) or
              (state == "error" and response.get("error") in ("unsupported", "broken") and not root.text_content()))
    else:
        ok = (ready and checks[key] and bool(text) and
              text == "".join(selection.split()) and isinstance(response.get("blocks"), list))
    return dict(key=key, case="CT-"+str(156+CASES.index(key)) if key in CASES else "deleted-list",
                state=state, reply=response.get("kind", response.get("error")), leaks=leaks,
                text=text if not leaks else None, cells=cells if not leaks else None, passed=ok and not leaks)


def open_page(browser, origin, width, script, errors):
    page = browser.new_page(viewport={"width":width, "height":880}, service_workers="block")
    page.context.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=origin, httpOnly=True, sameSite="Strict")])
    page.add_init_script(script)
    page.on("pageerror", lambda _: errors.append("pageerror"))
    allowed = {origin + path for path in ASSETS}
    page.context.route("**/*", lambda r: r.continue_() if r.request.url in allowed and r.request.method == "GET"
                       else (errors.append("network"), r.abort()))
    page.goto(origin)
    return page


def run(browser, origin, report, count):
    cases = dict(preflight.fixtures())
    cases["alternate"] = preflight.alternate_docx()
    cases["deletedNumber"] = deleted_number(cases["numbering"])
    for width in WIDTHS:
        page = open_page(browser, origin, width, AUDIT, report["errors"])
        for key in (*CASES, "deletedNumber"):
            result = observe(page, key, cases[key])
            report["cases"].append(dict(width=width, **result))
        page.close()
    report["visibility"] = readiness.matrix(SITE)
    report["extended"] = {}
    for width in (*WIDTHS,550):
        page = open_page(browser, origin, width, AUDIT, report["errors"])
        if width == 1100:
            report["marks"] = readiness.mark_limit(page)
        report["extended"][width] = readiness.exercise(page,width,PROOF)
        page.close()
    long_doc = timing.stable(preflight.docx("".join(
        f"<w:p><w:r><w:t>第{i}段落　文書の表示時間と折り返しを確認します。</w:t></w:r></w:p>"
        for i in range(4800))))
    fixtures = {"sample": (timing.stable(preflight.sample()), 5), "paragraphs": (long_doc, 4800)}
    report["fixtures"] = {k:sha256(blob).hexdigest() for k,(blob,_) in fixtures.items()}
    groups = report["groups"]
    for width in WIDTHS:
        for name, (blob, blocks) in fixtures.items():
            for _ in range(count):
                page = open_page(browser, origin, width, MEASURE, report["errors"])
                for state in ("first", "repeat"):
                    choose(page, blob)
                    row = page.evaluate("window.sampleTime")
                    groups.setdefault(f"{width}-{name}-{state}", []).append(row)
                    if row.get("ready") and row.get("blocks") == blocks:
                        del row["ready"], row["blocks"]
                page.close()
    if count == 30:
        report["summary"] = timing.evaluate(groups)
    elif groups.keys() != timing.LIMITS_MS.keys() or any(
            len(v) != 1 or set(v[0]) != {"dom", "frame"} or
            not 0 <= v[0]["dom"] <= v[0]["frame"] < 10000 for v in groups.values()):
        raise ValueError("invalid smoke measurement")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    PROOF.mkdir(exist_ok=True, parents=True)
    report = dict(smoke=args.smoke, formal_w5=False, sample="tests/word/check.py sample()",
                  build={p.name:sha256(p.read_bytes()).hexdigest() for p in SITE.iterdir() if p.is_file()},
                  cases=[], groups={}, errors=[])
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        report["chromium"] = browser.version
        try:
            run(browser, f"http://127.0.0.1:{http.server_port}/", report, 1 if args.smoke else 30)
            failed = [str(r["width"])+"-"+r["key"] for r in report["cases"] if not r["passed"]]
            if failed or report["errors"] or len(report["cases"]) != 22:
                raise ValueError((failed, report["errors"]))
            report["passed"] = True
        finally:
            (PROOF/"word-gate.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
            browser.close()
            http.shutdown()
    print("PASS Word 22 baseline /", sum(map(len, report["extended"].values())),
          "extended / 486 visibility / 2 limits /", sum(map(len, report["groups"].values())),
          "measurements (W5 fixtures)")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    main()
