"""W1–W3 checks for the built Word viewer. Only synthetic data on loopback."""
from functools import partial
from http.server import ThreadingHTTPServer
import os
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from check import NS, OUT, SITE, Quiet, docx, sample
from preflight import with_part


# Keep real Workers. Hold selected posts to simulate a stuck reader, malformed
# replies, or an already queued message delivered after a new selection.
AUDIT = """() => {
  const a = window.audit = {live:new Set(), timers:new Map(), hold:false, reply:null};
  const start = window.setTimeout.bind(window), clear = window.clearTimeout.bind(window);
  window.setTimeout = (fn, delay, ...args) => {
    const id = start(fn, delay, ...args);
    if (delay === 10000) a.timers.set(id, fn);
    return id;
  };
  window.clearTimeout = id => { a.timers.delete(id); clear(id); };
  window.Worker = class extends Worker {
    constructor(...args) {
      super(...args);
      a.live.add(this);
      this.addEventListener('message', e => a.reply = e.data);
    }
    postMessage(...args) {
      a.reply = null;
      if (a.hold) a.pending = this;
      else super.postMessage(...args);
    }
    terminate() { a.live.delete(this); super.terminate(); }
  };
  a.send = data => a.pending.dispatchEvent(new MessageEvent('message', {data}));
}"""


def semantics(page):
    article = page.locator("article")
    expect(article).to_be_visible()
    assert article.locator(":scope > *").evaluate_all("xs=>xs.map(x=>x.tagName)") == [
        "H1", "P", "H2", "SECTION", "P"]
    assert article.locator("h1,h2").all_text_contents() == ["海辺の図書室　春の活動報告", "月ごとの参加状況"]
    final = "次回は5月の第2土曜日です。\nお気に入りの一冊をお持ちください。"
    assert article.locator(":scope > p").all_text_contents() == [
        "桜の季節に合わせて、今年も朝の読書会を開きました。参加者が持ち寄った本をきっかけに、地元の風景を語り合いました。", final]
    assert article.locator("b").all_text_contents() == ["朝の読書会", "開催月", "テーマ", "参加人数"]
    assert article.locator("i").all_text_contents() == [final]
    assert article.locator("tr").evaluate_all(
        "rows=>rows.map(r=>Array.from(r.cells,c=>c.textContent))") == [
        ["開催月", "テーマ", "参加人数"], ["3月", "海の生き物", "18人"], ["4月", "丘の上の桜", "24人"]]


def exercise(page):
    article = page.locator("article")
    notice = page.locator("output")

    def load(blob):
        page.locator("input").set_input_files(dict(
            name="SENSITIVE_NAME.docx", mimeType="application/octet-stream", buffer=blob))

    def idle():
        assert page.evaluate("audit.live.size === 0 && audit.timers.size === 0")

    def recover():
        load(sample())
        expect(notice).to_contain_text("簡易表示")
        semantics(page)
        idle()

    recover()
    private = with_part("""<w:p><w:r><w:t>本文</w:t></w:r>
      <w:r><w:rPr><w:vanish/></w:rPr><w:t>SENSITIVE_HIDDEN</w:t></w:r>
      <w:del w:id="1" w:author="x"><w:r><w:delText>SENSITIVE_DELETED</w:delText></w:r></w:del>
      <w:r><w:instrText>SENSITIVE_INSTRUCTION</w:instrText></w:r>
      <w:r><w:commentReference w:id="0"/></w:r></w:p>""", "comments",
      f'<w:comments xmlns:w="{NS}"><w:comment w:id="0" w:author="x"><w:p><w:r>'
      '<w:t>SENSITIVE_COMMENT</w:t></w:r></w:p></w:comment></w:comments>')
    load(private)
    expect(notice).to_contain_text("部分表示")
    assert article.text_content() == "本文"
    assert page.evaluate("audit.reply?.blocks && !JSON.stringify(audit.reply).includes('SENSITIVE_')")
    assert "SENSITIVE_" not in page.locator("body").text_content()
    # File pickers may expose the selected filename, so inspect document content alone.
    assert "SENSITIVE_" not in article.aria_snapshot()
    idle()
    load(docx('<w:p><w:r><w:t>写真</w:t><w:drawing/></w:r></w:p>'))
    expect(notice).to_contain_text("部分表示")
    assert article.text_content() == "写真"
    explanation = page.locator("main").inner_text()
    assert "画像" in explanation and "1" in explanation
    page.screenshot(path=OUT/"omission.png", full_page=True)
    idle()

    paragraph = dict(heading=0, runs=[dict(text="OLD", bold=False, italic=False)])
    valid = dict(partial=False, blocks=[paragraph], omissions=[])
    page.evaluate("audit.hold = true")
    for bad in (None, dict(valid, partial="false"), dict(valid, blocks=[paragraph, None]),
                dict(valid, blocks=[dict(paragraph, heading=3)]),
                dict(valid, blocks=[dict(heading=0, runs=[dict(text="OLD", bold=1, italic=False)])]),
                dict(valid, blocks=[dict(rows=[[dict(span=65, paragraphs=[paragraph])]])]),
                dict(valid, partial=True, omissions=[dict(kind="image", block=2)])):
        load(sample())
        page.evaluate("data => audit.send(data)", bad)
        expect(notice).to_contain_text("開けません")
        expect(article).to_be_hidden()
        expect(article).to_be_empty()
        idle()

    load(sample())
    assert page.evaluate("audit.live.size === 1 && audit.timers.size === 1")
    page.evaluate("audit.hold = false")
    recover()
    page.evaluate("data => audit.send(data)", valid)
    semantics(page)
    idle()
    page.evaluate("audit.hold = true")
    load(sample())
    page.evaluate("audit.timers.values().next().value()")
    expect(article).to_be_hidden()
    expect(notice).not_to_contain_text("読み込み中")
    idle()
    load(sample())
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    idle()
    page.evaluate("audit.hold = false")
    recover()


def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}/"
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(service_workers="block", viewport={"width": 390, "height": 880})
        allowed = {origin + p for p in ("", "word.css", "worker.js", "word.js", "word.wasm")}
        seen, errors = set(), []

        def route(r):
            req = r.request
            if req.url not in allowed or req.method != "GET" or req.post_data_buffer is not None:
                errors.append("unexpected request")
                r.abort()
            else:
                seen.add(req.url)
                r.continue_()

        page.context.route("**/*", route)
        page.on("pageerror", lambda _: errors.append("page exception"))
        page.on("console", lambda m: errors.append("private log") if "SENSITIVE_" in m.text else None)
        page.goto(origin)
        page.evaluate(AUDIT)
        exercise(page)
        assert page.url == origin and seen == allowed and not errors, errors
        assert not page.context.cookies()
        assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length
          && !(await indexedDB.databases()).length && !(await caches.keys()).length""")
        print("PASS W1–W3", browser.version, "semantics / isolation / replies / cancellation")
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
