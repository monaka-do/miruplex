//! DrawingML presets with an explicit source viewport. Renderer support
//! is independent of successful retention; never imply rectangle fallback.
use super::*;

#[derive(Debug, PartialEq)]
pub(in super::super) struct Preset {
    kind: String,
    square: bool,
    pub(in super::super) split: Option<usize>,
    frame: [f64; 4],
    opacity: f64,
    flip: [bool; 2],
    adjustment: Option<i32>,
    stroke: Option<(f64, String, bool, bool)>,
}
impl Preset {
    // Check the original frame before visible_box clips it, and again after placement.
    pub(super) fn layer_fill(&self, rect: [f64; 4]) -> bool {
        let [x, y, w, h] = self.frame;
        self.frame == rect
            && x >= 0.
            && y >= 0.
            && w > 0.
            && h > 0.
            && x + w <= 960.
            && y + h <= 540.
            && self.stroke.is_none()
            && self.flip == [false; 2]
            && self.opacity > 0.
            && self.opacity < 1.
    }

    pub(super) fn mixed_rect(&self) -> bool {
        self.kind == "rect" && self.adjustment.is_none()
    }

    pub(super) fn mixed_backdrop(&self) -> bool {
        self.mixed_rect() && self.opacity > 0. && self.opacity <= 0.5
    }

    pub(super) fn is_text_box(&self) -> bool {
        self.kind == "textBox"
    }
    // The Worker protocol caps JSON at depth four. Keep the host report
    // descriptive while encoding section coordinates and stroke as scalars.
    pub(in super::super) fn section(&self) -> Value {
        let [x, y, w, h] = self.frame;
        let [fx, fy] = self.flip;
        let mut data = match &self.stroke {
            Some((width, color, dash, arrow)) => {
                json!([
                    self.kind,
                    x,
                    y,
                    w,
                    h,
                    self.opacity,
                    fx,
                    fy,
                    width,
                    color,
                    dash,
                    arrow
                ])
            }
            None => json!([self.kind, x, y, w, h, self.opacity, fx, fy]),
        };
        if let Some(adj) = self.adjustment {
            // Keep the four stroke slots reserved even for a fill-only shape.
            if let Value::Array(values) = &mut data {
                values.resize(12, Value::Null);
                values.push(json!(adj));
            }
        }
        data
    }

    pub(in super::super) fn wire(&self) -> Value {
        let mut value = json!({"kind":self.kind,"frame":self.frame,"opacity":self.opacity,
            "flip":self.flip,"stroke":self.stroke});
        if let Some(adj) = self.adjustment {
            value["adjustment"] = json!(adj);
        }
        value
    }
}

// DrawingML roundRect: a = pin(0, adj, 50000). No guide evaluation.
pub(super) fn adjustment(geom: &Node) -> Checked<Option<(i32, &Node)>> {
    let Some(list) = geom.child("a:avLst") else {
        return Ok(None);
    };
    list.check("a:avLst", &[])?;
    order(list, "a:gd?")?;
    let Some(gd) = list.child("a:gd") else {
        return Ok(None);
    };
    gd.leaf("a:gd", &["name", "fmla"])?;
    if geom.get("prst")? != "roundRect" || gd.get("name")? != "adj" {
        return Err(gd.err(Fault::Unsupported));
    }
    let value = gd
        .get("fmla")?
        .strip_prefix("val ")
        .filter(|s| s.strip_prefix('-').unwrap_or(s).len() <= 10 && !s.starts_with('+'))
        .and_then(|s| s.parse::<i32>().ok())
        .ok_or_else(|| gd.err(Fault::Unsupported))?;
    Ok(Some((value.clamp(0, 50000), gd)))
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
    if !line
        && stroke.as_ref().is_some_and(|s| s.2)
        && !(kind == "ellipse"
            && item.rect[2] == item.rect[3]
            && item.rect[2] <= 512.
            && opacity <= 0.125
            && stroke.as_ref().is_some_and(|s| (1.0..=2.).contains(&s.0)))
    {
        return Err(UNSUPPORTED);
    }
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
        square: false,
        split: None,
        frame: item.rect,
        opacity,
        flip: flips,
        adjustment: adjustment(geom)?.map(|(value, gd)| {
            source(item, "adjustment", gd.origin("fmla"));
            value
        }),
        stroke,
    });
    Ok(())
}

