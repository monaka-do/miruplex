//! Word non-display parts. The graph has already checked owners and types.
use super::*;

pub(super) fn validate(
    ty: &str,
    part: &mut xml::Part<'_>,
    profile: Profile,
    left: &mut usize,
) -> Checked<bool> {
    match ty.strip_prefix(MIME) {
        // §15.2.12.3, CT_Properties: zero properties. No arbitrary children,
        // text, or attributes enter the model or the alternate read path.
        Some("custom-properties+xml") => {
            require(profile == Profile::Transitional)?;
            let mut tags = Tags::root(
                part,
                "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties",
                "Properties",
            )?;
            tags.end()?;
            *left = left.checked_sub(1).ok_or(LIMIT)?;
        }
        Some(kind @ ("wordprocessingml.footnotes+xml" | "wordprocessingml.endnotes+xml")) => {
            require(profile == Profile::Transitional)?;
            crate::mce::unused_ignorable(
                part,
                &[
                    "http://schemas.microsoft.com/office/word/2010/wordml",
                    "http://schemas.microsoft.com/office/word/2012/wordml",
                    "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing",
                ],
            )?;
            // This subset does not consume alternate branches in private parts.
            if part.events().iter().any(
                |e| matches!(e, Event::Start(s) if s.name.uri.as_deref() != Some(uri(profile,"w"))),
            ) {
                return Err(UNSUPPORTED);
            }
            let root = node(profile, part.part_id, crate::mce::select(part, &[])?, left)?;
            separators(&root, kind == "wordprocessingml.footnotes+xml")?;
        }
        _ => return Ok(false),
    }
    Ok(true)
}

// §§17.11, 11.3.4, 11.3.7. Do not admit normal notes, arbitrary runs or
// relationships. The main story still rejects all actual note references.
fn separators(root: &Node, foot: bool) -> Checked<()> {
    let (plural, singular, reference) = if foot {
        ("w:footnotes", "w:footnote", "w:footnoteRef")
    } else {
        ("w:endnotes", "w:endnote", "w:endnoteRef")
    };
    root.check(plural, &[])?;
    let mut ids = BTreeSet::new();
    let mut kinds = BTreeSet::new();
    for note in &root.children {
        note.check(singular, &["w:id", "w:type"])?;
        let id = note.get("w:id")?.parse::<i32>().map_err(|_| INVALID)?;
        let kind = note.attr("w:type").unwrap_or("normal");
        let marker = match kind {
            "separator" => "w:separator",
            "continuationSeparator" => "w:continuationSeparator",
            _ => return Err(UNSUPPORTED),
        };
        require(ids.insert(id) && kinds.insert(kind))?;
        order(note, "w:p")?;
        let p = note.one("w:p")?;
        p.check("w:p", &[])?;
        order(p, "w:pPr? w:r+")?;
        if let Some(pr) = p.child("w:pPr") {
            pr.check("w:pPr", &[])?;
            order(pr, "w:spacing")?;
            let spacing = pr.one("w:spacing")?;
            spacing.leaf("w:spacing", &["w:after", "w:line", "w:lineRule"])?;
            if spacing.attr("w:after") != Some("0")
                || spacing.attr("w:line") != Some("240")
                || spacing.attr("w:lineRule") != Some("auto")
            {
                return Err(UNSUPPORTED);
            }
        }
        let mut runs = p.children.iter().filter(|r| r.name == "w:r");
        let last = runs.next_back().ok_or(INVALID)?;
        last.check("w:r", &[])?;
        order(last, marker)?;
        last.one(marker)?.leaf(marker, &[])?;
        if let Some(r) = runs.next() {
            require(runs.next().is_none())?;
            r.check("w:r", &[])?;
            order(r, &format!("w:rPr? {reference}"))?;
            r.one(reference)?.leaf(reference, &[])?;
            if let Some(pr) = r.child("w:rPr") {
                pr.check("w:rPr", &[])?;
                order(pr, "w:rStyle")?;
                let style = pr.one("w:rStyle")?;
                style.leaf("w:rStyle", &["w:val"])?;
                require(!style.get("w:val")?.is_empty())?;
            }
        }
    }
    Ok(())
}
