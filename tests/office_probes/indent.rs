// §2.1.44(a). Inspect one style transition, not the whole paragraph cascade.
#[test]
fn a12_office_indent() {
    let root = node("w:styles", &[], vec![]);
    let styles = Styles::read(&root, None).unwrap();
    let mut fmt = styles.base.clone();
    let props = |key, v| node("w:pPr", &[], vec![node("w:ind", &[(key, v)], vec![])]);
    styles
        .paragraph(&mut fmt, Some(&props("w:firstLine", "240")))
        .unwrap();
    assert_eq!(fmt.indent, 16.);
    // Zero character-units should cancel a previous character-unit value,
    // allowing the existing twip value to be seen.
    let result = ["100", "0"]
        .into_iter()
        .try_for_each(|v| styles.paragraph(&mut fmt, Some(&props("w:firstLineChars", v))));
    match result {
        Ok(()) => println!("OI indent {}px", fmt.indent),
        Err(e) => println!("OI indent {:?}", e.kind),
    }
}

#[test]
fn a12_iso_indent() {
    let root = node("w:styles", &[], vec![]);
    let styles = Styles::read(&root, None).unwrap();
    let mut fmt = styles.base.clone();
    for attrs in [
        vec![("w:right", "300")],
        vec![("w:hanging", "420"), ("w:firstLine", "120")],
    ] {
        let props = node("w:pPr", &[], vec![node("w:ind", &attrs, vec![])]);
        if let Err(e) = styles.paragraph(&mut fmt, Some(&props)) {
            println!("ISO indent {:?}", e.kind);
            return;
        }
    }
    println!("ISO indent {}/{}", fmt.right, fmt.indent);
}
