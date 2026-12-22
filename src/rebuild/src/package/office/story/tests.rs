use super::*;

fn node(name: &str, attrs: &[(&str, &str)], children: Vec<Node>) -> Node {
    Node {
        name: name.into(),
        attrs: attrs
            .iter()
            .map(|&(k, v)| (k.into(), (v.into(), 8)))
            .collect(),
        children,
        text: String::new(),
        part: 3,
        byte: 6,
    }
}
fn val(name: &str, v: &str) -> Node {
    node(name, &[("w:val", v)], vec![])
}
fn style(id: &str, children: Vec<Node>) -> Node {
    node(
        "w:style",
        &[("w:type", "character"), ("w:styleId", id)],
        children,
    )
}
fn sample() -> Node {
    node(
        "w:styles",
        &[],
        vec![
            style(
                "secret",
                vec![node(
                    "w:rPr",
                    &[],
                    vec![
                        node("w:vanish", &[], vec![]),
                        val("w:color", "aaccee"),
                        val("w:sz", "24"),
                    ],
                )],
            ),
            style("derived", vec![val("w:basedOn", "secret")]),
        ],
    )
}
fn run(text: &str, reveal: bool) -> Node {
    let mut props = vec![val("w:rStyle", "derived")];
    if reveal {
        props.extend([val("w:vanish", "off"), val("w:color", "123456")]);
    }
    let mut t = node("w:t", &[("xml:space", "preserve")], vec![]);
    t.text = text.into();
    node("w:r", &[], vec![node("w:rPr", &[], props), t])
}
fn paragraph(p: &Node) -> Checked<Paragraph> {
    let doc = Input {
        trial_safe: false,
        profile: Profile::Transitional,
        main: "main".into(),
        roots: BTreeMap::new(),
        links: BTreeMap::new(),
        types: BTreeMap::new(),
    };
    let root = sample();
    let styles = Styles::read(&root, None)?;
    let mut owner = Owner {
        doc: &doc,
        path: &doc.main,
        styles: &styles,
        ids: &mut DrawingIds::default(),
        images: BTreeSet::new(),
    };
    owner.paragraph(p, styles.base.clone())
}

#[test]
fn inherited_vanish_and_direct_override_are_run_scoped() {
    let p = node(
        "w:p",
        &[],
        vec![
            run("hidden", false),
            run(" visible ", true),
            run("hidden", false),
        ],
    );
    let item = paragraph(&p).unwrap().item();
    assert_eq!(item.text, " visible ");
    assert_eq!(item.px, 16.);
    assert_eq!(item.ink, "123456");
    assert!(!item.origin.contains_key("run0.1"));
    assert!(item.origin.contains_key("run1.1"));
}
#[test]
fn never_flatten_deleted_or_unvalidated_hidden_content() {
    for n in [
        node("w:del", &[], vec![run("deleted", true)]),
        node("w:fldSimple", &[], vec![run("result", true)]),
    ] {
        assert!(paragraph(&node("w:p", &[], vec![n])).is_err());
    }
    let mut invalid = run("hidden", false);
    invalid.children.push(node("w:drawing", &[], vec![]));
    assert!(paragraph(&node("w:p", &[], vec![invalid])).is_err());
}
// ISO/IEC 29500-1 §17.7.4.3: only an unresolved basedOn is ignored.
// An explicit reference to a missing run style must still fail closed.
#[test]
fn a9_orphan_is_root_and_preserves_local_properties() {
    let mut root = sample();
    root.children[0]
        .children
        .insert(0, val("w:basedOn", "absent"));
    let styles = Styles::read(&root, None).unwrap();
    let mut f = styles.base.clone();
    let run = |id| node("w:rPr", &[], vec![val("w:rStyle", id)]);
    styles.run(&mut f, Some(&run("derived"))).unwrap();
    assert!(f.hidden);
    assert_eq!(f.ink, "AACCEE");
    assert!(styles.run(&mut f, Some(&run("absent"))).is_err());
}

