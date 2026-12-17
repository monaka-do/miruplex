use super::*;
mod map;
const NS: &str = "http://schemas.microsoft.com/office/drawing/2014/chartex";
pub(crate) fn is_chart(n: N) -> bool {
    n.has_tag_name((NS, "chart"))
}

fn level(n: N<'_>) -> Result<Vec<Option<&str>>> {
    let count = attr(n, "ptCount").parse::<usize>().map_err(|_| BROKEN)?;
    if count == 0 || count > 4096 {
        return Err(LIMIT);
    }
    let mut out = vec![None; count];
    for pt in n.children().filter(|p| p.has_tag_name("pt")) {
        let idx = attr(pt, "idx").parse::<usize>().map_err(|_| BROKEN)?;
        let v = pt.text().ok_or(BROKEN)?;
        if v.len() > 256 || out.get_mut(idx).ok_or(BROKEN)?.replace(v).is_some() {
            return Err(BROKEN);
        }
    }
    Ok(out)
}
fn amounts(data: N, kind: &str) -> Result<Vec<f64>> {
    let dim = child(data, "numDim").ok_or(BROKEN)?;
    if attr(dim, "type") != kind || dim.children().filter(|n| n.has_tag_name("lvl")).count() != 1 {
        return Err(BAD);
    }
    level(child(dim, "lvl").ok_or(BROKEN)?)?
        .into_iter()
        .map(|v| {
            v.and_then(|s| s.parse::<f64>().ok())
                .filter(|x| x.is_finite() && x.abs() < 1e50)
                .ok_or(BROKEN)
        })
        .collect()
}
pub(crate) fn draw(scene: &mut Scene, root: N, Box2(x, y, w, h): Box2) -> Result<()> {
    profile_scope!(chart_draw);
    if !root.has_tag_name((NS, "chartSpace")) || w < 20. || h < 20. {
        return Err(BAD);
    }
    let mut series = root
        .descendants()
        .filter(|n| n.has_tag_name((NS, "series")) && !matches!(attr(*n, "hidden"), "1" | "true"));
    let s = series.next().ok_or(BROKEN)?;

    scene.approximate = true;
    let size = (h * 0.04).min(w * 0.04);
    if let Some(title) = find(root, "title") {
        let size = find(title, "rPr")
            .and_then(|r| attr(r, "sz").parse::<f64>().ok())
            .filter(|s| s.is_finite())
            .map(|s| (s / 75.).clamp(3., (h * 0.1).max(3.)))
            .unwrap_or(size);
        centered(
            scene,
            caption(title)?,
            x + w / 2.,
            y + size * 1.35,
            size,
            w,
            "#253551",
        )?;
    }
    let area = Box2(x + w * 0.05, y + h * 0.1, w * 0.9, h * 0.8);
    let kind = attr(s, "layoutId");
    if kind == "boxWhisker" {
        return boxes(
            scene,
            Box2(x + w * 0.046, y + h * 0.087, w * 0.94, h * 0.856),
            root,
            std::iter::once(s).chain(series),
        );
    }
    let pareto = if let Some(extra) = series.next() {
        if kind != "clusteredColumn"
            || attr(extra, "layoutId") != "paretoLine"
            || attr(extra, "ownerIdx") != "0"
            || series.next().is_some()
        {
            return Err(BAD);
        }
        true
    } else {
        false
    };
    let d = source(root, s)?;
    match kind {
        "regionMap" => map::draw(scene, s, d, area),
        "funnel" => {
            let vals = amounts(d, "val")?;
            let labels = level(child(child(d, "strDim").ok_or(BROKEN)?, "lvl").ok_or(BROKEN)?)?;
            if vals.len() != labels.len() || vals.iter().any(|v| *v <= 0.) {
                return Err(BROKEN);
            }
            let max = vals.iter().copied().fold(0., f64::max);
            let label_size = size * 0.75;
            let left = labels
                .iter()
                .flatten()
                .map(|v| label_width(v, label_size))
                .fold(0., f64::max)
                .min(w * 0.35)
                + size;
            let has_key = child(s, "tx").is_some();
            let top = if has_key { h * 0.18 } else { h * 0.1 };
            let area = Box2(
                x + left,
                y + top,
                w - left - size * 0.7,
                h - top - size * 0.6,
            );
            let step = area.3 / vals.len() as f64;
            scene.push(Item::Line(
                area.0,
                area.1,
                area.0,
                area.1 + area.3,
                "#d2d2d2".into(),
            ))?;
            if let Some(tx) = child(s, "tx") {
                centered(
                    scene,
                    caption(tx)?,
                    x + w * 0.55,
                    y + size * 3.4,
                    size * 0.8,
                    w,
                    "#334766",
                )?;
            }
            for (i, v) in vals.iter().enumerate() {
                let width = area.2 * v / max;
                let cy = area.1 + step * (i as f64 + 0.5);
                centered(
                    scene,
                    labels[i].ok_or(BROKEN)?.to_owned(),
                    x + left * 0.48,
                    cy + size * 0.35,
                    label_size.min(step * 0.5),
                    w * 0.18,
                    "#334766",
                )?;
                scene.push(Item::Rect(
                    Box2(
                        area.0 + (area.2 - width) / 2.,
                        cy - step * 0.15625,
                        width,
                        step * 0.3125,
                    ),
                    accent(scene, 0),
                    "none".into(),
                    0.,
                ))?;
            }
            Ok(())
        }
        "waterfall" | "clusteredColumn" => {
            if find(s, "subtotals").is_some_and(|n| n.first_element_child().is_some())
                || child(d, "strDim").is_some()
            {
                return Err(BAD);
            }
            let vals = amounts(d, "val")?;
            if kind == "waterfall" {
                return columns(scene, area, &vals, None);
            }
            let bins = find(s, "binning").ok_or(BAD)?;
            if bins.first_element_child().is_some()
                || bins
                    .attributes()
                    .any(|a| a.name() != "intervalClosed" || a.value() != "r")
            {
                return Err(BAD);
            }
            let (min, max, counts) = histogram(&vals)?;
            if pareto {
                return pareto_plot(scene, area, &counts, min, max);
            }
            columns(scene, area, &counts, Some((min, max)))
        }
        "treemap" | "sunburst" => {
            let weights = amounts(d, "size")?;
            if weights.iter().any(|v| *v <= 0.) {
                return Err(BAD);
            }
            let mut levels = Vec::new();
            for lvl in child(d, "strDim")
                .ok_or(BROKEN)?
                .children()
                .filter(|n| n.has_tag_name("lvl"))
            {
                if levels.len() >= 8 {
                    return Err(LIMIT);
                }
                let row = level(lvl)?;
                if row.len() != weights.len() {
                    return Err(BROKEN);
                }
                levels.push(row);
            }
            levels.reverse();
            if levels.is_empty() {
                return Err(BROKEN);
            }
            let margin = size * 0.4;
            let top = if find(root, "title").is_some() {
                size * 1.9
            } else {
                margin
            };
            let area = Box2(x + margin, y + top, w - 2. * margin, h - top - margin);
            let radius = area.2.min(area.3) / 2.;
            let tree = Tree {
                weights: &weights,
                levels: &levels,
                center: (area.0 + area.2 / 2., area.1 + area.3 / 2.),
                ring: radius / (levels.len() + 1) as f64,
                round: kind == "sunburst",
            };
            tree.draw(
                scene,
                0..weights.len(),
                0,
                area,
                (-std::f64::consts::FRAC_PI_2, std::f64::consts::TAU),
                0,
            )
        }
        _ => Err(BAD),
    }
}

