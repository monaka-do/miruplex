mod axes;
pub(super) mod extended;
mod solid;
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
fn pie_value(v: f64, sum: f64, show: bool, pct: bool) -> String {
    if !pct {
        return v.to_string();
    }
    let percent = tick(v / sum * 100.);
    if show {
        format!("{v}（{percent}%）")
    } else {
        format!("{percent}%")
    }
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
fn caption(n: N) -> Result<String> {
    let text = n
        .descendants()
        .filter(|e| e.has_tag_name("t"))
        .filter_map(|e| e.text())
        .collect::<String>();
    let value = if text.is_empty() {
        find(n, "v").and_then(|e| e.text()).ok_or(BROKEN)?.into()
    } else {
        text
    };
    if value.len() > 2048 {
        return Err(LIMIT);
    }
    Ok(value)
}
fn enabled(n: N, key: &str) -> bool {
    child(n, key).is_some_and(|v| !matches!(attr(v, "val"), "0" | "false"))
}
fn label_width(text: &str, size: f64) -> f64 {
    size * text
        .chars()
        .map(|c| if c.is_ascii() { 0.57 } else { 1. })
        .sum::<f64>()
}
fn centered(
    scene: &mut Scene,
    text: String,
    x: f64,
    y: f64,
    size: f64,
    width: f64,
    color: &str,
) -> Result<()> {
    let font = size.min(width / label_width(&text, 1.).max(1.));
    if font < 3. {
        return Err(BAD);
    }
    scene.push(Item::Label(
        x - label_width(&text, font) * 0.5,
        y,
        font,
        color.into(),
        text,
        true,
    ))
}
pub(super) fn draw(scene: &mut Scene, root: N, Box2(x, y, w, h): Box2) -> Result<()> {
    let plot = find(root, "plotArea").ok_or(BROKEN)?;
    if find(plot, "logBase").is_some() {
        return Err(BAD);
    }
    let mut axes = axes::Axes::parse(plot)?;
    let chart_root = find(root, "chart").unwrap_or(root);
    let heading = child(chart_root, "title").map(caption).transpose()?;
    let legend = child(chart_root, "legend");
    let legend_pos = legend
        .and_then(|n| child(n, "legendPos"))
        .map(|p| attr(p, "val"))
        .unwrap_or("r");
    let mut solid = None;
    let mut layered = None;
    let mut stacked = false;
    let mut bases = Vec::new();
    let mut amounts = Vec::new();
    let mut stack = Vec::new();
    let mut connect = Vec::new();
    let mut bubbles = Vec::new();
    let mut largest = 0_f64;
    let mut hole = None;
    let mut radar = false;
    let mut stock = false;
    let groups = plot
        .children()
        .filter(|n| n.is_element() && n.tag_name().name().ends_with("Chart"))
        .count();
    let mut point_colors = Vec::new();
    let mut boxes = Vec::new();
    let mut sets = Vec::new();
    let mut labels = Vec::new();
    let mut count = 0;
    let mut total = 0;
    for chart in plot
        .children()
        .filter(|n| n.is_element() && n.tag_name().name().ends_with("Chart"))
    {
        if solid.is_some() {
            return Err(BAD);
        }
        let kind = match chart.tag_name().name() {
            "bar3DChart" | "pie3DChart" | "area3DChart" | "line3DChart" | "surface3DChart" => {
                if !sets.is_empty() || axes.dual {
                    return Err(BAD);
                }
                solid = Some(solid::View::read(chart_root, chart)?);
                if chart.has_tag_name("pie3DChart") {
                    "pieChart"
                } else if chart.has_tag_name("bar3DChart") {
                    if child(chart, "shape").is_some_and(|n| attr(n, "val") != "box")
                        || (child(chart, "grouping")
                            .map(|v| attr(v, "val"))
                            .unwrap_or("standard")
                            != "clustered"
                            && chart.children().filter(|n| n.has_tag_name("ser")).count() > 1)
                    {
                        layered = Some(chart)
                    }
                    "barChart"
                } else {
                    layered = Some(chart);
                    "lineChart"
                }
            }
            "doughnutChart" if groups == 1 => {
                let ratio = child(chart, "holeSize")
                    .map(|v| attr(v, "val"))
                    .unwrap_or("50")
                    .trim_end_matches('%')
                    .parse::<u32>()
                    .map_err(|_| BROKEN)?;
                if !(10..=90).contains(&ratio) {
                    return Err(BAD);
                }
                hole = Some(ratio as f64 / 100.);
                "pieChart"
            }
            "radarChart" if groups == 1 => {
                radar = true;
                "lineChart"
            }
            "stockChart" if groups == 1 => {
                stock = true;
                "lineChart"
            }
            "bubbleChart" if groups == 1 => "scatterChart",
            kind => kind,
        };
        if !matches!(
            kind,
            "barChart" | "lineChart" | "areaChart" | "pieChart" | "scatterChart"
        ) {
            return Err(BAD);
        }
        match child(chart, "grouping").map(|v| attr(v, "val")) {
            Some("stacked")
                if groups == 1
                    && matches!(kind, "barChart" | "areaChart")
                    && (solid.is_none() || layered.is_some()) =>
            {
                stacked = true
            }
            Some("stacked" | "percentStacked") => return Err(BAD),
            _ => {}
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
            connect.push(
                !scatter
                    || (child(chart, "scatterStyle").is_some_and(|style| {
                        matches!(
                            attr(style, "val"),
                            "line" | "lineMarker" | "smooth" | "smoothMarker"
                        )
                    }) && child(s, "spPr")
                        .and_then(|p| child(p, "ln"))
                        .and_then(|l| child(l, "noFill"))
                        .is_none()),
            );
            let mut ys = nums(child(s, if scatter { "yVal" } else { "val" }).ok_or(BROKEN)?)?;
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
            if stacked {
                amounts.push(ys.clone());
                stack.resize(count, [0., 0.]);
                bases.push(accumulate(&mut stack, &mut ys, kind == "barChart")?);
            }
            if chart.has_tag_name("bubbleChart") {
                let sizes = nums(child(s, "bubbleSize").ok_or(BROKEN)?)?;
                if sizes.len() != count || sizes.iter().any(|v| *v <= 0.) {
                    return Err(BAD);
                }
                largest = sizes.iter().copied().fold(largest, f64::max);
                bubbles.push(sizes);
            }
            for &v in &ys {
                axes.y[side].add(v, !stock)?;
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
            if solid.is_some() && kind == "pieChart" {
                if !sets.is_empty() {
                    return Err(BAD);
                }
                point_colors = (0..count).map(|i| PALETTE[i % 6].to_owned()).collect();
                let mut seen = BTreeSet::new();
                for p in s.children().filter(|p| p.has_tag_name("dPt")) {
                    let i = attr(child(p, "idx").ok_or(BROKEN)?, "val")
                        .parse::<usize>()
                        .map_err(|_| BROKEN)?;
                    if i >= count || !seen.insert(i) {
                        return Err(BROKEN);
                    }
                    if let Some(props) = child(p, "spPr") {
                        point_colors[i] = scene.color(props, &point_colors[i]);
                    }
                }
            }
            let flags = child(s, "dLbls").or_else(|| child(chart, "dLbls"));
            if flags.is_some_and(|n| {
                child(n, "dLbl").is_some()
                    || enabled(n, "showSerName")
                    || (enabled(n, "showCatName") && kind != "pieChart")
                    || (enabled(n, "showPercent") && kind != "pieChart")
            }) {
                return Err(BAD);
            }
            let show = flags.is_some_and(|n| enabled(n, "showVal") && !enabled(n, "delete"));
            let pct = flags.is_some_and(|n| enabled(n, "showPercent"));
            sets.push((kind, horizontal, ys, xs, title, color, side, show, pct));
        }
    }
    if sets.is_empty() {
        return Err(BROKEN);
    }
    let size = (w / 34.).min(h / 12.).clamp(3., 18.);
    let pie = sets[0].0 == "pieChart";
    let heading_h = if heading.is_some() { size * 1.85 } else { 0. };
    let bottom = !pie && legend.is_some() && legend_pos == "b";
    let side_legend = !pie && legend.is_some() && matches!(legend_pos, "l" | "r" | "tr");
    let side_w = if side_legend { w * 0.25 } else { 0. };
    let top_key = !bottom && !side_legend;
    let l = x + size * 3. + if legend_pos == "l" { side_w } else { 0. };
    let t = y + heading_h + size * if top_key { 2. } else { 1. };
    let pw = w - side_w - size * if axes.dual { 7. } else { 4. };
    let inset = if solid.is_some() && !pie {
        w.min(h) * 0.075
    } else {
        0.
    };
    let l = l + inset;
    let t = t + inset;
    let pw = pw - 2. * inset;
    let has_axis_title = plot.children().any(|n| child(n, "title").is_some());
    let pad = if has_axis_title { size * 1.5 } else { 0. };
    let l = l + pad;
    let pw = pw - 2. * pad;
    let ph = h
        - 2. * inset
        - heading_h
        - size
            * (if top_key {
                4.
            } else if bottom {
                5.
            } else {
                3.
            })
        - pad;
    if let Some(text) = heading {
        centered(
            scene,
            text,
            x + w / 2.,
            y + size * 1.15,
            size * 1.16,
            w,
            "#162d52",
        )?;
    }
    for axis in plot
        .children()
        .filter(|n| matches!(n.tag_name().name(), "catAx" | "valAx" | "dateAx"))
    {
        if let Some(title) = child(axis, "title") {
            let pos = attr(child(axis, "axPos").ok_or(BROKEN)?, "val");
            let text = caption(title)?;
            match pos {
                "b" | "t" => centered(
                    scene,
                    text,
                    l + pw / 2.,
                    y + h - size * if bottom { 1.8 } else { 0.2 },
                    size * 0.85,
                    pw,
                    "#334766",
                )?,
                "l" | "r" => {
                    let cx = if pos == "l" {
                        l - size * 3.5
                    } else {
                        l + pw + size * 3.6
                    };
                    let cy = t + ph / 2.;
                    scene.push(Item::Group(format!("rotate(-90 {cx} {cy})")))?;
                    centered(scene, text, cx, cy, size * 0.85, ph, "#334766")?;
                    scene.push(Item::End)?;
                }
                _ => return Err(BAD),
            }
        }
    }
    if pw <= 0. || ph <= 0. {
        return Err(BAD);
    }
    if let Some(chart) = layered {
        scene.approximate = true;
        let rows = sets
            .iter()
            .map(|s| (s.2.as_slice(), s.4, s.5.as_str()))
            .collect::<Vec<_>>();
        return solid.ok_or(BAD)?.layers(
            scene,
            chart,
            Box2(x, y + heading_h, w, h - heading_h),
            axes.y[0],
            &rows,
            &labels,
            &bases,
        );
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
    if stock && !matches!(sets.len(), 3 | 4) {
        return Err(BAD);
    }
    if radar && count < 3 {
        return Err(BAD);
    }
    if sets[0].0 != "pieChart" && !radar {
        if horizontal {
            for (fraction, text) in axes.y[0].ticks()? {
                let u = l + pw * fraction;
                scene.push(Item::Line(u, t, u, t + ph, "#e4ebf6".into()))?;
                centered(scene, text, u, t + ph + size * 1.4, size, pw / 5., ink)?;
            }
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
                    let tx = if side == 0 {
                        l - size * 3.
                    } else {
                        l + pw + size * 0.55
                    };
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
    let mut data_labels = Vec::new();
    let mut bar_slot = 0;
    for (j, (kind, _, ys, xs, title, color, side, show, pct)) in sets.iter().enumerate() {
        let scale = axes.y[*side];
        let cy = |v: f64| t + ph * (1. - scale.fraction(v));
        let zero = cy(0.);
        let c = color.as_str();
        let slot = bar_slot;
        if *kind == "barChart" {
            bar_slot += 1;
        }
        let key = if axes.dual {
            format!("{}（{}軸）", title, if *side == 0 { "左" } else { "右" })
        } else {
            title.to_string()
        };
        let (kx, ky, kw) = if side_legend {
            (
                if legend_pos == "l" { x } else { x + w - side_w },
                t + size * 1.6 * (j + 1) as f64,
                side_w,
            )
        } else {
            let width = pw / sets.len() as f64;
            (
                l + j as f64 * width,
                if bottom {
                    y + h - size * 0.15
                } else {
                    y + heading_h + size
                },
                width,
            )
        };
        if !key.is_empty() && !stock {
            let mark = if legend.is_some() { size * 1.2 } else { 0. };
            let font = size.min((kw - mark) / label_width(&key, 1.).max(1.));
            if font < 3. || ky > y + h {
                return Err(BAD);
            }
            if mark > 0. {
                scene.push(Item::Rect(
                    Box2(kx, ky - font * 0.77, font * 0.77, font * 0.77),
                    c.into(),
                    "none".into(),
                    2.,
                ))?;
            }
            scene.push(Item::Label(kx + mark, ky, font, c.into(), key, true))?;
        }
        if *kind == "pieChart" {
            if let Some(view) = solid {
                view.pie(
                    scene,
                    Box2(l, t, pw, ph),
                    ys,
                    &labels,
                    &point_colors,
                    size,
                    (*show, *pct),
                )?;
                continue;
            }
            let sum: f64 = ys.iter().sum();
            if sets.len() != 1 || sum <= 0. || ys.iter().any(|v| *v < 0.) {
                return Err(BAD);
            }
            let (cx, cy, r) = (l + pw * 0.27, t + ph / 2., (pw * 0.24).min(ph / 2.));
            let mut a = -std::f64::consts::FRAC_PI_2;
            for (i, v) in ys.iter().enumerate() {
                let b = a + std::f64::consts::TAU * v / sum;
                let color = PALETTE[i % 6].to_owned();
                if let Some(ratio) = hole {
                    if *v > 0. {
                        let path = sector(cx, cy, r, ratio, a, b);
                        scene.push(Item::Path(path, color.clone()))?;
                    }
                } else if *v == sum {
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
                        "{}  {}",
                        labels
                            .get(i)
                            .cloned()
                            .unwrap_or_else(|| (i + 1).to_string()),
                        pie_value(*v, sum, *show, *pct)
                    ),
                    true,
                ))?;
                a = b;
            }
            continue;
        }
        if radar {
            let rad = pw.min(ph) * 0.38;
            let coord = |i: usize, frac: f64| {
                let angle = std::f64::consts::TAU * i as f64 / count as f64;
                (
                    l + pw * 0.5 + rad * frac * angle.sin(),
                    t + ph * 0.5 - rad * frac * angle.cos(),
                )
            };
            for i in 0..count {
                let next = (i + 1) % count;
                if j == 0 {
                    let (a, b) = coord(i, 1.);
                    scene.push(Item::Line(
                        l + pw * 0.5,
                        t + ph * 0.5,
                        a,
                        b,
                        "#aabacc".into(),
                    ))?;
                    for k in 1..=4 {
                        let (x, y) = coord(i, k as f64 / 4.);
                        let (u, v) = coord(next, k as f64 / 4.);
                        scene.push(Item::Line(x, y, u, v, "#dbe3ec".into()))?;
                    }
                    let (x, y) = coord(i, 1.2);
                    centered(
                        scene,
                        labels
                            .get(i)
                            .cloned()
                            .unwrap_or_else(|| (i + 1).to_string()),
                        x,
                        y + size * 0.35,
                        size,
                        pw * 0.27,
                        ink,
                    )?;
                }
                let (a, b) = coord(i, scale.fraction(ys[i]));
                let (x, y) = coord(next, scale.fraction(ys[next]));
                scene.push(Item::Line(a, b, x, y, c.into()))?;
                scene.push(Item::Oval(
                    Box2(a - 2., b - 2., 4., 4.),
                    c.into(),
                    "none".into(),
                ))?;
            }
            continue;
        }
        if stock && j != 0 {
            continue;
        }
        let step = pw / count as f64;
        let mut prev = None;
        let mut area = format!(
            "M {} {}",
            l + step / 2.,
            if stacked { cy(bases[j][0]) } else { zero }
        );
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
                    (
                        l - size * 3.,
                        t + ph * (1. - (i as f64 + 0.5) / count as f64),
                    )
                } else {
                    (u - size * 0.65, t + ph + size * 1.45)
                };
                scene.push(Item::Label(ax, ay, size, ink.into(), text, false))?;
            }
            let mut label_x = u;
            let mut label_center_y = None;
            let base = if stacked { bases[j][i] } else { 0. };
            let zero = cy(base);
            if stock {
                let k = sets.len() - 3;
                let (hi, lo, close) = (sets[k].2[i], sets[k + 1].2[i], sets[k + 2].2[i]);
                if !(lo..=hi).contains(&close) {
                    return Err(BROKEN);
                }
                scene.push(Item::Line(u, cy(hi), u, cy(lo), ink.into()))?;
                if k == 1 {
                    let open = ys[i];
                    if !(lo..=hi).contains(&open) {
                        return Err(BROKEN);
                    }
                    scene.push(Item::Rect(
                        Box2(
                            u - step * 0.22,
                            cy(open).min(cy(close)),
                            step * 0.44,
                            (cy(open) - cy(close)).abs().max(1.),
                        ),
                        if close >= open { "#ffffff" } else { ink }.into(),
                        ink.into(),
                        0.,
                    ))?;
                } else {
                    scene.push(Item::Line(
                        u,
                        cy(close),
                        u + step * 0.21,
                        cy(close),
                        ink.into(),
                    ))?;
                    for (v, col) in [(hi, PALETTE[0]), (lo, PALETTE[1]), (close, PALETTE[2])] {
                        scene.push(Item::Oval(
                            Box2(u - 2., cy(v) - 2., 4., 4.),
                            col.into(),
                            "none".into(),
                        ))?;
                    }
                }
                continue;
            }
            match *kind {
                "barChart" => {
                    let ratio = if stacked { 0.68 } else { 0.68 / bars as f64 };
                    let width = step * ratio;
                    let bx = u - step * 0.34 + width * if stacked { 0. } else { slot as f64 };
                    label_x = bx + width / 2.;
                    let bar = if horizontal {
                        let x0 = l + scale.fraction(base) * pw;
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
                    if horizontal {
                        label_x = l + scale.fraction(v) * pw;
                        label_center_y = Some(bar.1 + bar.3 / 2.);
                    }
                    if solid.is_some() {
                        boxes.push((bar, c.to_owned()));
                    } else {
                        scene.push(Item::Rect(
                            bar,
                            c.into(),
                            "none".into(),
                            width.min(16.) * 0.12,
                        ))?;
                    }
                }
                "areaChart" => {
                    write!(area, " L {u} {z}").map_err(|_| LIMIT)?;
                }
                _ => {
                    if connect[j] {
                        if let Some((a, b)) = prev {
                            scene.push(Item::Line(a, b, u, z, c.into()))?
                        }
                    }
                    let r = if bubbles.is_empty() {
                        3.
                    } else {
                        ph.min(pw) * 0.095 * (bubbles[j][i] / largest).sqrt()
                    };
                    scene.push(Item::Oval(
                        Box2(u - r, z - r, 2. * r, 2. * r),
                        c.into(),
                        "none".into(),
                    ))?;
                    prev = Some((u, z));
                }
            }
            if *show {
                let v = if stacked { amounts[j][i] } else { v };
                let font = size * 0.86;
                let label_y = if z < t + font {
                    z + font * 1.4
                } else {
                    z - font * 0.42
                };
                let value = if scale.percent {
                    format!("{}%", tick(100. * v))
                } else {
                    v.to_string()
                };
                let bw = (label_width(&value, font) + font * 0.7).min(step);
                let label_y = label_center_y.map_or(label_y, |center| center + font * 0.35);
                label_x = label_x.clamp(l + bw / 2., (l + pw - bw / 2.).max(l + bw / 2.));
                data_labels.push((value, label_x, label_y, font, step));
            }
        }
        if *kind == "areaChart" {
            if stacked {
                for i in (0..count).rev() {
                    write!(
                        area,
                        " L {} {}",
                        l + step * (i as f64 + 0.5),
                        cy(bases[j][i])
                    )
                    .map_err(|_| LIMIT)?;
                }
            } else {
                write!(area, " L {} {zero}", l + pw - step / 2.).map_err(|_| LIMIT)?;
            }
            area.push_str(" Z");
            scene.push(Item::Path(area, c.into()))?
        }
    }
    if let Some(view) = solid {
        if !pie {
            view.bars(scene, Box2(l, t, pw, ph), horizontal, boxes)?;
        }
    }
    for (value, u, z, font, step) in data_labels {
        let bw = (label_width(&value, font) + font * 0.7).min(step);
        scene.push(Item::Rect(
            Box2(u - bw / 2., z - font, bw, font * 1.25),
            "#ffffff".into(),
            "none".into(),
            3.,
        ))?;
        centered(scene, value, u, z, font, bw, "#162d52")?;
    }
    Ok(())
}

// Columns diverge at zero. Stacked areas follow the signed cumulative sum.
fn accumulate(stack: &mut [[f64; 2]], values: &mut [f64], diverge: bool) -> Result<Vec<f64>> {
    if stack.len() != values.len() {
        return Err(BROKEN);
    }
    let mut bases = Vec::with_capacity(values.len());
    for (pair, v) in stack.iter_mut().zip(values) {
        let sum = &mut pair[usize::from(diverge && *v < 0.)];
        bases.push(*sum);
        *sum += *v;
        *v = *sum;
    }
    Ok(bases)
}
// Two arcs per boundary handle the single nonzero slice as well.
fn sector(cx: f64, cy: f64, r: f64, hole: f64, a: f64, b: f64) -> String {
    let mid = (a + b) * 0.5;
    let pt = |k: f64, t: f64| format!("{} {}", cx + k * t.cos(), cy + k * t.sin());
    let q = r * hole;
    format!(
        "M {} A {r} {r} 0 0 1 {} A {r} {r} 0 0 1 {} L {} A {q} {q} 0 0 0 {} A {q} {q} 0 0 0 {} Z",
        pt(r, a),
        pt(r, mid),
        pt(r, b),
        pt(q, b),
        pt(q, mid),
        pt(q, a)
    )
}

#[cfg(test)]
mod more_tests {
    use super::*;
    #[test]
    fn ct62_stack_signed_values() {
        for diverge in [true, false] {
            let mut sums = [[0.; 2]; 2];
            let mut row = [12., 19.];
            accumulate(&mut sums, &mut row, diverge).unwrap();
            let mut next = [8., -5.];
            let bases = accumulate(&mut sums, &mut next, diverge).unwrap();
            assert_eq!(bases[0], 12.);
            assert_eq!(next, if diverge { [20., -5.] } else { [20., 14.] });
            assert_eq!(bases[1], if diverge { 0. } else { 19. });
        }
    }
    #[test]
    fn ct62_ring_has_inner_boundary() {
        let d = sector(0., 0., 10., 0.5, 0., std::f64::consts::TAU);
        assert_eq!(d.matches(" A ").count(), 4);
        assert!(d.contains(" A 5 5 0 0 0 "));
    }
}
