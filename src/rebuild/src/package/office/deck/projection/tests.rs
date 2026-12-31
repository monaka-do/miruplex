use super::*;

fn node(name: &str, byte: usize, children: Vec<Node>) -> Node {
    Node {
        name: name.into(),
        byte,
        part: 7,
        children,
        attrs: Default::default(),
        text: String::new(),
    }
}
fn shape(byte: usize) -> Node {
    let mut mark = node("a:buChar", byte + 2, vec![]);
    mark.attrs.insert("char".into(), ("•".into(), byte + 3));
    let mut t = node("a:t", byte + 5, vec![]);
    t.text = "same".into();
    node(
        "p:sp",
        byte,
        vec![node(
            "p:txBody",
            byte + 1,
            vec![node(
                "a:p",
                byte + 1,
                vec![
                    node("a:pPr", byte + 1, vec![mark]),
                    node("a:r", byte + 4, vec![t]),
                ],
            )],
        )],
    )
}
fn item(parent: usize, at: usize, text: &str) -> Item {
    let mut it = Item {
        text: text.into(),
        ..Default::default()
    };
    source(&mut it, "element", (7, parent, true));
    source(&mut it, "text", (7, at, true));
    it
}

#[test]
fn parent_ranges() {
    let xml = [shape(10), shape(30)];
    let mut map = Projection::new(&xml, 1);
    map.record(0, 1, 3, Kind::Rows).unwrap();
    map.record(1, 3, 5, Kind::Rows).unwrap();
    let mut items = [
        Item::default(),
        item(10, 13, "•"),
        item(10, 15, "same"),
        item(30, 33, "•"),
        item(30, 35, "same"),
    ];
    assert!(map.check(7, &items).is_ok());
    assert!(map.check(8, &items).is_err());
    assert!(map.check(7, &items[..4]).is_err());
    for (a, b) in [(1, 2), (2, 4), (1, 3)] {
        items.swap(a, b);
        assert!(map.check(7, &items).is_err());
        items.swap(a, b);
    }
    items[2] = item(10, 13, "•");
    assert!(map.check(7, &items).is_err());
    items[2] = item(10, 15, "changed");
    assert!(map.check(7, &items).is_err());
    items[2] = item(10, 15, "same");
    for end in [1, 2, 4, 6] {
        map.groups[0].end = end;
        assert!(map.check(7, &items).is_err());
    }
}

#[test]
fn one_and_many() {
    let mut shape = shape(10);
    let body = &mut shape.children[0];
    body.children[0].children[0].children.clear();
    let mut t = node("a:t", 22, vec![]);
    t.text = "same".into();
    body.children
        .push(node("a:p", 20, vec![node("a:r", 21, vec![t])]));
    let xml = [shape, node("p:sp", 30, vec![])];
    let mut map = Projection::new(&xml, 0);
    map.record(0, 0, 2, Kind::Rows).unwrap();
    map.record(1, 2, 3, Kind::Single).unwrap();
    let mut items = [
        item(10, 15, "same"),
        item(10, 22, "same"),
        item(30, 32, "same"),
    ];
    assert!(map.check(7, &items).is_ok());
    items.swap(0, 1);
    assert!(map.check(7, &items).is_err());
    items[0] = item(10, 15, "same");
    assert!(map.check(7, &items).is_err());
    items[1] = item(10, 22, "same");
    items[2].origin.insert("element".into(), (8, 30, true));
    assert!(map.check(7, &items).is_err());
}

#[test]
fn boundaries_and_failed_reservation() {
    let xml = [node("p:sp", 30, vec![])];
    let mut map = Projection::new(&xml, 4095);
    assert_eq!(map.reserve(usize::MAX), Err(LIMIT));
    assert!(map.groups.is_empty());
    assert_eq!(map.groups.capacity(), 0);
    assert_eq!(map.record(0, 4095, 4097, Kind::Single), Err(LIMIT));
    assert!(map.record(0, 4095, 4095, Kind::Single).is_err());
    assert!(map.record(0, 4094, 4096, Kind::Single).is_err());
    assert!(map.record(1, 4095, 4096, Kind::Single).is_err());
    assert!(map.groups.is_empty());
    map.record(0, 4095, 4096, Kind::Single).unwrap();
    assert_eq!(map.next(), 4096);
    println!(
        "group={} projection={} capacity={}",
        std::mem::size_of::<Group>(),
        std::mem::size_of::<Projection>(),
        map.groups.capacity()
    );
}

#[test]
fn skipped_and_unrelated_items() {
    let xml = [
        node("p:sp", 10, vec![]),
        node("p:pic", 20, vec![]),
        node("p:sp", 30, vec![]),
    ];
    let mut map = Projection::new(&xml, 0);
    map.record(1, 0, 1, Kind::Other).unwrap();
    let ptr = map.groups.as_ptr();
    map.record(2, 1, 2, Kind::Single).unwrap();
    assert_eq!(ptr, map.groups.as_ptr());
    let items = [Item::default(), item(30, 31, "title")];
    assert!(map.check(7, &items).is_ok());
    map.groups[1].index = 0;
    assert!(map.check(7, &items).is_err());
    map.groups[1].index = 2;
    map.groups[1].kind = Kind::Other;
    assert!(map.check(7, &items).is_err());
}

