//! DrawingML presets with an explicit source viewport. Renderer support
//! is independent of successful retention; never imply rectangle fallback.
use super::*;

#[derive(Debug, PartialEq)]
pub(in super::super) struct Preset {
    kind: String,
    frame: [f64; 4],
    opacity: f64,
    flip: [bool; 2],
    stroke: Option<(f64, String, bool, bool)>,
}
impl Preset {
    pub(in super::super) fn wire(&self) -> Value {
        json!({"kind":self.kind,"frame":self.frame,"opacity":self.opacity,
            "flip":self.flip,"stroke":self.stroke})
    }
}

pub(super) fn shape(
    item: &mut Item,
    sp: &Node,
    props: &Node,
    geom: &Node,
    palette: &Palette,
) -> Checked<()> {
    let kind = geom.get("prst")?;
    let tr = props.one("a:xfrm")?;
    let flips = [flag(tr, "flipH", false)?, flag(tr, "flipV", false)?];
    if flag(sp.one("p:nvSpPr")?.one("p:cNvSpPr")?, "txBox", false)? {
        return Err(sp.err(Fault::Unsupported));
    }
    let line = kind == "line";
    let stroke = if let Some(ln) = props
        .child("a:ln")
        .filter(|ln| ln.child("a:solidFill").is_some())
    {
        let width = num(ln, "w")?;
        if !(1..=20116800).contains(&width) {
            return Err(ln.err(Fault::Invalid));
        }
        if width > 128 * 9525 {
            return Err(LIMIT);
        }
        let color = palette.resolve(ln.one("a:solidFill")?, item, "stroke")?;
        let dashed = match ln.one("a:prstDash")?.get("val")? {
            "solid" => false,
            "dash" => true,
            _ => return Err(UNSUPPORTED),
        };
        let arrow = ln.child("a:tailEnd").is_some();
        if arrow && (!line || ln.one("a:tailEnd")?.get("type")? != "triangle") {
            return Err(UNSUPPORTED);
        }
        source(item, "lineWidth", ln.origin("w"));
        source(item, "dash", ln.one("a:prstDash")?.origin("val"));
        if arrow {
            source(item, "tail", ln.one("a:tailEnd")?.origin("type"));
        }
        Some((width as f64 / EMU, color, dashed, arrow))
    } else {
        if props.child("a:ln").is_some_and(|l| {
            l.attr("w").is_some()
                || l.child("a:tailEnd").is_some()
                || l.child("a:prstDash").is_some()
        }) {
            return Err(UNSUPPORTED);
        }
        None
    };
    if line {
        if stroke.is_none()
            || item.fill.is_some()
            || item.angle.is_some()
            || (item.rect[2] == 0.) == (item.rect[3] == 0.)
        {
            return Err(UNSUPPORTED);
        }
    } else if item.fill.is_none()
        || flips != [false, false]
        || item.rect[2] <= 0.
        || item.rect[3] <= 0.
    {
        return Err(UNSUPPORTED);
    }
    let alpha = props
        .child("a:solidFill")
        .and_then(|s| s.child("a:srgbClr"))
        .and_then(|c| c.child("a:alpha"));
    let opacity = if let Some(a) = alpha {
        let v = num(a, "val")?;
        if !(1..=100000).contains(&v) {
            return Err(UNSUPPORTED);
        }
        source(item, "fillAlpha", a.origin("val"));
        v as f64 / 100000.
    } else {
        1.
    };
    for key in ["flipH", "flipV"] {
        if tr.attr(key).is_some() {
            source(item, key, tr.origin(key));
        }
    }
    item.insets = Some([0.; 4]);
    item.px = 1.;
    item.ink = "000000".into();
    item.preset = Some(Preset {
        kind: kind.into(),
        frame: item.rect,
        opacity,
        flip: flips,
        stroke,
    });
    Ok(())
}

pub(super) fn text_box(item: &mut Item, props: &Node) -> Checked<()> {
    if item.text.is_empty()
        || item.fill.is_some()
        || item.angle.is_some()
        || item.shadow.is_some()
        || item.text.contains(['\n', '\r', '\t'])
        || props
            .child("a:ln")
            .is_some_and(|l| !l.attrs.is_empty() || !l.children.is_empty())
    {
        return Err(UNSUPPORTED);
    }
    let tr = props.one("a:xfrm")?;
    if flag(tr, "flipH", false)? || flag(tr, "flipV", false)? {
        return Err(UNSUPPORTED);
    }
    item.preset = Some(Preset {
        kind: "textBox".into(),
        frame: item.rect,
        opacity: 1.,
        flip: [false, false],
        stroke: None,
    });
    Ok(())
}

