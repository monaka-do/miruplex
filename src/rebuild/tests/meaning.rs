use rebuild_xml::{
    meaning::{resolve, Fill, Resolved, Rule, Stop},
    structure::validate,
    xml::{parse, Limits},
    Error, Fault, Profile, Role,
};

fn one(input: &str, role: Role) -> Result<Resolved, Stop> {
    let xml = parse(11, input.as_bytes(), Limits::default()).unwrap();
    let part = validate(&xml, Profile::Strict, role, &[]).map_err(Stop::Failure)?;
    resolve(&part, None)
}

fn word(span: &str, second: &str) -> Result<Resolved, Stop> {
    let input = format!(
        r#"<w:document xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main">
        <w:body><w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="920"/><w:gridCol w:w="1500"/><w:gridCol w:w="400"/></w:tblGrid>
        <w:tr><w:tc><w:tcPr>{span}</w:tcPr><w:p><w:r><w:t>字</w:t><w:t>字</w:t></w:r></w:p></w:tc>
        <w:tc><w:p>{second}</w:p></w:tc></w:tr></w:tbl></w:body></w:document>"#
    );
    one(&input, Role::Document)
}

#[test]
fn grid_span_and_provenance() {
    for (span, width, rule) in [
        ("", 1, Rule::Default),
        (r#"<w:gridSpan w:val="1"/>"#, 1, Rule::Explicit),
        (r#"<w:gridSpan w:val="2"/>"#, 2, Rule::Explicit),
    ] {
        let Resolved::Word(t) = word(span, "").unwrap() else {
            panic!()
        };
        assert_eq!(
            t.widths.iter().map(|v| v.value).collect::<Vec<_>>(),
            [920, 1500, 400]
        );
        let first = &t.rows[0][0];
        assert_eq!(first.span.value, width);
        assert_eq!(first.span.source.rule, rule);
        assert_eq!(first.text.value, "字字");
        assert_eq!(first.text.depends_on.len(), 1);
        assert_eq!(t.rows[0][1].text.value, "");
    }
    for width in ["0", "-1", "3", "4294967296"] {
        assert!(word(&format!(r#"<w:gridSpan w:val="{width}"/>"#), "").is_err());
    }
}

#[test]
fn hidden_and_deleted_runs_stop_at_structure() {
    for run in [
        "<w:r><w:rPr><w:vanish/></w:rPr><w:t>hidden</w:t></w:r>",
        "<w:del><w:r><w:delText>deleted</w:delText></w:r></w:del>",
    ] {
        assert!(matches!(
            word("", run),
            Err(Stop::Failure(Error {
                kind: Fault::Unsupported,
                ..
            }))
        ));
    }
}

fn sheet(rows: &str) -> Result<Resolved, Stop> {
    one(
        &format!(
            r#"<worksheet xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main"><sheetData>{rows}</sheetData></worksheet>"#
        ),
        Role::Worksheet,
    )
}

#[test]
fn sparse_rows_and_stored_zero() {
    let Resolved::Excel(cells) = sheet(r#"<row r="10" hidden="0"><c r="ab10"/><c t="n"><v>0</v></c></row><row><c><v>-2.5E2</v></c></row>"#).unwrap() else { panic!() };
    assert_eq!(cells.len(), 3);
    assert_eq!(cells[0].column.value, 28);
    assert!(cells[0].number.is_none());
    assert_eq!(cells[1].column.value, 29);
    assert_eq!(cells[1].column.depends_on, [cells[0].column.source]);
    assert_eq!(cells[1].number.as_ref().unwrap().value, 0.0);
    assert_eq!(cells[1].numeric_type.rule, Rule::Explicit);
    assert_eq!(cells[1].hidden.source.rule, Rule::Explicit);
    assert_eq!(cells[2].row.value, 11);
    assert_eq!(cells[2].row.depends_on, [cells[1].row.source]);
    assert_eq!(cells[2].column.value, 1);
    assert_eq!(cells[2].column.source.rule, Rule::Default);
    assert_eq!(cells[2].numeric_type.rule, Rule::Default);
    assert_eq!(cells[2].number.as_ref().unwrap().value, -250.0);
}

#[test]
fn address_limits_and_duplicates() {
    assert!(sheet(r#"<row r="1048576"><c r="XFD1048576"/></row>"#).is_ok());
    for rows in [
        r#"<row><c r="A0"/></row>"#,
        r#"<row r="0"/>"#,
        r#"<row><c r="A2"/></row>"#,
        r#"<row><c r="XFE1"/></row>"#,
        r#"<row><c r="XFD1"/><c/></row>"#,
        r#"<row r="1048576"/><row/>"#,
        r#"<row><c/><c r="a1"/></row>"#,
        r#"<row/><row r="1"/>"#,
        r#"<row><c r="AAA9999999999999999999999999"/></row>"#,
    ] {
        assert!(matches!(
            sheet(rows),
            Err(Stop::InvalidReference(Error { part_id: 11, .. }))
        ));
    }
}

#[test]
fn hidden_rows_styles_and_unknown_numbers() {
    assert_eq!(
        sheet(r#"<row hidden="true"><c><v>77</v></c></row>"#),
        Err(Stop::Suppressed)
    );
    let Resolved::Excel(cells) =
        sheet(r#"<row hidden="1"><c><v>77</v></c></row><row><c/></row>"#).unwrap()
    else {
        panic!()
    };
    assert_eq!(cells.len(), 1);
    assert_eq!(cells[0].row.value, 2);
    assert!(cells[0].number.is_none());
    for value in ["NaN", "", "1e309", "1e-999", "3.5.0"] {
        assert!(sheet(&format!("<row><c><v>{value}</v></c></row>")).is_err());
    }
    for rows in [
        r#"<row><c t="s"><v>4</v></c></row>"#,
        r#"<row><c s="1"/></row>"#,
        r#"<row ht="0"/>"#,
    ] {
        assert!(matches!(
            sheet(rows),
            Err(Stop::Failure(Error {
                kind: Fault::Unsupported,
                ..
            }))
        ));
    }
    assert!(matches!(
        one(
            r#"<worksheet xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main"><cols><col min="1" max="1" hidden="1"/></cols><sheetData/></worksheet>"#,
            Role::Worksheet
        ),
        Err(Stop::Failure(Error {
            kind: Fault::Unsupported,
            ..
        }))
    ));
}

#[test]
fn next_uses_previous_column_even_after_reordering() {
    let Resolved::Excel(cells) = sheet(r#"<row r="7"><c r="C7"/><c r="a7"/><c/></row>"#).unwrap()
    else {
        panic!()
    };
    assert_eq!(
        cells.iter().map(|c| c.column.value).collect::<Vec<_>>(),
        [3, 1, 2]
    );
    assert_eq!(cells[2].column.depends_on, [cells[1].column.source]);
}

fn slide(role: &str, props: &str, title: &str) -> String {
    format!(
        r#"<p:{role} xmlns:p="http://purl.oclc.org/ooxml/presentationml/main" xmlns:a="http://purl.oclc.org/ooxml/drawingml/main">
      <p:cSld><p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name="g"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
      <p:sp><p:nvSpPr><p:cNvPr id="2" name="s"/><p:cNvSpPr/><p:nvPr><p:ph type="title" idx="0"/></p:nvPr></p:nvSpPr>
      <p:spPr>{props}</p:spPr><p:txBody><a:bodyPr/><a:p><a:r><a:t>{title}</a:t></a:r></a:p></p:txBody>
      </p:sp></p:spTree></p:cSld></p:{role}>"#
    )
}

fn ppt(content: &str, layout: &str) -> Result<Resolved, Stop> {
    let slide = parse(51, content.as_bytes(), Limits::default()).unwrap();
    let layout = parse(59, layout.as_bytes(), Limits::default()).unwrap();
    let slide = validate(&slide, Profile::Strict, Role::Slide, &[]).map_err(Stop::Failure)?;
    let layout = validate(&layout, Profile::Strict, Role::Layout, &[]).map_err(Stop::Failure)?;
    resolve(&slide, Some(&layout))
}

fn layout() -> String {
    slide(
        "sldLayout",
        r#"<a:xfrm><a:off x="-32" y="4"/><a:ext cx="800" cy="88"/></a:xfrm>
        <a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="aa0066"/></a:solidFill>"#,
        "prompt",
    )
}

#[test]
fn title_uses_distinct_origins_per_property() {
    let child = slide("sld", "", "題名").replace(" idx=\"0\"", "");
    let parent = layout();
    let Resolved::PowerPoint(t) = ppt(&child, &parent).unwrap() else {
        panic!()
    };
    assert_eq!(t.text.value, "題名");
    assert_eq!(t.text.source.part_id, 51);
    assert_eq!(t.index.source.rule, Rule::Default);
    assert_eq!(t.layout_index.source.rule, Rule::Explicit);
    assert_eq!(t.fill.value, Fill::Rgb(0xaa0066));
    assert_eq!(t.fill.source.rule, Rule::Inherited);
    assert_eq!(t.fill.source.byte, parent.find("val=").unwrap());
    assert_eq!(t.fill.depends_on, [t.index.source, t.layout_index.source]);
    assert_eq!(t.x.value, -32);
    assert_eq!(t.y.value, 4);
    assert_eq!(t.x.source.part_id, 59);
    assert_eq!(t.geometry.rule, Rule::Inherited);
    let changed = parent.replace("aa0066", "000011");
    let Resolved::PowerPoint(t) = ppt(&child, &changed).unwrap() else {
        panic!()
    };
    assert_eq!(t.fill.value, Fill::Rgb(0x11));
    for (fill, value) in [
        (
            r#"<a:solidFill><a:srgbClr val="aa0066"/></a:solidFill>"#,
            Fill::Rgb(0xaa0066),
        ),
        ("<a:noFill/>", Fill::None),
    ] {
        let child = slide(
            "sld",
            &format!(r#"<a:xfrm><a:off x="0" y="1"/></a:xfrm>{fill}"#),
            "S",
        );
        let Resolved::PowerPoint(t) = ppt(&child, &changed).unwrap() else {
            panic!()
        };
        assert_eq!(t.fill.value, value);
        assert_eq!(t.fill.source.rule, Rule::Explicit);
        assert_eq!(t.fill.source.part_id, 51);
        assert_eq!(t.x.value, 0);
        assert_eq!(t.x.source.rule, Rule::Explicit);
        assert_eq!(t.cx.value, 800);
        assert_eq!(t.cy.value, 88);
        assert_eq!(t.cx.source.rule, Rule::Inherited);
    }
}

#[test]
fn hidden_slide_and_hidden_shape() {
    let slide = slide("sld", "", "secret");
    for hidden in [
        slide.replace("<p:sld ", r#"<p:sld show="0" "#),
        slide.replace("id=\"1\"", r#"id="1" hidden="true""#),
        slide.replace("id=\"2\"", r#"id="2" hidden="1""#),
    ] {
        assert_eq!(ppt(&hidden, &layout()), Err(Stop::Suppressed));
    }
}

#[test]
fn parent_must_resolve_uniquely_and_completely() {
    let content = slide("sld", "", "S");
    assert!(one(&content, Role::Slide).is_err());
    let parent = layout();
    let shape = &parent[parent.find("<p:sp>").unwrap()..parent.find("</p:spTree>").unwrap()];
    for bad in [
        parent.replace(
            "</p:spTree>",
            &format!("{}</p:spTree>", shape.replace("id=\"2\"", "id=\"3\"")),
        ),
        parent.replace("idx=\"0\"", "idx=\"1\""),
        parent.replace("title", "ctrTitle"),
        parent.replace("rect", "ellipse"),
        parent.replacen("<a:xfrm>", r#"<a:xfrm rot="120">"#, 1),
        parent.replace(
            r#"<a:solidFill><a:srgbClr val="aa0066"/></a:solidFill>"#,
            "",
        ),
        parent.replace(
            r#"<a:srgbClr val="aa0066"/>"#,
            r#"<a:schemeClr val="accent1"/>"#,
        ),
        parent.replace(r#"<a:ext cx="800" cy="88"/>"#, ""),
    ] {
        assert!(matches!(
            ppt(&content, &bad),
            Err(Stop::Failure(Error {
                kind: Fault::Unsupported,
                ..
            }))
        ));
    }
}

#[test]
fn relative_absolute_and_mixed_addresses_identify_the_same_cell() {
    for address in ["D07", "$D$7", "D$7", "$D7", "$d$007"] {
        let Resolved::Excel(cells) =
            sheet(&format!(r#"<row r="7"><c r="{address}"/><c/></row>"#)).unwrap()
        else {
            panic!()
        };
        assert_eq!((cells[0].column.value, cells[0].row.value), (4, 7));
        assert_eq!(cells[0].column.source.rule, Rule::Explicit);
        assert_eq!(cells[1].column.value, 5);
        assert!(matches!(
            sheet(&format!(
                r#"<row r="7"><c r="D7"/><c r="{address}"/></row>"#
            )),
            Err(Stop::InvalidReference(_))
        ));
    }
    for bad in [
        "$$D7", "D$$7", "D7$", "D$7$0", "$7", "D$", "D00", "$D$0", "D$+7",
    ] {
        assert!(matches!(
            sheet(&format!(r#"<row r="7"><c r="{bad}"/></row>"#)),
            Err(Stop::InvalidReference(_))
        ));
    }
}

#[test]
fn grid_span_sign_and_range() {
    for (width, kind) in [
        ("-1", Fault::Invalid),
        ("-0", Fault::Invalid),
        ("-4294967296", Fault::Invalid),
        ("0", Fault::Invalid),
        ("4294967296", Fault::Unsupported),
    ] {
        let result = word(&format!(r#"<w:gridSpan w:val="{width}"/>"#), "");
        let Err(Stop::Failure(err)) = result else {
            panic!("width {width}")
        };
        assert_eq!(err.kind, kind, "{width}");
    }
}
