"""Run against the built private preview using an already authenticated Playwright page."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from playwright.sync_api import expect


def missing_letter(doc):
    out = BytesIO()
    with ZipFile(BytesIO(doc)) as src, ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "word/document.xml":
                needle = "取り戻し".encode()
                assert data.count(needle) == 1
                data = data.replace(needle, "取戻し".encode())
            dst.writestr(name, data)
    return out.getvalue()


def compare(page):
    with ZipFile(Path(__file__).with_name("fixtures.zip")) as z:
        orig, edit = [z.read(name + ".docx") for name in ("sample", "variant")]
    records = []
    for label, buf in (("orig", orig), ("color", edit), ("missing", missing_letter(edit))):
        name = label + ".docx"
        page.locator("#file").set_input_files(dict(name=name, mimeType="application/octet-stream", buffer=buf))
        expect(page.locator("#name")).to_have_text(name)
        expect(page.locator("#status")).to_have_attribute("data-state", "ready", timeout=15000)
        expect(page.locator("#preview .word-body")).to_have_count(2)
        record = page.locator("#preview .word-body").evaluate_all("""pages=>pages.map(p=>
            Array.from(p.children, b=>[b.tagName, b.textContent,
                Array.from(b.querySelectorAll('th,td'),c=>[c.rowSpan,c.colSpan,c.textContent])]))""")
        records.append(record)
    first, second, control = [json.dumps(x, ensure_ascii=False) for x in records]
    assert first == second and second.count("取り戻し") == 1
    assert control != first and control == first.replace("取り戻し", "取戻し")
    blocks = sum(records[0], [])
    cells = sum(len(b[2]) for b in blocks)
    assert cells > 0
    print("PASS", page.viewport_size["width"], "pages=2", "blocks", len(blocks),
          "cells", cells, "ordered content", sha256(first.encode()).hexdigest(), "1-char deletion detected")
