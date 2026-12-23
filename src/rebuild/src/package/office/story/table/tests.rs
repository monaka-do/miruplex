use super::*;

fn xml_node(body: &str) -> Node {
    let profile = Profile::Transitional;
    let src = format!("<w:root xmlns:w=\"{}\">{body}</w:root>", uri(profile, "w"));
    let part = xml::parse(1, src.as_bytes(), xml::Limits::default()).unwrap();
    node(
        profile,
        1,
        crate::mce::select(&part, &[]).unwrap(),
        &mut 16384,
    )
    .unwrap()
    .children
    .remove(0)
}

fn fixture() -> String {
    use std::fmt::Write;
    let mut edges = String::new();
    let mut padding = String::new();
    for k in ["top", "left", "bottom", "right"] {
        write!(
            edges,
            r#"<w:{k} w:val="single" w:color="000000" w:sz="4"/>"#
        )
        .unwrap();
        write!(padding, r#"<w:{k} w:w="60" w:type="dxa"/>"#).unwrap();
    }
    format!(
        r#"<w:tbl>
        <w:tblPr><w:tblW w:type="dxa" w:w="1500"/><w:jc w:val="right"/>
        <w:tblBorders>{edges}<w:insideH w:val="single" w:color="auto" w:sz="4"/>
        <w:insideV w:val="single" w:color="auto" w:sz="4"/></w:tblBorders></w:tblPr>
        <w:tblGrid><w:gridCol w:w="1500"/></w:tblGrid>
        <w:tr><w:trPr><w:trHeight w:hRule="atLeast" w:val="900"/></w:trPr>
        <w:tc><w:tcPr><w:tcW w:type="dxa" w:w="1500"/>
        <w:tcBorders>{edges}</w:tcBorders>
        <w:shd w:val="clear" w:color="auto" w:fill="AABBCC"/>
        <w:tcMar>{padding}</w:tcMar><w:textDirection w:val="tbRl"/>
        <w:vAlign w:val="center"/></w:tcPr><w:p><w:r><w:t>X</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>"#
    )
}

fn render(source: &str) -> Checked<Vec<Item>> {
    let doc = Input {
        trial_safe: false,
        profile: Profile::Transitional,
        main: "main".into(),
        roots: BTreeMap::new(),
        links: BTreeMap::new(),
        types: BTreeMap::new(),
    };
    let root = xml_node("<w:styles/>");
    let styles = Styles::read(&root, None)?;
    let mut owner = Owner {
        doc: &doc,
        path: &doc.main,
        styles: &styles,
        ids: &mut DrawingIds::default(),
        images: BTreeSet::new(),
    };
    let grid = read(&mut owner, &xml_node(source))?;
    let mut page = Page {
        background: None,
        part: 1,
        hidden: false,
        size: Some([400., 400.]),
        items: vec![],
    };
    let flow = Flow {
        region: Region::FixedBody,
        limit: 300.,
        paging: Paging::default(),
    };
    grid.draw(&mut page, 10., 20., 200., flow)?;
    Ok(page.items)
}

#[test]
fn a10_table_valid() {
    let cells = render(&fixture()).unwrap();
    assert_eq!(cells.len(), 1);
    assert_eq!(cells[0].rect, [110., 20., 100., 60.]);
    assert_eq!(cells[0].text, "X");
}

#[test]
fn a10_table_invalid() {
    for bad in [
        fixture().replacen("\"1500\"", "\"800\"", 1),
        fixture().replace("\"right\"", "\"unknown\""),
        fixture().replace("w:jc ", "w:unknown "),
    ] {
        assert!(render(&bad).is_err());
    }
}

#[test]
fn a10_edges_valid() {
    let cells = render(&fixture().replace(
        "w:tcBorders><w:top w:val=\"single\"",
        "w:tcBorders><w:top w:val=\"dotted\"",
    ))
    .unwrap();
    assert!(cells[0].border);
    assert_eq!(
        cells[0].word_cell,
        Some(json!([-4, 4, 4, 4, 4., 4., 4., 4., true, true]))
    );
}

#[test]
fn a10_edges_invalid() {
    for bad in [
        fixture().replace(
            "w:tcBorders><w:top w:val=\"single\"",
            "w:tcBorders><w:top w:val=\"unknown\"",
        ),
        fixture().replacen("w:sz=\"4\"", "w:sz=\"97\"", 1),
        fixture().replace("w:sz=\"4\"", "w:sz=\"0\""),
        fixture().replace("single", "unknown"),
        fixture().replace("000000", "12345G"),
    ] {
        assert!(render(&bad).is_err());
    }
}

#[test]
fn a10_height_valid() {
    let cells = render(&fixture().replace("atLeast", "exact")).unwrap();
    assert_eq!(cells[0].rect[3], 60.);
    let short = render(&fixture().replace("\"900\"", "\"15\"")).unwrap();
    assert!(short[0].rect[3] > 1.);
}

#[test]
fn a10_height_invalid() {
    for bad in [
        fixture()
            .replace("atLeast", "exact")
            .replace("\"900\"", "\"0\""),
        fixture().replace("\"900\"", "\"-1\""),
        fixture().replace("atLeast", "unknown"),
    ] {
        assert!(render(&bad).is_err());
    }
}

#[test]
fn a10_cell_valid() {
    let cells = render(&fixture()).unwrap();
    assert_eq!(cells[0].fill.as_deref(), Some("AABBCC"));
    assert_eq!(
        cells[0].word_cell,
        Some(json!([4, 4, 4, 4, 4., 4., 4., 4., true, true]))
    );
}

#[test]
fn a10_cell_invalid() {
    for bad in [
        fixture().replace("AABBCC", "AABBZZ"),
        fixture().replace("tbRl", "other"),
        fixture().replace("center", "xyz"),
        fixture().replace("\"60\"", "\"-1\""),
        fixture().replace("w:tcMar>", "w:unknown>"),
    ] {
        assert!(render(&bad).is_err());
    }
}

fn two_rows(first: &str, second: &str) -> String {
    let part =
        |src: &str| src[src.find("<w:tr>").unwrap()..src.find("</w:tbl>").unwrap()].to_owned();
    first.replace("</w:tbl>", &format!("{}</w:tbl>", part(second)))
}

#[test]
fn a10_merge_valid() {
    let first = fixture().replace(
        "<w:tcBorders>",
        r#"<w:vMerge w:val="restart"/><w:tcBorders>"#,
    );
    let second = first
        .replace("restart", "continue")
        .replace("<w:t>X</w:t>", "")
        .replace(
            r#"<w:bottom w:val="single" w:color="000000" w:sz="4"/>"#,
            r#"<w:bottom w:val="single" w:color="000000" w:sz="12"/>"#,
        );
    let cells = render(&two_rows(&first, &second)).unwrap();
    assert_eq!(cells.len(), 1);
    assert_eq!(cells[0].row_span, 2);
    assert_eq!(cells[0].rect[3], 120.);
    assert_eq!(cells[0].word_cell.as_ref().unwrap()[2], 12);
}

#[test]
fn a10_merge_invalid() {
    let first = fixture().replace(
        "<w:tcBorders>",
        r#"<w:vMerge w:val="restart"/><w:tcBorders>"#,
    );
    let second = first.replace("restart", "continue");
    assert!(render(&second).is_err());
    assert!(render(&two_rows(&first, &second)).is_err());
    let empty = second.replace("<w:t>X</w:t>", "");
    assert!(render(&two_rows(&first, &empty.replace("AABBCC", "000000"))).is_err());
    assert!(render(&two_rows(
        &first,
        &empty.replace("<w:vMerge", r#"<w:gridSpan w:val="2"/><w:vMerge"#)
    ))
    .is_err());
}

#[test]
fn a10_shared_edge() {
    let row = fixture();
    let second = row.replace(
        r#"<w:top w:val="single" w:color="000000" w:sz="4"/>"#,
        r#"<w:top w:val="dotted" w:color="000000" w:sz="12"/>"#,
    );
    let cells = render(&two_rows(&row, &second)).unwrap();
    assert_eq!(cells[0].word_cell.as_ref().unwrap()[2], 0);
    assert_eq!(cells[1].word_cell.as_ref().unwrap()[0], 4);
}

#[test]
fn a10_cell_indent_unsupported() {
    for indent in [
        r#"w:left="120""#,
        r#"w:right="120""#,
        r#"w:left="120" w:hanging="80""#,
    ] {
        let src = fixture().replace("<w:p>", &format!("<w:p><w:pPr><w:ind {indent}/></w:pPr>"));
        assert_eq!(render(&src).unwrap_err().kind, Fault::Unsupported);
    }
}

#[test]
fn a10_paragraphs_valid() {
    let src = fixture()
        .replace("</w:tc>", "<w:p><w:r><w:t>Y</w:t></w:r></w:p></w:tc>")
        .replace("\"900\"", "\"30\"");
    let items = render(&src).unwrap();
    assert_eq!(items[0].text, "X\nY");
    assert_ne!(items[0].origin["p0"], items[0].origin["p1"]);
    assert!(items[0].origin.contains_key("p1.run0.0"));
    assert!(items[0].rect[3] > items[0].px * 2.);
}

#[test]
fn a10_paragraphs_invalid() {
    for body in [
        r#"<w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:t>Y</w:t></w:r>"#,
        r#"<w:r><w:rPr><w:b/></w:rPr><w:t>Y</w:t></w:r>"#,
        r#"<w:r><w:br w:type="page"/></w:r>"#,
        r#"<w:del><w:r><w:t>secret</w:t></w:r></w:del>"#,
    ] {
        let src = fixture().replace("</w:tc>", &format!("<w:p>{body}</w:p></w:tc>"));
        assert!(render(&src).is_err());
    }
    let src = fixture().replace(
        "</w:tc>",
        &format!(
            "<w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc>",
            "Y".repeat(16384)
        ),
    );
    assert_eq!(render(&src).unwrap_err().kind, Fault::Limit);
}

// The lower left cell appears *after* the right-side merge anchor in the XML.
fn right_merge(upper: i32, lower: i32) -> String {
    let table = fixture()
        .replacen("w:w=\"1500\"", "w:w=\"3000\"", 1)
        .replace("</w:tblGrid>", "<w:gridCol w:w=\"1500\"/></w:tblGrid>");
    let cell = &table[table.find("<w:tc>").unwrap()..table.find("</w:tr>").unwrap()];
    let row = |width, merge| {
        let left = cell.replace(
            r#"<w:right w:val="single" w:color="000000" w:sz="4"/>"#,
            &format!(r#"<w:right w:val="single" w:color="000000" w:sz="{width}"/>"#),
        );
        let right = cell
            .replace(
                "<w:tcBorders>",
                &format!(r#"<w:vMerge w:val="{merge}"/><w:tcBorders>"#),
            )
            .replace("<w:t>X</w:t>", "");
        table.replace(cell, &(left + &right))
    };
    two_rows(&row(upper, "restart"), &row(lower, "continue"))
}

#[test]
fn a10_merge_split_edge_invalid() {
    assert_eq!(
        render(&right_merge(4, 12)).unwrap_err().kind,
        Fault::Unsupported
    );
}

#[test]
fn a10_merge_uniform_edge_valid() {
    let cells = render(&right_merge(12, 12)).unwrap();
    assert_eq!(cells.len(), 3);
    assert_eq!(cells[1].row_span, 2);
    assert_eq!(cells[1].word_cell.as_ref().unwrap()[3], 12);
    assert_eq!(cells[2].text, "X");
}