// Scott's rule for automatic bins. The minimum belongs to the first bin.
fn histogram(vals: &[f64]) -> Result<(f64, f64, Vec<f64>)> {
    if vals.len() < 2 {
        return Err(BAD);
    }
    let n = vals.len() as f64;
    let min = vals.iter().copied().fold(f64::INFINITY, f64::min);
    let max = vals.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let mean = vals.iter().sum::<f64>() / n;
    let width =
        3.5 * (vals.iter().map(|x| (x - mean).powi(2)).sum::<f64>() / (n - 1.)).sqrt() / n.cbrt();
    if width <= 0. {
        return Err(BAD);
    }
    let bins = (((max - min) / width).ceil() as usize).max(1);
    if bins > 256 {
        return Err(LIMIT);
    }
    let mut out = vec![0.; bins];
    for v in vals {
        let idx = (((v - min) / width).ceil() as usize).saturating_sub(1);
        out[idx.min(bins - 1)] += 1.;
    }
    Ok((min, min + width * bins as f64, out))
}
fn columns(
    scene: &mut Scene,
    Box2(x, y, w, h): Box2,
    values: &[f64],
    range: Option<(f64, f64)>,
) -> Result<()> {
    let mut sum = 0.;
    let mut scale = axes::Scale::default();
    for v in values {
        sum = if range.is_some() { *v } else { sum + v };
        scale.add(sum, true)?;
    }
    let cy = |n| y + h * (1. - scale.fraction(n));
    let step = w / values.len() as f64;
    let font = (h * 0.04).min(16.);
    for (f, label) in scale.ticks()? {
        let b = y + h * (1. - f);
        scene.push(Item::Line(x, b, x + w, b, "#dbe3ec".into()))?;
        centered(scene, label, x - w * 0.027, b, font, w * 0.05, "#334766")?;
    }
    sum = 0.;
    for (i, &v) in values.iter().enumerate() {
        let a = x + step * i as f64;
        let gap = if range.is_some() { 0. } else { 0.16 * step };
        let base = if range.is_some() { 0. } else { sum };
        sum = base + v;
        if i > 0 && gap > 0. {
            scene.push(Item::Line(
                a - gap,
                cy(base),
                a + gap,
                cy(base),
                "#879ab4".into(),
            ))?
        }
        scene.push(Item::Rect(
            Box2(
                a + gap,
                cy(base).min(cy(sum)),
                step - gap * 2.,
                (cy(base) - cy(sum)).abs(),
            ),
            if v < 0. { "#cf5147" } else { "#477dbc" }.into(),
            "#ffffff".into(),
            0.,
        ))?;
        let name = if let Some((start, end)) = range {
            let delta = (end - start) / values.len() as f64;
            format!(
                "{}{}, {}]",
                if i == 0 { "[" } else { "(" },
                tick(start + i as f64 * delta),
                tick(start + (i + 1) as f64 * delta)
            )
        } else {
            (i + 1).to_string()
        };
        centered(
            scene,
            name,
            a + step / 2.,
            y + h + font * 1.4,
            font,
            step,
            "#334766",
        )?;
        centered(
            scene,
            tick(v),
            a + step / 2.,
            cy(sum) + if v < 0. { font } else { -2. },
            font,
            step,
            "#334766",
        )?;
    }
    Ok(())
}

