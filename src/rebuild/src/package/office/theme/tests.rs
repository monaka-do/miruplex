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
        part: 1,
        byte: 0,
    }
}
fn val(name: &str, v: &str) -> Node {
    node(name, &[("val", v)], vec![])
}
fn clr(transforms: Vec<Node>) -> Node {
    node("a:schemeClr", &[("val", "phClr")], transforms)
}
fn concrete() -> Node {
    val("a:srgbClr", "002244")
}
fn line(miter: Vec<Node>) -> Node {
    let mut children = vec![
        node("a:solidFill", &[], vec![clr(vec![])]),
        val("a:prstDash", "solid"),
    ];
    children.extend(miter);
    node("a:ln", &[], children)
}

#[test]
fn word_scheme_transforms_repeat_in_source_order() {
    let mixed = clr(vec![
        val("a:lumMod", "110000"),
        val("a:satMod", "150000"),
        val("a:tint", "67000"),
        val("a:shade", "63000"),
        val("a:lumMod", "-20.125%"),
    ]);
    inert(&mixed, true).unwrap();
    assert!(inert(&mixed, false).is_err());
    for v in ["-2147483648", "+2147483647", "110%", "0.0%"] {
        inert(&clr(vec![val("a:lumMod", v)]), true).unwrap();
    }
    for bad in [
        val("a:lumMod", "-2147483649"),
        val("a:lumMod", "2147483648"),
        val("a:lumMod", "1.%"),
        val("a:lumMod", "1.2"),
        val("a:lumMod", "1e3%"),
        val("a:lumMod", "1.2.3%"),
        val("a:lumMod", "+20%"),
        val("a:lumMod", "NaN"),
        val("a:tint", "100001"),
        val("a:shade", "-1"),
        val("a:lumOff", "20000"),
        node("a:lumMod", &[], vec![]),
        node("a:lumMod", &[("val", "1"), ("lim", "1")], vec![]),
        node("a:lumMod", &[("val", "1")], vec![concrete()]),
    ] {
        assert!(inert(&clr(vec![bad]), true).is_err());
    }
    assert!(inert(&node("a:schemeClr", &[], vec![val("a:lumMod", "1")]), true).is_err());
}

#[test]
fn word_only_line_join_and_shadow_alignment() {
    let miter = |v| node("a:miter", &[("lim", v)], vec![]);
    let shadow = |v| node("a:outerShdw", &[("algn", v)], vec![concrete()]);
    for valid in [
        line(vec![miter("800000")]),
        line(vec![miter("90.5%")]),
        line(vec![node("a:miter", &[], vec![])]),
        shadow("ctr"),
    ] {
        inert(&valid, true).unwrap();
        assert!(inert(&valid, false).is_err());
    }
    for invalid in [
        line(vec![miter("-1")]),
        line(vec![miter("-1%")]),
        line(vec![miter("2147483648")]),
        line(vec![miter("1"), miter("1")]),
        line(vec![val("a:lumMod", "1")]),
        line(vec![node("a:miter", &[], vec![concrete()])]),
        shadow("in"),
        node("a:outerShdw", &[("algn", "ctr")], vec![]),
        node("a:outerShdw", &[], vec![concrete(), concrete()]),
        node(
            "a:srgbClr",
            &[("val", "112233")],
            vec![val("a:lumMod", "1")],
        ),
    ] {
        assert!(inert(&invalid, true).is_err());
    }
}

#[test]
fn word_palette_is_not_a_style_matrix() {
    let mut slot = concrete();
    slot.children.push(val("a:lumMod", "110000"));
    let fields = [
        "dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5",
        "accent6", "hlink", "folHlink",
    ];
    let mut slots: Vec<_> = fields
        .into_iter()
        .map(|name| node(&format!("a:{name}"), &[], vec![concrete()]))
        .collect();
    slots[4].children = vec![slot];
    let theme = node(
        "a:theme",
        &[],
        vec![node(
            "a:themeElements",
            &[],
            vec![
                node("a:clrScheme", &[("name", "sample")], slots),
                node("a:fontScheme", &[], vec![]),
                node("a:fmtScheme", &[], vec![]),
            ],
        )],
    );
    let err = check(&theme, true).unwrap_err();
    assert_eq!(err, INVALID);
}