// §20.1.7.6. Retain the unmodified shape frame. Use the visible
// intersection only for the bounded placement and coverage checks.
pub(super) fn visible_box(item: &mut Item, [width, height]: [f64; 2]) -> Checked<()> {
    let Some(p) = &item.preset else { return Ok(()) };
    let [mut x, mut y, mut w, mut h] = p.frame;
    if p.kind == "textBox" {
        let [l, t, r, b] = item.insets.ok_or(INVALID)?;
        let line = item.px * 1.25;
        if line > h - t - b + 1e-7 || w <= l + r || t < 0. || b < 0. || t > 4096. || b > 4096. {
            return Err(UNSUPPORTED);
        }
        y += t + (h - t - b - line) * f64::from(item.anchor) / 2.;
        h = line;
        item.insets = Some([l, 0., r, 0.]);
        let trim = (-x).max(x + w - width).max(0.);
        if trim > 0. {
            if item.align != 1 || l != r || trim * 2. >= w - l - r {
                return Err(UNSUPPORTED);
            }
            x += trim;
            w -= 2. * trim;
        }
    } else {
        if p.kind == "line" {
            let weight = p.stroke.as_ref().ok_or(INVALID)?.0;
            x -= weight / 2.;
            y -= weight / 2.;
            w += weight;
            h += weight;
        }
        if item.angle.is_none() && item.shadow.is_none() && p.stroke.is_none() {
            if w > 4096. || h > 4096. || w * h > 8388608. {
                return Err(LIMIT);
            }
            let right = (x + w).min(width);
            let bottom = (y + h).min(height);
            x = x.max(0.);
            y = y.max(0.);
            w = right - x;
            h = bottom - y;
        }
    }
    item.rect = [x, y, w, h];
    Ok(())
}

// The bounding rectangle of a preset is not necessarily covered by its paint.
// Prove coverage of the whole foreground line box, never a glyph sample.
// Account for the inner half of the outline using an expanded line box.
pub(super) fn covers(prior: &Item, item: &Item) -> bool {
    let Some(p) = &prior.preset else {
        return true; // original rectangular path, checked in place()
    };
    if item.angle.unwrap_or(0) != 0
        || p.opacity != 1.
        || prior.angle.unwrap_or(0) % rotation::FULL as i32 != 0
    {
        return false;
    }
    let [x, y, w, h] = item.rect;
    let [l, t, r, b] = item.insets.unwrap_or_default();
    let [left, top, width, height] = p.frame;
    let margin = p.stroke.as_ref().map_or(0., |s| s.0 / 2.);
    let (rx, ry) = (width / 2., height / 2.);
    let (cx, cy) = (left + rx, top + ry);
    let dx = (x + l - cx).abs().max((x + w - r - cx).abs()) + margin;
    let dy = (y + t - cy).abs().max((y + h - b - cy).abs()) + margin;
    match p.kind.as_str() {
        "rect" => dx <= rx && dy <= ry,
        "ellipse" => (dx / rx).powi(2) + (dy / ry).powi(2) <= 1.,
        // Only the unadjusted preset is supported. The default corner radius
        // is 16667/100000 of the shorter side; the central strip is solid.
        "wedgeRoundRectCallout" => dx <= rx && dy <= ry - width.min(height) / 4.,
        _ => false,
    }
}

// The fill frame and the painted extent differ for outlines and arrowheads.
pub(super) fn paint_bounds(item: &Item) -> [f64; 4] {
    let [x, y, w, h] = item.slide_bounds();
    let Some(p) = &item.preset else {
        return [x, y, w, h];
    };
    if p.kind == "textBox" {
        let [l, _, r, _] = item.insets.unwrap_or_default();
        return [x + l, y, w - l - r, h];
    }
    let Some((width, _, _, arrow)) = &p.stroke else {
        return [x, y, w, h];
    };
    let margin = if *arrow {
        3. * width
    } else if p.kind == "line" {
        0.
    } else {
        width / 2.
    };
    [x - margin, y - margin, w + 2. * margin, h + 2. * margin]
}

pub(super) fn matching_line(prior: &Item, ink: &str) -> bool {
    prior.preset.as_ref().is_some_and(|p| {
        p.kind == "line"
            && p.stroke
                .as_ref()
                .is_some_and(|(_, color, _, _)| color == ink)
    })
}
