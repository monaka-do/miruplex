"""L4 独立試験。inspect と rlib のビルド後に python3 -B evidence/rebuild-next/layout_checks.py。
--prepare は比較器と入力生成だけ。画面・書式・折り返し・重なり・回転の適合判定は対象外。
"""
from collections import Counter
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/rebuild"))
from verify import CARGO, components, ensure, fixtures, pack, unique

OK = dict(xml="ok", structure="ok")
HIDDEN = dict(OK, meaning="suppressed")
L2_STOP = dict(xml="ok", structure="unsupported")
L3_STOP = dict(OK, meaning="unsupported")
L4_STOP = dict(OK, layout="unsupported")
SECRET = "OUT_OF_VIEW_不可視"


def change(xml, before, after):
    ensure(xml.count(before) == 1, "input mutation")
    return xml.replace(before, after)


def cmd(order, origin, bounds, text, fill=None, clip=None):
    return dict(order=order, origin=origin, bounds=list(map(float, bounds)),
                clip=list(map(float, bounds if clip is None else clip)), text=text, fill=fill)


def result(layout, commands):
    return dict(OK, layout=layout, observations=dict(commands=commands, resources=[]))


def word(span, widths=(1000, 1000, 1000), texts=("L", "R"), layout=None):
    left = sum(widths[:span]) / 15
    right = widths[span] / 15
    commands = [
        cmd(0, dict(row=1, column=1, span=span), [0, 0, left, 32], texts[0]),
        cmd(1, dict(row=1, column=span+1, span=1), [left, 0, right, 32], texts[1],
            clip=[left, 0, min(right, 960-left), 32]),
    ]
    return result(layout or dict(leftWidth=span, rightColumn=span+1), commands)


def sheet(cells, layout=None):
    # 行列番号は元の1始まり。非表示行を物理的に詰める機能は試作外。
    positions = [[column, row] for _, column, row, value in cells if value != ""]
    commands = [cmd(i, dict(row=row, column=column),
                    [80*(column-1), 24*(row-1), 80, 24], text)
                for i, column, row, text in cells]
    return result(layout or (dict(positions=positions) if commands else dict(empty=True)), commands)


def title(box, text, color, layout=None):
    # EMU整数のままページと交差させてからCSS px化。丸め誤差が判定に混ざらない対照。
    x, y, cx, cy = box
    x0, x1 = max(0, x), min(9144000, x+cx)
    y0, y1 = max(0, y), min(6858000, y+cy)
    if x0 >= x1 or y0 >= y1:
        return result(dict(empty=True), [])
    clip = [v / 9525 for v in (x0, y0, x1-x0, y1-y0)]
    item = cmd(0, dict(boxEmu=list(box)), [v / 9525 for v in box], text, color, clip)
    return result(layout or dict(boxEmu=list(box)), [item])


def fixed(key, expected):
    if "layout" not in expected:
        return expected
    layout = expected["layout"]
    if "/w/" in key:
        return word(expected["meaning"]["span"], layout=layout)
    if "/s/" in key:
        return sheet([(0, 3, 7, ""), (1, 4, 7, "0"), (2, 1, 8, "9")], layout)
    return title(layout["boxEmu"], "TITLE", expected["meaning"]["fill"], layout)