#[test]
fn malformed_style_graph_stops_even_before_projection() {
    let mut s = sample();
    s.children[0]
        .children
        .insert(0, val("w:basedOn", "derived"));
    assert!(Styles::read(&s, None).is_err());
    for bad in [
        style("secret", vec![]),
        style(
            "bad",
            vec![node("w:rPr", &[], vec![val("w:vanish", "maybe")])],
        ),
    ] {
        let mut s = sample();
        s.children.push(bad);
        assert!(Styles::read(&s, None).is_err());
    }
}
#[test]
fn only_explicit_standalone_page_break_can_split_pages() {
    let mut p = node(
        "w:p",
        &[],
        vec![node(
            "w:r",
            &[],
            vec![node("w:br", &[("w:type", "page")], vec![])],
        )],
    );
    assert!(paragraph(&p).unwrap().break_only);
    p.children.push(run("after", true));
    assert!(paragraph(&p).is_err());
}

#[test]
fn toggles_resolve_once_per_style_level() {
    for (parent, child, default, paragraph_hidden, direct, expected) in [
        ("1", Some("1"), false, false, None, true),
        ("1", Some("0"), false, false, None, false),
        ("1", None, false, false, None, true),
        ("0", Some("1"), false, false, None, true),
        ("1", None, false, true, None, false),
        ("0", Some("1"), true, false, None, true),
        ("0", Some("1"), true, false, Some("0"), false),
    ] {
        let mut root = sample();
        root.children[0].children[0].children[0] = val("w:vanish", parent);
        if let Some(v) = child {
            root.children[1]
                .children
                .push(node("w:rPr", &[], vec![val("w:vanish", v)]));
        }
        if default {
            root.children.insert(
                0,
                node(
                    "w:docDefaults",
                    &[],
                    vec![
                        node(
                            "w:rPrDefault",
                            &[],
                            vec![node("w:rPr", &[], vec![val("w:vanish", "1")])],
                        ),
                        node("w:pPrDefault", &[], vec![node("w:pPr", &[], vec![])]),
                    ],
                ),
            );
        }
        if paragraph_hidden {
            root.children.push(node(
                "w:style",
                &[
                    ("w:styleId", "defaultP"),
                    ("w:type", "paragraph"),
                    ("w:default", "1"),
                ],
                vec![node("w:rPr", &[], vec![val("w:vanish", "1")])],
            ));
        }
        let styles = Styles::read(&root, None).unwrap();
        let mut fmt = styles.base.clone();
        styles.paragraph(&mut fmt, None).unwrap();
        let mut props = vec![val("w:rStyle", "derived")];
        if let Some(v) = direct {
            props.push(val("w:vanish", v));
        }
        styles
            .run(&mut fmt, Some(&node("w:rPr", &[], props)))
            .unwrap();
        assert_eq!(fmt.hidden, expected);
    }
}

