//! Small independent cases for stored results, visibility and reference integrity.
use super::*;

fn part(id: u64, xml: &str) -> Node {
    let p = Profile::Transitional;
    let first = xml.find([' ', '>']).unwrap();
    let entry = Entry {
        id,
        bytes: format!(
            r#"{} xmlns="{}" xmlns:r="{}"{}"#,
            &xml[..first],
            uri(p, "x"),
            uri(p, "r"),
            &xml[first..]
        )
        .into_bytes(),
    };
    let doc = document::parse(&entry).unwrap();
    node(p, id, crate::mce::select(&doc, &[]).unwrap(), &mut 4096).unwrap()
}
const STYLES: &str = r#"<styleSheet>
<numFmts><numFmt numFmtId="165" formatCode="0.0%"/></numFmts>
<fonts><font/><font><b/></font></fonts><fills><fill><patternFill/></fill></fills><borders><border/></borders>
<cellStyleXfs><xf/><xf fontId="1" numFmtId="165"/></cellStyleXfs>
<cellXfs><xf xfId="0"/>
<xf xfId="1" fontId="0" applyFont="0" numFmtId="0" applyNumberFormat="0"/>
<xf xfId="1" fontId="0" applyFont="1" numFmtId="0" applyNumberFormat="1"/></cellXfs></styleSheet>"#;
fn doc(first: &str, last: &str, styles: &str) -> Input {
    let book = r#"<workbook><bookViews><workbookView/></bookViews><sheets>
    <sheet name="Main" sheetId="12" r:id="a"/><sheet name="Other" sheetId="2" r:id="b" state="veryHidden"/>
    </sheets></workbook>"#;
    let mut input = Input {
        trial_safe: false,
        profile: Profile::Transitional,
        main: "main".into(),
        links: BTreeMap::new(),
        types: BTreeMap::new(),
        roots: BTreeMap::from([("main".into(), part(1, book))]),
    };
    for (i, (key, kind, raw)) in [
        ("a", "worksheet", format!("<worksheet>{first}</worksheet>")),
        ("b", "worksheet", format!("<worksheet>{last}</worksheet>")),
        ("c", "styles", styles.into()),
        ("d", "sharedStrings", "<sst><si><t>0</t></si></sst>".into()),
    ]
    .into_iter()
    .enumerate()
    {
        input.roots.insert(key.into(), part(i as u64 + 2, &raw));
        input.links.entry("main".into()).or_default().insert(
            key.into(),
            Link {
                kind: format!("{TRANS}/{kind}"),
                path: key.into(),
            },
        );
    }
    input
}
const EMPTY: &str = "<sheetData/>";
#[test]
fn stored_values_are_not_recalculated() {
    let data = r#"<sheetViews><sheetView workbookViewId="0" showZeros="0"/></sheetViews>
    <sheetData><row><c><f>1+1</f><v>17</v></c><c><f>1+1</f><v>0</v></c>
    <c t="s"><v>0</v></c><c t="b"><v>0</v></c><c t="str"><f>1+1</f><v>未達</v></c>
    <c t="inlineStr"><is><t xml:space="preserve"> 零 </t></is></c>
    <c t="e"><v>#N/A</v></c></row></sheetData>"#;
    let pages = read(&doc(data, data, STYLES)).unwrap().unwrap();
    assert_eq!(
        pages[0]
            .items
            .iter()
            .map(|v| (v.col, v.text.as_str()))
            .collect::<Vec<_>>(),
        [
            (1, "17"),
            (3, "0"),
            (4, "FALSE"),
            (5, "未達"),
            (6, " 零 "),
            (7, "#N/A")
        ]
    );
    assert!(pages[0].items[0].origin.contains_key("formula"));
    assert!(pages[1].hidden && pages[1].items.is_empty());
    let missing = r#"<sheetData><row><c><f>1+1</f></c><c><f>1+1</f><v/></c>
        <c t="str"><f>1+1</f><v/></c><c t="str"><f>1+1</f></c></row></sheetData>"#;
    let pages = read(&doc(missing, EMPTY, STYLES)).unwrap().unwrap();
    assert_eq!(pages[0].items.len(), 4);
    for item in &pages[0].items {
        assert!(item.text.is_empty() && item.origin.contains_key("formula"));
        assert_eq!(item.excel, Some((false, item.col != 3)));
        assert_eq!(item.origin.contains_key("missingCache"), item.col != 3);
        assert_eq!(item.origin.contains_key("value"), item.col == 3);
    }
}
#[test]
fn row_default_and_apply_flags() {
    let data = r#"<cols><col min="1" max="4" style="1"/></cols><sheetData>
        <row s="1" customFormat="1"><c><v>0.5</v></c><c s="0"><v>0.5</v></c><c s="2"><v>0.5</v></c></row>
        <row><c><v>0.5</v></c></row></sheetData>"#;
    let pages = read(&doc(data, EMPTY, STYLES)).unwrap().unwrap();
    assert_eq!(
        pages[0]
            .items
            .iter()
            .map(|v| (v.bold, v.text.as_str()))
            .collect::<Vec<_>>(),
        [
            (true, "50.0%"),
            (false, "0.5"),
            (false, "0.5"),
            (false, "0.5")
        ]
    );
    for group in ["Font", "Fill", "Border", "NumberFormat", "Alignment"] {
        let styles = STYLES.replace(r#"<xf xfId="0"/>"#, &format!(r#"<xf apply{group}="0"/>"#));
        assert!(read(&doc(data, EMPTY, &styles)).is_err());
    }
    for change in [
        STYLES.replace("0.0%", ";;;"),
        STYLES.replace("xfId=\"1\"", "xfId=\"2\""),
        STYLES.replace("fontId=\"0\"", "fontId=\"2\""),
    ] {
        assert!(read(&doc(data, EMPTY, &change)).is_err());
    }
}
#[test]
fn merges_preserve_visible_extents_and_never_unhide_the_anchor() {
    let data = r#"<cols><col min="2" max="2" hidden="1"/></cols><sheetData>
        <row><c><v>5</v></c><c><v>7</v></c></row><row hidden="1"><c><v>8</v></c></row></sheetData>
        <mergeCells><mergeCell ref="A1:C2"/></mergeCells>"#;
    let pages = read(&doc(data, EMPTY, STYLES)).unwrap().unwrap();
    let cells = &pages[0].items;
    assert_eq!(cells.len(), 1);
    assert_eq!(
        (cells[0].span, cells[0].row_span, cells[0].rect),
        (3, 2, [0., 0., 128., 20.])
    );
    let hidden = data.replace("min=\"2\"", "min=\"1\"");
    assert!(read(&doc(&hidden, EMPTY, STYLES)).unwrap().unwrap()[0]
        .items
        .is_empty());
    let overlap = data.replace("</mergeCells>", r#"<mergeCell ref="B2:C3"/></mergeCells>"#);
    assert!(read(&doc(EMPTY, &overlap, STYLES)).is_err());
}
#[test]
fn later_hidden_part_checked_before_projection() {
    let far = r#"<sheetData><row r="1048576"><c><v>2</v></c></row></sheetData>"#;
    assert!(read(&doc(far, EMPTY, STYLES)).unwrap().is_err());
    for cell in [
        r#"<c s="3"/>"#,
        r#"<c t="s"><v>1</v></c>"#,
        r#"<c r="A0"/>"#,
        "<c><v>4</v><f>1+1</f></c>",
        "<c><f>Missing!A1</f><v>5</v></c>",
    ] {
        let data = format!("<sheetData><row>{cell}</row></sheetData>");
        assert!(read(&doc(far, &data, STYLES)).is_err());
    }
}

#[test]
fn blank_zero_retains_formatting() {
    let data = r#"<sheetViews><sheetView workbookViewId="0" showZeros="0"/></sheetViews>
    <sheetData><row><c><v>0</v></c><c><f>1+1</f><v>0</v></c><c t="s"><v>0</v></c></row></sheetData>"#;
    for (style,check_fill) in [
        (STYLES.replace("<patternFill/>",r#"<patternFill patternType="solid"><fgColor rgb="FF15344B"/></patternFill>"#),true),
        (STYLES.replace("<border/>",r#"<border><left style="thin"/><right style="thin"/><top style="thin"/><bottom style="thin"/></border>"#),false),
    ]{
        let pages=read(&doc(data,EMPTY,&style)).unwrap().unwrap();
        let items=&pages[0].items;
        assert_eq!(items.iter().map(|i|i.text.as_str()).collect::<Vec<_>>(),["","","0"]);
        assert!(items.iter().all(|i|if check_fill{i.fill.as_deref()==Some("15344B")}else{i.border}));
        assert!(items.iter().all(|item|item.excel==Some((false,false))));
        assert!(items[1].origin.contains_key("formula") && items[1].origin.contains_key("value"));
    }
}
#[test]
fn shared_counts_and_cached_strings() {
    let data = r#"<sheetData><row><c t="s"><v>0</v></c><c t="str"><f>1+1</f><v>未達</v></c></row></sheetData>"#;
    for (attrs, valid) in [
        (r#"count="2" uniqueCount="1""#, true),
        ("", true),
        (r#"count="2""#, false),
        (r#"uniqueCount="1""#, false),
        (r#"count="1" uniqueCount="1""#, false),
        (r#"count="2" uniqueCount="2""#, false),
    ] {
        let mut d = doc(data, EMPTY, STYLES);
        d.roots.insert(
            "d".into(),
            part(5, &format!("<sst {attrs}><si><t>0</t></si></sst>")),
        );
        assert_eq!(read(&d).is_ok(), valid);
    }
}

#[test]
fn wrapping_follows_the_chosen_alignment_record() {
    let data = r#"<sheetData><row ht="32" customHeight="1"><c t="inlineStr"><is><t xml:space="preserve"> 起
終 </t></is></c></row></sheetData>"#;
    let parent = STYLES.replace(
        "<cellStyleXfs><xf/>",
        r#"<cellStyleXfs><xf><alignment wrapText="1"/></xf>"#,
    );
    for (apply, wrap, outcome) in [
        ("0", "0", true),
        ("false", "true", true),
        ("1", "0", false),
        ("true", " true ", true),
    ] {
        let styles = parent.replace(
            r#"<xf xfId="0"/>"#,
            &format!(
                r#"<xf xfId="0" applyAlignment="{apply}"><alignment wrapText="{wrap}"/></xf>"#
            ),
        );
        let pages = read(&doc(data, EMPTY, &styles)).unwrap().unwrap();
        let item = &pages[0].items[0];
        assert_eq!(item.excel, Some((outcome, false)));
        assert_eq!(item.text, " 起\n終 ");
        let (part, at, is_explicit) = item.origin["wrapText"];
        assert_eq!((part, is_explicit), (4, true));
        assert_eq!(at < item.origin["xf"].1, matches!(apply, "0" | "false"));
    }
    let pages = read(&doc(data, EMPTY, &parent)).unwrap().unwrap();
    let item = &pages[0].items[0];
    assert_eq!(item.excel, Some((true, false)));
    assert!(!item.origin["applyAlignment"].2);
    assert!(item.origin["wrapText"].2);
    let invalid = parent.replace(
        r#"<xf xfId="0"/>"#,
        r#"<xf xfId="0" applyAlignment="0"><alignment wrapText="2"/></xf>"#,
    );
    assert!(read(&doc(data, EMPTY, &invalid)).is_err());
}

#[test]
fn no_cache_marker_for_hidden_cells_or_merge_continuations() {
    let data = r#"<cols><col min="3" max="3" hidden="1"/></cols><sheetData>
        <row><c><v>1</v></c><c><f>1+1</f></c><c><f>1+1</f></c></row>
        <row hidden="1"><c><f>1+1</f></c></row>
        <row><c><f>1+1</f></c><c><v>1</v></c></row></sheetData>
        <mergeCells><mergeCell ref="A1:B1"/><mergeCell ref="A3:B3"/></mergeCells>"#;
    let pages = read(&doc(data, data, STYLES)).unwrap().unwrap();
    assert!(pages[1].hidden && pages[1].items.is_empty());
    let items = &pages[0].items;
    assert_eq!(items.len(), 2);
    assert_eq!(items[0].excel, Some((false, false)));
    assert_eq!(items[1].excel, Some((false, true)));
    assert!(items[1].text.is_empty());
    assert_eq!(items[1].span, 2);
}

#[test]
fn a7_print_titles() {
    let mut d = doc(EMPTY, EMPTY, STYLES);
    let mut run = |reference: &str| {
        let src = format!(
            r#"<workbook><sheets><sheet name="Main" sheetId="1" r:id="a"/>
        <sheet name="Other" sheetId="2" r:id="b"/></sheets><definedNames>
        <definedName name="_xlnm.Print_Titles" localSheetId="0">{reference}</definedName>
        </definedNames></workbook>"#
        );
        d.roots.insert("main".into(), part(1, &src));
        read(&d).and_then(|p| p)
    };
    for bad in [
        "Other!$1:$3",
        "Main!$3:$2",
        "Main!$0:$2",
        "Main!$1:$1048577",
        "Main!$A$1:$C$2",
        "[X]Main!$1:$3",
        "Main!$1:$2+1",
    ] {
        assert!(run(bad).is_err());
    }
    assert!(run("Main!$3:$5").is_ok());
    assert!(run("'Main'!$1:$1").is_ok());
}

#[test]
fn a7_integer_percent() {
    let xml = STYLES.replace("0.0%", "0%");
    let data = r#"<sheetData><row><c s="1"><v>0.125</v></c><c s="1"><v>-0.0049</v></c><c s="1"><v>-1.5e-2</v></c></row></sheetData>"#;
    let pages = read(&doc(data, EMPTY, &xml)).unwrap().unwrap();
    assert_eq!(
        pages[0]
            .items
            .iter()
            .map(|v| v.text.as_str())
            .collect::<Vec<_>>(),
        ["13%", "0%", "-2%"]
    );
    assert!(read(&doc(data, EMPTY, &xml.replace("0%", ";;;"))).is_err());
}

#[test]
fn a7_pattern() {
    let xml=STYLES.replace("<patternFill/>",r#"<patternFill patternType="darkVertical"><fgColor rgb="FF123456"/><bgColor rgb="FFABCDEF"/></patternFill>"#);
    let data = "<sheetData><row><c><v>1</v></c></row></sheetData>";
    assert!(read(&doc(data, EMPTY, &xml.replace("FF123456", "GG123456"))).is_err());
    let pages = read(&doc(data, EMPTY, &xml)).unwrap().unwrap();
    assert_eq!(pages[0].items[0].fill.as_deref(), Some("ABCDEF"));
    assert_eq!(pages[0].items[0].wire(true, None)["stripe"], "123456");
}

#[test]
fn a7_diagonal() {
    let xml=STYLES.replace("<border/>",r#"<border diagonalDown="1" diagonalUp="1"><diagonal style="thin"><color auto="1"/></diagonal></border>"#);
    let data = "<sheetData><row><c><v>1</v></c></row></sheetData>";
    assert!(read(&doc(data, EMPTY, &xml.replace("auto=\"1\"", "auto=\"7\""))).is_err());
    let pages = read(&doc(data, EMPTY, &xml)).unwrap().unwrap();
    assert!(!pages[0].items[0].border);
    assert_eq!(pages[0].items[0].wire(true, None)["diagonal"], 3);
}

#[test]
fn a7_rotation() {
    let data = "<sheetData><row><c><v>1</v></c></row></sheetData>";
    for (angle, ok) in [(45, true), (255, true), (181, false)] {
        let xml = STYLES.replace(
            r#"<xf xfId="0"/>"#,
            &format!(r#"<xf xfId="0"><alignment textRotation="{angle}"/></xf>"#),
        );
        let result = read(&doc(data, EMPTY, &xml));
        assert_eq!(result.is_ok(), ok);
        if ok {
            assert_eq!(
                result.unwrap().unwrap()[0].items[0].wire(true, None)["rotation"],
                angle
            );
        }
    }
}

#[test]
fn a7_fit_height() {
    for (height, ok) in [
        ("0", true),
        ("3", true),
        ("-1", false),
        ("4294967296", false),
    ] {
        let data = format!(r#"<sheetData/><pageSetup fitToHeight="{height}"/>"#);
        assert_eq!(read(&doc(&data, EMPTY, STYLES)).is_ok(), ok);
    }
}