// Squarify sorted siblings along the shorter edge. Each strip uses exactly
// its share of the remaining area, without reserving space for header bands.
fn tiles(mut b: Box2, weights: &[f64]) -> Vec<Box2> {
    let mut result = Vec::with_capacity(weights.len());
    let mut total = weights.iter().sum::<f64>();
    let mut i = 0;
    while i < weights.len() {
        let vertical = b.2 >= b.3;
        let side = b.2.min(b.3);
        let k = side / b.2.max(b.3) * total;
        let score =
            |sum: f64, last: f64| (k * weights[i] / (sum * sum)).max(sum * sum / (k * last));
        let mut sum = weights[i];
        let mut j = i + 1;
        while j < weights.len() && score(sum + weights[j], weights[j]) <= score(sum, weights[j - 1])
        {
            sum += weights[j];
            j += 1;
        }
        let thickness = b.2.max(b.3)
            * if j == weights.len() {
                1.
            } else {
                (sum / total).min(1.)
            };
        let mut offset = 0.;
        for value in &weights[i..j] {
            let length = side * value / sum;
            result.push(if vertical {
                Box2(b.0, b.1 + offset, thickness, length)
            } else {
                Box2(b.0 + offset, b.1, length, thickness)
            });
            offset += length;
        }
        if vertical {
            b.0 += thickness;
            b.2 -= thickness;
        } else {
            b.1 += thickness;
            b.3 -= thickness;
        }
        total -= sum;
        i = j;
    }
    result
}
struct Tree<'a> {
    weights: &'a [f64],
    levels: &'a [Vec<Option<&'a str>>],
    center: (f64, f64),
    ring: f64,
    round: bool,
}
impl Tree<'_> {
    // Higher levels are sparse: a label starts a group that ends at its next sibling.
    fn draw(
        &self,
        scene: &mut Scene,
        indices: std::ops::Range<usize>,
        depth: usize,
        Box2(x, y, w, h): Box2,
        (start, span): (f64, f64),
        color: usize,
    ) -> Result<()> {
        let row = &self.levels[depth];
        if row[indices.start].is_none() {
            return Err(BROKEN);
        }
        let total = self.weights[indices.clone()].iter().sum::<f64>();
        let mut offset = 0.;
        let mut i = indices.start;
        let mut siblings = Vec::new();
        while i < indices.end {
            let end = (i + 1..indices.end)
                .find(|&j| row[j].is_some())
                .unwrap_or(indices.end);
            siblings.push((i, end, self.weights[i..end].iter().sum::<f64>()));
            i = end;
        }
        siblings.sort_by(|a, b| b.2.total_cmp(&a.2));
        let rects = tiles(
            Box2(x, y, w, h),
            &siblings.iter().map(|s| s.2).collect::<Vec<_>>(),
        );
        for (sibling, (i, end, weight)) in siblings.into_iter().enumerate() {
            let fraction = weight / total;
            let label = row[i].ok_or(BROKEN)?.to_string();
            let col = if depth == 0 { sibling % 6 } else { color };
            let paint = accent(scene, col);
            let a = start + offset * span;
            let sweep = span * fraction;
            let children = depth + 1 < self.levels.len()
                && self.levels[depth + 1][i..end].iter().any(Option::is_some);
            if !children && end - i > 1 {
                return Err(BROKEN);
            }
            let rect = rects[sibling];
            let (tx, ty, width, font) = if self.round {
                let (cx, cy) = self.center;
                let inner = self.ring * (depth + 1) as f64;
                let outer = inner + self.ring;
                scene.push(Item::Drawing(
                    sector(cx, cy, outer, inner / outer, a, a + sweep),
                    paint,
                    "#ffffff".into(),
                    1.5,
                ))?;
                let angle = a + sweep / 2.;
                let r = (inner + outer) * 0.5;
                (
                    cx + r * angle.cos(),
                    cy + r * angle.sin(),
                    self.ring.min(r * sweep) * 0.9,
                    self.ring * 0.17,
                )
            } else {
                if !children {
                    scene.push(Item::Rect(rect, paint, "#ffffff".into(), 0.))?;
                }
                let font = 12_f64.min(rect.3 * 0.35);
                (
                    rect.0 + 5.,
                    rect.1 + rect.3 - 2. - font * 0.3,
                    rect.2 - 8.,
                    font,
                )
            };
            if children {
                self.draw(scene, i..end, depth + 1, rect, (a, sweep), col)?
            }
            if self.round {
                centered(scene, label, tx, ty + font * 0.3, font, width, "#ffffff")?;
            } else if depth == 0 || !children {
                let font = font.min(width / label_width(&label, 1.).max(1.));
                if font < 3. {
                    return Err(BAD);
                }
                scene.push(Item::Label(
                    tx,
                    if children {
                        rect.1 + font + 4.
                    } else {
                        ty + font * 0.3
                    },
                    font,
                    "#ffffff".into(),
                    label,
                    false,
                ))?;
            }
            offset += fraction;
        }
        Ok(())
    }
}