def extras(load):
    # §17.4.17。等幅や2列幅に固定せず、3列結合・互いに異なる幅・部分可視を確認。
    table, = load("w/double")
    grid = '<w:gridCol w:w="1000"/>' * 3
    for name, widths in (("unequal", [555, 775, 910, 1501]), ("edge", [1800, 4200, 8100, 1500])):
        source = change(table, grid, "".join(f'<w:gridCol w:w="{v}"/>' for v in widths))
        source = change(change(change(source, 'w:val="2"', 'w:val="3"'), ">L<", ">X<"), ">R<", ">Y<")
        yield "w/" + name, [source], word(3, widths, ("X", "Y"))
    yield "w/insufficient-grid", [change(table, 'w:val="2"', 'w:val="3"')], L3_STOP

    # 先行セルが配置できても後続セルで停止したら途中結果を渡さない。
    yield "w/multiline-stop", [change(table, ">R<", ">X&#10;Y<")], L4_STOP

    # §§18.3.1.4・73。空セルの連続、境界と遠方セル、非表示の前後、同じ値の重複。
    s, = load("s/implicit")
    def xml(rows):
        return [s[:s.index("<row")] + rows + s[s.index("</sheetData>"):]]
    yield "s/empty-zero", xml('<row r="4"><c r="F4"/><c/><c><v>0</v></c></row>'
                             '<row><c><v>-12.5</v></c><c><v>0</v></c></row>'), sheet([
        (0, 6, 4, ""), (1, 7, 4, ""), (2, 8, 4, "0"), (3, 1, 5, "-12.5"), (4, 2, 5, "0")])
    yield "s/hidden-first", xml('<row r="7" hidden="true"><c><v>789521</v></c></row>'
                               '<row><c><v>6</v></c></row>'), sheet([(0, 1, 8, "6")])
    yield "s/hidden-last", xml('<row><c><v>0</v></c></row>'
                              '<row hidden="1"><c><v>789521</v></c></row>'), sheet([(0, 1, 1, "0")])
    yield "s/hidden-all", xml('<row hidden="1"><c><v>789521</v></c></row>'), HIDDEN
    yield "s/page-edge", xml('<row r="30"><c r="L30"><v>0</v></c><c><v>789521</v></c></row>'
                            '<row><c><v>789521</v></c></row>'), sheet([(0, 12, 30, "0")])
    yield "s/outside-before", xml('<row><c r="M1"><v>789521</v></c></row>'
                                 '<row><c><v>1</v></c></row>'), sheet([(1, 1, 2, "1")])
    yield "s/far", xml('<row r="1048576"><c r="XFD1048576"><v>789521</v></c></row>'), sheet([])
    yield "s/merged", [change(s, "</worksheet>", '<mergeCells><mergeCell ref="D7:E7"/></mergeCells></worksheet>')], L2_STOP
    yield "s/hidden-column", [change(s, "<sheetData>", '<cols><col min="4" max="4" hidden="1"/></cols><sheetData>')], L2_STOP

    # §§19.3.1.36・38・44。親だけ、子の原点だけ、子の寸法だけの変更を区別。
    slide, parent = load("p/inherit")
    parent = change(change(parent, "CC0000", "517A9B"), "GUIDE", SECRET)
    slide = change(slide, "TITLE", "ALT")
    def set_box(box):
        x, y, cx, cy = box
        return change(parent, '<a:off x="914400" y="457200"/><a:ext cx="3657600" cy="914400"/>',
                      f'<a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>')
    box = (381001, 762002, 1143003, 571504)
    yield "p/parent", [slide, set_box(box)], title(box, "ALT", "517A9B")
    yield "p/tiny-stop", [slide, set_box((*box[:3], 9525))], L4_STOP
    for name, prop, merged in (
        ("offset", '<a:off x="0" y="-9525"/>', [0, -9525, *box[2:]]),
        ("extent", '<a:ext cx="1905000" cy="381000"/>', [*box[:2], 1905000, 381000]),
    ):
        child = change(slide, "<p:spPr>", f"<p:spPr><a:xfrm>{prop}</a:xfrm><a:noFill/>")
        yield "p/" + name, [child, set_box(box)], title(merged, "ALT", None)
    for delta in (-1, 0, 1):
        for edge, x, y in (("left", -box[2]+delta, 0), ("right", 9144000-delta, 0),
                           ("top", 0, -box[3]+delta), ("bottom", 0, 6858000-delta)):
            edge_box = (x, y, *box[2:])
            text = "A" if delta > 0 else SECRET
            yield f"p/{edge}-{delta:+d}", [change(slide, "ALT", text), set_box(edge_box)], title(edge_box, text, "517A9B")
    yield "p/hidden-shape", [change(slide, 'name="shape"', 'name="shape" hidden="1"'), parent], HIDDEN
    yield "p/hidden-tree", [change(slide, 'name="group"', 'name="group" hidden="1"'), parent], HIDDEN
    # 未対応機能は停止だけを確認。成功件数には含めない。
    yield "p/rotate", [slide, change(parent, "<a:xfrm>", '<a:xfrm rot="5400000">')], L3_STOP
    yield "p/wrap", [change(slide, "<a:bodyPr/>", '<a:bodyPr wrap="square"/>'), parent], L3_STOP
    yield "p/autofit", [change(slide, "<a:bodyPr/>", "<a:bodyPr><a:spAutoFit/></a:bodyPr>"), parent], L2_STOP
    second = slide[slide.index("<p:sp>"):slide.index("</p:sp>")+7]
    second = change(second, 'id="2"', 'id="3"')
    yield "p/overlap", [change(slide, "</p:spTree>", second + "</p:spTree>"), parent], L3_STOP


def cases():
    data = fixtures()
    ensure(len(data) == 34, "corpus")
    for key, entry in data.items():
        yield key, entry["parts"], fixed(key, entry["expected"])
    for profile in ("Strict", "Transitional"):
        for name, parts, expected in extras(lambda k: data[profile + "/" + k]["parts"]):
            for part in parts:
                ElementTree.fromstring(part)
            yield profile + "/" + name, parts, expected


