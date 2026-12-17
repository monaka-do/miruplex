"""Run from the repository root via tools/verify.py perf."""
import argparse
import json
from io import BytesIO
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as xml
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.util import Inches

import phase41
import phase51
from perf_metrics import summarize


def charts():
    """One dense line chart and a real OOXML 3D column chart."""
    deck = Presentation()
    for kind, cols, series in [(XL_CHART_TYPE.LINE, 96, 32),
                               (XL_CHART_TYPE.COLUMN_CLUSTERED, 8, 3)]:
        data = CategoryChartData()
        data.categories = [str(i) for i in range(cols)]
        for s in range(series):
            data.add_series(f"S{s}", [10 + (i + 3*s) % 75 for i in range(cols)])
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        chart = slide.shapes.add_chart(kind, Inches(.25), Inches(.1),
                                       Inches(9.5), Inches(7), data).chart
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    raw, out = BytesIO(), BytesIO()
    deck.save(raw)
    c = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    with ZipFile(raw) as src, ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for path in sorted(src.namelist()):
            data = src.read(path)
            if path == "ppt/charts/chart2.xml":
                doc = xml.fromstring(data)
                plot = doc.find(".//"+c+"plotArea")
                plot.find(c+"barChart").tag = c+"bar3DChart"
                view = xml.Element(c+"view3D")
                for key, value in (("rotX", "19"), ("rotY", "22"), ("rAngAx", "1")):
                    xml.SubElement(view, c+key, val=value)
                plot.addprevious(view)
                data = xml.tostring(doc)
            with dst.open(path, "w") as target:
                target.write(data)
    return out.getvalue()


def fixtures(out):
    mixed = phase41.fixture()
    (out/"mixed.pptx").write_bytes(mixed)
    (out/"charts.pptx").write_bytes(charts())
    required = ["zip_read", "xml_parse", "shape_tree", "svg_write", "json_encode"]
    cases = [
        dict(name="mixed", slides=phase41.scenes, maxXmlParses=17, required=required + ["text"]),
        dict(name="charts", slides=["line32", "columns3d"], maxXmlParses=15,
             required=required + ["chart_parse", "chart_layout", "chart_draw"]),
    ]
    (out/"cases.json").write_text(json.dumps(cases))
    return mixed


def instrument(root):
    phase51.instrument(root)
    # CT-105. Worker and Window time origins can be rounded independently.
    # Keep the old signed estimate for diagnostics, but time the actual request
    # and reply on the same Window clock for the report.
    phase41.inject(root, "engine.js", [
        ("const reply = await this.receive({ index,",
         "const requestStart = performance.now(); const reply = await this.receive({ index,"),
        ("source.expanded = reply.expanded;",
         "reply.stats.roundtrip = performance.now() - requestStart; source.expanded = reply.expanded;")
    ])


def chromium(base, current, deck, out):
    blocks = []
    with phase41.sync_playwright() as pw:
        for tag in "abbabaab":
            folder = base if tag == "a" else current
            block = phase41.run(pw, folder, deck, cycles=7, cold=5, shots=None,
                                instrument=instrument)
            blocks.append(dict(tag=tag, **block))
            (out/"browser.json").write_text(json.dumps(blocks))
    return blocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    current = Path("dist")
    deck = fixtures(out)
    target = Path("target/profile-stages")
    subprocess.run(["cargo", "build", "--locked", "--release", "--features", "profile-stages",
                    "--target", "wasm32-unknown-unknown", "--target-dir", target], check=True)
    subprocess.run(["node", "tests/perf.mjs", args.baseline/"miruplex.wasm",
                    current/"miruplex.wasm", target/"wasm32-unknown-unknown/release/miruplex.wasm",
                    out], check=True)
    wasm = json.loads((out/"wasm.json").read_text())
    blocks = chromium(args.baseline, current, deck, out) if args.browser else []
    report, failures = summarize(wasm, blocks)
    (out/"summary.md").write_text(report)
    if failures:
        raise SystemExit("Performance regression: " + ", ".join(failures))


if __name__ == "__main__":
    main()
