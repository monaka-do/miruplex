//! ISO 29500-1 §§21.1.2.1–3. Direct, horizontal paragraph boxes only.
//! Retain run boundaries and the complete text. Actual glyph extents are
//! checked by the viewer; never replace a missing glyph with another bullet.
use super::*;

pub(super) fn rows(sp: &Node, body: &Node, palette: Option<&Palette>) -> Checked<Vec<Item>> {
    if placeholder(sp)?.is_some() || sp.child("p:style").is_some() {
        return Err(UNSUPPORTED);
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
        || flag(frame, "rtlCol", false)?
        || !matches!(frame.attr("anchor"), Some("t" | "ctr"))
    {
        return Err(frame.err(Fault::Unsupported));
    }
    order(body.one("a:lstStyle")?, "")?;
    order(body, "a:bodyPr a:lstStyle a:p+")?;
    let paras = &body.children[2..];
    if !(2..=8).contains(&paras.len()) {
        return Err(body.err(Fault::Unsupported));
    }
    // A mixed list consists of one unmarked heading and up to three
    // explicit hanging bullets. Preserve the existing four-row list limit.
    let list = paras.iter().any(|p| {
        p.child("a:pPr")
            .is_some_and(|pr| pr.child("a:buChar").is_some())
    });
    if list && (paras.len() > 4 || frame.attr("anchor") != Some("ctr")) {
        return Err(UNSUPPORTED);
    }
    let mut rows = Vec::with_capacity(2 * paras.len());
    let mut used = 0.;
    for (index, para) in paras.iter().enumerate() {
        order(para, "a:pPr a:r+ a:endParaRPr?")?;
        let p = para.one("a:pPr")?;
        let mut item = Item {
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
        source(&mut item, "align", p.origin("algn"));
        source(&mut item, "marL", p.origin("marL"));
        source(&mut item, "indent", p.origin("indent"));
        item.align = match p.attr("algn") {
            None | Some("l") => 0,
            Some("ctr") => 1,
            _ => return Err(UNSUPPORTED),
        };
        let bullet = p.child("a:buChar");
        if list && (bullet.is_some() != (index > 0) || p.child("a:spcAft").is_none()) {
            return Err(UNSUPPORTED);
        }
        let offset = num(p, "marL")? as f64 / EMU;
        let hanging = -(num(p, "indent")? as f64) / EMU;
        if let Some(b) = bullet {
            order(p, "a:spcAft a:buSzPct a:buChar")?;
            if index == 0 || p.attr("lvl").is_some() || b.get("char")? != "▸" || hanging != offset
            {
                return Err(p.err(Fault::Unsupported));
            }
            source(&mut item, "bulletSize", p.one("a:buSzPct")?.origin("val"));
        } else {
            order(p, "a:spcAft? a:buNone")?;
            if offset != 0.
                || hanging != 0.
                || p.attr("lvl").is_some()
                || p.attr("rtl").is_some()
                || p.attrs
                    .keys()
                    .any(|k| !matches!(k.as_str(), "algn" | "marL" | "indent"))
            {
                return Err(p.err(Fault::Unsupported));
            }
        }
        let after = if let Some(space) = p.child("a:spcAft") {
            let points = space.one("a:spcPts")?;
            source(&mut item, "after", points.origin("val"));
            num(points, "val")? as f64 / 75.
        } else {
            0.
        };
        let mut end = 0;
        let mut first = None;
        for (i, r) in para.children.iter().filter(|n| n.name == "a:r").enumerate() {
            if i >= 9 || (i > 0 && bullet.is_some()) {
                return Err(r.err(Fault::Unsupported));
            }
            let fmt = r.one("a:rPr")?;
            fmt.check("a:rPr", &["lang", "sz", "dirty", "b", "i"])?;
            order(fmt, "a:solidFill a:latin? a:ea? a:cs?")?;
            let fill = fmt.one("a:solidFill")?;
            order(fill, "a:srgbClr")?;
            let color = fill.one("a:srgbClr")?;
            let t = r.one("a:t")?;
            if t.text.is_empty() || t.text.contains(['\n', '\r', '\t']) {
                return Err(UNSUPPORTED);
            }
            let first_fmt = *first.get_or_insert(fmt);
            if ["a:latin", "a:ea", "a:cs"]
                .iter()
                .any(|k| !same_style(first_fmt.child(k), fmt.child(k)))
            {
                return Err(UNSUPPORTED);
            }
            let mut style = if let Some(palette) = palette {
                run_style(&mut item, Some(fmt), &[], None, palette, &i.to_string())?
            } else {
                TextRun {
                    end: 0,
                    px: num(fmt, "sz")? as f64 / 75.,
                    bold: flag(fmt, "b", false)?,
                    italic: flag(fmt, "i", false)?,
                    ink: rgb(color, "val")?,
                    underline: "none",
                }
            };
            if !(1.0..=512.).contains(&style.px) {
                return Err(UNSUPPORTED);
            }
            end += t.text.chars().count();
            style.end = end;
            if i == 0 {
                item.bold = style.bold;
                item.italic = style.italic;
                item.ink = style.ink.clone();
                source(&mut item, "text", element(t));
                source(&mut item, "ink", color.origin("val"));
            }
            source(&mut item, &format!("text{i}"), element(t));
            if style.px > item.px {
                source(&mut item, "size", fmt.origin("sz"));
            }
            item.px = item.px.max(style.px);
            item.text.push_str(&t.text);
            item.runs.push(style);
        }
        if item.runs.len() == 1 {
            item.runs.clear();
        }
        let line = item.px * 1.25;
        let available = width - 19.2 - offset;
        if available < item.px || item.text.trim().is_empty() {
            return Err(UNSUPPORTED);
        }
        if let Some(b) = bullet {
            if hanging < item.px {
                return Err(UNSUPPORTED);
            }
            let mut mark = Item {
                rect: [x + 9.6, used, hanging, line],
                text: b.get("char")?.into(),
                px: item.px,
                ink: item.ink.clone(),
                bold: item.bold,
                italic: item.italic,
                insets: Some([0.; 4]),
                origin: item.origin.clone(),
                sources: item.sources.clone(),
                ..Item::default()
            };
            source(&mut mark, "text", b.origin("char"));
            source(&mut mark, "text0", b.origin("char"));
            rows.push(mark);
        }
        item.rect = [x + 9.6 + offset, used, available, line];
        rows.push(item);
        used += line;
        if index + 1 < paras.len() {
            used += after;
        }
    }
    if used > height - 9.6 + 1e-7 {
        return Err(body.err(Fault::Unsupported));
    }
    let dy = if frame.attr("anchor") == Some("ctr") {
        (height - used) / 2.
    } else {
        4.8
    };
    for row in &mut rows {
        row.rect[1] += y + dy;
        preset::text_box(row, props, frame)?;
    }
    Ok(rows)
}