def compare(a, b, path=""):
    if isinstance(b, float):
        ensure(type(a) in (int, float) and isfinite(a) and abs(a-b) <= 1e-9, path)
    elif isinstance(b, list):
        ensure(type(a) is list and len(a) == len(b), path + ".length")
        for i, (obs, exp) in enumerate(zip(a, b)):
            compare(obs, exp, f"{path}[{i}]")
    elif isinstance(b, dict):
        ensure(type(a) is dict and a.keys() == b.keys(), path + ".keys")
        for k, v in b.items():
            compare(a[k], v, path + "." + k)
    else:
        ensure(type(a) is type(b) and a == b, path)


def check(parts, blob, expected):
    p = subprocess.run([CARGO/"debug/examples/inspect", "layout"], input=blob, capture_output=True, timeout=5, check=True)
    ensure(not p.stderr, "stderr")
    observed = json.loads(p.stdout, object_pairs_hook=unique)
    if "observations" not in expected and expected.get("meaning") != "suppressed":
        diag = observed.get("diagnostic", {})
        part, byte = diag.get("part"), diag.get("byte")
        ensure(type(part) is int and 1 <= part <= len(parts), "part")
        ensure(type(byte) is int and 0 <= byte <= len(parts[part-1].encode()), "byte")
        expected = dict(expected, diagnostic=dict(part=part, byte=byte, retryable=False))
    compare(observed, expected)


# inspect の固定表示範囲外。Rust 型のまま部分要求を全走査と照合する。
TYPED = r"""
use rebuild_xml::{layout::{place, Rect, Request}, meaning::resolve, structure::validate,
                  xml::{parse, Limits}, Profile::*, Role::*, Fault};
fn main() {
    let args: Vec<_> = std::env::args().collect();
    let profile = if args[1] == "Strict" { Strict } else { Transitional };
    let part = |i: usize| parse(i as u64, args[i].as_bytes(), Limits::default()).unwrap();
    let (w,s,p,l) = (part(2),part(3),part(4),part(5));
    let w = validate(&w, profile, Document, &[]).unwrap();
    let s = validate(&s, profile, Worksheet, &[]).unwrap();
    let p = validate(&p, profile, Slide, &[]).unwrap();
    let l = validate(&l, profile, Layout, &[]).unwrap();
    let word = resolve(&w,None).unwrap();
    let sheet = resolve(&s,None).unwrap();
    let slide = resolve(&p,Some(&l)).unwrap();
    let req = Request::default();
    // CT-160関連。全走査の2セル目の枠を部分要求に再利用するとき、
    // 幅を再加算して隣のセルから3.55e-15 pxだけ文字が漏れないこと。
    let adjacent = part(6);
    let adjacent = validate(&adjacent, profile, Document, &[]).unwrap();
    let adjacent = resolve(&adjacent,None).unwrap();
    let full = place(&adjacent,req).unwrap();
    let viewport = full.commands[1].bounds;
    let single = place(&adjacent,Request{viewport,..req}).unwrap();
    assert_eq!(single.commands.iter().map(|c| c.order).collect::<Vec<_>>(), [1]);
    let rect = |x,y,width,height| Rect{x,y,width,height};
    // 逆に、3列目に実際に少しだけ掛かる要求まで丸めて捨てない。
    let right = full.commands[2].bounds.x;
    let viewport = rect(0., 0., right + 1e-9, 32.);
    let cross = place(&adjacent, Request{viewport,..req}).unwrap();
    assert_eq!(cross.commands.iter().map(|c| c.order).collect::<Vec<_>>(), [0, 1, 2]);
    assert!(cross.commands[2].clip.width > 0.);
    for data in [&word, &sheet, &slide] {
        let entire = place(data,req).unwrap();
        for viewport in [
            rect(82., 4., 80., 20.),   // 結合開始列は範囲外、2つの枠が部分交差
            rect(168., 148., 80., 44.), // 空のC7とD7の0、A8は範囲外
            rect(240., 144., 80., 24.), // D7だけ。境界接触のC7は除外
            rect(100., 62., 120., 75.),
            rect(500., 500., 400., 200.),
        ] {
            let cut = place(data,Request{viewport,..req}).unwrap();
            let mut expected = Vec::new();
            for item in &entire.commands {
                let b = item.bounds;
                let x = b.x.max(viewport.x);
                let y = b.y.max(viewport.y);
                let w = (b.x+b.width).min(viewport.x+viewport.width)-x;
                let h = (b.y+b.height).min(viewport.y+viewport.height)-y;
                if w > 0. && h > 0. { expected.push((item, rect(x,y,w,h))); }
            }
            assert!(cut.resources.is_empty());
            assert_eq!(cut.commands.len(), expected.len());
            for (a,(b,clip)) in cut.commands.iter().zip(expected) {
                assert_eq!((a.order,a.origin,a.bounds,a.clip), (b.order,b.origin,b.bounds,clip));
                assert_eq!((&a.text,a.fill,a.font_size), (&b.text,b.fill,16.));
                assert_eq!((a.text_x,a.baseline), (b.bounds.x+4., b.bounds.y+b.bounds.height/2.+5.));
            }
        }
        for n in [f64::NAN,f64::INFINITY,f64::NEG_INFINITY] {
            for viewport in [rect(n,0.,5.,1.),rect(0.,n,5.,1.),rect(0.,0.,n,1.),rect(0.,0.,1.,n)] {
                assert_eq!(place(data,Request{viewport,..req}).unwrap_err().kind,Fault::Invalid);
            }
            let mut altered = req;
            altered.metrics.font_size = n;
            assert_eq!(place(data,altered).unwrap_err().kind, Fault::Invalid);
            altered = req;
            altered.metrics.baseline_offset = n;
            assert_eq!(place(data,altered).unwrap_err().kind, Fault::Invalid);
        }
        let mut next = Request{font_generation: 99,..req};
        assert_eq!(place(data,next).unwrap_err().kind, Fault::Unsupported);
        next.metrics.generation = 99;
        next.metrics.font_size = 14.;
        next.metrics.baseline_offset = 3.;
        let new = place(data,next).unwrap();
        assert_eq!(new.font_generation,99);
        assert_eq!(new.commands.len(),entire.commands.len());
        for (changed,old) in new.commands.iter().zip(&entire.commands) {
            assert_eq!((changed.font_size,changed.baseline), (14.,old.baseline-2.));
        }
        assert_eq!(place(data,req).unwrap(),entire);
    }
    // Word 2セル、列幅参照3、UTF-8本文4バイト。
    let limit = Request{max_steps:5,max_commands:2,max_text_bytes:4,..req};
    for low in [Request{max_steps:4,..limit},Request{max_commands:1,..limit},Request{max_text_bytes:3,..limit}] {
        assert_eq!(place(&word,low).unwrap_err().kind, Fault::Limit);
        assert_eq!(place(&word,limit).unwrap(), place(&word,req).unwrap());
    }
}
"""


