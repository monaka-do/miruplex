mod analysis;
mod axes;
pub(super) mod extended;
mod solid;
use super::*;
const PALETTE: [&str; 6] = [
    "#2455de", "#08a897", "#e68740", "#8456ce", "#c64366", "#4789bb",
];
fn accent(scene: &Scene, i: usize) -> String {
    scene
        .colors
        .get(&format!("accent{}", 1 + i % 6))
        .cloned()
        .unwrap_or_else(|| PALETTE[i % 6].into())
}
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
fn point_index(point: N, count: usize) -> Result<usize> {
    attr(child(point, "idx").ok_or(BROKEN)?, "val")
        .parse::<usize>()
        .ok()
        .filter(|i| *i < count)
        .ok_or(BROKEN)
}

// Group the integer part only. Unknown codes retain the existing numeric fallback.
fn label_number(v: f64, code: &str, percent: bool) -> String {
    let code = code.split(';').next().unwrap_or("");
    if code == "0.0" {
        return format!("{v:.1}");
    }
    if code == "#,##0" {
        let digits = format!("{:.0}", v.abs().round());
        let mut text = String::new();
        if v <= -0.5 {
            text.push('-');
        }
        for (i, d) in digits.chars().enumerate() {
            if i > 0 && (digits.len() - i) % 3 == 0 {
                text.push(',');
            }
            text.push(d);
        }
        return text;
    }
    if percent {
        format!("{}%", tick(100. * v))
    } else {
        v.to_string()
    }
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
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ChartKind {
    Bar,
    Line,
    Area,
    Pie,
    Scatter,
}

struct StackedValues {
    bases: Vec<f64>,
    amounts: Vec<f64>,
}

struct PointLabel<'a> {
    visible: bool,
    text: Option<String>,
    position: &'a str,
}

struct Labels<'a> {
    show_value: bool,
    show_percent: bool,

    code: &'a str,
    outside: bool,
    points: BTreeMap<usize, PointLabel<'a>>,
}

#[derive(Clone, Copy)]
struct LineStyle {
    connect: bool,
    no_marker: bool,
    radius: Option<f64>,
    dashed: bool,
    pen: Option<f64>,
}

impl Series<'_> {
    fn base(&self, i: usize) -> f64 {
        self.stack.as_ref().map_or(0., |stack| stack.bases[i])
    }
}

struct Series<'a> {
    stack: Option<StackedValues>,
    bubble_sizes: Option<Vec<f64>>,
    overlay: analysis::Overlay,
    line: LineStyle,
    invert: bool,
    point_fills: BTreeMap<usize, String>,
    labels: Labels<'a>,
    kind: ChartKind,
    horizontal: bool,
    values: Vec<f64>,
    x_values: Vec<f64>,
    title: &'a str,
    color: String,
    side: usize,
}

struct Chart<'a> {
    plot: N<'a>,
    axes: axes::Axes<'a>,
    heading: Option<String>,
    legend: Option<N<'a>>,
    legend_pos: &'a str,
    solid: Option<solid::View>,
    layered: Option<N<'a>>,
    stacked: bool,
    largest: f64,
    hole: Option<f64>,
    radar: bool,
    stock: bool,
    groups: usize,
    point_colors: Vec<String>,
    sets: Vec<Series<'a>>,
    labels: Vec<String>,
    count: usize,
    analytical: bool,
    flat: bool,
    vary: bool,
    palette: Vec<String>,
    gap: f64,
    pie: bool,
    solid_key: bool,
    horizontal: bool,
    scatter: bool,
    bars: usize,
}
struct Layout {
    bounds: Box2,
    area: Box2,
    size: f64,
    compact: bool,
    heading_h: f64,
    bottom: bool,
    side_legend: bool,
    side_w: f64,
    category_width: f64,
    inside: bool,
    ink: &'static str,
}

#[derive(Default)]
struct Foreground {
    boxes: Vec<(Box2, String)>,
    category_labels: Vec<Item>,
    data_labels: Vec<DataLabel>,
}

struct DataLabel {
    value: String,
    x: f64,
    y: f64,
    font: f64,
    space: f64,
}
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

pub(super) fn draw(scene: &mut Scene, root: N, bounds: Box2) -> Result<()> {
    let mut chart = Chart::parse(scene, root)?;
    let layout = chart.layout(bounds)?;
    chart.titles(scene, &layout)?;
    chart.render(scene, &layout)
}