#[test]
fn first_line_and_auto_pitch_survive_placement() {
    let p = || {
        paragraph(&node(
            "w:p",
            &[],
            vec![
                node(
                    "w:pPr",
                    &[],
                    vec![
                        node(
                            "w:spacing",
                            &[("w:line", "300"), ("w:lineRule", "auto")],
                            vec![],
                        ),
                        node("w:ind", &[("w:firstLine", "320")], vec![]),
                    ],
                ),
                run("続きは本文左端へ", true),
            ],
        ))
        .unwrap()
    };
    let pages = place(Story {
        part: 3,
        section: Section {
            size: [816., 1056.],
            left: 120.,
            right: 120.,
            top: 96.,
            bottom: 96.,
            head: 32.,
            foot: 32.,
        },
        header: Some(p()),
        footer: Some(p()),
        pages: vec![
            vec![Block::Para(Box::new(p()))],
            vec![Block::Para(Box::new(p()))],
        ],
    })
    .unwrap();
    assert_eq!(pages.len(), 2);
    for page in pages {
        let [head, body, foot] = page.items.as_slice() else {
            panic!("unexpected paragraph count")
        };
        assert_eq!(head.wire(true, None)["flow"], json!([0, 0., 960.]));
        assert_eq!(foot.wire(true, None)["flow"], json!([3, 0., 960.]));
        assert_eq!(body.wire(true, None)["flow"], json!([1, 320. / 15., 960.]));
        for margin in [head, foot] {
            assert_eq!(
                margin.wire(true, None)["paging"],
                json!([96., 0, 0., 0., 0, 0.])
            );
        }
        assert_eq!(
            body.wire(true, None)["paging"],
            json!([96., 1, 96., 25., 1, 0.])
        );
        assert!(body.wire(false, None).get("flow").is_none());
        assert!(body.wire(false, None).get("paging").is_none());
        assert_eq!(body.line, 0.);
        // First line starts inside the full text interval. Subsequent ones
        // regain its width. Font 16 x nominal 1.25 x auto 300/240 = 25px.
        assert_eq!(body.rect, [120. + 320. / 15., 96., 576. - 320. / 15., 25.]);
        assert_eq!(head.rect[1], 32.);
        assert_eq!(foot.rect[1], 999.);
        for item in &page.items {
            item.flow.unwrap().check(item, 1056.).unwrap();
        }
    }
}

#[test]
fn flow_cannot_expand_into_margins_or_lose_a_cell_boundary() {
    let mut item = Item {
        rect: [12., 48., 100., 20.],
        text: "本文".into(),
        ..Item::default()
    };
    let flow = Flow {
        region: Region::Paragraph { first_line: 12. },
        limit: 68.,
        paging: Paging {
            top: 48.,
            block: 1,
            y: 48.,
            height: 20.,
            ..Paging::default()
        },
    };
    assert!(flow.check(&item, 96.).is_ok());
    for limit in [0., 67., 97., f64::NAN] {
        assert!(Flow { limit, ..flow }.check(&item, 96.).is_err());
    }
    for first_line in [-1., 12.1, f64::NAN] {
        assert!(Flow {
            region: Region::Paragraph { first_line },
            ..flow
        }
        .check(&item, 96.)
        .is_err());
    }
    assert!(Flow {
        region: Region::Footer,
        ..flow
    }
    .check(&item, 96.)
    .is_err());
    item.row = 1;
    assert!(flow.check(&item, 96.).is_err());
    let cell = Flow {
        region: Region::FixedBody,
        ..flow
    };
    cell.check(&item, 96.).unwrap();
    assert_eq!(cell.wire(), json!([2, 0., 68.]));
}

#[test]
fn pagination_inherits_only_paragraph_properties_and_explicit_false_wins() {
    let mut root = sample();
    let props = |items| node("w:pPr", &[], items);
    let pstyle = |id, items| {
        node(
            "w:style",
            &[("w:type", "paragraph"), ("w:styleId", id)],
            items,
        )
    };
    let unused = || {
        props(vec![
            val("w:keepNext", "off"),
            val("w:keepLines", "on"),
            val("w:widowControl", "off"),
        ])
    };
    // The existing closed style grammar rejects pPr on a character style.
    let mut bad = sample();
    bad.children[0].children.insert(0, unused());
    assert!(Styles::read(&bad, None).is_err());
    root.children.push(pstyle("unused", vec![unused()]));
    root.children.insert(
        0,
        node(
            "w:docDefaults",
            &[],
            vec![
                node("w:rPrDefault", &[], vec![node("w:rPr", &[], vec![])]),
                node(
                    "w:pPrDefault",
                    &[],
                    vec![props(vec![val("w:widowControl", "off")])],
                ),
            ],
        ),
    );
    root.children.push(pstyle(
        "p",
        vec![props(vec![
            node("w:keepNext", &[], vec![]),
            val("w:keepLines", "1"),
        ])],
    ));
    root.children.push(pstyle(
        "child",
        vec![
            val("w:basedOn", "p"),
            props(vec![
                val("w:keepNext", "true"),
                node("w:widowControl", &[], vec![]),
            ]),
        ],
    ));
    let styles = Styles::read(&root, None).unwrap();
    let mut f = styles.base.clone();
    assert!(!f.widow_control && !f.keep_lines && !f.keep_next);
    styles
        .paragraph(
            &mut f,
            Some(&props(vec![
                val("w:pStyle", "child"),
                val("w:keepLines", "false"),
            ])),
        )
        .unwrap();
    assert!(f.widow_control && !f.keep_lines && f.keep_next);
    styles
        .run(
            &mut f,
            Some(&node("w:rPr", &[], vec![val("w:rStyle", "derived")])),
        )
        .unwrap();
    // A non-selected paragraph style does not participate. The run inherits
    // visibility from its character style, retaining the paragraph switches.
    assert!(f.hidden && f.widow_control && !f.keep_lines && f.keep_next);
    for name in ["widowControl", "keepLines", "keepNext"] {
        assert!(f.origin.contains_key(name));
    }
    for bad in [
        vec![val("w:widowControl", "maybe")],
        vec![val("w:keepNext", "on"), val("w:keepNext", "off")],
        vec![val("w:widowControl", "1"), val("w:pageBreakBefore", "1")],
    ] {
        assert!(styles.paragraph(&mut f, Some(&props(bad))).is_err());
    }
}

