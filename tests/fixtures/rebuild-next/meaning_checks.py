"""L3 独立対照。inspect ビルド後に python3 -B evidence/rebuild-next/meaning_checks.py。
--prepare は入力と期待値の検査だけ。非表示等の安全停止は実際の停止層別に集計。
"""
from collections import Counter
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/rebuild"))
from verify import fixtures, components, pack, package_run, ensure, CARGO

STAGES = ("xml", "structure", "meaning")
OK = dict(xml="ok", structure="ok")
UNSUPPORTED = dict(xml="ok", structure="unsupported")
BAD_REF = dict(OK, meaning="invalid-reference")
HIDDEN = dict(OK, meaning="suppressed")
# 安全停止を要求する範囲。分類が規定されている対照では個別の期待値を使う。
STOP = tuple(dict(OK, meaning=reason) for reason in ("invalid", "unsupported", "invalid-reference"))
SECRET = "UNPUBLISHED_情報"


def same(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(same(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(map(same, actual, expected))
    return actual == expected


def change(body, old, new):
    ensure(body.count(old) == 1 and old != new, "mutation precondition")
    return body.replace(old, new)


def word(load):
    doc, = load("w/double")
    def span(value):
        return change(doc, 'w:val="2"', f'w:val="{value}"')
    # §17.4.17、CT-160、CT-177。書式を保って明示値の字句表現だけを変更。
    yield "cell-plus", [span("+02")], dict(OK, meaning=dict(span=2, source="cell"))
    yield "no-tcpr", [change(doc, '<w:tcPr><w:gridSpan w:val="2"/></w:tcPr>', '')], dict(
        OK, meaning=dict(span=1, source="default"))
    for value in ("0", "-1"):
        yield "nonpositive-" + value, [span(value)], STOP
    # CT-156、157、162。対応外の表示規則を黙って無視しない。
    secret = change(doc, ">L<", f">{SECRET}<")
    for name, prop in (("vanish", "<w:vanish/>"), ("style", '<w:rStyle w:val="Invisible"/>')):
        yield name, [change(secret, "<w:t>" + SECRET, f"<w:rPr>{prop}</w:rPr><w:t>{SECRET}")], UNSUPPORTED
    yield "deleted-row", [change(secret, "<w:tr>", '<w:tr><w:trPr><w:del w:id="1" w:author="A"/></w:trPr>')], UNSUPPORTED


def excel(load):
    sheet, = load("s/implicit")
    direct, = load("s/explicit")
    # §§18.3.1.4・73、18.17.2.3.1、CT-178。明示と省略を混ぜ、同じ値・番地で出所だけ変化。
    def cells(a, b, c, numbers=(0, 9)):
        result = dict(addresses=["AA7", "A8"], sources=[a, b, c])
        return dict(OK, meaning=result, observations=dict(numbers=list(map(float, numbers))))
    implicit = change(sheet, "C7", "Z7")
    yield "carry", [implicit], cells("previous-column", "previous-row", "first-column")
    yield "row-explicit", [change(implicit, "<row>", '<row r="8">')], cells("previous-column", "row", "first-column")
    yield "col-explicit", [change(implicit, "<c><v>0", '<c r="AA7"><v>0')], cells("cell", "previous-row", "first-column")
    yield "saved-value", [change(implicit, ">9<", ">37<")], cells("previous-column", "previous-row", "first-column", (0, 37))
    def visible(addresses, sources, numbers):
        return dict(OK, meaning=dict(addresses=addresses, sources=sources), observations=dict(numbers=numbers))
    # §18.17.2.3.1。単一セルの参照形式・大文字小文字と不正な行0を区別。
    for ref in ("d7", "D07", "$D$7", "$D7", "D$7", "B7"):
        expected = visible(["B7" if ref == "B7" else "D7", "A8"], ["cell", "row", "cell"], [0.0, 9.0])
        yield "legal-" + ref, [change(direct, "D7", ref)], expected
    for ref in ("A0", "C7", "c7", "D8", "XFE7", "D1048577", "D$$7", "$$D7", "$C$07", "D7$"):
        yield "ref-" + ref, [change(direct, "D7", ref)], BAD_REF
    # 明示逆順の次も直前の列の次。既出列（空セルを含む）に重なる場合だけ停止。
    unordered = change(change(sheet, "C7", "G7"), "<c><v>0", '<c r="B7"/><c><v>0')
    yield "after-B", [unordered], visible(["C7", "A8"], ["previous-column", "previous-row", "first-column"], [0.0, 9.0])
    yield "duplicate-after-B", [change(unordered, "G7", "C7")], BAD_REF
    yield "invalid-empty", [change(sheet, "C7", "A0")], BAD_REF
    yield "implicit-overflow", [change(sheet, "C7", "XFD7")], BAD_REF
    yield "invalid-late", [change(direct, "A8", "A0")], BAD_REF
    for value in ("NaN", "1e400", SECRET):
        yield "bad-number-" + ("text" if value == SECRET else value), [change(sheet, ">9<", f">{value}<")], STOP
    # CT-166、169。隠し行は先頭と末尾、列・書式は未対応なら停止。
    first = change(sheet, '<row r="7">', '<row r="7" hidden="1">')
    yield "hidden", [first], visible(["A8"], ["previous-row", "first-column"], [9.0])
    yield "hidden-last", [change(sheet, "<row>", '<row hidden=" true ">')], visible(["D7"], ["previous-column"], [0.0])
    yield "all-hidden", [change(first, "<row>", '<row hidden="1">')], HIDDEN
    yield "row-style", [change(sheet, "<row>", '<row s="1" customFormat="true">')], STOP
    yield "cell-style", [change(sheet, "<c><v>9", '<c s="1"><v>9')], STOP
    for name, prop in (("column", 'hidden="1"'), ("column-style", 'style="1"')):
        col = f'<cols><col min="4" max="4" {prop}/></cols>'
        yield name, [change(sheet, "<sheetData>", col + "<sheetData>")], UNSUPPORTED
    cond = '<conditionalFormatting sqref="D7"><cfRule type="expression" dxfId="0" priority="1"><formula>1</formula></cfRule></conditionalFormatting>'
    yield "conditional", [change(sheet, "</worksheet>", cond + "</worksheet>")], UNSUPPORTED


def ppt(load):
    slide, layout = load("p/inherit")
    direct, _ = load("p/explicit")
    red = '<a:solidFill><a:srgbClr val="CC0000"/></a:solidFill>'
    clear = "<a:noFill/>"
    def paint(color, source):
        return dict(OK, meaning=dict(fill=color, source=source, geometry="layout"))
    # §§19.3.1.36・38・44、CT-176。親の案内文・色を差替。両部品の idx も変更。
    slide = change(slide, 'idx="4"', 'idx="97"')
    direct = change(direct, 'idx="4"', 'idx="97"')
    layout = change(change(layout, 'idx="4"', 'idx="97"'), "GUIDE", SECRET)
    none = change(direct, red, clear)
    for rgb in ("175934", "000000"):
        parent = change(layout, "CC0000", rgb)
        yield "parent-" + rgb, [slide, parent], paint(rgb, "layout")
        yield "explicit-" + rgb, [change(direct, "CC0000", "123456"), parent], paint("123456", "slide")
        yield "no-fill-" + rgb, [none, parent], paint(None, "slide")
    yield "inherit-no-fill", [slide, change(layout, red, clear)], paint(None, "layout")
    yield "unresolved-fill", [slide, change(layout, red, "")], STOP
    scheme = '<a:solidFill><a:schemeClr val="accent1"/></a:solidFill>'
    yield "theme-needed", [change(direct, red, scheme), layout], UNSUPPORTED
    yield "unmatched", [slide, change(layout, 'idx="97"', 'idx="96"')], STOP
    extra = layout[layout.index("<p:sp>"):layout.index("</p:sp>") + len("</p:sp>")]
    extra = change(change(extra, 'id="2"', 'id="33"'), "CC0000", "222222")
    for order, tag in (("before", "<p:sp>"), ("after", "</p:spTree>")):
        yield "ambiguous-" + order, [slide, change(layout, tag, extra + tag)], STOP
    # CT-167。偽の別表記、図形・図形木の hidden、非表示後の本文不在。
    secret = change(slide, "TITLE", SECRET)
    yield "show-false", [change(secret, "<p:sld ", '<p:sld show=" false " '), layout], HIDDEN
    for name in ("group", "shape"):
        tag = f'name="{name}"'
        yield "hidden-" + name, [change(secret, tag, tag + ' hidden="1"'), layout], (*STOP, HIDDEN)


def cases():
    data = fixtures()
    ensure(len(data) == 34, "corpus size")
    for key, entry in data.items():
        expected = {k: v for k, v in entry["expected"].items() if k in STAGES}
        if "/s/" in key and isinstance(expected.get("meaning"), dict):
            expected["observations"] = dict(numbers=[0.0, 9.0])
        yield key, components(key, entry["parts"]), expected
    for profile in ("Strict", "Transitional"):
        def load(suffix):
            return data[profile + "/" + suffix]["parts"]
        for kind, generate in (("w", word), ("s", excel), ("p", ppt)):
            for name, parts, expected in generate(load):
                for xml in parts:
                    ElementTree.fromstring(xml)
                key = f"{profile}/{kind}/extra-{name}"
                yield key, components(key, parts), expected


def matches(observed, expected, files):
    # bridge の試験用観測と診断も全キーを検査。停止後に値が残れば不一致。
    if isinstance(expected.get("meaning"), dict):
        return same(observed, {"observations": {}, **expected})
    if expected.get("meaning") == "suppressed":
        return same(observed, expected)
    diag = observed.get("diagnostic")
    if not isinstance(diag, dict):
        return False
    part, byte = diag.get("part"), diag.get("byte")
    paths = [path for path in ("word/document.xml", "xl/worksheets/sheet1.xml",
                               "ppt/slides/slide1.xml", "ppt/slideLayouts/slideLayout1.xml")
             if path in files]
    if type(part) is not int or not 1 <= part <= len(paths):
        return False
    if type(byte) is not int or not 0 <= byte <= len(files[paths[part-1]].encode()):
        return False
    return same(observed, dict(expected, diagnostic=dict(part=part, byte=byte, retryable=False)))


# 実行時の JSON に公開しない値・型・出所は同一 rlib で別途確認。
TYPED = r"""
use rebuild_xml::{meaning::{resolve, Resolved, Rule::*, Fill, Source},
    structure::validate, xml::{parse, Limits}, Profile::*, Role::*};
fn main() {
    let a: Vec<_> = std::env::args().collect();
    let profile = if a[1] == "Strict" { Strict } else { Transitional };
    let part = |id, i: usize| parse(id, a[i].as_bytes(), Limits::default()).unwrap();
    let (w,s,p,l) = (part(8,2),part(7,3),part(6,4),part(5,5));
    let word = validate(&w,profile,Document,&[]).unwrap();
    let sheet = validate(&s,profile,Worksheet,&[]).unwrap();
    let slide = validate(&p,profile,Slide,&[]).unwrap();
    let parent = validate(&l,profile,Layout,&[]).unwrap();
    let source = |i:usize, pat:&str, rule| Source {
        part_id: (10-i) as u64, byte: a[i].find(pat).unwrap(), rule
    };
    let Resolved::Word(w) = resolve(&word,None).unwrap() else { panic!() };
    assert_eq!((w.rows.len(), w.rows[0].len()), (1,2));
    let cells = &w.rows[0];
    assert_eq!(cells[0].span.value,2u32);
    assert_eq!(cells[0].span.source,source(2,"w:val=",Explicit));
    assert_eq!(cells[1].span.source,source(2,"<w:tc><w:p>",Default));
    assert_eq!((&*cells[0].text.value,&*cells[1].text.value),("L","R"));
    let Resolved::Excel(s) = resolve(&sheet,None).unwrap() else { panic!() };
    assert_eq!(s.len(),3);
    assert_eq!((s[0].column.value,s[0].row.value),(3u32,7u32));
    assert!(s[0].number.is_none());
    assert_eq!(s[1].column.source,source(3,"<c><v>0",Next));
    assert_eq!(s[1].column.depends_on,[source(3,"r=\"C7",Explicit)]);
    assert_eq!(s[2].row.depends_on,[source(3,"r=\"7",Explicit)]);
    assert_eq!(s[2].column.source,source(3,"<c><v>9",Default));
    assert_eq!(s[1].number.as_ref().unwrap().value,0f64);
    assert_eq!(s[2].number.as_ref().unwrap().value,9f64);
    assert!(resolve(&slide,None).is_err());
    assert!(resolve(&slide,Some(&slide)).is_err());
    let Resolved::PowerPoint(t) = resolve(&slide,Some(&parent)).unwrap() else { panic!() };
    assert_eq!(t.text.value,"TITLE");
    assert_eq!(t.text.source,source(4,"<a:t>",Explicit));
    assert_eq!(t.show.source,source(4,"<p:sld ",Default));
    assert_eq!(t.geometry,source(5,"prst=",Inherited));
    let keys = [source(4,"idx=",Explicit),source(5,"idx=",Explicit)];
    let mixed = a[6]=="mixed";
    for (v,pat,value) in [(&t.cx,"cx=",3657600i64), (&t.cy,"cy=",914400),
                          (&t.x,"x=",if mixed {0} else {914400}), (&t.y,"y=",if mixed {-7} else {457200})] {
        let child = mixed && pat.len()==2;
        assert_eq!(v.value,value);
        let at = if child {4} else {5};
        let mut expected = source(at,&format!(" {pat}"),if child {Explicit} else {Inherited});
        expected.byte += 1;
        assert_eq!(v.source,expected);
        if !child { assert_eq!(v.depends_on,keys) }
    }
    if mixed {
        assert_eq!(t.fill.value,Fill::None);
        assert_eq!(t.fill.source,source(4,"<a:noFill",Explicit));
        assert!(t.fill.depends_on.is_empty());
    } else {
        assert_eq!(t.fill.value,Fill::Rgb(0xCC0000));
        assert_eq!(t.fill.source,source(5,"val=",Inherited));
        assert_eq!(t.fill.depends_on,keys);
    }
}
"""


def typed():
    deps = CARGO / "debug/deps"
    data = fixtures()
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "typed"
        subprocess.run(["rustc", "--edition=2021", "-L", f"dependency={deps}", "--extern",
                        f"rebuild_xml={deps}/librebuild_xml.rlib", "-", "-o", exe],
                       input=TYPED.encode(), check=True)
        for profile in ("Strict", "Transitional"):
            def load(suffix):
                return data[profile + "/" + suffix]["parts"]
            slide, layout = load("p/inherit")
            fixed = [exe, profile, *load("w/double"), *load("s/implicit")]
            mixed = change(slide, "<p:spPr>", '<p:spPr><a:xfrm><a:off x="0" y="-7"/></a:xfrm><a:noFill/>')
            for child, mode in ((slide, "base"), (mixed, "mixed")):
                subprocess.run([*fixed, child, layout, mode], timeout=5, check=True)


def main(prepare):
    ensure(not same({"span": True}, {"span": 1}) and not same([1.0], [1]), "typed comparison")
    if not prepare:
        typed()
    tests = list(cases())
    ensure(len({k for k, _, _ in tests}) == len(tests), "duplicate test")
    counts, failed = Counter(), []
    for key, files, expected in tests:
        blob = pack(files)
        if prepare:
            continue
        observed = package_run(blob)
        choices = expected if isinstance(expected, tuple) else (expected,)
        if not any(matches(observed, choice, files) for choice in choices):
            # 失敗時にも文書由来の値を出力しない。
            failed.append(key)
            continue
        stage = next(s for s in STAGES if observed[s] != "ok")
        counts[stage + "/" + ("success" if isinstance(observed[stage], dict) else observed[stage])] += 1
    print("L3", "prepared" if prepare else "checked", len(tests), dict(counts))
    ensure(not failed, failed)


if __name__ == "__main__":
    ensure(sys.argv[1:] in ([], ["--prepare"]), "usage: meaning_checks.py [--prepare]")
    main("--prepare" in sys.argv)
