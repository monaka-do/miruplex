"""CT-115/116. Run after npm run build; export the generated slides as a
two-page PDF in desktop PowerPoint, then rerun with --pdf path/to/export.pdf.
Only local Chromium and Poppler are used. Scores are diagnostic, not a gate.
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Thread

from lxml import etree
import numpy as np
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.util import Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "review/office"
DECK = OUT / "office-bullets.pptx"
MODES = ("eaVert", "vert", "vert270", "wordArtVert")
TITLES = ("CT-115", "CT-116")


def frame(slide, x, y, w, h, mode=None):
    tf = slide.shapes.add_textbox(*map(Pt, (x, y, w, h))).text_frame
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Pt(0)
    if mode:
        tf._txBody.bodyPr.set("vert", mode)
    return tf


def text(p, value, size=22, color="192E45"):
    run = p.add_run()
    run.text = value
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)


def label(slide, x, y, title, size=16, w=204):
    text(frame(slide, x, y, w, 40).paragraphs[0], title, size, "166B82")


def item(tf, pieces, *, symbol=None, rid=None, percent=100):
    p = tf.add_paragraph() if tf.text else tf.paragraphs[0]
    if rid and tf.text:
        p.space_before = Pt(16)
    props = p._p.get_or_add_pPr()
    props.set("marL", str(Pt(40)))
    props.set("indent", str(Pt(-40)))
    if rid:
        etree.SubElement(props, qn("a:buSzPct"), val=str(percent*1000))
        bullet = etree.SubElement(props, qn("a:buBlip"))
        etree.SubElement(bullet, qn("a:blip"), {qn("r:embed"): rid})
    elif symbol:
        etree.SubElement(props, qn("a:buChar"), char=symbol)
    else:
        etree.SubElement(props, qn("a:buAutoNum"), type="arabicPeriod")
    for i, piece in enumerate(pieces):
        text(p, piece, color="166B82" if i else "192E45")


def fixture():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label(slide, 36, 20, "CT-115    縦書きの箇条書き", 24, 800)
    for i, mode in enumerate(MODES):
        x = 24 + 232*i
        label(slide, x, 83, mode)
        tf = frame(slide, x, 132, 208, 348, mode)
        item(tf, ["赤青", "黄緑紫灰黒白茶紺桃橙銀金青赤"], symbol="●")
        item(tf, ["春夏秋冬"], symbol="◆")
        item(tf, ["一番"])
        item(tf, ["二番"])
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label(slide, 36, 20, "CT-116    画像の行頭記号", 24, 800)
    marker = BytesIO()
    Image.new("RGB", (40, 40), "#DA2347").save(marker, "PNG")
    _, rid = slide.part.get_or_add_image_part(marker)
    label(slide, 36, 85, "横書き   /   100% ・ 50% ・ 125%", w=480)
    tf = frame(slide, 36, 150, 420, 340)
    item(tf, ["折り返した行の先頭には行頭記号を追加しません。"], rid=rid)
    item(tf, ["半分の大きさ"], rid=rid, percent=50)
    item(tf, ["拡大した記号"], rid=rid, percent=125)
    label(slide, 536, 85, "縦書き   /   100% ・ 50% ・ 125%", w=390)
    tf = frame(slide, 536, 150, 335, 340, "eaVert")
    item(tf, ["折り返して次の列に移っても記号は先頭にだけ表示します。"], rid=rid)
    item(tf, ["半分の大きさ"], rid=rid, percent=50)
    item(tf, ["拡大した記号"], rid=rid, percent=125)
    deck.save(DECK)


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def render():
    handler = partial(Quiet, directory=ROOT/"dist")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width": 1440, "height": 1050})
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url) else r.abort())
        page.goto(url)
        page.add_style_tag(content="main{width:1280px} #slide{border-radius:0}")
        page.locator("#file").set_input_files(DECK)
        for i, title in enumerate(TITLES, 1):
            if i > 1:
                page.locator("#next").click()
            expect(page.locator("#slide")).to_have_attribute("data-page", str(i))
            svg = page.locator("#slide svg")
            expect(svg).to_contain_text(title)
            expect(svg.locator("image")).to_have_count(6 if i == 2 else 0)
            if i == 2:
                columns = svg.locator("text").evaluate_all("""nodes=>nodes.filter(n=>
                    n.style.writingMode==='vertical-rl' && n.textContent
                ).map(n=>n.getAttribute('x'))""")
                if len(set(columns)) < 4:
                    raise ValueError("Vertical picture list must wrap across at least four columns")
            snap = Image.open(BytesIO(svg.screenshot())).convert("RGB")
            if snap.width != 1280 or snap.height not in (720, 721):
                raise ValueError(f"Unexpected SVG size {snap.size}")
            snap.crop((0, 0, 1280, 720)).save(OUT/f"miruplex-{i}.png")
        browser.close()
        server.shutdown()


def marker_boxes(img):
    # Only the image markers use red. Split the horizontal list by row and
    # the vertical list by column; report any missing or merged marks too.
    red = (img[:, :, 0] > 160) & (img[:, :, 1] < 95) & (img[:, :, 2] < 145)
    boxes = []
    for side, axis in [(red[:, :640], 1), (red[:, 640:], 0)]:
        indices = np.flatnonzero(side.any(axis=axis))
        groups = np.split(indices, np.flatnonzero(np.diff(indices) > 1)+1)
        for group in groups if axis else reversed(groups):
            if not group.size:
                continue
            y, x = np.nonzero(side)
            take = np.isin(y if axis else x, group)
            x, y = x[take], y[take]
            boxes.append([int(x.min())+(0 if axis else 640), int(y.min()),
                          int(np.ptp(x))+1, int(np.ptp(y))+1])
    return boxes


def compare(pdf):
    def output(*args):
        return subprocess.check_output([*args, pdf], env={**os.environ, "LC_ALL": "C"}, text=True)
    info = output("pdfinfo")
    if not re.search(r"^Pages:\s+2\s*$", info, re.M):
        raise ValueError("Expected two slides")
    producer = next((line for line in info.splitlines() if line.startswith("Producer:")), "")
    if not re.search(r"^(Creator|Producer):.*PowerPoint", info, re.I | re.M):
        raise ValueError("PowerPoint metadata missing. Use PowerPoint's own PDF export.")
    compare_pages(pdf, producer)


def compare_pages(pdf, producer):
    result = {"producer": producer, "size": [1280, 720], "pages": {}}
    for i, title in enumerate(TITLES, 1):
        if title not in subprocess.check_output(
            ["pdftotext", "-f", str(i), "-l", str(i), pdf, "-"], text=True
        ):
            raise ValueError(f"Expected {title} on page {i}")
        data = subprocess.check_output(["pdftoppm", "-f", str(i), "-singlefile", "-png",
                                        "-r", "96", pdf])
        ref = Image.open(BytesIO(data)).convert("RGB")
        if ref.width not in (1280, 1281) or ref.height not in (720, 721):
            raise ValueError(f"Unexpected PDF size {ref.size}")
        ref = ref.crop((0, 0, 1280, 720))
        app = Image.open(OUT/f"miruplex-{i}.png").convert("RGB")
        sheet = Image.new("RGB", (2560, 720))
        sheet.paste(ref, (0, 0))
        sheet.paste(app, (1280, 0))
        sheet.save(OUT/f"comparison-{i}.png")
        a, b = np.asarray(ref, dtype=np.int16), np.asarray(app, dtype=np.int16)
        diff = np.abs(a-b)
        scores = result["pages"][title] = {}
        for j, name in enumerate(MODES if i == 1 else ("horizontal", "vertical")):
            step = 320 if i == 1 else 640
            scores[name+"_rgb_mae"] = round(float(diff[160:, j*step:(j+1)*step].mean()), 3)
        if i == 2:
            scores["pdf_xywh"] = marker_boxes(a)
            scores["miruplex_xywh"] = marker_boxes(b)
    (OUT/"comparison.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n")
    print("Comparison saved. Left: PDF. Right: Miruplex. Inspect both pages and comparison.json.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.pdf or not DECK.exists():
        fixture()
        print(DECK)
    render()
    if args.pdf:
        compare(args.pdf.resolve())
