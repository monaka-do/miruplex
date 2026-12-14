mod axes;
use super::*;
const PALETTE: [&str; 6] = [
    "#2455de", "#08a897", "#e68740", "#8456ce", "#c64366", "#4789bb",
];
fn tick(value: f64) -> String {
    if value == 0. {
        return "0".into();
    }
    if !(0.001..10000.).contains(&value.abs()) {
        return format!("{value:.2e}");
    }
    let s = format!("{value:.4}");
    s.trim_end_matches('0').trim_end_matches('.').into()
}
fn values(n: N) -> Result<Vec<String>> {
    let count = find(n, "ptCount")
        .and_then(|p| attr(p, "val").parse::<usize>().ok())
        .ok_or(BROKEN)?;
    if count == 0 || count > 4096 {
        return Err(BAD);
    }
    let mut points = vec![None; count];
    for pt in n.descendants().filter(|p| p.has_tag_name("pt")) {
        let i = attr(pt, "idx").parse::<usize>().map_err(|_| BROKEN)?;
        let v = child(pt, "v").and_then(|v| v.text()).ok_or(BROKEN)?;
        if v.len() > 1024
            || points
                .get_mut(i)
                .ok_or(BROKEN)?
                .replace(v.to_owned())
                .is_some()
        {
            return Err(BROKEN);
        }
    }
    points.into_iter().collect::<Option<Vec<_>>>().ok_or(BROKEN)
}
fn nums(n: N) -> Result<Vec<f64>> {
    values(n)?
        .iter()
        .map(|s| {
            s.parse::<f64>()
                .ok()
                .filter(|v| v.is_finite() && v.abs() < 1e100)
                .ok_or(BROKEN)
        })
        .collect()
}
pub(super) fn draw(scene: &mut Scene, root: N, Box2(x, y, w, h): Box2) -> Result<()> {
    let plot = find(root, "plotArea").ok_or(BROKEN)?;
    if find(plot, "logBase").is_some() {
        return Err(BAD);
    }
    let mut axes = axes::Axes::parse(plot)?;
    let mut sets = Vec::new();
    let mut labels = Vec::new();
    let mut count = 0;
    let mut total = 0;
    for chart in plot
        .children()
        .filter(|n| n.is_element() && n.tag_name().name().ends_with("Chart"))
    {
        let kind = chart.tag_name().name();
        if !matches!(
            kind,
            "barChart" | "lineChart" | "areaChart" | "pieChart" | "scatterChart"
        ) || child(chart, "grouping")
            .is_some_and(|v| matches!(attr(v, "val"), "stacked" | "percentStacked"))
        {
            return Err(BAD);
        }
        let horizontal = child(chart, "barDir").is_some_and(|n| attr(n, "val") == "bar");
        let side = axes.bind(chart, horizontal)?;
        let series = chart
            .children()
            .filter(|n| n.has_tag_name("ser"))
            .collect::<Vec<_>>();
        if series.is_empty() {
            return Err(BROKEN);
        }
        for s in series {
            let scatter = kind == "scatterChart";
            let ys = nums(child(s, if scatter { "yVal" } else { "val" }).ok_or(BROKEN)?)?;
            if !scatter && count != 0 && count != ys.len() {
                return Err(BAD);
            }
            count = ys.len();
            total += count;
            if sets.len() >= 32 || total > 4096 {
                return Err(LIMIT);
            }
            let xs = if scatter {
                nums(child(s, "xVal").ok_or(BROKEN)?)?
            } else {
                vec![]
            };
            if scatter && xs.len() != count {
                return Err(BROKEN);
            }
            if let Some(cat) = child(s, "cat") {
                let v = values(cat)?;
                if v.len() != count || (!labels.is_empty() && labels != v) {
                    return Err(BAD);
                }
                labels = v;
            }
            for &v in &ys {
                axes.y[side].add(v, true)?;
            }
            for &v in &xs {
                axes.x.add(v, false)?;
            }
            let title = child(s, "tx")
                .and_then(|t| find(t, "v"))
                .and_then(|n| n.text())
                .unwrap_or("");
            let paint = child(s, "spPr").and_then(|sp| {
                if kind == "lineChart" {
                    child(sp, "ln")
                } else {
                    Some(sp)
                }
            });
            let fallback = PALETTE[sets.len() % PALETTE.len()];
            let color = paint
                .map(|v| scene.color(v, fallback))
                .unwrap_or_else(|| fallback.into());
            sets.push((kind, horizontal, ys, xs, title, color, side));
        }
    }
    if sets.is_empty() {
        return Err(BROKEN);
    }
    let size = (w / 34.).min(h / 12.).clamp(3., 18.);
    let (l, t, pw, ph) = (
        x + size * 3.,
        y + size * 2.,
        w - size * if axes.dual { 7. } else { 4. },
        h - size * 4.,
    );
    if pw <= 0. || ph <= 0. {
        return Err(BAD);
    }
    let scatter = sets[0].0 == "scatterChart";
    let horizontal = sets[0].1;
    if sets
        .iter()
        .any(|s| s.1 != horizontal || (s.0 == "scatterChart") != scatter)
    {
        return Err(BAD);
    }
    let ink = "#334766";
    scene.approximate = true;
    if axes.dual && !(sets.iter().any(|s| s.6 == 0) && sets.iter().any(|s| s.6 == 1)) {
        return Err(BAD);
    }
    if sets[0].0 != "pieChart" {
        if horizontal {
            let axis = l + axes.y[0].fraction(0.) * pw;
            scene.push(Item::Line(axis, t, axis, t + ph, ink.into()))?;
        } else {
            for side in 0..=usize::from(axes.dual) {
                let scale = axes.y[side];
                let zero = t + ph * (1. - scale.fraction(0.));
                let color = if axes.dual {
                    sets.iter().find(|s| s.6 == side).ok_or(BROKEN)?.5.as_str()
                } else {
                    ink
                };
                if side == 0 {
                    scene.push(Item::Line(l, zero, l + pw, zero, "#b1c3dd".into()))?;
                }
                for (fraction, label) in scale.ticks()? {
                    let line_y = t + ph * (1. - fraction);
                    if side == 0 && (line_y - zero).abs() > 1. {
                        scene.push(Item::Line(l, line_y, l + pw, line_y, "#e4ebf6".into()))?;
                    }
                    let font = size.min(size * 4.3 / label.len() as f64);
                    let tx = if side == 0 { x } else { l + pw + size * 0.55 };
                    scene.push(Item::Label(
                        tx,
                        line_y + font * 0.32,
                        font,
                        color.into(),
                        label,
                        false,
                    ))?;
                }
            }
        }
    }
    if scatter {
        for (fraction, label) in axes.x.ticks()? {
            scene.push(Item::Label(
                l + pw * fraction - size * 0.28 * label.len() as f64,
                t + ph + size * 1.45,
                size,
                ink.into(),
                label,
                false,
            ))?;
        }
    }
    let bars = sets.iter().filter(|s| s.0 == "barChart").count();
    let mut bar_slot = 0;
    for (j, (kind, _, ys, xs, title, color, side)) in sets.iter().enumerate() {
        let scale = axes.y[*side];
        let cy = |v: f64| t + ph * (1. - scale.fraction(v));
        let zero = cy(0.);
        let c = color.as_str();
        let slot = bar_slot;
        if *kind == "barChart" {
            bar_slot += 1;
        }
        scene.push(Item::Label(
            l + j as f64 * pw / sets.len() as f64,
            y + size,
            size,
            c.into(),
            if axes.dual {
                format!("{}（{}軸）", title, if *side == 0 { "左" } else { "右" })
            } else {
                title.to_string()
            },
            true,
        ))?;
        if *kind == "pieChart" {
            let sum: f64 = ys.iter().sum();
            if sets.len() != 1 || sum <= 0. || ys.iter().any(|v| *v < 0.) {
                return Err(BAD);
            }
            let (cx, cy, r) = (l + pw * 0.27, t + ph / 2., (pw * 0.24).min(ph / 2.));
            let mut a = -std::f64::consts::FRAC_PI_2;
            for (i, v) in ys.iter().enumerate() {
                let b = a + std::f64::consts::TAU * v / sum;
                let color = PALETTE[i % 6].to_owned();
                if *v == sum {
                    scene.push(Item::Oval(
                        Box2(cx - r, cy - r, r * 2., r * 2.),
                        color.clone(),
                        "none".into(),
                    ))?
                } else if *v > 0. {
                    scene.push(Item::Path(
                        format!(
                            "M {cx} {cy} L {} {} A {r} {r} 0 {} 1 {} {} Z",
                            cx + r * a.cos(),
                            cy + r * a.sin(),
                            u8::from(*v > sum / 2.),
                            cx + r * b.cos(),
                            cy + r * b.sin()
                        ),
                        color.clone(),
                    ))?
                }
                scene.push(Item::Label(
                    l + pw * 0.56,
                    t + size * 1.35 * (i + 1) as f64,
                    size,
                    color,
                    format!(
                        "{}  {v}",
                        labels
                            .get(i)
                            .cloned()
                            .unwrap_or_else(|| (i + 1).to_string())
                    ),
                    true,
                ))?;
                a = b;
            }
            continue;
        }
        let step = pw / count as f64;
        let mut prev = None;
        let mut area = format!("M {} {zero}", l + step / 2.);
        for (i, &v) in ys.iter().enumerate() {
            let mut u = l + step * (i as f64 + 0.5);
            let z = cy(v);
            if scatter {
                u = l + pw * axes.x.fraction(xs[i]);
            }
            if j == 0 && !scatter {
                let text = labels
                    .get(i)
                    .cloned()
                    .unwrap_or_else(|| (i + 1).to_string());
                let (ax, ay) = if horizontal {
                    (x, t + ph * (1. - (i as f64 + 0.5) / count as f64))
                } else {
                    (u - size * 0.65, t + ph + size * 1.45)
                };
                scene.push(Item::Label(ax, ay, size, ink.into(), text, false))?;
            }
            match *kind {
                "barChart" => {
                    let ratio = 0.68 / bars as f64;
                    let width = step * ratio;
                    let bx = u - step * 0.34 + width * slot as f64;
                    let bar = if horizontal {
                        let x0 = l + scale.fraction(0.) * pw;
                        let x1 = l + scale.fraction(v) * pw;
                        Box2(
                            x0.min(x1),
                            t + ph * (1. - (bx - l + width) / pw),
                            (x1 - x0).abs(),
                            ph * width / pw,
                        )
                    } else {
                        Box2(bx, z.min(zero), width, (zero - z).abs())
                    };
                    scene.push(Item::Rect(
                        bar,
                        c.into(),
                        "none".into(),
                        width.min(16.) * 0.12,
                    ))?;
                }
                "areaChart" => {
                    write!(area, " L {u} {z}").map_err(|_| LIMIT)?;
                }
                _ => {
                    if !scatter {
                        if let Some((a, b)) = prev {
                            scene.push(Item::Line(a, b, u, z, c.into()))?
                        }
                    }
                    scene.push(Item::Oval(
                        Box2(u - 3., z - 3., 6., 6.),
                        c.into(),
                        "none".into(),
                    ))?;
                    prev = Some((u, z));
                }
            }
        }
        if *kind == "areaChart" {
            scene.push(Item::Path(
                format!("{area} L {} {zero} Z", l + pw - step / 2.),
                c.into(),
            ))?
        }
    }
    Ok(())
}
