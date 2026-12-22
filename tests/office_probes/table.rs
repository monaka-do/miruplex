// Run these in the original table test module. Use the production parser
// before page layout for the row-cardinality probe (a wide page is irrelevant).
fn a12_row(count: usize) -> Checked<usize> {
    let doc = Input {
        trial_safe: false,
        profile: Profile::Transitional,
        main: "main".into(),
        roots: BTreeMap::new(),
        links: BTreeMap::new(),
        types: BTreeMap::new(),
    };
    let styles_xml = xml_node("<w:styles/>");
    let styles = Styles::read(&styles_xml, None)?;
    let mut owner = Owner {
        doc: &doc,
        path: &doc.main,
        styles: &styles,
        ids: &mut DrawingIds::default(),
        images: BTreeSet::new(),
    };
    let col = r#"<w:gridCol w:w="150"/>"#;
    let table = fixture()
        .replace("1500", "150")
        .replacen(r#"w:w="150""#, &format!(r#"w:w="{}""#, count * 150), 1)
        .replace(col, &col.repeat(count));
    let cell = &table[table.find("<w:tc>").unwrap()..table.find("</w:tc>").unwrap() + 7];
    let table = table.replace(cell, &cell.repeat(count));
    assert_eq!(table.matches("<w:tc>").count(), count);
    Ok(read(&mut owner, &xml_node(&table))?.cells.len())
}

#[test]
fn a12_office_paragraphs() {
    assert_eq!(a12_row(63).unwrap(), 63);
    match a12_row(64) {
        Ok(n) => println!("OI paragraphs 63-ok/64-count-{n}"),
        Err(e) => println!("OI paragraphs 63-ok/64-{:?}", e.kind),
    }
}

#[test]
fn a12_office_table() {
    let width = |kind: &str| {
        let src = fixture().replacen(
            r#"w:type="dxa" w:w="1500""#,
            &format!(r#"w:type="{kind}" w:w="1500""#),
            1,
        );
        assert_ne!(src, fixture());
        render(&src).map(|cells| cells[0].rect)
    };
    let (nil, auto) = (width("nil"), width("auto"));
    let result = match (nil, auto) {
        (Ok(a), Ok(b)) if a == b => "equal",
        (Ok(_), Ok(_)) => "different",
        (Err(_), Err(_)) => "both-rejected",
        (Err(_), Ok(_)) => "nil-rejected",
        (Ok(_), Err(_)) => "auto-rejected",
    };
    println!("OI table {result}");
}

#[test]
fn a12_office_edges() {
    let first = fixture();
    let second = first.replace(
        r#"<w:tcBorders><w:top w:val="single" w:color="000000" w:sz="4"/>"#,
        r#"<w:tcBorders><w:top w:val="dotted" w:color="000000" w:sz="12"/>"#,
    );
    assert_ne!(first, second);
    match render(&two_rows(&first, &second)) {
        Ok(cells) => {
            assert_eq!(cells.len(), 2);
            let edges = [
                &cells[0].word_cell.as_ref().unwrap()[2],
                &cells[1].word_cell.as_ref().unwrap()[0],
            ];
            let mut nonzero = edges.iter().filter(|v| v.as_i64().unwrap() != 0);
            let result = match (nonzero.next().map(|v| v.as_i64().unwrap()), nonzero.next()) {
                (Some(4), None) => "single-4",
                (Some(-12), None) => "dotted-12",
                _ => "other",
            };
            println!("OI edges {result}");
        }
        Err(e) => println!("OI edges {:?}", e.kind),
    }
}

#[test]
fn a12_office_height() {
    let source = fixture().replace("atLeast", "exact");
    assert!(source.contains(r#"w:hRule="exact" w:val="900""#));
    assert!(source.contains(r#"<w:bottom w:w="60" w:type="dxa"/>"#));
    match render(&source) {
        Ok(cells) => println!("OI height {}px", cells[0].rect[3]),
        Err(e) => println!("OI height {:?}", e.kind),
    }
}

#[test]
fn a12_office_cell() {
    let source = fixture();
    assert!(!source.contains("themeFill"));
    assert!(source.contains(r#"w:color="auto" w:fill="AABBCC""#));
    match render(&source) {
        Ok(cells) => println!("OI cell {}", cells[0].fill.as_deref().unwrap_or("none")),
        Err(e) => println!("OI cell {:?}", e.kind),
    }
}

#[test]
fn a12_office_merge() {
    let span = |n| {
        let table = fixture().replace(
            "<w:tcBorders>",
            &format!(r#"<w:gridSpan w:val="{n}"/><w:tcBorders>"#),
        );
        assert_ne!(table, fixture());
        render(&table).map(|cells| cells[0].span)
    };
    assert_eq!(span(1).unwrap(), 1);
    match span(0) {
        Ok(n) => println!("OI merge span-{n}"),
        Err(e) => println!("OI merge {:?}", e.kind),
    }
}

#[test]
fn a12_iso_table() {
    match render(&fixture()) {
        Ok(c) => println!("ISO table {}px", c[0].rect[2]),
        Err(e) => println!("ISO table {:?}", e.kind),
    }
}

#[test]
fn a12_iso_edges() {
    let src = fixture().replace(
        r#"<w:tcBorders><w:top w:val="single""#,
        r#"<w:tcBorders><w:top w:val="dotted""#,
    );
    assert_ne!(src, fixture());
    match render(&src) {
        Ok(c) => println!("ISO edges {}", c[0].word_cell.as_ref().unwrap()[0]),
        Err(e) => println!("ISO edges {:?}", e.kind),
    }
}

#[test]
fn a12_iso_height() {
    match render(&fixture().replace("atLeast", "exact")) {
        Ok(c) => println!("ISO height {}px", c[0].rect[3]),
        Err(e) => println!("ISO height {:?}", e.kind),
    }
}

#[test]
fn a12_iso_cell() {
    // Isolate empty-cell shading from the color vs fill precedence in §2.1.144(d).
    let empty = fixture().replace("<w:t>X</w:t>", "").replace(
        r#"w:color="auto" w:fill="AABBCC""#,
        r#"w:color="AABBCC" w:fill="AABBCC""#,
    );
    assert!(empty.contains(r#"w:color="AABBCC" w:fill="AABBCC""#));
    assert!(!empty.contains("<w:t>"));
    assert_ne!(empty, fixture());
    match render(&empty) {
        Ok(c) => println!("ISO cell {}", c[0].fill.as_deref().unwrap_or("none")),
        Err(e) => println!("ISO cell {:?}", e.kind),
    }
}

#[test]
fn a12_iso_paragraphs() {
    let src = fixture().replace("</w:tc>", "<w:p><w:r><w:t>Y</w:t></w:r></w:p></w:tc>");
    match render(&src) {
        Ok(c) => println!("ISO paragraphs {:?}", c[0].text),
        Err(e) => println!("ISO paragraphs {:?}", e.kind),
    }
}

#[test]
fn a12_iso_merge() {
    let first = fixture().replace(
        "<w:tcBorders>",
        r#"<w:vMerge w:val="restart"/><w:tcBorders>"#,
    );
    let second = first
        .replace("restart", "continue")
        .replace("<w:t>X</w:t>", "");
    match render(&two_rows(&first, &second)) {
        Ok(c) => println!("ISO merge {}/{}", c.len(), c[0].row_span),
        Err(e) => println!("ISO merge {:?}", e.kind),
    }
}
