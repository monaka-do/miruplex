//! CT-357. One unwrapped run per paragraph, explicit hanging bullets only.
use super::*;
mod foreground;

pub(super) fn explicit(p: &Node) -> bool {
    p.child("a:spcAft").is_some() || p.child("a:buSzPct").is_some()
}

// CT_TextBulletSizePercent takes ST_TextBulletSizePercent, not the
// union ST_TextBulletSize. Never silently convert a decimal extension.
pub(super) fn bullet_size(n: &Node) -> Checked<()> {
    n.check("a:buSzPct", &["val"])?;
    order(n, "")?;
    let value = n.get("val")?;
    let Some(digits) = value.strip_suffix('%') else {
        return Err(n.err(Fault::Unsupported));
    };
    if !digits.bytes().all(|c| c.is_ascii_digit()) {
        return Err(n.mismatch(Mismatch::Type));
    }
    match digits.trim_start_matches('0').parse::<u16>() {
        Ok(100) => Ok(()),
        Ok(25..=400) => Err(n.err(Fault::Unsupported)),
        _ => Err(n.mismatch(Mismatch::Type)),
    }
}

pub(super) fn list(sp: &Node, palette: &Palette) -> Checked<Option<Vec<Item>>> {
    project(sp, Some(palette))
}

// A compatibility preflight checks the same geometry and direct formatting
// without projecting anything. The reader still resolves the actual palette.
pub(super) fn project(sp: &Node, palette: Option<&Palette>) -> Checked<Option<Vec<Item>>> {
    let Some(body) = sp.child("p:txBody") else {
        return Ok(None);
    };
    if body.children.iter().filter(|p| p.name == "a:p").count() > 1
        && body.children.iter().any(|p| {
            p.child("a:pPr")
                .is_some_and(|p| p.child("a:buNone").is_some())
        })
        && flag(sp.one("p:nvSpPr")?.one("p:cNvSpPr")?, "txBox", false)?
    {
        return foreground::rows(sp, body, palette).map(Some);
    }
    if !body
        .children
        .iter()
        .any(|p| p.child("a:pPr").is_some_and(explicit))
    {
        return Ok(None);
    }
    if placeholder(sp)?.is_some()
        || sp.child("p:style").is_some()
        || !flag(sp.one("p:nvSpPr")?.one("p:cNvSpPr")?, "txBox", false)?
    {
        return Err(sp.err(Fault::Unsupported));
    }
    let props = sp.one("p:spPr")?;
    order(props, "a:xfrm a:prstGeom a:noFill a:ln?")?;
    let tr = props.one("a:xfrm")?;
    tr.check("a:xfrm", &[])?;
    order(tr, "a:off a:ext")?;
    let off = tr.one("a:off")?;
    let ext = tr.one("a:ext")?;
    let x = coordinate(off, "x")? / EMU;
    let y = coordinate(off, "y")? / EMU;
    let width = num(ext, "cx")? as f64 / EMU;
    let height = num(ext, "cy")? as f64 / EMU;
    let frame = body.one("a:bodyPr")?;
    frame.leaf("a:bodyPr", &["wrap", "rtlCol", "anchor"])?;
    if frame.attr("wrap") != Some("square")
        || frame.attr("anchor") != Some("ctr")
        || flag(frame, "rtlCol", false)?
    {
        return Err(frame.err(Fault::Unsupported));
    }
    order(body.one("a:lstStyle")?, "")?;
    // The source has four rows. Bound expansion before allocating items.
    let paragraphs = &body.children[2..];
    if !(1..=4).contains(&paragraphs.len()) {
        return Err(body.err(Fault::Unsupported));
    }
    // §21.1.2.1.1. Default horizontal inset 91440 EMU, vertical 45720.
    let mut rows = Vec::with_capacity(2 * paragraphs.len());
    let mut used = 0.;
    for (i, para) in paragraphs.iter().enumerate() {
        order(para, "a:pPr a:r a:endParaRPr?")?;
        let p = para.one("a:pPr")?;
        if !explicit(p)
            || p.attr("lvl").is_some() && num(p, "lvl")? > 1
            || p.attr("marL").is_none()
            || p.attr("indent").is_none()
        {
            return Err(p.err(Fault::Unsupported));
        }
        let bullet = p.one("a:buChar")?;
        let points = p.one("a:spcAft")?.one("a:spcPts")?;
        let text = para.one("a:r")?;
        let t = text.one("a:t")?;
        let r = text
            .child("a:rPr")
            .ok_or_else(|| text.err(Fault::Unsupported))?;
        r.check("a:rPr", &["lang", "dirty", "sz"])?;
        order(r, "a:solidFill")?;
        if bullet.get("char")? != "•" || t.text.trim().is_empty() || r.attr("sz").is_none() {
            return Err(para.err(Fault::Unsupported));
        }
        let px = num(r, "sz")? as f64 / 75.;
        let line = px * 1.25;
        let offset = num(p, "marL")? as f64 / EMU;
        let hanging = -(num(p, "indent")? as f64) / EMU;
        let available = width - 19.2 - offset;
        if hanging < px
            || hanging > offset
            || px > 512.
            || px * t.text.chars().count() as f64 > available
        {
            return Err(p.err(Fault::Unsupported));
        }
        for (value, left, w, origin) in [
            ("•", offset - hanging, hanging, bullet.origin("char")),
            (t.text.as_str(), offset, available, element(t)),
        ] {
            let mut item = Item {
                rect: [x + 9.6 + left, used, w, line],
                text: value.to_string(),
                px,
                insets: Some([0.; 4]),
                ..Item::default()
            };
            source(&mut item, "element", element(sp));
            source(&mut item, "off", element(off));
            source(&mut item, "ext", element(ext));
            source(
                &mut item,
                "geometry",
                props.one("a:prstGeom")?.origin("prst"),
            );
            source(&mut item, "anchor", frame.origin("anchor"));
            source(&mut item, "text", origin);
            source(&mut item, "size", r.origin("sz"));
            source(&mut item, "level", p.origin("lvl"));
            source(&mut item, "marL", p.origin("marL"));
            source(&mut item, "indent", p.origin("indent"));
            source(&mut item, "bulletSize", p.one("a:buSzPct")?.origin("val"));
            source(&mut item, "after", points.origin("val"));
            if let Some(palette) = palette {
                item.ink = palette.resolve(r.one("a:solidFill")?, &mut item, "ink")?;
            }
            rows.push(item);
        }
        used += line;
        if i + 1 < paragraphs.len() {
            used += num(points, "val")? as f64 / 75.;
        }
    }
    if used > height - 9.6 + 1e-7 {
        return Err(body.err(Fault::Unsupported));
    }
    for row in &mut rows {
        row.rect[1] += y + (height - used) / 2.;
        preset::text_box(row, props, frame)?;
    }
    Ok(Some(rows))
}

