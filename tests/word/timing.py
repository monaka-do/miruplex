"""Local DOCX trial. First use per context vs immediate reselection, same browser."""
import hashlib
import json
import math
import os
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from statistics import median
from threading import Thread
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import sync_playwright
from check import Quiet, SITE, docx, sample

# Stage the file before firing the same change handler. All outcomes count.
MEASURE = """async n => {
  const input=document.querySelector('input'), article=document.querySelector('article');
  const status=document.querySelector('output');
  input.onchange=window.handler;
  return new Promise(resolve=>{
    const begin=performance.now();
    const timer=setTimeout(()=>resolve({error:'timeout'}),12000);
    const observer=new MutationObserver(()=>{
      if(status.textContent.includes('読み込み中')) return;
      observer.disconnect();
      const dom=performance.now()-begin;
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        clearTimeout(timer);
        if(article.hidden || article.children.length!==n || !status.textContent.startsWith('簡易表示'))
          resolve({error:'unexpected display'});
        else resolve({dom,frame:performance.now()-begin});
      }));
    });
    observer.observe(status,{childList:true});
    input.dispatchEvent(new Event('change'));
  });
}"""


def stable(blob):
    buf = BytesIO()
    with ZipFile(BytesIO(blob)) as original, ZipFile(buf, "w", ZIP_DEFLATED) as archive:
        for name in original.namelist():
            with archive.open(name, "w") as f:
                f.write(original.read(name))
    return buf.getvalue()


# W5 is an independent contract. Missing fixtures or loops must fail the gate.
LIMITS_MS = {f"{width}-{fixture}-{state}": limit
             for width in (390, 1100)
             for fixture, limit in (("sample", 1000), ("paragraphs", 3000))
             for state in ("first", "repeat")}


def evaluate(groups):
    if not isinstance(groups, dict) or groups.keys() != LIMITS_MS.keys():
        raise ValueError("W5 requires exactly eight measurement groups")
    summary = {}
    for name, limit in LIMITS_MS.items():
        rows = groups[name]
        if not isinstance(rows, list) or len(rows) != 30:
            raise ValueError(f"W5 {name} requires 30 measurements")
        for index, row in enumerate(rows, 1):
            if (not isinstance(row, dict) or set(row) != {"dom", "frame"}
                    or not all(type(v) in (int, float) and 0 <= v < 10000 and math.isfinite(v)
                               for v in row.values())
                    or row["dom"] > row["frame"]):
                raise ValueError(f"W5 {name} trial {index} failed or invalid")
        values = sorted(row["frame"] for row in rows)
        p95 = values[28]  # nearest rank, 29th of 30
        if p95 > limit:
            raise ValueError(f"W5 {name} p95 {p95} ms exceeds {limit} ms")
        summary[name] = dict(count=len(values), median=median(values), p95=p95,
                             maximum=values[-1], limit=limit)
    return summary


def main():
    cases = {"sample": (stable(sample()), 5),
             "paragraphs": (stable(docx("".join(
                 f"<w:p><w:r><w:t>第{i}段落　文書の表示時間と折り返しを確認します。</w:t></w:r></w:p>"
                 for i in range(4800)))), 4800)}
    result = dict(build={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(SITE.iterdir())},
                  fixtures={k: hashlib.sha256(v[0]).hexdigest() for k, v in cases.items()}, groups={})
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        result["chromium"] = browser.version
        for width in [1100, 390]:
            for name, (blob, count) in cases.items():
                for trial in range(30):
                    page = browser.new_page(viewport={"width":width, "height":880}, device_scale_factor=1)
                    page.goto(f"http://127.0.0.1:{http.server_port}/")
                    for state in ("first", "repeat"):
                        page.evaluate("()=>{const f=document.querySelector('input');window.handler=f.onchange;f.onchange=null}")
                        page.locator("input").set_input_files(dict(name="check.docx",mimeType="application/octet-stream",buffer=blob))
                        row = page.evaluate(MEASURE, count)
                        result["groups"].setdefault(f"{width}-{name}-{state}", []).append(row)
                    page.close()
        browser.close()
        http.shutdown()
    # Preserve unrounded measurements even on failure, before printing any success.
    try:
        result["summary"] = evaluate(result["groups"])
    finally:
        Path("target/word/timing.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    for name, stats in result["summary"].items():
        print(name, stats["count"], stats["median"], stats["p95"], stats["maximum"])
    print("PASS W5 8 groups / 240 measurements")


if __name__ == "__main__":
    main()
