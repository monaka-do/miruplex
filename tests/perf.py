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
from perf_metrics import write_report
from perf_validation import CASES, COLD, CYCLES, ORDER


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
    cases = [dict(name=name, **spec) for name, spec in CASES.items()]
    (out/"cases.json").write_text(json.dumps(cases))
    return mixed


def instrument_viewport(root):
    # CT-153. Time only the viewport supplied to this publication. Wrapping
    # viewport() globally would also count asynchronous resize callbacks.
    module = phase41.slide_module(root)
    source = (root/module).read_text()
    anchor = "delete sample.sent;"
    if "function viewport()" not in (root/"main.js").read_text():
        # The pre-viewport renderer measured width inline during image planning.
        # It cannot provide a comparable duration. Reject an unknown call site.
        if ("data.work);" not in source or
                "host.clientWidth / viewport.width" not in (root/"view.js").read_text()):
            raise ValueError("Unrecognized viewport instrumentation target")
        phase41.inject(root, module, [(anchor, anchor + """
            Object.assign(data.stats,{viewportMode:"legacy",viewportCalls:null,viewportMs:null});""")])
        return
    eager = "data.work, viewport());" in source
    mode = "all" if eager else "images"
    timer = """
        const stats=data.stats;
        stats.viewportMode="%s";
        stats.viewportCalls=0;
        stats.viewportMs=0;
        const timedViewport=()=>{
            const start=performance.now();
            const box=viewport();
            stats.viewportMs+=performance.now()-start;
            stats.viewportCalls++;
            return box;
        };""" % mode
    call = "data.work, viewport" + ("()" if eager else "") + ");"
    phase41.inject(root, module, [
        (anchor, anchor + timer),
        (call, call.replace("viewport", "timedViewport")),
    ])


def instrument_svg(root):
    # phase41 already brackets the entire SVG interval. Share its endpoints
    # so the five adjacent stages cover that interval exactly, on one clock.
    boundaries = [
        ("validateSvg(doc);", "validateStart"),
        ("const candidate = document.", "transferStart"),
        ("await prepareFonts(candidate);", "fontsStart"),
        ("layoutText(candidate,", "layoutStart"),
    ]
    edits = [(anchor, f"const {name}=performance.now();" + anchor)
             for anchor, name in boundaries]
    edits.append(("sample.svg=performance.now()-start;", """
        const layoutEnd=performance.now();
        sample.svg=layoutEnd-start;
        sample.svgStages={
            parse:validateStart-start,
            validate:transferStart-validateStart,
            transfer:fontsStart-transferStart,
            fonts:layoutStart-fontsStart,
            layout:layoutEnd-layoutStart
        };"""))
    phase41.inject(root, "view.js", edits)


def instrument(root):
    phase51.instrument(root)
    instrument_svg(root)
    instrument_viewport(root)
    # CT-105. Worker and Window time origins can be rounded independently.
    # Keep the old signed estimate for diagnostics, but time the actual request
    # and reply on the same Window clock for the report.
    # Retain comparability with releases using the original slide-index protocol.
    start = "const reply = await this.receive({ "
    request = start + ("...target," if start + "...target," in (root/"engine.js").read_text() else "index,")
    phase41.inject(root, "engine.js", [
        (request, "const requestStart = performance.now(); " + request),
        ("source.expanded = reply.expanded;",
         "reply.stats.roundtrip = performance.now() - requestStart; source.expanded = reply.expanded;")
    ])


def chromium(base, current, deck, out):
    blocks = []
    with phase41.sync_playwright() as pw:
        for tag in ORDER:
            folder = base if tag == "a" else current
            block = phase41.run(pw, folder, deck, cycles=CYCLES, cold=COLD, shots=None,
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
    failures = write_report(out, wasm, blocks, require_browser=args.browser)
    if failures:
        raise SystemExit("Performance regression: " + ", ".join(failures))


if __name__ == "__main__":
    main()