fn source<'a>(root: N<'a>, s: N) -> Result<N<'a>> {
    let id = child(s, "dataId")
        .and_then(|n| n.attribute("val"))
        .ok_or(BROKEN)?;
    let mut data = root
        .descendants()
        .filter(|n| n.has_tag_name((NS, "data")) && n.attribute("id") == Some(id));
    let d = data.next().ok_or(BROKEN)?;
    if data.next().is_some() {
        return Err(BROKEN);
    }
    Ok(d)
}

fn median(a: &[f64]) -> f64 {
    (a[(a.len() - 1) / 2] + a[a.len() / 2]) / 2.
}
fn quartiles(sorted: &[f64], inclusive: bool) -> Result<[f64; 3]> {
    if sorted.len() < 3 {
        return Err(BAD);
    }
    let half = (sorted.len() + usize::from(inclusive)) / 2;
    Ok([
        median(&sorted[..half]),
        median(sorted),
        median(&sorted[sorted.len() - half..]),
    ])
}
fn boxes<'a>(
    scene: &mut Scene,
    Box2(x, y, w, h): Box2,
    root: N<'a>,
    series: impl Iterator<Item = N<'a>>,
) -> Result<()> {
    let mut data = Vec::new();
    let mut scale = axes::Scale::default();
    let mut total = 0;
    for s in series {
        if attr(s, "layoutId") != "boxWhisker" {
            return Err(BAD);
        }
        if data.len() >= 32 {
            return Err(LIMIT);
        }
        let d = source(root, s)?;
        if child(d, "strDim").is_some() {
            return Err(BAD);
        }
        let mut v = amounts(d, "val")?;
        total += v.len();
        if total > 4096 {
            return Err(LIMIT);
        }
        for &val in &v {
            scale.add(val, true)?
        }
        v.sort_by(f64::total_cmp);
        let inclusive = match find(s, "statistics").map(|n| attr(n, "quartileMethod")) {
            Some("inclusive") => true,
            Some("exclusive") | None => false,
            _ => return Err(BAD),
        };
        let q = quartiles(&v, inclusive)?;
        data.push((v, q, find(s, "visibility")));
    }
    scale.round_range();
    let cy = |v| y + h * (1. - scale.fraction(v));
    for (f, label) in scale.ticks()? {
        let t = y + h * (1. - f);
        scene.push(Item::Line(x, t, x + w, t, "#dbe3ec".into()))?;
        centered(
            scene,
            label,
            x - w * 0.025,
            t,
            h * 0.04,
            w * 0.05,
            "#334766",
        )?;
    }
    let step = w / (data.len() as f64 + 3.);
    let left = x + step * 1.5;
    let ink = "#283d59";
    for (j, (v, [q1, q2, q3], vis)) in data.into_iter().enumerate() {
        let pad = (q3 - q1) * 1.5;
        let low = v.iter().copied().find(|n| *n >= q1 - pad).ok_or(BAD)?;
        let high = v
            .iter()
            .copied()
            .rev()
            .find(|n| *n <= q3 + pad)
            .ok_or(BAD)?;
        let u = left + step * (j as f64 + 0.5);
        let r = step * 0.45;
        scene.push(Item::Line(u, cy(low), u, cy(high), ink.into()))?;
        for z in [low, high] {
            scene.push(Item::Line(
                u - r * 0.45,
                cy(z),
                u + r * 0.45,
                cy(z),
                ink.into(),
            ))?
        }
        scene.push(Item::Rect(
            Box2(u - r, cy(q3), 2. * r, cy(q1) - cy(q3)),
            accent(scene, j),
            ink.into(),
            0.,
        ))?;
        scene.push(Item::Line(u - r, cy(q2), u + r, cy(q2), "#ffffff".into()))?;
        if vis.is_some_and(|n| matches!(attr(n, "meanMarker"), "1" | "true")) {
            let m = cy(v.iter().sum::<f64>() / v.len() as f64);
            for d in [-4., 4.] {
                scene.push(Item::Line(u - 4., m + d, u + 4., m - d, ink.into()))?
            }
        }
        if !vis.is_some_and(|n| matches!(attr(n, "outliers"), "0" | "false")) {
            for n in v {
                if n < low || n > high {
                    scene.push(Item::Oval(
                        Box2(u - 2., cy(n) - 2., 4., 4.),
                        ink.into(),
                        "none".into(),
                    ))?
                }
            }
        }
    }
    Ok(())
}