pub(super) fn text_box(item: &mut Item, props: &Node, body: &Node) -> Checked<()> {
    if item.text.is_empty()
        || item.fill.is_some()
        || item.angle.is_some()
        || (item.shadow.is_some() && (!item.runs.is_empty() || props.child("a:noFill").is_none()))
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
    // §§21.1.2.1.1–3. Wrapping is independent of the autofit choice.
    // Use the saved scale of the standalone textbox before line breaking,
    // anchoring and occlusion checks. Never infer an extra shrink-to-fit.
    if let Some(fit) = body
        .child("a:normAutofit")
        .filter(|n| n.attr("fontScale").is_some())
    {
        let percent = grammar::fit_percent(fit, "fontScale")? as f64;
        let scaled = item.px * percent / 100000.;
        for run in &mut item.runs {
            run.px = run.px * percent / 100000.;
            if !(1.0..=512.).contains(&run.px) {
                return Err(UNSUPPORTED);
            }
        }
        if item.px > 512. || scaled < 1. {
            return Err(UNSUPPORTED);
        }
        item.px = scaled;
        source(item, "fontScale", fit.origin("fontScale"));
    }
    item.preset = Some(Preset {
        kind: "textBox".into(),
        square: body.attr("wrap") == Some("square"),
        split: None,
        frame: item.rect,
        opacity: 1.,
        flip: [false, false],
        adjustment: None,
        stroke: None,
    });
    Ok(())
}

// §20.1.7.6. Retain the unmodified shape frame. Use the visible
// intersection only for the bounded placement and coverage checks.
pub(super) fn visible_box(item: &mut Item, [width, height]: [f64; 2]) -> Checked<()> {
    let Some(p) = &mut item.preset else {
        return Ok(());
    };
    let [mut x, mut y, mut w, mut h] = p.frame;
    if p.kind == "textBox" {
        let [l, t, r, b] = item.insets.ok_or(INVALID)?;
        let line = item.px * 1.25;
        if line > h - t - b + 1e-7 || w <= l + r || t < 0. || b < 0. || t > 4096. || b > 4096. {
            return Err(UNSUPPORTED);
        }
        let trim = (-x).max(x + w - width).max(0.);
        if trim > 0. {
            if item.align != 1 || l != r || trim * 2. >= w - l - r {
                return Err(UNSUPPORTED);
            }
            x += trim;
            w -= 2. * trim;
        }
        // §21.1.2.1.1 wrap="square". Only a single soft break between
        // ordinary full-width Japanese characters; never divide a cluster.
        // Reserve the complete block before all overlap and visibility checks.
        let available = w - l - r;
        let ordinary = |c: char| {
            matches!(c, 'あ'..='ん' | 'ア'..='ン' | '一'..='鿿')
                && !"ぃぅぇぉっゃゅょゎィゥェォッャュョヮ".contains(c)
        };
        if p.square
            && item
                .text
                .chars()
                .all(|c| ordinary(c) || matches!(c, '？' | '！' | '。' | '、'))
        {
            let mut run = item.runs.iter().peekable();
            let mut used = 0.;
            for (index, (byte, c)) in item.text.char_indices().enumerate() {
                if run.peek().is_some_and(|r| r.end == index) {
                    run.next();
                }
                let px = run.peek().map_or(item.px, |r| r.px);
                if used + px > available + 1e-7 {
                    if p.split.is_some()
                        || !item.underlines.is_empty()
                        || px > available + 1e-7
                        || !ordinary(c)
                    {
                        return Err(UNSUPPORTED);
                    }
                    p.split = Some(byte);
                    used = 0.;
                }
                used += px;
            }
        }
        let lines = if p.split.is_some() { 2. * line } else { line };
        if lines > h - t - b + 1e-7 {
            return Err(UNSUPPORTED);
        }
        y += t + (h - t - b - lines) * f64::from(item.anchor) / 2.;
        h = lines;
        item.insets = Some([l, 0., r, 0.]);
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

// P-CHEVRON-INSET-01. A separate, single-run label with the original
// defaults. Never join a projected pair across a hidden or skipped shape.
fn label_source<'a>(tree: &'a Node, prior: &Item, label: &Item) -> Option<&'a Node> {
    let a = prior.origin.get("element")?;
    let b = label.origin.get("element")?;
    let pair = tree
        .children
        .windows(2)
        .find(|pair| element(&pair[0]) == *a && element(&pair[1]) == *b)?;
    let sp = &pair[1];
    let body = sp.one("p:txBody").ok()?;
    let frame = body.one("a:bodyPr").ok()?;
    frame.leaf("a:bodyPr", &["wrap", "anchor", "rtlCol"]).ok()?;
    let para = body.one("a:p").ok()?;
    order(para, "a:pPr a:r a:endParaRPr?").ok()?;
    let p = para.one("a:pPr").ok()?;
    p.check("a:pPr", &["marL", "indent"]).ok()?;
    order(p, "a:buNone").ok()?;
    let run = para.one("a:r").ok()?.one("a:rPr").ok()?;
    run.check("a:rPr", &["sz", "b", "lang", "dirty"]).ok()?;
    order(run, "a:solidFill").ok()?;
    let ink = run.one("a:solidFill").ok()?.one("a:srgbClr").ok()?;
    if sp.child("p:style").is_some()
        || frame.attr("wrap") != Some("square")
        || frame.attr("anchor") != Some("ctr")
        || flag(frame, "rtlCol", false).ok()?
        || !body.one("a:lstStyle").ok()?.children.is_empty()
        || num(p, "marL").ok()? != 0
        || num(p, "indent").ok()? != 0
        || num(run, "sz").ok()? != 2000
        || !flag(run, "b", false).ok()?
        || rgb(ink, "val").ok()? != "FFFFFF"
    {
        return None;
    }
    Some(sp)
}