#[test]
fn virtual_body_is_bounded_and_restarts_after_explicit_breaks() {
    let make = |count: usize| {
        let mut blocks = Vec::new();
        for index in 0..count {
            let mut p = paragraph(&node("w:p", &[], vec![run("word", true)])).unwrap();
            if index == 1 {
                p.format.keep_next = true;
                p.format.keep_lines = true;
                p.format.widow_control = false;
                p.format.before = 5.;
                p.format.after = 9.;
            }
            blocks.push(Block::Para(Box::new(p)));
        }
        blocks
    };
    let story = |n| Story {
        part: 3,
        section: Section {
            size: [192., 100.],
            left: 20.,
            right: 20.,
            top: 10.,
            bottom: 10.,
            head: 0.,
            foot: 0.,
        },
        header: None,
        footer: None,
        pages: vec![make(n), make(1)],
    };
    let pages = place(story(5)).unwrap();
    let items = &pages[0].items;
    check_page(items, 100.).unwrap();
    assert_eq!(
        items[1].wire(true, None)["paging"],
        json!([10., 2, 35., 20., 6, 5.])
    );
    assert_eq!(items[2].rect[1], 64.);
    assert_eq!(items[4].rect[1], 104.);
    assert_eq!(
        pages[1].items[0].wire(true, None)["paging"],
        json!([10., 1, 10., 20., 1, 0.])
    );
    let mut too_tall = story(1);
    too_tall.section.bottom = 71.;
    assert_eq!(place(too_tall).unwrap_err(), UNSUPPORTED);
    assert_eq!(place(story(319)).unwrap_err(), LIMIT);
}

#[test]
fn reject_ambiguous_or_unbounded_virtual_blocks() {
    let item = |block, y| Item {
        text: "x".into(),
        rect: [20., y, 10., 20.],
        flow: Some(Flow {
            region: Region::Paragraph { first_line: 0. },
            limit: 90.,
            paging: Paging {
                top: 10.,
                block,
                y,
                height: 20.,
                flags: 1,
                before: 0.,
            },
        }),
        ..Item::default()
    };
    check_page(&[item(2, 10.), item(4, 6380.)], 100.).unwrap();
    for bad in [
        item(0, 10.),
        item(1, 9.),
        item(2, 6380. + 1. / 15.),
        item(4097, 20.),
    ] {
        assert!(check_page(&[bad], 100.).is_err());
    }
    for bad in [item(2, 10.), item(2, 30.), item(1, 30.), item(3, 29.)] {
        assert!(check_page(&[item(2, 10.), bad], 100.).is_err());
    }
    let mut group = [item(1, 10.), item(1, 10.)];
    for cell in &mut group {
        let flow = cell.flow.as_mut().unwrap();
        flow.region = Region::FixedBody;
        flow.paging.flags = 0;
        cell.row = 1;
    }
    check_page(&group, 100.).unwrap();
    group[0].flow.as_mut().unwrap().paging.height = 22.;
    assert!(check_page(&group, 100.).is_err());
}

