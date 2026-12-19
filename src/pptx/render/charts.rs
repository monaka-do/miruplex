//! Standard OOXML charts. Parse series and axes once, compute the layout,
//! then paint in document order with labels and solid bars deferred.
mod analysis;
mod axes;
mod cartesian;
mod decorations;
pub(super) mod extended;
mod layout;
mod parse;
mod polar;
mod solid;
use super::*;
use polar::sector;
const PALETTE: [&str; 6] = [
    "#2455de", "#08a897", "#e68740", "#8456ce", "#c64366", "#4789bb",
];
fn accent(scene: &Scene, i: usize) -> String {
    const KEYS: [&str; 6] = [
        "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
    ];
    scene
        .colors
        .get(KEYS[i % 6])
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
// Validate the complete cache before parsing numbers to retain error precedence.
fn values(n: N) -> Result<Vec<&str>> {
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
        if v.len() > 1024 || points.get_mut(i).ok_or(BROKEN)?.replace(v).is_some() {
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
    percent_area: bool,
    largest: f64,
    hole: Option<f64>,
    radar: bool,
    stock: bool,
    groups: usize,
    point_colors: Vec<String>,
    sets: Vec<Series<'a>>,
    labels: Vec<&'a str>,
    count: usize,
    analytical: bool,
    flat: bool,
    vary: bool,
    gap: f64,
    pie: bool,
    solid_key: bool,
    horizontal: bool,
    scatter: bool,
    bars: usize,
}
struct Layout<'a> {
    bounds: Box2,
    area: Box2,
    size: f64,
    compact: bool,
    heading_h: f64,
    bottom: bool,
    side_legend: bool,
    outer_ticks: bool,
    side_w: f64,
    category_width: f64,
    inside: bool,
    ink: &'a str,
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
#[derive(Debug, PartialEq, Eq)]
pub(super) enum Outcome {
    Drawn,
    UnsupportedType,
}
pub(super) fn draw(scene: &mut Scene, root: N, bounds: Box2) -> Result<Outcome> {
    let mut chart = Chart::parse(scene, root)?;
    // CT-129. Verify all series and point caches before reporting a
    // split pie. Drawing it as an ordinary pie would misrepresent data.
    if child(chart.plot, "ofPieChart").is_some() {
        return Ok(Outcome::UnsupportedType);
    }
    let defaults = child(root, "txPr").and_then(|n| find(n, "defRPr"));
    let ink = scene
        .colors
        .get("tx1")
        .map(String::as_str)
        .unwrap_or("#334766");
    let ink = defaults.map_or_else(|| ink.to_owned(), |p| scene.color(p, ink));
    let font = defaults
        .and_then(|p| attr(p, "sz").parse::<u32>().ok())
        .filter(|sz| (100..=400000).contains(sz))
        .map(|sz| f64::from(sz) / 75.);
    let layout = chart.layout(bounds, &ink, font)?;
    chart.titles(scene, &layout)?;
    chart.render(scene, &layout)?;
    Ok(Outcome::Drawn)
}

impl Chart<'_> {
    fn render(&self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        profile_scope!(chart_draw);
        let Box2(x, y, w, h) = layout.bounds;
        if let Some(chart) = self.layered {
            scene.note("chart");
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
        scene.note("chart");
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
        let mut legend = self.compact_legend(layout);
        for (j, series) in self.sets.iter().enumerate() {
            self.legend_entry(scene, layout, j, legend.as_mut())?;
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
#[cfg(test)]
mod more_tests {
    use super::*;
    #[test]
    fn point_cache_preserves_order_and_rejects_duplicate_or_missing_indices() {
        let xml = parse(
            r#"<val><ptCount val="2"/><pt idx="1"><v>42</v></pt><pt idx="0"><v>3</v></pt></val>"#,
        )
        .unwrap();
        assert_eq!(nums(xml.root_element()).unwrap(), [3., 42.]);
        for extra in [
            "",
            r#"<pt idx="0"><v>2</v></pt>"#,
            r#"<pt idx="2"><v>2</v></pt>"#,
        ] {
            let raw = format!(r#"<val><ptCount val="2"/><pt idx="0"><v>1</v></pt>{extra}</val>"#);
            let xml = parse(&raw).unwrap();
            assert_eq!(nums(xml.root_element()), Err(BROKEN));
        }
    }

    #[test]
    fn unknown_chart_kind_is_an_unsupported_drawing() {
        let xml = parse("<chart><plotArea><unknownChart/></plotArea></chart>").unwrap();
        assert_eq!(
            draw(
                &mut Scene::default(),
                xml.root_element(),
                Box2(0., 0., 640., 360.)
            ),
            Err(BAD)
        );
    }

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