fn label_inset(prior: &Item, label: &Item, [width, height]: [f64; 2]) -> Option<f64> {
    let base = prior.preset.as_ref()?;
    let text = label.preset.as_ref()?;
    if base.kind != "chevron"
        || base.stroke.is_some()
        || base.opacity != 1.
        || base.flip != [false, false]
        || base.adjustment.is_some()
        || prior.fill.as_deref().is_none_or(|c| c == "FFFFFF")
        || text.kind != "textBox"
        || label.ink != "FFFFFF"
        || label.fill.is_some()
        || label.align != 0
        || label.anchor != 1
        || !label.bold
        || label.italic
        || label.underline.is_some()
        || !label.underlines.is_empty()
        || !label.runs.is_empty()
        || label.insets != Some([9.6, 4.8, 9.6, 4.8])
        || covers(prior, label)
    {
        return None;
    }
    let jp = |c: char| matches!(c,'ぁ'..='ゖ'|'ァ'..='ヶ'|'一'..='鿿');
    let mut chars = label.text.chars();
    if !chars.next()?.is_ascii_digit()
        || !(0..3).all(|_| chars.next().is_some_and(jp))
        || chars.next()? != '：'
        || !(0..2).all(|_| chars.next().is_some_and(jp))
        || chars.next().is_some()
    {
        return None;
    }
    let [x, y, w, h] = base.frame;
    let [left, top, lw, lh] = text.frame;
    let side = (w - lw) / 2.;
    let inset = w.min(h) / 2. - side + 1.;
    if x < 0.
        || y < 0.
        || x + w > width
        || y + h > height
        || side <= 0.
        || top != y
        || h != lh
        || (x + side - left).abs() > 1e-7
        || inset <= 10.6
        || inset > 20.6
        || 7. * label.px > lw - 2. * inset
    {
        return None;
    }
    Some(inset)
}