impl<'a> Chart<'a> {
    fn parse(scene: &Scene, root: N<'a>) -> Result<Self> {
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
    fn layout(&self, bounds: Box2) -> Result<Layout> {
        let Box2(x, y, w, h) = bounds;
        let mut size = (w / 34.).min(h / 12.).clamp(3., 18.);
        if self.solid_key {
            size = size.min(44. / 3.);
        }
        let bottom_pie = self.pie
            && self.solid.is_none()
            && self.count <= 10
            && self.labels.len() == self.count
            && self
                .labels
                .iter()
                .map(|v| label_width(v, 12.) + 22.)
                .sum::<f64>()
                <= w;
        let compact = (self.flat || bottom_pie || self.radar)
            && self.legend.is_some()
            && self.legend_pos == "b"
            && w >= 240.
            && h >= 180.;
        if compact {
            size = (w / 18.).min(h / 13.).min(11. * 96. / 72.);
        }
        let heading_h = if self.heading.is_some() && self.solid_key {
            size * 3.9
        } else if self.heading.is_some() {
            size * 1.85
        } else {
            0.
        };
        let bottom = !self.pie && self.legend.is_some() && self.legend_pos == "b";
        let side_legend =
            !self.pie && self.legend.is_some() && matches!(self.legend_pos, "l" | "r" | "tr");
        let side_w = if side_legend { w * 0.25 } else { 0. };
        let top_key = (self.legend.is_some() || self.axes.dual) && !bottom && !side_legend;
        let l = x + size * 3. + if self.legend_pos == "l" { side_w } else { 0. };
        let t = y + heading_h + size * if top_key { 2. } else { 1. };
        let pw = w - side_w - size * if self.axes.dual { 7. } else { 4. };
        let inset = if self.solid.is_some() && !self.pie {
            w.min(h) * 0.075
        } else {
            0.
        };
        let l = l + inset;
        let t = t + inset;
        let pw = pw - 2. * inset;
        // Reserve space for category names and end self.labels outside self.horizontal self.bars.
        let category_width = if self.horizontal {
            self.labels
                .iter()
                .map(|s| label_width(s, size))
                .fold(0., f64::max)
                .min(w * 0.43)
        } else {
            0.
        };
        let extra_left = if self.horizontal {
            (category_width - size * 2.5).max(0.)
        } else {
            0.
        };
        let extra_right = if self.horizontal && self.sets.iter().any(|s| s.labels.outside) {
            size * 2.5
        } else {
            0.
        };
        let l = l + extra_left;
        let pw = pw - extra_left - extra_right;
        let has_axis_title = self.plot.children().any(|n| child(n, "title").is_some());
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

        // With hidden ticks leave headroom for the outside self.labels on unbounded self.bars.
        let (t, ph) = if !self.horizontal
            && self.axes.y[0].hidden
            && self.sets[0].kind == ChartKind::Bar
            && self.sets.iter().any(|s| s.labels.outside)
            && ph > size * 5.
        {
            let headroom = ph * 0.12;
            (t + headroom, ph - headroom)
        } else {
            (t, ph)
        };
        let inside = self.axes.y[0].fraction(0.) > 0. && self.axes.y[0].fraction(0.) < 1.;
        let (l, t, pw, ph) = if compact && !has_axis_title && extra_left == 0. && extra_right == 0.
        {
            let top = if self.heading.is_some() {
                size * 3.95
            } else {
                size
            };
            let left = if self.horizontal && inside {
                size * 1.65
            } else {
                let widest = self.axes.y[0]
                    .ticks()?
                    .iter()
                    .map(|(_, s)| s.len())
                    .max()
                    .unwrap_or(1);
                size * (1.15 + 0.53 * widest as f64)
            };
            let right = size
                * if self.axes.dual {
                    1.95
                } else if self.horizontal
                    || self.sets[0].kind == ChartKind::Scatter
                    || self.sets[0].kind == ChartKind::Area
                {
                    1.45
                } else {
                    1.
                };
            let foot = size
                * if self.pie || self.radar {
                    2.9
                } else if inside && !self.horizontal {
                    3.4
                } else {
                    4.83
                };
            (x + left, y + top, w - left - right, h - top - foot)
        } else {
            (l, t, pw, ph)
        };
        let ink = if compact { "#262626" } else { "#334766" };
        Ok(Layout {
            bounds,
            area: Box2(l, t, pw, ph),
            size,
            compact,
            heading_h,
            bottom,
            side_legend,
            side_w,
            category_width,
            inside,
            ink,
        })
    }
    fn titles(&mut self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        if let Some(text) = self.heading.take() {
            centered(
                scene,
                text,
                x + w / 2.,
                y + layout.size
                    * if layout.compact || self.solid_key {
                        2.3
                    } else {
                        1.15
                    },
                layout.size
                    * if layout.compact || self.solid_key {
                        1.63
                    } else {
                        1.16
                    },
                w,
                if self.solid_key { "#101010" } else { "#162d52" },
            )?;
        }
        for axis in self
            .plot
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
                        y + h - layout.size * if layout.bottom { 1.8 } else { 0.2 },
                        layout.size * 0.85,
                        pw,
                        "#334766",
                    )?,
                    "l" | "r" => {
                        let cx = if pos == "l" {
                            l - layout.size * 3.5
                        } else {
                            l + pw + layout.size * 3.6
                        };
                        let cy = t + ph / 2.;
                        scene.push(Item::Group(format!("rotate(-90 {cx} {cy})")))?;
                        centered(scene, text, cx, cy, layout.size * 0.85, ph, "#334766")?;
                        scene.push(Item::End)?;
                    }
                    _ => return Err(BAD),
                }
            }
        }
        if pw <= 0. || ph <= 0. {
            return Err(BAD);
        }
        Ok(())
    }
    fn render(&self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let Box2(x, y, w, h) = layout.bounds;
        if let Some(chart) = self.layered {
            scene.approximate = true;
            return self.solid.ok_or(BAD)?.layers(
                scene,
                chart,
                Box2(x, y + layout.heading_h, w, h - layout.heading_h),
                self.axes.y[0],
                &self.sets,
                &self.labels,
            );
        }
        if self.sets.iter().any(|s| {
            s.horizontal != self.horizontal || (s.kind == ChartKind::Scatter) != self.scatter
        }) {
            return Err(BAD);
        }
        scene.approximate = true;
        if self.axes.dual
            && !(self.sets.iter().any(|s| s.side == 0) && self.sets.iter().any(|s| s.side == 1))
        {
            return Err(BAD);
        }
        if self.stock && !matches!(self.sets.len(), 3 | 4) {
            return Err(BAD);
        }
        if self.radar && self.count < 3 {
            return Err(BAD);
        }

        self.draw_axes(scene, layout)?;
        let mut foreground = Foreground::default();
        let mut bar_slot = 0;
        for (j, series) in self.sets.iter().enumerate() {
            self.legend_entry(scene, layout, j)?;
            if series.kind == ChartKind::Pie {
                self.draw_pie(scene, layout, series)?;
            } else if self.radar {
                self.draw_radar(scene, layout, j)?;
            } else if !self.stock || j == 0 {
                self.cartesian(scene, layout, j, bar_slot, &mut foreground)?;
            }
            if series.kind == ChartKind::Bar {
                bar_slot += 1;
            }
        }
        self.foreground(scene, layout, foreground)
    }
    fn draw_axes(&self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let Box2(l, t, pw, ph) = layout.area;
        if self.sets[0].kind != ChartKind::Pie && !self.radar {
            if self.horizontal {
                if !self.axes.y[0].hidden {
                    for (fraction, text) in self.axes.y[0].ticks()? {
                        let u = l + pw * fraction;
                        scene.push(Item::Line(
                            u,
                            t,
                            u,
                            t + ph,
                            if layout.compact { "#999999" } else { "#e4ebf6" }.into(),
                        ))?;
                        centered(
                            scene,
                            text,
                            u,
                            t + ph + layout.size * 1.4,
                            layout.size,
                            pw / 5.,
                            layout.ink,
                        )?;
                    }
                }
                let axis = l + self.axes.y[0].fraction(0.) * pw;
                scene.push(Item::Line(axis, t, axis, t + ph, layout.ink.into()))?;
            } else {
                for side in 0..=usize::from(self.axes.dual) {
                    let scale = self.axes.y[side];
                    let zero = t + ph * (1. - scale.fraction(0.));
                    let color = if self.axes.dual && !layout.compact {
                        self.sets
                            .iter()
                            .find(|s| s.side == side)
                            .ok_or(BROKEN)?
                            .color
                            .as_str()
                    } else {
                        layout.ink
                    };
                    if side == 0 {
                        scene.push(Item::Line(l, zero, l + pw, zero, "#b1c3dd".into()))?;
                    }
                    if scale.hidden {
                        continue;
                    }
                    for (fraction, label) in scale.ticks()? {
                        let line_y = t + ph * (1. - fraction);
                        if side == 0 && (line_y - zero).abs() > 1. {
                            if self.analytical {
                                scene.push(Item::Drawing(
                                    format!("M{l} {line_y} L{} {line_y}", l + pw),
                                    "none".into(),
                                    "#666666".into(),
                                    0.8,
                                ))?;
                            } else {
                                scene.push(Item::Line(
                                    l,
                                    line_y,
                                    l + pw,
                                    line_y,
                                    if layout.compact { "#999999" } else { "#e4ebf6" }.into(),
                                ))?;
                            }
                        }
                        let font = layout.size.min(layout.size * 4.3 / label.len() as f64);
                        let tx = if side == 0 {
                            l - if layout.compact {
                                label_width(&label, font) + layout.size * 0.65
                            } else {
                                layout.size * 3.
                            }
                        } else {
                            l + pw + layout.size * 0.55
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
        if self.scatter {
            for (fraction, label) in self.axes.x.ticks()? {
                scene.push(Item::Label(
                    l + pw * fraction - layout.size * 0.28 * label.len() as f64,
                    t + ph + layout.size * 1.45,
                    layout.size,
                    layout.ink.into(),
                    label,
                    false,
                ))?;
            }
        }
        Ok(())
    }
    fn legend_entry(&self, scene: &mut Scene, layout: &Layout, j: usize) -> Result<()> {
        let series = &self.sets[j];
        let Series { title, side, .. } = series;
        let c = series.color.as_str();
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, _) = layout.area;
        let key = if self.axes.dual {
            format!("{}（{}軸）", title, if *side == 0 { "左" } else { "右" })
        } else {
            title.to_string()
        };
        let (kx, ky, kw) = if layout.compact && !self.analytical && !self.vary && !self.axes.dual {
            let slot = |s: &str| label_width(s, layout.size) + layout.size * 1.6;
            let total = self.sets.iter().map(|s| slot(s.title)).sum::<f64>();
            let scale = (pw / total).min(1.);
            (
                x + (w - total * scale) / 2.
                    + self.sets[..j].iter().map(|s| slot(s.title)).sum::<f64>() * scale,
                y + h - layout.size * 1.12,
                slot(title) * scale,
            )
        } else if layout.side_legend {
            (
                if self.legend_pos == "l" {
                    x
                } else {
                    x + w - layout.side_w
                },
                t + layout.size * 1.6 * (j + 1) as f64,
                layout.side_w,
            )
        } else {
            let width = pw / self.sets.len() as f64;
            (
                l + j as f64 * width,
                if layout.bottom {
                    y + h - layout.size * if layout.compact { 1.12 } else { 0.15 }
                } else {
                    y + layout.heading_h + layout.size
                },
                width,
            )
        };
        if self.vary
            && self.analytical
            && layout.bottom
            && !self.labels.is_empty()
            && self.labels.len() <= 10
            && !series.overlay.has_curve()
        {
            let delta = kw / self.labels.len() as f64;
            for (i, label) in self.labels.iter().enumerate() {
                let u = kx + delta * i as f64;
                scene.push(Item::Rect(
                    Box2(
                        u,
                        ky - layout.size * 0.7,
                        layout.size * 0.65,
                        layout.size * 0.65,
                    ),
                    self.palette[i % 6].clone(),
                    "none".into(),
                    0.,
                ))?;
                scene.push(Item::Label(
                    u + layout.size * 0.8,
                    ky,
                    layout.size * 0.9,
                    layout.ink.into(),
                    label.clone(),
                    false,
                ))?;
            }
        } else if (self.legend.is_some() || self.axes.dual)
            && !key.is_empty()
            && (!self.stock || layout.bottom)
            && !(self.pie && (layout.compact || self.solid_key))
        {
            let mark = if layout.compact {
                layout.size * 0.8
            } else if self.legend.is_some() {
                layout.size * 1.2
            } else {
                0.
            };
            let font = layout.size.min((kw - mark) / label_width(&key, 1.).max(1.));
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
            if layout.bottom && series.overlay.has_curve() {
                let start = kx + kw * 0.36;
                scene.push(Item::Line(
                    start,
                    ky - font * 0.35,
                    start + font * 2.,
                    ky - font * 0.35,
                    "#C00000".into(),
                ))?;
                scene.push(Item::Label(
                    start + font * 2.3,
                    ky,
                    font,
                    layout.ink.into(),
                    series.overlay.name.clone(),
                    false,
                ))?;
            }
            scene.push(Item::Label(
                kx + mark,
                ky,
                font,
                if layout.compact { layout.ink } else { c }.into(),
                key,
                !layout.compact,
            ))?;
        }
        Ok(())
    }
    fn draw_pie(&self, scene: &mut Scene, layout: &Layout, series: &Series) -> Result<()> {
        let Series {
            values: ys,
            labels:
                Labels {
                    show_value: show,
                    show_percent: pct,
                    ..
                },
            ..
        } = series;
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        if let Some(view) = self.solid {
            view.pie(
                scene,
                if self.solid_key {
                    Box2(x, y + layout.heading_h, w, h - layout.heading_h)
                } else {
                    Box2(l, t, pw, ph)
                },
                solid::Pie {
                    values: ys,
                    labels: &self.labels,
                    colors: &self.point_colors,
                    show: *show,
                    percent: *pct,
                },
                layout.size,
            )?;
            return Ok(());
        }
        let sum: f64 = ys.iter().sum();
        if self.sets.len() != 1 || sum <= 0. || ys.iter().any(|v| *v < 0.) {
            return Err(BAD);
        }
        let (cx, cy, r) = if self.legend.is_none() && !*show && !*pct {
            (
                x + w / 2.,
                y + layout.heading_h + (h - layout.heading_h) / 2.,
                w.min(h - layout.heading_h) * 0.47,
            )
        } else if layout.compact {
            (
                x + w * 0.5,
                t + ph * 0.5,
                ph.min(pw) * if self.hole.is_some() { 0.46 } else { 0.395 },
            )
        } else {
            (l + pw * 0.27, t + ph / 2., (pw * 0.24).min(ph / 2.))
        };
        let angle = find(self.plot, "firstSliceAng")
            .and_then(|n| attr(n, "val").parse::<u16>().ok())
            .unwrap_or(0);
        let mut a = (angle as f64 - 90.).to_radians();
        let key_size = layout.size.min(12.);
        let key_width = |v: &str| label_width(v, key_size) + 22.;
        let mut key_x = x + (w - self.labels.iter().map(|s| key_width(s)).sum::<f64>()) / 2.;
        for (i, v) in ys.iter().enumerate() {
            let b = a + std::f64::consts::TAU * v / sum;
            let color = series
                .point_fills
                .get(&i)
                .unwrap_or(&self.palette[i % 6])
                .clone();
            if let Some(ratio) = self.hole {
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
            if layout.compact {
                let baseline = y + h - layout.size * 1.12;
                scene.push(Item::Rect(
                    Box2(
                        key_x,
                        baseline - key_size * 0.69,
                        key_size * 0.6,
                        key_size * 0.6,
                    ),
                    color,
                    "none".into(),
                    0.,
                ))?;
                scene.push(Item::Label(
                    key_x + key_size * 0.9,
                    baseline,
                    key_size,
                    layout.ink.into(),
                    self.labels[i].clone(),
                    false,
                ))?;
                key_x += key_width(&self.labels[i]);
                if (*show || *pct) && *v > 0. {
                    let radius = r * (self.hole.unwrap_or(0.5) + 1.) / 2.;
                    let theta = (a + b) / 2.;
                    centered(
                        scene,
                        pie_value(*v, sum, *show, *pct),
                        cx + radius * theta.cos(),
                        cy + radius * theta.sin() + layout.size * 0.3,
                        layout.size * 0.9,
                        r * 0.8,
                        layout.ink,
                    )?;
                }
            } else if self.legend.is_some() || *show || *pct {
                scene.push(Item::Label(
                    l + pw * 0.56,
                    t + layout.size * 1.35 * (i + 1) as f64,
                    layout.size,
                    color,
                    format!(
                        "{}  {}",
                        self.labels
                            .get(i)
                            .cloned()
                            .unwrap_or_else(|| (i + 1).to_string()),
                        pie_value(*v, sum, *show, *pct)
                    ),
                    true,
                ))?;
            }
            a = b;
        }
        Ok(())
    }
    fn draw_radar(&self, scene: &mut Scene, layout: &Layout, j: usize) -> Result<()> {
        let series = &self.sets[j];
        let ys = &series.values;
        let c = series.color.as_str();
        let scale = self.axes.y[series.side];
        let Box2(l, t, pw, ph) = layout.area;
        let rad = pw.min(ph) * 0.38;
        let coord = |i: usize, frac: f64| {
            let angle = std::f64::consts::TAU * i as f64 / self.count as f64;
            (
                l + pw * 0.5 + rad * frac * angle.sin(),
                t + ph * 0.5 - rad * frac * angle.cos(),
            )
        };
        for i in 0..self.count {
            let next = (i + 1) % self.count;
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
                    self.labels
                        .get(i)
                        .cloned()
                        .unwrap_or_else(|| (i + 1).to_string()),
                    x,
                    y + layout.size * 0.35,
                    layout.size,
                    pw * 0.27,
                    layout.ink,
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
        Ok(())
    }
    fn category_label(
        &self,
        layout: &Layout,
        i: usize,
        slot_index: usize,
        u: f64,
        scale: axes::Scale,
        zero: f64,
    ) -> Item {
        let Box2(l, t, pw, ph) = layout.area;
        let text = self
            .labels
            .get(i)
            .cloned()
            .unwrap_or_else(|| (i + 1).to_string());
        let label_size = if self.horizontal {
            layout
                .size
                .min(layout.category_width.max(layout.size * 2.5) / label_width(&text, 1.).max(1.))
                .min(ph / self.count as f64 * 0.85)
        } else {
            layout.size
        };
        let (ax, ay) = if self.horizontal {
            (
                if layout.compact && layout.inside {
                    l + pw * scale.fraction(0.) - layout.size * 2.4
                } else {
                    l - label_width(&text, label_size) - layout.size * 0.45
                },
                t + ph * (1. - (slot_index as f64 + 0.5) / self.count as f64) + label_size * 0.32,
            )
        } else {
            (
                u - label_width(&text, layout.size) * 0.5,
                if layout.compact && layout.inside {
                    zero + layout.size * 1.65
                } else {
                    t + ph + layout.size * 1.45
                },
            )
        };
        Item::Label(ax, ay, label_size, layout.ink.into(), text, false)
    }
    fn cartesian(
        &self,
        scene: &mut Scene,
        layout: &Layout,
        j: usize,
        slot: usize,
        foreground: &mut Foreground,
    ) -> Result<()> {
        let series = &self.sets[j];
        let Series {
            kind,
            values: ys,
            x_values: xs,
            color,
            side,
            labels: Labels {
                show_value: show, ..
            },
            ..
        } = series;
        let Box2(x, _, w, _) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        let scale = self.axes.y[*side];
        let cy = |v: f64| t + ph * (1. - scale.fraction(v));
        let zero = cy(0.);
        let c = color.as_str();

        let edge = self.count > 1
            && self.groups == 1
            && matches!(*kind, ChartKind::Line | ChartKind::Area)
            && child(self.plot, "valAx")
                .and_then(|ax| child(ax, "crossBetween"))
                .is_some_and(|v| attr(v, "val") == "midCat");
        let step = pw / (self.count - usize::from(edge)) as f64;
        let start = l + if edge { 0. } else { step / 2. };
        let mut prev = None;
        let mut area = format!(
            "M {} {}",
            start,
            if self.stacked {
                cy(series.base(0))
            } else {
                zero
            }
        );
        for (i, &v) in ys.iter().enumerate() {
            let slot_index = if self.axes.reverse_categories {
                self.count - 1 - i
            } else {
                i
            };
            let mut u = start + step * slot_index as f64;
            let z = cy(v);
            if self.scatter {
                u = l + pw * self.axes.x.fraction(xs[i]);
            }
            if j == 0 && !self.scatter {
                foreground
                    .category_labels
                    .push(self.category_label(layout, i, slot_index, u, scale, zero));
            }
            let mut label_x = u;
            let mut label_center_y = None;
            let base = series.base(i);
            let zero = cy(base);
            if self.stock {
                let k = self.sets.len() - 3;
                let (hi, lo, close) = (
                    self.sets[k].values[i],
                    self.sets[k + 1].values[i],
                    self.sets[k + 2].values[i],
                );
                if !(lo..=hi).contains(&close) {
                    return Err(BROKEN);
                }
                scene.push(Item::Line(u, cy(hi), u, cy(lo), layout.ink.into()))?;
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
                        if close >= open { "#ffffff" } else { layout.ink }.into(),
                        layout.ink.into(),
                        0.,
                    ))?;
                } else {
                    scene.push(Item::Line(
                        u,
                        cy(close),
                        u + step * 0.21,
                        cy(close),
                        layout.ink.into(),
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
                ChartKind::Bar => {
                    let fraction = if self.stacked || self.bars == 1 {
                        self.gap
                    } else {
                        self.bars as f64 / (self.bars as f64 + 1. / self.gap - 1.)
                    };
                    let ratio = if self.stacked {
                        fraction
                    } else {
                        fraction / self.bars as f64
                    };
                    let width = step * ratio;
                    let bx = u - step * fraction * 0.5
                        + width * if self.stacked { 0. } else { slot as f64 };
                    label_x = bx + width / 2.;
                    let bar = if self.horizontal {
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
                    if self.horizontal {
                        label_x = l + scale.fraction(v) * pw;
                        label_center_y = Some(bar.1 + bar.3 / 2.);
                    }
                    if self.solid.is_some() {
                        foreground.boxes.push((bar, c.to_owned()));
                    } else {
                        scene.push(Item::Rect(
                            bar,
                            if let Some(fill) = series.point_fills.get(&i) {
                                fill.clone()
                            } else if v < base && series.invert {
                                "#ffffff".into()
                            } else if self.vary {
                                self.palette[i % 6].clone()
                            } else {
                                c.into()
                            },
                            if v < base && series.invert {
                                c.into()
                            } else {
                                "none".into()
                            },
                            0.,
                        ))?;
                    }
                }
                ChartKind::Area => {
                    write!(area, " L {u} {z}").map_err(|_| LIMIT)?;
                }
                ChartKind::Pie => return Err(BAD),
                ChartKind::Line | ChartKind::Scatter => {
                    let LineStyle {
                        connect,
                        no_marker,
                        radius,
                        dashed,
                        pen,
                    } = series.line;
                    if connect {
                        if let Some((a, b)) = prev {
                            if dashed || pen.is_some() {
                                let width = pen.unwrap_or(2.);
                                if dashed {
                                    scene.extra(
                                        scene.items.len(),
                                        format!(
                                            " stroke-dasharray='{:.2} {:.2}'",
                                            width * 4.,
                                            width * 3.
                                        ),
                                    );
                                }
                                scene.push(Item::Drawing(
                                    format!("M{a} {b} L{u} {z}"),
                                    "none".into(),
                                    c.into(),
                                    width,
                                ))?;
                            } else {
                                scene.push(Item::Line(a, b, u, z, c.into()))?;
                            }
                        }
                    }
                    let r = if let Some(sizes) = &series.bubble_sizes {
                        ph.min(pw) * 0.125 * (sizes[i] / self.largest).sqrt()
                    } else if layout.compact {
                        layout.size * 0.31
                    } else {
                        3.
                    };
                    if !no_marker {
                        let r = radius.unwrap_or(r);
                        scene.push(Item::Oval(
                            Box2(u - r, z - r, 2. * r, 2. * r),
                            c.into(),
                            if radius.is_some() { "#ffffff" } else { "none" }.into(),
                        ))?;
                    }
                    prev = Some((u, z));
                }
            }
            let custom = series.labels.points.get(&i);
            if custom.map_or(*show, |p| p.visible) {
                let v = series.stack.as_ref().map_or(v, |stack| stack.amounts[i]);
                let font = layout.size * 0.86;
                let label_y = if (v < 0. && z + font * 1.4 < t + ph) || z < t + font {
                    z + font * 1.4
                } else {
                    z - font * 0.42
                };
                let value = custom
                    .and_then(|p| p.text.clone())
                    .unwrap_or_else(|| label_number(v, series.labels.code, scale.percent));
                let space = if custom.is_some() || self.horizontal {
                    pw
                } else {
                    step
                };
                let bw = (label_width(&value, font) + font * 0.7).min(space);
                let mut label_y = label_center_y.map_or(label_y, |center| center + font * 0.35);
                if self.horizontal && series.labels.outside {
                    label_x += if v < 0. { -bw / 2. } else { bw / 2. };
                } else if custom.is_some_and(|p| p.position == "b") {
                    label_y = z + font * 1.4;
                } else if custom.is_some() || series.labels.outside && v >= 0. {
                    label_y = z - font * 0.5 - series.line.radius.unwrap_or(0.);
                }
                let (lo, hi) = if self.horizontal || custom.is_some() {
                    (x, x + w)
                } else {
                    (l, l + pw)
                };
                label_x = label_x.clamp(lo + bw / 2., (hi - bw / 2.).max(lo + bw / 2.));
                foreground.data_labels.push(DataLabel {
                    value,
                    x: label_x,
                    y: label_y,
                    font,
                    space,
                });
            }
        }
        if *kind == ChartKind::Area {
            if self.stacked {
                for i in (0..self.count).rev() {
                    write!(
                        area,
                        " L {} {}",
                        start + step * i as f64,
                        cy(series.base(i))
                    )
                    .map_err(|_| LIMIT)?;
                }
            } else {
                write!(area, " L {} {zero}", start + step * (self.count - 1) as f64)
                    .map_err(|_| LIMIT)?;
            }
            area.push_str(" Z");
            scene.push(Item::Path(area, c.into()))?
        }
        series.overlay.draw(scene, Box2(l, t, pw, ph), step, cy)?;
        Ok(())
    }
    fn foreground(&self, scene: &mut Scene, layout: &Layout, foreground: Foreground) -> Result<()> {
        let Foreground {
            boxes,
            category_labels,
            data_labels,
        } = foreground;
        let Box2(l, t, pw, ph) = layout.area;
        if let Some(view) = self.solid {
            if !self.pie {
                view.bars(scene, Box2(l, t, pw, ph), self.horizontal, boxes)?;
            }
        }
        for item in category_labels {
            scene.push(item)?;
        }
        for DataLabel {
            value,
            x: u,
            y: z,
            font,
            space: step,
        } in data_labels
        {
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
    fn sample_chart(kind: &str, body: &str, category: &str, bounds: &str) -> Result<Scene> {
        let (cat, val) = if kind == "bar" {
            ("l", "b")
        } else {
            ("b", "l")
        };
        let chart = if kind == "line" {
            "lineChart"
        } else {
            "barChart"
        };
        let xml = format!(
            r#"<chart><plotArea><{chart}><barDir val="{kind}"/>
        <ser><tx><v>Unused legend</v></tx>{body}
        <cat><ptCount val="2"/><pt idx="0"><v>First</v></pt><pt idx="1"><v>Last</v></pt></cat>
        <val><ptCount val="2"/><pt idx="0"><v>1200</v></pt><pt idx="1"><v>300</v></pt></val>
        </ser><axId val="1"/><axId val="2"/></{chart}>
        <catAx><axId val="1"/><scaling><orientation val="{category}"/></scaling><axPos val="{cat}"/></catAx>
        <valAx><axId val="2"/><scaling>{bounds}</scaling><axPos val="{val}"/><delete/></valAx>
        </plotArea></chart>"#
        );
        let doc = parse(&xml)?;
        let mut scene = Scene::default();
        draw(&mut scene, doc.root_element(), Box2(0., 0., 640., 360.))?;
        Ok(scene)
    }

    #[test]
    fn ct95_96_reverse_bars_and_explicit_bounds() {
        for rev in [true, false] {
            let scene = sample_chart(
                "bar",
                "",
                if rev { "maxMin" } else { "minMax" },
                "<min val='0'/><max val='2400'/>",
            )
            .unwrap();
            let bars: Vec<_> = scene
                .items
                .iter()
                .filter_map(|item| match item {
                    Item::Rect(b, ..) => Some(b),
                    _ => None,
                })
                .collect();
            assert_eq!(bars.len(), 2);
            assert_eq!(bars[0].1 < bars[1].1, rev);
            assert!((bars[0].2 - (640. - bars[0].0 - 18.) / 2.).abs() < 0.01);
            let labels: Vec<_> = scene
                .items
                .iter()
                .filter_map(|item| match item {
                    Item::Label(_, y, _, _, _, _) => Some(y),
                    _ => None,
                })
                .collect();
            assert_eq!(labels[0] < labels[1], rev);
        }
        assert!(matches!(
            sample_chart("bar", "", "maxMin", "<max val='1000'/>"),
            Err(BAD)
        ));
    }

    #[test]
    fn ct98_point_label_overrides_and_bad_index() {
        let body="<dLbls><dLbl><idx val='1'/><tx><rich><t>Goal &amp; 40%</t></rich></tx></dLbl><showVal val='0'/></dLbls>";
        let svg = sample_chart("line", body, "minMax", "")
            .unwrap()
            .svg(640., 360.)
            .unwrap();
        assert_eq!(svg.matches("Goal &amp; 40%").count(), 1);
        assert!(!svg.contains(">1200<"));
        assert!(matches!(
            sample_chart("line", &body.replace("val='1'", "val='2'"), "minMax", ""),
            Err(BROKEN)
        ));
        assert!(matches!(
            sample_chart(
                "line",
                &body.replace("</dLbl>", "</dLbl><dLbl><idx val='1'/></dLbl>"),
                "minMax",
                ""
            ),
            Err(BROKEN)
        ));
    }

    #[test]
    fn ct99_101_color_format_hidden_axis_and_absent_legend() {
        let style="<dPt><idx val='1'/><spPr><solidFill><srgbClr val='CD4321'/></solidFill></spPr></dPt><dLbls><numFmt formatCode='#,##0'/><showVal val='1'/></dLbls>";
        let svg = sample_chart("col", style, "minMax", "")
            .unwrap()
            .svg(640., 360.)
            .unwrap();
        assert_eq!(svg.matches("#CD4321").count(), 1);
        assert_eq!(svg.matches("<text ").count(), 4);
        assert!(svg.contains(">1,200<") && !svg.contains("Unused legend"));
        assert_eq!(label_number(-1234567., "#,##0;-#,##0", false), "-1,234,567");
        assert_eq!(label_number(2., "0.0", false), "2.0");
        assert!(matches!(
            sample_chart("col", &style.repeat(2), "minMax", ""),
            Err(BROKEN)
        ));
    }
    #[test]
    fn ct88_theme_accent_and_fallback() {
        let mut scene = Scene::default();
        scene.colors.insert("accent2".into(), "#112233".into());
        assert_eq!(accent(&scene, 0), PALETTE[0]);
        assert_eq!(accent(&scene, 1), "#112233");
        assert_eq!(accent(&scene, 7), "#112233");
    }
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
