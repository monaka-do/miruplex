"""Compare local Miruplex builds against a PowerPoint PDF in the same Chromium."""
import argparse
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from html import escape
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import mkdtemp
from threading import Thread

from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright, expect
from verify import ROOT, Quiet


VIEWPORT = {"width": 1440, "height": 1100}
DPR = 1


def font_fingerprint():
    """Hash the system font inventory without file names or installation paths."""
    try:
        raw = subprocess.check_output(
            ["fc-list", "-f", "%{family}\t%{style}\t%{fontversion}\n"],
            stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    fonts = sorted(line for line in raw.splitlines() if line.strip())
    return sha256(b"\n".join(fonts)).hexdigest() if fonts else None


def build_id(folder):
    digest = sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def page_map(count, pdf_count, hidden, selected):
    skip = set(hidden)
    if not skip.issubset(range(1, count + 1)) or count - len(skip) != pdf_count:
        raise ValueError("PPTX/PDF page counts disagree. Check --skip and PDF order.")
    mapping = {i: j for j, i in enumerate(
        (i for i in range(1, count + 1) if i not in skip), 1)}
    if not set(selected).issubset(mapping):
        raise ValueError("Selected slide missing or excluded from PDF")
    return {i: mapping[i] for i in sorted(set(selected) or mapping.keys())}


def pdf_pages(pdf):
    result = subprocess.run(["pdfinfo", str(pdf)], env=dict(os.environ, LC_ALL="C"),
                            capture_output=True, check=True, timeout=30)
    return int(re.search(rb"^Pages:\s+(\d+)", result.stdout, re.M)[1])


def reference(pdf, number, path):
    subprocess.run(["pdftoppm", "-f", str(number), "-l", str(number), "-singlefile",
                    "-scale-to", "1280", "-png", str(pdf), str(path.with_suffix(""))],
                   check=True, timeout=60, capture_output=True)


@contextmanager
def preview(browser, folder, deck):
    if not (folder / "index.html").is_file():
        raise ValueError(f"Missing build in {folder}")
    handler = partial(Quiet, directory=str(folder))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        blocked = []
        page = browser.new_page(viewport=VIEWPORT, service_workers="block", device_scale_factor=DPR)

        def local(route):
            if route.request.url.startswith(url):
                route.continue_()
            else:
                blocked.append(route.request.resource_type)
                route.abort()

        try:
            page.route("**/*", local)
            page.goto(url)
            page.add_style_tag(content="main{width:1280px} #slide{border-radius:0}")
            page.locator("#file").set_input_files(deck)
            expect(page.locator("#count")).to_have_text(re.compile(r"^[1-9]\d*$"), timeout=20000)
            yield page, int(page.locator("#count").inner_text())
        finally:
            page.close()
            server.shutdown()
        if blocked:
            raise RuntimeError(f"Blocked external requests: {len(blocked)}")


def displayed(slide, shown, errors):
    return not errors and shown == str(slide)


def capture(page, slide, output):
    if slide != 1:
        field = page.locator("#page")
        field.fill(str(slide))
        field.dispatch_event("change")
    status = page.locator("#status")
    expect(status).not_to_have_text("準備中…", timeout=30000)
    host = page.locator("#slide")
    ok = displayed(slide, host.get_attribute("data-page"), page.locator("#status.error").count())
    if ok:
        host.locator("svg").first.screenshot(path=output, animations="disabled")
    return dict(ok=ok, status=status.inner_text(), detail=page.locator("#detail").text_content())


def pixels(path):
    with Image.open(path) as im:
        return im.convert("RGB")


def compare(ref, before, after):
    if before.size != after.size:
        raise ValueError("Slide dimensions changed")
    w, h = before.size
    if abs(ref.width * h - ref.height * w) > 2 * max(w, h):
        raise ValueError("PDF and PPTX aspect ratios disagree")
    # Chromium can round a fractional SVG origin outwards. Avoid shifting
    # every glyph by resampling a 720px reference to a 721px screenshot.
    if abs(w-ref.width) <= 1 and abs(h-ref.height) <= 1:
        box = (0, 0, min(w, ref.width), min(h, ref.height))
        ref, before, after = (img.crop(box) for img in (ref, before, after))
    else:
        ref = ref.resize(before.size, Image.Resampling.LANCZOS)

    def mae(image):
        return sum(ImageStat.Stat(ImageChops.difference(ref, image)).mean) / 3

    old, new = mae(before), mae(after)
    diff = ImageChops.difference(before, after)
    return dict(before_mae=old, after_mae=new, delta=new-old, bbox=diff.getbbox())


def report(out, rows, version, builds, fonts_before, fonts_after):
    rows.sort(key=lambda r: (r["result"] == "error", r.get("delta", 0) > 0,
                             r.get("after_mae", 0)), reverse=True)
    if not fonts_before or not fonts_after:
        state, label = "unavailable", "取得不能"
    elif fonts_before != fonts_after:
        state, label = "changed", "撮影前後で変化"
    else:
        state, label = "stable", fonts_before
    fonts = fonts_before if state == "stable" else None
    results = dict(chromium=version, viewport=VIEWPORT, dpr=DPR, fontconfig_sha256=fonts,
                   fontconfig_status=state, builds=builds, slides=rows)
    (out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    html = ['<!doctype html><meta charset=utf-8><title>Miruplex 比較</title>',
            '<style>body{font:16px sans-serif;margin:2em}img{width:32%}pre{white-space:pre-wrap}</style>',
            '<h1>PDF ／ 変更前 ／ 変更後</h1><p>表示失敗、誤差増加、変更後の誤差が大きい順。RGB平均絶対誤差は小さいほど原本に近い。</p>']
    html.append(f'<p>Chromium {escape(version)}　表示領域 {VIEWPORT["width"]}×{VIEWPORT["height"]}　'
                f'DPR {DPR}　フォント一覧の SHA-256 <code>{escape(label)}</code></p>')
    for row in rows:
        i = row["slide"]
        score = "表示失敗" if row["result"] == "error" else (
            f'{row["before_mae"]:.4f} → {row["after_mae"]:.4f}　差 {row["delta"]:+.4f}')
        html.append(f'<h2>{i} 枚目　{score}</h2>')
        for key in ("pdf", "before", "after"):
            name = f"{i}-{key}.png"
            html.append(f'<a href="{name}"><img src="{name}" alt="{key}"></a>'
                        if (out / name).exists() else '<span>表示失敗</span>')
        for key in ("before", "after"):
            data = row[key]
            html.append(f'<details><summary>{key}　{escape(data["status"])}</summary>'
                        f'<pre>{escape(data["detail"])}</pre></details>')
    (out / "index.html").write_text("\n".join(html))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--before", type=Path, required=True, help="trusted pre-change dist")
    parser.add_argument("--after", type=Path, default=ROOT/"dist")
    parser.add_argument("--slides", type=int, nargs="+", default=[])
    parser.add_argument("--skip", type=int, nargs="+", default=[], help="slides omitted from PDF")
    args = parser.parse_args()
    base = ROOT/"target/investigate"
    base.mkdir(exist_ok=True, parents=True)
    out = Path(mkdtemp(dir=base))
    pdf = args.pdf.resolve()
    count = pdf_pages(pdf)
    folders = {"before": args.before.resolve(), "after": args.after.resolve()}
    if folders["before"] == folders["after"]:
        parser.error("Copy the pre-change dist first. See docs/agent-workflow.md")
    builds = {k: build_id(v) for k, v in folders.items()}
    rows = []
    fonts_before = font_fingerprint()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        with preview(browser, args.before.resolve(), args.pptx) as (old, n), \
             preview(browser, args.after.resolve(), args.pptx) as (new, m):
            if n != m:
                raise ValueError("Slide count changed")
            for i, j in page_map(n, count, args.skip, args.slides).items():
                ref, a, b = [out/f"{i}-{key}.png" for key in ("pdf", "before", "after")]
                reference(pdf, j, ref)
                row = dict(slide=i, pdf_page=j, before=capture(old, i, a),
                           after=capture(new, i, b), result="error")
                if row["before"]["ok"] and row["after"]["ok"]:
                    row.update(compare(pixels(ref), pixels(a), pixels(b)))
                    row["result"] = "changed" if row["bbox"] else "same"
                rows.append(row)
        if builds != {k: build_id(v) for k, v in folders.items()}:
            raise RuntimeError("Build changed during capture. Repeat with isolated dist folders.")
        version = browser.version
        browser.close()
    fonts_after = font_fingerprint()
    report(out, rows, version, builds, fonts_before, fonts_after)
    errors = [r["slide"] for r in rows if r["result"] == "error"]
    worse = [r["slide"] for r in rows if r.get("delta", 0) > 0]
    print(f'{len(rows)} slides | errors={errors} increased={worse} | {out}/index.html')
    return int(bool(errors or worse))


if __name__ == "__main__":
    raise SystemExit(main())