pub(super) fn fit_labels(
    plan: &mut Plan,
    root: &Node,
    size: [f64; 2],
    pending: &mut Vec<InsetChange>,
) {
    if plan.hidden
        || plan.items.len() > 4096
        || plan
            .background
            .as_ref()
            .is_none_or(|bg| bg.colors != ["FFFFFF"])
        || plan.items.iter().any(|s| {
            s.shadow.is_some() || s.angle.is_some() || s.chart.is_some() || s.image.is_some()
        })
    {
        return;
    }
    let Ok(tree) = root.one("p:cSld").and_then(|n| n.one("p:spTree")) else {
        return;
    };
    for i in 1..plan.items.len() {
        if pending.len() >= 3 {
            break;
        }
        let prior = &plan.items[i - 1];
        let label = &plan.items[i];
        let Some(inset) = label_inset(prior, label, size) else {
            continue;
        };
        let Some(sp) = label_source(tree, prior, label) else {
            continue;
        };
        // The entire original chevron, not just the narrowed text area,
        // must be isolated from paints before and after the pair.
        let [x, y, w, h] = prior.rect;
        if plan.items.iter().enumerate().any(|(j, s)| {
            if j == i || j == i - 1 {
                return false;
            }
            let [a, b, c, d] = paint_bounds(s);
            a + c > x && b + d > y && a < x + w && b < y + h
        }) {
            continue;
        }
        let label = &mut plan.items[i];
        label.insets = Some([inset, 4.8, inset, 4.8]);
        source(label, "chevronInset", element(sp));
        pending.push((sp.part, sp.byte, 9.6, inset));
    }
}

// The bounding rectangle of a preset is not necessarily covered by its paint.
// Prove coverage of the whole foreground line box, never a glyph sample.
// Account for the inner half of the outline using an expanded line box.
// A translucent rectangle affects contrast even when its outline misses
// the text. Require a single known solid backdrop and no other fill layer.
pub(super) fn blended(prior: &Item, base: Option<&Background>, ink: &str) -> bool {
    let Some(p) = &prior.preset else { return false };
    if p.opacity == 1. {
        return false;
    }
    let Some([bg]) = base.map(|b| b.colors.as_slice()) else {
        return true;
    };
    let Some(fill) = &prior.fill else { return true };
    // Include quantization of alpha and the composited channel.
    (0..6).step_by(2).all(|i| {
        let channel = |s: &str| u8::from_str_radix(&s[i..i + 2], 16).unwrap() as f64;
        (channel(bg) * (1. - p.opacity) + channel(fill) * p.opacity - channel(ink)).abs() <= 2.
    })
}

pub(super) fn translucent(item: &Item) -> bool {
    item.preset.as_ref().is_some_and(|p| p.opacity < 1.)
}

// A single final highlight. The viewer checks the actual measured text
// inside the inner edge before attaching either layer.
pub(super) fn highlight(shape: &Item, label: &Item, base: Option<&Background>) -> bool {
    let Some([bg]) = base.map(|b| b.colors.as_slice()) else {
        return false;
    };
    if (0..6).step_by(2).all(|i| {
        let channel = |s: &str| u8::from_str_radix(&s[i..i + 2], 16).unwrap();
        channel(bg).abs_diff(channel(&label.ink)) <= 4
    }) {
        return false;
    }

    let (Some(s), Some(t)) = (&shape.preset, &label.preset) else {
        return false;
    };
    let [x, y, w, h] = s.frame;
    let [a, b, c, d] = label.rect;
    s.kind == "ellipse"
        && s.opacity > 0.
        && s.opacity <= 0.125
        && s.stroke
            .as_ref()
            .is_some_and(|(width, _, dash, arrow)| *width >= 1. && *width <= 2. && *dash && !arrow)
        && shape.angle.is_none()
        && shape.shadow.is_none()
        && w == h
        && w <= 512.
        && t.is_text_box()
        && t.split.is_none()
        && label.align == 1
        && label.fill.is_none()
        && label.shadow.is_none()
        && label.runs.is_empty()
        && !label.text.is_empty()
        && label.underline.is_none()
        && a == x
        && c == w
        && b > y
        && b + d < y + h
        && label.insets == Some([0.; 4])
}