#[path = "a9_styles.rs"]
mod a9_styles;

#[test]
fn a9_page_defaults() {
    // §§17.6.12–13. Empty numbering has no restart/format override.
    let section = |orientation: &str, page: Node| {
        node(
            "w:sectPr",
            &[],
            vec![
                node(
                    "w:pgSz",
                    &[
                        ("w:w", "11906"),
                        ("w:h", "16838"),
                        ("w:orient", orientation),
                    ],
                    vec![],
                ),
                node(
                    "w:pgMar",
                    &[
                        ("w:top", "720"),
                        ("w:bottom", "720"),
                        ("w:left", "720"),
                        ("w:right", "720"),
                        ("w:header", "360"),
                        ("w:footer", "360"),
                        ("w:gutter", "0"),
                    ],
                    vec![],
                ),
                page,
            ],
        )
    };
    let empty = || node("w:pgNumType", &[], vec![]);
    let page = Section::read(&section("portrait", empty())).unwrap();
    assert_eq!(page.size, [11906.0 / 15.0, 16838.0 / 15.0]);
    for orient in ["landscape", "other"] {
        assert!(Section::read(&section(orient, empty())).is_err());
    }
    let numbered = node("w:pgNumType", &[("w:start", "2")], vec![]);
    assert!(Section::read(&section("portrait", numbered)).is_err());
    let mut duplicate = section("portrait", empty());
    duplicate.children.push(empty());
    assert!(Section::read(&duplicate).is_err());
}

#[test]
fn a10_indent_inheritance() {
    let root = node("w:styles", &[], vec![]);
    let styles = Styles::read(&root, None).unwrap();
    let mut fmt = styles.base.clone();
    let props = |a: &[(&str, &str)]| node("w:pPr", &[], vec![node("w:ind", a, vec![])]);
    styles
        .paragraph(&mut fmt, Some(&props(&[("w:left", "4800")])))
        .unwrap();
    assert_eq!(fmt.indent, 0.);
    styles
        .paragraph(&mut fmt, Some(&props(&[("w:firstLine", "240")])))
        .unwrap();
    styles
        .paragraph(&mut fmt, Some(&props(&[("w:right", "300")])))
        .unwrap();
    assert_eq!((fmt.left, fmt.right, fmt.indent), (320., 20., 16.));
    styles
        .paragraph(
            &mut fmt,
            Some(&props(&[
                ("w:left", "420"),
                ("w:hanging", "420"),
                ("w:firstLine", "120"),
            ])),
        )
        .unwrap();
    assert_eq!((fmt.left, fmt.right, fmt.indent), (28., 20., -28.));
}

#[test]
fn a10_indent_invalid() {
    let root = node("w:styles", &[], vec![]);
    let styles = Styles::read(&root, None).unwrap();
    let negative = node(
        "w:pPr",
        &[],
        vec![node("w:ind", &[("w:left", "-120")], vec![])],
    );
    let mut fmt = styles.base.clone();
    assert_eq!(
        styles
            .paragraph(&mut fmt, Some(&negative))
            .unwrap_err()
            .kind,
        Fault::Unsupported
    );
    for pair in [
        ("w:hanging", "-1"),
        ("w:left", "NaN"),
        ("w:firstLine", "1.2"),
        ("w:leftChars", "20"),
        ("w:right", "4294967296"),
    ] {
        let mut fmt = styles.base.clone();
        let p = node("w:pPr", &[], vec![node("w:ind", &[pair], vec![])]);
        assert!(styles.paragraph(&mut fmt, Some(&p)).is_err());
    }
}
