"""W6 private, local-only DOCX text comparison. Never emit submitted data."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
import re
from playwright.sync_api import expect
from pathlib import Path
import sys
from threading import Thread

from build import ROOT, SITE
from check import Quiet, docx, sync_playwright

IDS = tuple(f"{group}{i}" for group in "ABCD" for i in range(1, 4))
WIDTHS = (1100, 390)
NORMAL = "簡易表示 ・ 画面幅に合わせて文字を折り返します。"
UNSUPPORTED = "DOCXを開けませんでした。対応していない文書形式や書式を含むため、表示を停止しました。"


def require(ok):
    if not ok:
        raise ValueError()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def private_file(folder, name, cap):
    path = folder / name
    require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= cap)
    return path.read_bytes()


def read(folder):
    require(folder != ROOT and ROOT not in folder.parents)
    expected = json.loads(private_file(folder, "expected.json", 32 << 20), object_pairs_hook=unique)
    blobs = {key: private_file(folder, key + ".docx", 8 << 20) for key in IDS}
    return blobs, expected


def validate(blobs, expected):
    require(set(blobs) == set(expected) == set(IDS))
    require(len({sha256(blob).digest() for blob in blobs.values()}) == len(IDS))
    for key in IDS:
        item = expected[key]
        require(set(item) == {"status", "paragraphs"})
        status, paragraphs = item["status"], item["paragraphs"]
        require(isinstance(paragraphs, list) and all(isinstance(p, str) for p in paragraphs))
        if status == UNSUPPORTED:
            require(not paragraphs)
        else:
            require(status == NORMAL or status.startswith("部分表示 ・ 省略した項目は "))
            require(status != NORMAL or any(paragraphs))
    for group in "AB":
        require(any(expected[k]["status"] == NORMAL for k in IDS if k.startswith(group)))


def compare(observed, expected):
    require(set(observed) == {(k, w) for k in IDS for w in WIDTHS})
    for (key, width), actual in observed.items():
        require(actual == expected[key])


def run(blobs, expected):
    validate(blobs, expected)
    observed = {}
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{http.server_port}/"
        allowed = {origin + asset for asset in ("", "word.js", "worker.js", "word.css", "word.wasm")}
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        violations = []

        def intercept(route):
            if route.request.method == "GET" and route.request.url in allowed:
                route.continue_()
            else:
                violations.append(True)
                route.abort()

        for width in WIDTHS:
            page = browser.new_page(viewport={"width": width, "height": 880}, service_workers="block")
            page.context.route("**/*", intercept)
            page.on("pageerror", lambda _: violations.append(True))
            for key in IDS:
                page.goto(origin)
                page.locator("input").set_input_files(dict(name="input.docx", mimeType="application/octet-stream",
                                                           buffer=blobs[key]))
                expect(page.locator("output")).to_have_text(
                    re.compile(r"^(簡易表示|部分表示|DOCXを開けません|本文がありません)"), timeout=12000)
                observed[key, width] = page.evaluate("""() => ({
                    status: document.querySelector('output').textContent,
                    paragraphs: Array.from(document.querySelectorAll('article :is(h1,h2,p)'), p => p.textContent)
                })""")
            page.close()
        browser.close()
        http.shutdown()
        require(not violations)
        compare(observed, expected)
        return observed, browser.version


def must_fail(check):
    try:
        check()
    except ValueError:
        return
    raise RuntimeError()


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        blobs = {k: docx(f"<w:p><w:r><w:t>{k}</w:t></w:r></w:p>") for k in IDS}
        expected = {k: dict(status=NORMAL, paragraphs=[k]) for k in IDS}
        observed, _ = run(blobs, expected)
        must_fail(lambda: validate(blobs, dict(list(expected.items())[:-1])))
        must_fail(lambda: validate(dict(blobs, A2=blobs["A1"]), expected))
        must_fail(lambda: compare(observed, dict(expected, A1=dict(status=NORMAL, paragraphs=["wrong"]))))
        del observed["D3", 390]
        must_fail(lambda: compare(observed, expected))
        print("W6 synthetic self-test PASS samples=12 widths=2 real=0")
    elif len(sys.argv) == 3 and sys.argv[1] == "--private":
        blobs, expected = read(Path(sys.argv[2]).resolve(strict=True))
        # Suppress browser and asynchronous driver diagnostics, including
        # callbacks outside the ordinary exception handler.
        saved = os.dup(2)
        try:
            with open(os.devnull, "w") as sink:
                os.dup2(sink.fileno(), 2)
            _, version = run(blobs, expected)
        finally:
            os.dup2(saved, 2)
            os.close(saved)
        normal = sum(v["status"] == NORMAL for v in expected.values())
        rejected = sum(v["status"] == UNSUPPORTED for v in expected.values())
        print(f"W6 local text MATCH chromium={version} widths=2 normal={normal} "
              f"partial={len(IDS)-normal-rejected} rejected={rejected}")
    else:
        raise ValueError()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("W6 FAIL (private details suppressed)")
