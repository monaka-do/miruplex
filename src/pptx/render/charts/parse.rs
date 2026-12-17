use super::*;

impl LineStyle {
    fn parse(s: N, chart: N, paint: Option<N>, scatter: bool) -> Self {
        let connect = !scatter
            || (child(chart, "scatterStyle").is_some_and(|style| {
                matches!(
                    attr(style, "val"),
                    "line" | "lineMarker" | "smooth" | "smoothMarker"
                )
            }) && child(s, "spPr")
                .and_then(|p| child(p, "ln"))
                .and_then(|l| child(l, "noFill"))
                .is_none());
        let marker = child(s, "marker").filter(|_| chart.has_tag_name("lineChart"));
        let no_marker = marker
            .and_then(|m| child(m, "symbol"))
            .is_some_and(|n| attr(n, "val") == "none");
        let radius = marker
            .and_then(|m| child(m, "size"))
            .and_then(|n| attr(n, "val").parse::<u8>().ok())
            .map(|pt| f64::from(pt.clamp(2, 72)) * 2. / 3.);
        let line = paint.filter(|_| chart.has_tag_name("lineChart"));
        let dashed = line
            .and_then(|n| child(n, "prstDash"))
            .is_some_and(|n| attr(n, "val") == "dash");
        let pen = line
            .and_then(|n| attr(n, "w").parse::<u32>().ok())
            .map(|w| (w as f64 / 9525.).clamp(0.25, 32.));
        Self {
            connect,
            no_marker,
            radius,
            dashed,
            pen,
        }
    }
}
impl<'a> Labels<'a> {
    fn parse(s: N<'a>, chart: N<'a>, kind: ChartKind, count: usize) -> Result<Self> {
        let flags = child(s, "dLbls").or_else(|| child(chart, "dLbls"));
        if flags.is_some_and(|n| {
            (child(n, "dLbl").is_some() && !chart.has_tag_name("lineChart"))
                || enabled(n, "showSerName")
                || (enabled(n, "showCatName") && kind != ChartKind::Pie)
                || (enabled(n, "showPercent") && kind != ChartKind::Pie)
        }) {
            return Err(BAD);
        }
        let show = flags.is_some_and(|n| enabled(n, "showVal") && !enabled(n, "delete"));
        let code = flags
            .and_then(|n| child(n, "numFmt"))
            .map(|n| attr(n, "formatCode"))
            .unwrap_or("");
        let outside = flags
            .and_then(|n| child(n, "dLblPos"))
            .is_some_and(|n| attr(n, "val") == "outEnd");
        let mut point_labels = BTreeMap::new();
        if let Some(flags) = flags {
            for label in flags.children().filter(|n| n.has_tag_name("dLbl")) {
                let i = point_index(label, count)?;
                if enabled(label, "showSerName")
                    || enabled(label, "showCatName")
                    || enabled(label, "showPercent")
                {
                    return Err(BAD);
                }
                let custom = child(label, "tx").map(caption).transpose()?;
                let visible = !enabled(flags, "delete")
                    && !enabled(label, "delete")
                    && (custom.is_some()
                        || if child(label, "showVal").is_some() {
                            enabled(label, "showVal")
                        } else {
                            show
                        });
                let pos = child(label, "dLblPos")
                    .map(|n| attr(n, "val"))
                    .unwrap_or("t");
                if point_labels
                    .insert(
                        i,
                        PointLabel {
                            visible,
                            text: custom,
                            position: pos,
                        },
                    )
                    .is_some()
                {
                    return Err(BROKEN);
                }
            }
        }
        let pct = flags.is_some_and(|n| enabled(n, "showPercent"));
        Ok(Self {
            code,
            outside,
            points: point_labels,
            show_value: show,
            show_percent: pct,
        })
    }
}