def typed():
    deps = CARGO / "debug/deps"
    data = fixtures()
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "layout-check"
        subprocess.run(["rustc", "--edition=2021", "-L", f"dependency={deps}", "--extern",
                        f"rebuild_xml={deps}/librebuild_xml.rlib", "-", "-o", exe],
                       input=TYPED.encode(), check=True)
        for profile in ("Strict", "Transitional"):
            def parts(key):
                return data[profile + "/" + key]["parts"]
            word = change(parts("w/double")[0], ">L<", ">左<")
            adjacent = parts("w/implicit")[0]
            for width in (82, 241, 900):
                adjacent = adjacent.replace('w:w="1000"', f'w:w="{width}"', 1)
            adjacent = change(adjacent, "</w:tr>", "<w:tc><w:p><w:r><w:t>Y</w:t></w:r></w:p></w:tc></w:tr>")
            done = subprocess.run([exe, profile, word, *parts("s/implicit"), *parts("p/inherit"), adjacent],
                                  timeout=5, capture_output=True)
            ensure(done.returncode == 0 and not done.stderr, ("typed", profile, done.returncode))
    print("L4 typed: 2 profiles, 34 partial viewports, invalid floats, stale metrics, Word budgets")


def main(prepare):
    counts, failed, keys = Counter(), [], set()
    for key, parts, expected in cases():
        ensure(key not in keys, "duplicate key")
        keys.add(key)
        blob = pack(components(key, parts))
        if not prepare:
            try:
                check(parts, blob, expected)
            except AssertionError as e:
                failed.append((key, str(e)))
                continue
        if "observations" in expected:
            outcome = "empty" if expected["layout"].get("empty") else "visible"
        else:
            outcome = next(k+"/"+v for k, v in expected.items() if v != "ok")
        counts[outcome] += 1
    print("L4", "prepared" if prepare else "checked", len(keys), dict(counts), "mismatches", len(failed))
    ensure(not failed, failed[:8])
    if not prepare:
        typed()


if __name__ == "__main__":
    ensure(sys.argv[1:] in ([], ["--prepare"]), "usage: layout_checks.py [--prepare]")
    main("--prepare" in sys.argv)