fn pareto_plot(
    scene: &mut Scene,
    Box2(x, y, w, h): Box2,
    counts: &[f64],
    low: f64,
    high: f64,
) -> Result<()> {
    let mut bins = counts.iter().copied().enumerate().collect::<Vec<_>>();
    bins.sort_by(|a, b| b.1.total_cmp(&a.1));
    let total = counts.iter().sum::<f64>();
    let width = w * 0.9;
    let step = width / bins.len() as f64;
    let interval = (high - low) / bins.len() as f64;
    let font = h * 0.037;
    for k in 0..=4 {
        let t = y + h * (1. - k as f64 / 4.);
        scene.push(Item::Line(x, t, x + width, t, "#dbe3ec".into()))?;
        centered(
            scene,
            format!("{}%", 25 * k),
            x + width + w * 0.05,
            t,
            font,
            w * 0.09,
            "#334766",
        )?;
        centered(
            scene,
            tick(bins[0].1 * k as f64 / 4.),
            x - w * 0.025,
            t,
            font,
            w * 0.05,
            "#334766",
        )?;
    }
    let mut sum = 0.;
    let mut prev = None;
    for (j, (idx, n)) in bins.iter().enumerate() {
        let center = x + step * (j as f64 + 0.5);
        let base = low + interval * (*idx as f64);
        let height = h * n / bins[0].1;
        scene.push(Item::Rect(
            Box2(center - step / 2., y + h - height, step, height),
            "#477dbc".into(),
            "#ffffff".into(),
            0.,
        ))?;
        centered(
            scene,
            format!(
                "{}{}, {}]",
                if *idx == 0 { "[" } else { "(" },
                tick(base),
                tick(base + interval)
            ),
            center,
            y + h + font * 1.3,
            font,
            step,
            "#334766",
        )?;
        sum += n;
        let t = y + h * (1. - sum / total);
        if let Some((a, b)) = prev {
            scene.push(Item::Line(a, b, center, t, "#cf5147".into()))?;
        }
        scene.push(Item::Oval(
            Box2(center - 3., t - 3., 6., 6.),
            "#cf5147".into(),
            "none".into(),
        ))?;
        prev = Some((center, t));
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct89_rectangles_partition_parent_by_weight() {
        let weights = [6., 5., 4., 4., 3., 1.];
        let cells = tiles(Box2(7., 11., 460., 200.), &weights);
        assert_eq!(cells.len(), weights.len());
        for (i, &Box2(x, y, w, h)) in cells.iter().enumerate() {
            assert!((w * h - 4000. * weights[i]).abs() < 1e-8);
            assert!(x >= 7. && y >= 11. && x + w <= 467.000001 && y + h <= 211.000001);
            for &Box2(a, b, c, d) in &cells[..i] {
                assert!(
                    x + w <= a + 1e-8
                        || a + c <= x + 1e-8
                        || y + h <= b + 1e-8
                        || b + d <= y + 1e-8
                );
            }
        }
    }
    #[test]
    fn ct63_bins_and_quartiles() {
        let (_, _, counts) = histogram(&[12., 10., 11., 13., 15.]).unwrap();
        assert_eq!(counts, [4., 1.]);
        assert!(histogram(&[3., 3.]).is_err());
        assert_eq!(
            quartiles(&[1., 2., 3., 4., 7.], false).unwrap(),
            [1.5, 3., 5.5]
        );
        assert_eq!(
            quartiles(&[1., 2., 3., 4., 7.], true).unwrap(),
            [2., 3., 4.]
        );
    }
    #[test]
    fn ct63_read_actual_chart_data() {
        let render = |extra: &str, idx: &str| {
            let xml=format!("<chartSpace xmlns='{NS}'><data id='0'><numDim type='val'><lvl ptCount='2'><pt idx='0'>2</pt><pt idx='{idx}'>-1</pt></lvl></numDim></data><series layoutId='waterfall'><dataId val='0'/></series>{extra}</chartSpace>");
            let d = parse(&xml).unwrap();
            let mut scene = Scene::default();
            draw(&mut scene, d.root_element(), Box2(0., 0., 450., 360.))?;
            Ok::<_, crate::error::PreviewError>(scene)
        };
        let out = render("", "1").unwrap();
        assert!(out
            .items
            .iter()
            .any(|v| matches!(v,Item::Rect(_,color,..) if color=="#cf5147")));
        assert!(render("", "0").is_err());
        assert!(render("<series layoutId='regionMap'/>", "1").is_err());
    }
}