impl<'a> Chart<'a> {
    pub(super) fn parse(scene: &Scene, root: N<'a>) -> Result<Self> {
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
        let right_key = legend.is_some() && matches!(legend_pos, "r" | "");
        let mut solid = None;
        let mut layered = None;
        let mut stacked = false;
        let mut stack = Vec::new();
        let mut largest = 0_f64;
        let mut hole = None;
        let mut radar = false;
        let mut stock = false;
        let groups = plot
            .children()
            .filter(|n| n.is_element() && n.tag_name().name().ends_with("Chart"))
            .count();
        let mut point_colors = Vec::new();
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
                        ChartKind::Pie
                    } else if chart.has_tag_name("bar3DChart") {
                        if (right_key
                            && child(chart, "barDir").is_some_and(|v| attr(v, "val") == "col")
                            && !chart
                                .descendants()
                                .any(|n| n.has_tag_name("showVal") && attr(n, "val") != "0"))
                            || child(chart, "shape").is_some_and(|n| attr(n, "val") != "box")
                            || (child(chart, "grouping")
                                .map(|v| attr(v, "val"))
                                .unwrap_or("standard")
                                != "clustered"
                                && chart.children().filter(|n| n.has_tag_name("ser")).count() > 1)
                        {
                            layered = Some(chart)
                        }
                        ChartKind::Bar
                    } else {
                        layered = Some(chart);
                        ChartKind::Line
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
                    ChartKind::Pie
                }
                "radarChart" if groups == 1 => {
                    radar = true;
                    ChartKind::Line
                }
                "stockChart" if groups == 1 => {
                    stock = true;
                    ChartKind::Line
                }
                "bubbleChart" if groups == 1 => ChartKind::Scatter,
                "barChart" => ChartKind::Bar,
                "lineChart" => ChartKind::Line,
                "areaChart" => ChartKind::Area,
                "pieChart" => ChartKind::Pie,
                "scatterChart" => ChartKind::Scatter,
                _ => return Err(BAD),
            };
            match child(chart, "grouping").map(|v| attr(v, "val")) {
                Some("stacked")
                    if groups == 1
                        && matches!(kind, ChartKind::Bar | ChartKind::Area)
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
                let scatter = kind == ChartKind::Scatter;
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
                let stacked_values = if stacked {
                    let amounts = ys.clone();
                    stack.resize(count, [0., 0.]);
                    let bases = accumulate(&mut stack, &mut ys, kind == ChartKind::Bar)?;
                    Some(StackedValues { bases, amounts })
                } else {
                    None
                };
                let bubble_sizes = if chart.has_tag_name("bubbleChart") {
                    let sizes = nums(child(s, "bubbleSize").ok_or(BROKEN)?)?;
                    if sizes.len() != count || sizes.iter().any(|v| *v <= 0.) {
                        return Err(BAD);
                    }
                    largest = sizes.iter().copied().fold(largest, f64::max);
                    Some(sizes)
                } else {
                    None
                };
                for &v in &ys {
                    axes.y[side].add(v, !stock)?;
                }
                let extras = s
                    .children()
                    .filter(|n| n.has_tag_name("trendline") || n.has_tag_name("errBars"))
                    .count();
                let mut overlay = analysis::Overlay::default();
                if extras > 0 {
                    if horizontal
                        || stacked
                        || solid.is_some()
                        || !matches!(kind, ChartKind::Bar | ChartKind::Line)
                        || (kind == ChartKind::Bar
                            && chart.children().filter(|n| n.has_tag_name("ser")).count() != 1)
                        || extras
                            > usize::from(child(s, "trendline").is_some())
                                + usize::from(child(s, "errBars").is_some())
                    {
                        return Err(BAD);
                    }
                    overlay = analysis::Overlay::read(s, &ys, &mut axes.y[side])?;
                }
                for &v in &xs {
                    axes.x.add(v, false)?;
                }
                let title = child(s, "tx")
                    .and_then(|t| find(t, "v"))
                    .and_then(|n| n.text())
                    .unwrap_or("");
                let paint = child(s, "spPr").and_then(|sp| {
                    if kind == ChartKind::Line {
                        child(sp, "ln")
                    } else {
                        Some(sp)
                    }
                });
                let line = LineStyle::parse(s, chart, paint, scatter);
                let invert = enabled(s, "invertIfNegative");
                let mut point_fills = BTreeMap::new();
                let index = child(s, "idx")
                    .and_then(|n| attr(n, "val").parse().ok())
                    .unwrap_or(sets.len());
                let default_color = accent(scene, index);
                let fallback = default_color.as_str();
                let color = paint
                    .map(|v| scene.color(v, fallback))
                    .unwrap_or_else(|| fallback.into());
                if solid.is_some() && kind == ChartKind::Pie {
                    if !sets.is_empty() {
                        return Err(BAD);
                    }
                    point_colors = (0..count).map(|i| accent(scene, i)).collect();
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
                if matches!(kind, ChartKind::Bar | ChartKind::Pie) && solid.is_none() {
                    let mut seen = BTreeSet::new();
                    for point in s.children().filter(|n| n.has_tag_name("dPt")) {
                        let i = point_index(point, count)?;
                        if !seen.insert(i) {
                            return Err(BROKEN);
                        }
                        if let Some(props) =
                            child(point, "spPr").filter(|p| child(*p, "solidFill").is_some())
                        {
                            point_fills.insert(i, scene.color(props, &color));
                        }
                    }
                }
                sets.push(Series {
                    stack: stacked_values,
                    bubble_sizes,
                    overlay,
                    line,
                    invert,
                    point_fills,
                    labels: Labels::parse(s, chart, kind, count)?,
                    kind,
                    horizontal,
                    values: ys,
                    x_values: xs,
                    title,
                    color,
                    side,
                });
            }
        }
        if sets.is_empty() {
            return Err(BROKEN);
        }
        let analytical = sets.iter().any(|s| s.overlay.active());
        let flat = !radar && solid.is_none() && sets[0].kind != ChartKind::Pie;
        if flat && !analytical {
            for scale in &mut axes.y {
                scale.auto_range();
            }
            axes.x.auto_range();
        }
        if analytical {
            for scale in &mut axes.y {
                scale.round_range();
            }
        }
        let vary = sets.len() == 1
            && sets[0].kind == ChartKind::Bar
            && child(plot, "barChart").is_some_and(|v| enabled(v, "varyColors"))
            && solid.is_none();
        let palette: Vec<_> = (0..6).map(|i| accent(scene, i)).collect();
        let gap = child(plot, "barChart")
            .and_then(|c| child(c, "gapWidth"))
            .and_then(|n| attr(n, "val").trim_end_matches('%').parse::<u32>().ok())
            .map(|v| 100. / (100. + v.min(500) as f64))
            .unwrap_or(0.68);
        let pie = sets[0].kind == ChartKind::Pie;
        let solid_key = solid.is_some() && right_key;
        if solid.is_some() && !pie {
            let coarse = layered.is_some_and(|c| {
                c.has_tag_name("surface3DChart")
                    || child(c, "shape").is_some_and(|n| attr(n, "val") == "cone")
            });
            axes.y[0].solid_range(coarse);
        }
        let horizontal = sets[0].horizontal;
        let scatter = sets[0].kind == ChartKind::Scatter;
        let bars = sets.iter().filter(|s| s.kind == ChartKind::Bar).count();
        Ok(Self {
            plot,
            axes,
            heading,
            legend,
            legend_pos,
            solid,
            layered,
            stacked,
            largest,
            hole,
            radar,
            stock,
            groups,
            point_colors,
            sets,
            labels,
            count,
            analytical,
            flat,
            vary,
            palette,
            gap,
            pie,
            solid_key,
            horizontal,
            scatter,
            bars,
        })
    }
}
