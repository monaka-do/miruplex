//! ISO/IEC 29500-1 §§17.7.5.1–5, 17.18.97, 17.3.2.42, 22.9.2.17.
use super::*;

fn defaults(children: Vec<Node>) -> Node {
    node("w:styles", &[], vec![node("w:docDefaults", &[], children)])
}

#[test]
fn optional_properties_keep_order_and_cardinality() {
    let p = || node("w:pPrDefault", &[], vec![]);
    let r = || node("w:rPrDefault", &[], vec![]);
    for children in [vec![r(), p()], vec![p()], vec![r()], vec![]] {
        let root = defaults(children);
        let styles = Styles::read(&root, None).unwrap();
        assert!(styles.base.origin.is_empty());
    }
    let props = node("w:pPr", &[], vec![val("w:keepNext", "1")]);
    let root = defaults(vec![node("w:pPrDefault", &[], vec![props])]);
    assert!(Styles::read(&root, None).unwrap().base.keep_next);
    let pr = || node("w:pPr", &[], vec![]);
    for children in [
        vec![r(), r()],
        vec![p(), r()],
        vec![node("w:pPrDefault", &[], vec![pr(), pr()])],
        vec![node("w:rPrDefault", &[], vec![pr()])],
        vec![node("w:pPrDefault", &[("w:val", "1")], vec![])],
    ] {
        assert!(Styles::read(&defaults(children), None).is_err());
    }
}

fn inactive(prop: Node, legal: bool) {
    let mut root = sample();
    root.children
        .push(style("unused", vec![node("w:rPr", &[], vec![prop])]));
    let result = Styles::read(&root, None);
    if !legal {
        assert!(result.is_err());
        return;
    }
    let styles = result.unwrap();
    let mut f = styles.base.clone();
    let chosen = node("w:rPr", &[], vec![val("w:rStyle", "unused")]);
    assert_eq!(
        styles.run(&mut f, Some(&chosen)).unwrap_err().kind,
        Fault::Unsupported
    );
}

#[test]
fn deferred_vertical_position_requires_a_known_value() {
    for v in ["baseline", "superscript", "subscript"] {
        inactive(val("w:vertAlign", v), true);
    }
    inactive(val("w:vertAlign", "super"), false);
    inactive(node("w:vertAlign", &[], vec![]), false);
}

#[test]
fn deferred_dark_color_does_not_authorize_cached_rgb() {
    for (v, legal) in [("dark2", true), ("dark3", false)] {
        inactive(
            node(
                "w:color",
                &[("w:val", "112233"), ("w:themeColor", v)],
                vec![],
            ),
            legal,
        );
    }
}

#[test]
fn missing_parent_does_not_bypass_depth_or_kind_checks() {
    let mut root = node("w:styles", &[], vec![]);
    for i in 1..=25 {
        root.children.push(style(
            &i.to_string(),
            vec![val("w:basedOn", &(i - 1).to_string())],
        ));
        let result = Styles::read(&root, None);
        if i == 25 {
            assert!(matches!(result, Err(e) if e.kind == Fault::Limit));
        } else {
            assert!(result.is_ok());
        }
    }
    let mut root = sample();
    root.children[0].attrs.get_mut("w:type").unwrap().0 = "paragraph".into();
    assert!(Styles::read(&root, None).is_err());
}