pub(in super::super) const RULE: &str = "P-BULLET-SIZE-01/1.0";

fn tree_mut(root: &mut Node) -> Option<&mut Node> {
    root.children
        .iter_mut()
        .find(|c| c.name == "p:cSld")?
        .children
        .iter_mut()
        .find(|c| c.name == "p:spTree")
}

// Only direct paragraph properties of slide shapes. Do not traverse
// arbitrary descendants, templates, private text or embedded objects.
fn sizes(sp: &mut Node) -> impl Iterator<Item = &mut Node> {
    sp.children
        .iter_mut()
        .filter(|c| c.name == "p:txBody")
        .flat_map(|b| b.children.iter_mut().filter(|c| c.name == "a:p"))
        .flat_map(|p| p.children.iter_mut().filter(|c| c.name == "a:pPr"))
        .flat_map(|p| p.children.iter_mut().filter(|c| c.name == "a:buSzPct"))
}

fn eligible(sp: &Node) -> Checked<bool> {
    if sp.name != "p:sp" {
        return Ok(false);
    }
    let nv = sp.one("p:nvSpPr")?;
    Ok(!flag(nv.one("p:cNvPr")?, "hidden", false)?
        && flag(nv.one("p:cNvSpPr")?, "txBox", false)?
        && placeholder(sp)?.is_none())
}

fn repair_slide(root: &mut Node, changes: &mut Vec<(u64, usize)>) -> Option<()> {
    if root.name != "p:sld" || !flag(root, "show", true).ok()? {
        return None;
    }
    let group = root
        .one("p:cSld")
        .ok()?
        .one("p:spTree")
        .ok()?
        .one("p:nvGrpSpPr")
        .ok()?
        .one("p:cNvPr")
        .ok()?;
    if flag(group, "hidden", false).ok()? {
        return None;
    }
    let error = validate(root).err()?;
    if error.kind != Fault::Unsupported {
        return None;
    }
    let mut changed = BTreeSet::new();
    let mut owners = Vec::new();
    for (i, sp) in tree_mut(root)?.children.iter_mut().enumerate() {
        if !eligible(sp).unwrap_or(false) {
            continue;
        }
        let before = changed.len();
        for n in sizes(sp) {
            if changes.len() + changed.len() >= 64 {
                break;
            }
            if let Some((v, _)) = n.attrs.get_mut("val") {
                if v == "100000" {
                    *v = "100%".into();
                    changed.insert(n.byte);
                }
            }
        }
        if changed.len() != before {
            owners.push(i);
        }
    }
    if changed.is_empty() {
        return None;
    }
    // Atomic per slide. Failure must leave the strict diagnostic and
    // original offsets intact, including when an unrelated sibling failed.
    if changed.first() != Some(&error.byte)
        || validate(root).is_err()
        || !tree_mut(root).is_some_and(|tree| {
            owners
                .iter()
                .all(|&i| matches!(project(&tree.children[i], None), Ok(Some(_))))
        })
    {
        for sp in &mut tree_mut(root)?.children {
            for n in sizes(sp) {
                if changed.contains(&n.byte) {
                    if let Some((v, _)) = n.attrs.get_mut("val") {
                        *v = "100000".into();
                    }
                }
            }
        }
        return None;
    }
    changes.extend(changed.into_iter().map(|at| (root.part, at)));
    Some(())
}

pub(in super::super) fn repair(doc: &mut Input, plain: &BTreeSet<u64>) -> Option<Value> {
    if plain.is_empty()
        || doc.profile != Profile::Transitional
        || !detailed_presentation(doc.root(&doc.main).ok()?)
    {
        return None;
    }
    let paths: Vec<_> = slides::listing(
        doc,
        &doc.main,
        "p:sldIdLst",
        "p:sldId",
        "slide",
        &mut BTreeSet::new(),
    )
    .ok()?
    .into_iter()
    .map(str::to_owned)
    .collect();
    let mut changes = Vec::new();
    for path in paths {
        if let Some(root) = doc.roots.get_mut(&path).filter(|s| plain.contains(&s.part)) {
            repair_slide(root, &mut changes);
        }
    }
    let &(part, byte) = changes.first()?;
    Some(json!({
        "rule": RULE,
        "original":{"stage":"Structure","status":"unsupported","part":part,"byte":byte},
        "changes": changes,
        "notice":"箇条書きの記号サイズ100000を閲覧時だけ100%として扱いました。原本は変更していません"
    }))
}