pub(super) fn covers(prior: &Item, item: &Item) -> bool {
    let Some(p) = &prior.preset else {
        return true; // original rectangular path, checked in place()
    };
    if item.angle.unwrap_or(0) != 0
        || (p.opacity != 1.
            && !(p.kind == "rect"
                && p.opacity <= 0.5
                && item.preset.as_ref().is_some_and(Preset::is_text_box)))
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
        // CT-356. The unadjusted chevron is solid throughout the central
        // strip, but the left notch and the tapered tip are not rectangles.
        "chevron" => p.stroke.is_none() && dx <= rx - width.min(height) / 2. && dy <= ry,
        // CT-358. Match drawPreset's clamped DrawingML radius. The entire
        // text box must fit, including its outermost corner at (dx, dy).
        "roundRect"
            if p.stroke.as_ref().is_none_or(|(_, ink, dash, arrow)| {
                !dash
                    && !arrow
                    && (Some(ink) == prior.fill.as_ref()
                        || (p.adjustment.is_some()
                            && item.preset.as_ref().is_some_and(|text| {
                                // Unlike the fill, a contrasting stroke must also
                                // clear the original text viewport before insets.
                                let [a, b, c, d] = text.frame;
                                let pad = margin
                                    + width.min(height) * f64::from(p.adjustment.unwrap_or(16667))
                                        / 100000.;
                                text.is_text_box()
                                    && a > left + pad
                                    && b > top + pad
                                    && a + c < left + width - pad
                                    && b + d < top + height - pad
                            })))
            }) =>
        {
            let radius = width.min(height) * f64::from(p.adjustment.unwrap_or(16667)) / 100000.;
            let corner_x = (dx - (rx - radius)).max(0.);
            let corner_y = (dy - (ry - radius)).max(0.);
            dx <= rx && dy <= ry && corner_x.hypot(corner_y) <= radius
        }
        "ellipse" => (dx / rx).powi(2) + (dy / ry).powi(2) <= 1.,
        // Only the unadjusted preset is supported. The default corner radius
        // is 16667/100000 of the shorter side; the central strip is solid.
        "wedgeRoundRectCallout" => dx <= rx && dy <= ry - width.min(height) / 4.,
        _ => false,
    }
}

// Local viewport expansion, shared with shadow allocation. The line
// rectangle already accounts for the pen, but not its triangular head.
pub(super) fn paint_padding(item: &Item) -> (f64, f64) {
    let Some(p) = &item.preset else {
        return (0., 0.);
    };
    let margin = p.stroke.as_ref().map_or(0., |(width, _, _, arrow)| {
        if *arrow {
            3. * width
        } else if p.kind == "line" {
            0.
        } else {
            width / 2.
        }
    });
    let tip = if p.kind == "wedgeRoundRectCallout" {
        p.frame[3] / 8.
    } else {
        0.
    };
    (margin, tip)
}

pub(super) fn paint_bounds(item: &Item) -> [f64; 4] {
    let [x, y, w, h] = item.slide_bounds();
    if item.preset.as_ref().is_some_and(|p| p.kind == "textBox") {
        let [l, _, r, _] = item.insets.unwrap_or_default();
        return [x + l, y, w - l - r, h];
    }
    let (margin, tip) = paint_padding(item);
    if margin == 0. && tip == 0. {
        return [x, y, w, h];
    }
    // Project the local pen and downward-only tail around the original
    // xfrm centre. The extra tail moves left under a clockwise quarter turn.
    let angle = i64::from(item.angle.unwrap_or(0)).rem_euclid(rotation::FULL);
    let (c, s) = effects::offset(1., angle);
    let pad = margin * (c.abs() + s.abs());
    let (dx, dy) = (-tip * s, tip * c);
    [
        x - pad + dx.min(0.),
        y - pad + dy.min(0.),
        w + 2. * pad + dx.abs(),
        h + 2. * pad + dy.abs(),
    ]
}