#[test]
fn same_text_different_run_sources() {
    let mut body = node("p:txBody", 1, vec![node("a:p", 2, vec![])]);
    let mut row = item(0, 4, "甲甲甲");
    for (i, at) in [4, 6, 8].into_iter().enumerate() {
        let mut t = node("a:t", at, vec![]);
        t.text = "甲".into();
        source(&mut row, &format!("text{i}"), element(&t));
        body.children[0].children.push(node("a:r", at - 1, vec![t]));
        row.runs.push(TextRun {
            end: i + 1,
            px: 12.,
            bold: false,
            italic: false,
            ink: "000000".into(),
            underline: "none",
        });
    }
    let valid = |r: &Item| check_rows(&body, std::slice::from_ref(r)).is_ok();
    assert!(valid(&row));
    source(&mut row, "text1", (7, 8, true));
    source(&mut row, "text2", (7, 6, true));
    assert!(!valid(&row));
    source(&mut row, "text1", (7, 6, true));
    row.origin.remove("text2");
    assert!(!valid(&row));
    source(&mut row, "text2", (7, 8, true));
    row.runs[1].end = 3;
    assert!(!valid(&row));
    row.runs[1].end = 2;
    row.runs.pop();
    assert!(!valid(&row));
}

#[test]
fn final_text_layers_rebind_every_parent() {
    let xml = [shape(10), shape(30)];
    let mut rows = [
        item(10, 13, "•"),
        item(10, 15, "same"),
        item(30, 33, "•"),
        item(30, 35, "same"),
    ];
    check_text_layers(&xml, &rows).unwrap();
    assert!(check_text_layers(&xml, &rows[2..]).is_err());
    assert!(check_text_layers(&xml[..1], &rows).is_err());
    assert!(check_text_layers(&xml, &rows[1..]).is_err());
    for (a, b) in [(0, 1), (1, 3), (0, 2)] {
        rows.swap(a, b);
        assert!(check_text_layers(&xml, &rows).is_err());
        rows.swap(a, b);
    }
    rows[1] = item(10, 13, "•");
    assert!(check_text_layers(&xml, &rows).is_err());
    rows[1] = item(10, 15, "same");
    rows[1].fill = Some("FFFFFF".into());
    assert!(check_text_layers(&xml, &rows).is_err());
}

#[test]
fn text_layer_marker_cannot_carry_runs() {
    let xml = [shape(10)];
    let mut rows = [item(10, 13, "•"), item(10, 15, "same")];
    rows[0].runs.push(TextRun {
        end: 1,
        px: 12.,
        bold: false,
        italic: false,
        ink: "000000".into(),
        underline: "none",
    });
    assert!(check_text_layers(&xml, &rows).is_err());
}

// The logical text frame survives paragraph expansion. No rect is needed
// to detect a row that escaped its own parent (including a hanging marker).
#[test]
fn mixed_rebinds_the_whole_range_inside_the_original_frame() {
    let mut sp = shape(10);
    let mut off = node("a:off", 30, vec![]);
    let mut ext = node("a:ext", 31, vec![]);
    for key in ["x", "y"] {
        off.attrs.insert(key.into(), ("95250".into(), 30));
    }
    for key in ["cx", "cy"] {
        ext.attrs.insert(key.into(), ("952500".into(), 31));
    }
    sp.children
        .push(node("p:spPr", 28, vec![node("a:xfrm", 29, vec![off, ext])]));
    let xml = [sp];
    let mut rows = [item(10, 13, "•"), item(10, 15, "same")];
    rows[0].rect = [10., 40., 20., 30.];
    rows[1].rect = [30., 40., 80., 30.];
    check_mixed_layers(&xml, &rows).unwrap();
    rows[0].rect[0] = 9.;
    assert_eq!(check_mixed_layers(&xml, &rows), Err(UNSUPPORTED));
    rows[0].rect[0] = 10.;
    rows[1].rect[2] = 81.;
    assert_eq!(check_mixed_layers(&xml, &rows), Err(UNSUPPORTED));
    rows[1].rect[2] = 80.;
    rows.swap(0, 1);
    assert!(check_mixed_layers(&xml, &rows).is_err());
    rows.swap(0, 1);
    assert!(check_mixed_layers(&xml, &rows[..1]).is_err());
    assert!(check_mixed_layers(&[], &rows).is_err());
    source(&mut rows[1], "element", (8, 10, true));
    assert!(check_mixed_layers(&xml, &rows).is_err());
}

#[test]
fn mixed_contact_crossing_and_clipping() {
    let frame = [80., 60., 600., 180.];
    assert!(!intersects(frame, [680., 0., 200., 400.]));
    assert!(intersects(frame, [679., 0., 200., 400.]));
    assert!(contains([0., 0., 680., 240.], frame));
    assert!(!contains([0., 0., 679., 240.], frame));
    assert!(!contains([0., 0., 960., 540.], [-1., 0., 100., 100.]));
}