pub(super) fn matching_line(prior: &Item, ink: &str) -> bool {
    prior.preset.as_ref().is_some_and(|p| {
        p.kind == "line"
            && p.stroke
                .as_ref()
                .is_some_and(|(_, color, _, _)| color == ink)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mobile_shadow_preserves_fractional_and_painted_extents() {
        let frame = [0., 0., 100., 50.];
        let mut item = Item {
            rect: frame,
            preset: Some(Preset {
                kind: "ellipse".into(),
                frame,
                square: false,
                split: None,
                opacity: 1.,
                flip: [false; 2],
                adjustment: None,
                stroke: None,
            }),
            ..Item::default()
        };
        for (dx, edge) in [(1.5, 103.9), (1.4, 103.3)] {
            item.shadow = Some((dx, 0., 1., "000000".into(), 1.));
            let mut areas = vec![];
            let label = Item {
                text: "x".into(),
                rect: [edge, 10., 10., 12.],
                px: 8.,
                insets: Some([0.; 4]),
                ..Item::default()
            };
            effects::check_coverage(&mut areas, &label).unwrap();
            assert_eq!(effects::check_coverage(&mut areas, &item), Err(UNSUPPORTED));
            assert_eq!(
                item.shadow_area(dx, 0., 1.).unwrap(),
                (104. + dx.max(dx.round())) * 54.
            );
        }
        assert_eq!(item.shadow_offset(-1.5, 1.), -2.);
        assert_eq!(item.shadow_offset(-1.5, 0.), -1.5);
        item.angle = Some(5_400_000);
        assert_eq!(item.shadow_offset(1.5, 1.), 1.5);
        item.angle = None;
        item.preset = None;
        assert_eq!(item.shadow_offset(1.5, 1.), 1.5);
    }

    #[test]
    fn callout_viewport_rotates_about_the_body_and_charges_its_shadow() {
        let frame = [100., 50., 400., 400.];
        let mut item = Item {
            rect: frame,
            preset: Some(Preset {
                kind: "wedgeRoundRectCallout".into(),
                frame,
                square: false,
                split: None,
                opacity: 1.,
                flip: [false; 2],
                adjustment: None,
                stroke: Some((8., "0000FF".into(), false, false)),
            }),
            shadow: Some((0., 100., 0., "FF0000".into(), 1.)),
            ..Item::default()
        };
        for (angle, expected) in [
            (0, [96., 46., 408., 458.]),
            (5_400_000, [46., 46., 458., 408.]),
            (10_800_000, [96., -4., 408., 458.]),
            (-5_400_000, [96., 46., 458., 408.]),
        ] {
            item.angle = Some(angle);
            assert_eq!(paint_bounds(&item), expected);
            assert_eq!(
                item.shadow_area(0., 100., 0.),
                Ok(expected[2] * (expected[3] + 100.))
            );
        }
        item.angle = Some(2_700_000);
        let [x, y, w, h] = paint_bounds(&item);
        let c = std::f64::consts::FRAC_1_SQRT_2;
        assert!((x - (300. - 458. * c)).abs() < 1e-7);
        assert!((y - (250. - 408. * c)).abs() < 1e-7);
        assert!((w - 866. * c).abs() < 1e-7 && (h - w).abs() < 1e-7);
        assert_eq!(item.shadow_area(0., 100., 0.), Ok(w * (h + 100.)));
    }

    #[test]
    fn soft_break_counts_against_document_byte_and_line_limits() {
        let doc = Input {
            trial_safe: false,
            profile: Profile::Transitional,
            main: "slide.xml".into(),
            roots: BTreeMap::new(),
            links: BTreeMap::new(),
            types: BTreeMap::new(),
        };
        let files = Files::from([(
            doc.main.clone(),
            Entry {
                id: 1,
                bytes: vec![0],
            },
        )]);
        let frame = [0., 0., 32., 40.];
        let item = |text: String| Item {
            text,
            rect: frame,
            px: 16.,
            sources: vec![1],
            origin: BTreeMap::from([("element".into(), (1, 0, true))]),
            insets: Some([0.; 4]),
            ..Item::default()
        };
        let check = |count: usize, filler: usize| {
            let mut items: Vec<_> = (0..count)
                .map(|_| Item {
                    preset: Some(Preset {
                        kind: "textBox".into(),
                        frame,
                        square: true,
                        split: Some(6),
                        opacity: 1.,
                        flip: [false; 2],
                        adjustment: None,
                        stroke: None,
                    }),
                    ..item("春夏秋".into())
                })
                .collect();
            if filler > 0 {
                items.push(item("x".repeat(filler)));
            }
            let page = Page {
                background: None,
                size: Some([960., 720.]),
                part: 1,
                hidden: false,
                items,
            };
            super::super::super::validate("pptx", &[page], &files, &doc)
        };
        // At the limits, then a single emitted byte or line over.
        assert_eq!(check(1, (256 << 10) - 10), Ok(()));
        assert_eq!(check(2048, 0), Ok(()));
        assert_eq!(check(1, (256 << 10) - 9), Err(LIMIT));
        assert_eq!(check(2048, 1), Err(LIMIT));
    }
}
