//! ISO/IEC 29500-1 §21.2.2. Narrow PowerPoint chart projection, invoked only
//! after embedded::Shared::verify bound ALL cached points to visible cells.
//! No worksheet values, formula strings, style names or relationship targets
//! are used to construct the display list.
use super::*;

fn shape(node: &Node, pattern: &str) -> Checked<()> {
    node.check(&node.name, &[])?;
    order(node, pattern)
}

fn child<'a>(node: &'a Node, name: &str, pattern: &str) -> Checked<&'a Node> {
    let n = node.one(name)?;
    shape(n, pattern)?;
    Ok(n)
}

fn val(node: &Node) -> Checked<&str> {
    node.leaf(&node.name, &["val"])?;
    node.get("val")
}

fn expect(node: &Node, name: &str, value: &str) -> Checked<()> {
    let n = node.one(name)?;
    if val(n)? != value {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(())
}

fn text(n: &Node, max: usize) -> Checked<&str> {
    require(n.attrs.is_empty() && n.children.is_empty())?;
    require(!n.text.is_empty() && n.text.len() <= max && !n.text.chars().any(char::is_control))?;
    Ok(&n.text)
}

fn paint(props: &Node) -> Checked<String> {
    let fill = child(props, "a:solidFill", "a:srgbClr")?;
    let color = fill.one("a:srgbClr")?;
    let rgb = val(color)?;
    if rgb.len() != 6 || !rgb.bytes().all(|c| c.is_ascii_hexdigit()) {
        return Err(color.err(Fault::Invalid));
    }
    Ok(rgb.to_ascii_uppercase())
}

fn clear(node: &Node) -> Checked<()> {
    let props = child(node, "c:spPr", "a:noFill a:ln a:effectLst")?;
    child(props, "a:noFill", "")?;
    child(props, "a:effectLst", "")?;
    child(child(props, "a:ln", "a:noFill")?, "a:noFill", "")?;
    Ok(())
}

fn fixed_paint(node: &Node, color: &str) -> Checked<()> {
    if paint(node)? != color {
        return Err(node
            .one("a:solidFill")?
            .one("a:srgbClr")?
            .err(Fault::Unsupported));
    }
    Ok(())
}

fn line(node: &Node, width: &str, color: &str) -> Checked<()> {
    let ln = node.one("a:ln")?;
    ln.check("a:ln", &["w", "cap"])?;
    order(ln, "a:solidFill a:prstDash a:round")?;
    if ln.get("cap")? != "flat" || ln.get("w")? != width {
        return Err(ln.err(Fault::Unsupported));
    }
    fixed_paint(ln, color)?;
    expect(ln, "a:prstDash", "solid")?;
    child(ln, "a:round", "")?;
    Ok(())
}

// The renderer supplies fixed inks and sizes. Never promote text hidden
// by the source style to a visible default. The legend inherits its style.
#[derive(Clone, Copy)]
enum LabelRole {
    Title,
    Axis,
    Legend,
    BarValue,
    RingDefaults,
    LineLegend,
    LineAxis,
    LineDefaults,
    RingValue,
}

fn run_props(node: &Node, role: LabelRole) -> Checked<()> {
    let (size, color, face) = match role {
        LabelRole::LineLegend => {
            shape(node, "a:solidFill")?;
            return fixed_paint(node, "E6E6F0");
        }
        LabelRole::LineAxis => ("1200", "9AA0B4", "Arial"),
        LabelRole::LineDefaults => ("1200", "000000", "Arial"),
        LabelRole::Title => ("1400", "000000", "+mn-lt"),
        LabelRole::Axis => ("1200", "000000", "+mn-lt"),
        LabelRole::Legend => ("", "", "+mn-lt"),
        LabelRole::BarValue => ("1100", "000000", "Arial"),
        LabelRole::RingDefaults => ("1800", "000000", "Arial"),
        LabelRole::RingValue => ("1200", "FFFFFF", "Arial"),
    };
    if matches!(role, LabelRole::Legend) {
        shape(node, "a:latin a:cs")?;
    } else {
        node.check(&node.name, &["sz", "b", "i", "u", "strike"])?;
        order(node, "a:solidFill a:latin")?;
        fixed_paint(node, color)?;
        if node.get("sz")? != size
            || node.get("b")? != "0"
            || node.get("i")? != "0"
            || node.get("u")? != "none"
            || node.get("strike")? != "noStrike"
        {
            return Err(node.err(Fault::Unsupported));
        }
    }
    for font in node.children.iter().filter(|n| n.name != "a:solidFill") {
        font.leaf(&font.name, &["typeface"])?;
        if font.get("typeface")? != face {
            return Err(font.err(Fault::Unsupported));
        }
    }
    Ok(())
}

fn paragraph(body: &Node, role: LabelRole) -> Checked<&Node> {
    shape(body, "a:bodyPr a:lstStyle a:p")?;
    child(body, "a:bodyPr", "")?;
    child(body, "a:lstStyle", "")?;
    let sequence = match role {
        LabelRole::Title => "a:pPr a:r",
        LabelRole::Legend | LabelRole::Axis | LabelRole::LineLegend | LabelRole::LineAxis => {
            "a:pPr a:endParaRPr"
        }
        _ => "a:pPr",
    };
    let p = child(body, "a:p", sequence)?;
    run_props(child(p, "a:pPr", "a:defRPr")?.one("a:defRPr")?, role)?;
    if let Some(end) = p.child("a:endParaRPr") {
        end.leaf("a:endParaRPr", &["lang"])?;
        if end.get("lang")? != "en-US" {
            return Err(end.err(Fault::Invalid));
        }
    }
    Ok(p)
}

fn decorations(chart: &Node) -> Checked<&str> {
    shape(
        chart,
        "c:date1904 c:roundedCorners c:chart c:spPr c:externalData",
    )?;
    expect(chart, "c:date1904", "0")?;
    expect(chart, "c:roundedCorners", "1")?;
    clear(chart)?;
    let root = child(
        chart,
        "c:chart",
        "c:title c:autoTitleDeleted c:plotArea c:legend c:plotVisOnly c:dispBlanksAs",
    )?;
    expect(root, "c:autoTitleDeleted", "0")?;
    expect(root, "c:plotVisOnly", "1")?;
    expect(root, "c:dispBlanksAs", "span")?;
    let legend = child(root, "c:legend", "c:legendPos c:overlay c:txPr")?;
    expect(legend, "c:legendPos", "b")?;
    expect(legend, "c:overlay", "0")?;
    paragraph(legend.one("c:txPr")?, LabelRole::Legend)?;
    let title = child(root, "c:title", "c:tx c:layout c:overlay")?;
    child(title, "c:layout", "")?;
    expect(title, "c:overlay", "0")?;
    let p = paragraph(
        child(title, "c:tx", "c:rich")?.one("c:rich")?,
        LabelRole::Title,
    )?;
    let run = child(p, "a:r", "a:rPr a:t")?;
    run_props(run.one("a:rPr")?, LabelRole::Title)?;
    text(run.one("a:t")?, 128)
}

fn fmt(n: &Node, code: &str, linked: &str) -> Checked<()> {
    let format = n.one("c:numFmt")?;
    format.leaf("c:numFmt", &["formatCode", "sourceLinked"])?;
    require(format.get("formatCode")? == code && format.get("sourceLinked")? == linked)
}

fn display(n: &Node, ring: bool, individual: bool) -> Checked<()> {
    fmt(n, if ring { "0%" } else { "#,##0" }, "0")?;
    let role = if individual {
        LabelRole::RingValue
    } else if ring {
        LabelRole::RingDefaults
    } else {
        LabelRole::BarValue
    };
    paragraph(n.one("c:txPr")?, role)?;
    expect(n, "c:showLegendKey", "0")?;
    expect(n, "c:showVal", if ring { "0" } else { "1" })?;
    expect(
        n,
        "c:showCatName",
        if ring && !individual { "1" } else { "0" },
    )?;
    expect(n, "c:showSerName", "0")?;
    expect(n, "c:showPercent", if ring { "1" } else { "0" })?;
    expect(n, "c:showBubbleSize", "0")?;
    Ok(())
}

fn labels(node: &Node, ring: bool) -> Checked<()> {
    const FLAGS: &str = "c:txPr c:showLegendKey c:showVal c:showCatName c:showSerName c:showPercent c:showBubbleSize";
    let points = if ring {
        "c:dLbl c:dLbl c:dLbl c:dLbl "
    } else {
        ""
    };
    let list = child(
        node,
        "c:dLbls",
        &format!("{points}c:numFmt {FLAGS} c:showLeaderLines"),
    )?;
    for (idx, label) in list
        .children
        .iter()
        .take_while(|n| n.name == "c:dLbl")
        .enumerate()
    {
        shape(label, &format!("c:idx c:numFmt c:spPr {FLAGS}"))?;
        expect(label, "c:idx", &idx.to_string())?;
        child(label, "c:spPr", "")?;
        display(label, true, true)?;
    }
    display(list, ring, false)?;
    expect(list, "c:showLeaderLines", "0")
}

fn axis(n: &Node, cat: bool, id: u32, other: u32, dark: bool) -> Checked<()> {
    let common = "c:axId c:scaling c:delete c:axPos";
    let ticks =
        "c:numFmt c:majorTickMark c:minorTickMark c:tickLblPos c:spPr c:txPr c:crossAx c:crosses";
    if cat {
        shape(
            n,
            &format!("{common} {ticks} c:auto c:lblAlgn c:noMultiLvlLbl"),
        )?;
        expect(n, "c:auto", "1")?;
        expect(n, "c:lblAlgn", "ctr")?;
        expect(n, "c:noMultiLvlLbl", "1")?;
    } else {
        shape(
            n,
            &format!("{common} c:majorGridlines {ticks} c:crossBetween"),
        )?;
        let grid = child(n, "c:majorGridlines", "c:spPr")?;
        line(
            child(grid, "c:spPr", "a:ln")?,
            "6350",
            if dark { "2E3245" } else { "E5E7EB" },
        )?;
        expect(n, "c:crossBetween", "between")?;
    }
    for (name, expected) in [("c:axId", id), ("c:crossAx", other)] {
        let reference = n.one(name)?;
        if sheets::uint(val(reference)?) != Ok(expected) {
            return Err(reference.err(Fault::Invalid));
        }
    }
    expect(
        child(n, "c:scaling", "c:orientation")?,
        "c:orientation",
        "minMax",
    )?;
    expect(n, "c:delete", "0")?;
    expect(n, "c:axPos", if cat { "b" } else { "l" })?;
    fmt(n, "General", if cat { "1" } else { "0" })?;
    expect(n, "c:majorTickMark", "out")?;
    expect(n, "c:minorTickMark", "none")?;
    expect(n, "c:tickLblPos", if cat { "low" } else { "nextTo" })?;
    line(child(n, "c:spPr", "a:ln")?, "12700", "888888")?;
    paragraph(
        n.one("c:txPr")?,
        if dark {
            LabelRole::LineAxis
        } else {
            LabelRole::Axis
        },
    )?;
    expect(n, "c:crosses", "autoZero")
}

// CT_BarChart has two axis references. Separate the third-reference
// classification from rendering so it cannot silently become a strict pass.
fn axes(plot: &Node) -> Checked<(u32, u32, bool)> {
    let bar = plot.one("c:barChart")?;
    let mut ids = bar
        .children
        .iter()
        .filter(|n| n.name == "c:axId")
        .map(|n| sheets::uint(val(n)?));
    let x = ids.next().ok_or(INVALID)??;
    let y = ids.next().ok_or(INVALID)??;
    require(x != y)?;
    let extra = ids.next().transpose()?;
    require(ids.next().is_none() && extra.is_none_or(|z| z != x && z != y))?;
    axis(plot.one("c:catAx")?, true, x, y, false)?;
    axis(plot.one("c:valAx")?, false, y, x, false)?;
    Ok((x, y, extra.is_some()))
}

pub(super) fn extra_axis(plot: &Node) -> Checked<bool> {
    if plot.child("c:barChart").is_none() {
        return Ok(false);
    }
    shape(plot, "c:layout c:barChart c:catAx c:valAx c:spPr")?;
    Ok(axes(plot)?.2)
}

fn color_list(s: &Node, ring: bool, colors: &mut Vec<String>) -> Checked<()> {
    if ring {
        shape(
            s,
            "c:idx c:order c:tx c:spPr c:dPt c:dPt c:dPt c:dPt c:dLbls c:cat c:val",
        )?;
        let props = child(s, "c:spPr", "a:solidFill a:ln a:effectLst")?;
        expect(
            child(props, "a:solidFill", "a:schemeClr")?,
            "a:schemeClr",
            "accent1",
        )?;
        child(props, "a:effectLst", "")?;
        line(props, "9525", "F9F9F9")?;
        for (i, pt) in s.children.iter().filter(|n| n.name == "c:dPt").enumerate() {
            shape(pt, "c:idx c:bubble3D c:spPr")?;
            expect(pt, "c:idx", &i.to_string())?;
            expect(pt, "c:bubble3D", "0")?;
            let shape = child(pt, "c:spPr", "a:solidFill a:effectLst")?;
            child(shape, "a:effectLst", "")?;
            colors.push(paint(shape)?);
        }
    } else {
        shape(
            s,
            "c:idx c:order c:tx c:spPr c:invertIfNegative c:dLbls c:cat c:val",
        )?;
        expect(s, "c:invertIfNegative", "0")?;
        let props = child(s, "c:spPr", "a:solidFill a:effectLst")?;
        child(props, "a:effectLst", "")?;
        colors.push(paint(props)?);
    }
    labels(s, ring)
}

fn points(cache: &Node) -> impl Iterator<Item = &Node> {
    cache.children.iter().filter(|n| n.name == "c:pt")
}

type Series<'a> = (&'a str, Vec<(&'a str, f64)>);

// Fixed point count per label/legend layout. The embedded
// reader already checks numeric and string formats, ranges, indices, counts
// and equality with the corresponding worksheet cells.
fn data(s: &Node, ring: bool, count: usize) -> Checked<Series<'_>> {
    let title = s.one("c:tx")?.one("c:strRef")?.one("c:strCache")?;
    let label = text(title.one("c:pt")?.one("c:v")?, 64)?;
    let cat = s.one("c:cat")?;
    let categories = if let Some(r) = cat.child("c:multiLvlStrRef") {
        r.one("c:multiLvlStrCache")?.one("c:lvl")?
    } else {
        cat.one("c:strRef")?.one("c:strCache")?
    };
    let values = s.one("c:val")?.one("c:numRef")?.one("c:numCache")?;
    if let Some(code) = values.child("c:formatCode") {
        require(text(code, 64)? == "General")?;
    }
    require(points(categories).count() == count && points(values).count() == count)?;
    let mut pairs = Vec::new();
    for (x, y) in points(categories).zip(points(values)) {
        let name = text(x.one("c:v")?, 64)?;
        let value = sheets::number(text(y.one("c:v")?, 64)?)?;
        require(
            (0.0..=1e12).contains(&value)
                && if ring {
                    value > 0.
                } else {
                    value.fract() == 0.
                },
        )?;
        pairs.push((name, value));
    }
    if ring {
        let total = pairs.iter().map(|p| p.1).sum::<f64>();
        require(pairs.iter().all(|p| p.1 < total))?;
    }
    Ok((label, pairs))
}

// Standalone two-line slide profile. No combination or secondary axis.
fn line_labels(parent: &Node) -> Checked<()> {
    let n=child(parent,"c:dLbls","c:numFmt c:txPr c:showLegendKey c:showVal c:showCatName c:showSerName c:showPercent c:showBubbleSize c:showLeaderLines")?;
    fmt(n, "#,##0", "0")?;
    paragraph(n.one("c:txPr")?, LabelRole::LineDefaults)?;
    for key in [
        "c:showLegendKey",
        "c:showVal",
        "c:showCatName",
        "c:showSerName",
        "c:showPercent",
        "c:showBubbleSize",
        "c:showLeaderLines",
    ] {
        expect(n, key, "0")?;
    }
    Ok(())
}

fn line_profile(chart: &Node, plot: &Node, width: f64, repair: bool) -> Checked<Vec<Value>> {
    if width < 500. {
        return Err(UNSUPPORTED);
    }
    shape(
        chart,
        "c:date1904 c:roundedCorners c:chart c:spPr c:externalData",
    )?;
    expect(chart, "c:date1904", "0")?;
    expect(chart, "c:roundedCorners", "1")?;
    clear(chart)?;
    let root = child(
        chart,
        "c:chart",
        "c:autoTitleDeleted c:plotArea c:legend c:plotVisOnly c:dispBlanksAs",
    )?;
    expect(root, "c:autoTitleDeleted", "1")?;
    expect(root, "c:plotVisOnly", "1")?;
    expect(root, "c:dispBlanksAs", "span")?;
    let legend = child(root, "c:legend", "c:legendPos c:overlay c:txPr")?;
    expect(legend, "c:legendPos", "t")?;
    expect(legend, "c:overlay", "0")?;
    paragraph(legend.one("c:txPr")?, LabelRole::LineLegend)?;
    shape(plot, "c:layout c:lineChart c:catAx c:valAx c:spPr")?;
    child(plot, "c:layout", "")?;
    let props = child(plot, "c:spPr", "a:solidFill a:ln a:effectLst")?;
    fixed_paint(props, "12141C")?;
    child(child(props, "a:ln", "a:noFill")?, "a:noFill", "")?;
    child(props, "a:effectLst", "")?;
    // P-LINE-PROFILE-01. Accept only the entire alternate sequence. Project
    // standard grouping and bind the first two IDs without copying the XML tree.
    let group = plot.one("c:lineChart")?;
    if repair {
        shape(
            group,
            "c:varyColors c:ser c:ser c:dLbls c:marker c:axId c:axId c:axId",
        )?;
    } else {
        shape(
            group,
            "c:grouping c:varyColors c:ser c:ser c:dLbls c:marker c:axId c:axId",
        )?;
        expect(group, "c:grouping", "standard")?;
    }
    expect(group, "c:varyColors", "0")?;
    expect(group, "c:marker", "1")?;
    line_labels(group)?;
    let mut ids = group
        .children
        .iter()
        .filter(|n| n.name == "c:axId")
        .map(|n| sheets::uint(val(n)?));
    let x = ids.next().ok_or(INVALID)??;
    let y = ids.next().ok_or(INVALID)??;
    if repair {
        let tail = ids.next().ok_or(INVALID)??;
        require(tail != x && tail != y)?;
    }
    require(x != y && ids.next().is_none())?;
    axis(plot.one("c:catAx")?, true, x, y, true)?;
    axis(plot.one("c:valAx")?, false, y, x, true)?;
    let mut series = Vec::new();
    let mut colors = Vec::new();
    for s in group.children.iter().filter(|n| n.name == "c:ser") {
        if repair {
            shape(s,"c:idx c:order c:tx c:spPr c:invertIfNegative c:dLbls c:marker c:cat c:val c:smooth")?;
            expect(s, "c:invertIfNegative", "0")?;
        } else {
            shape(
                s,
                "c:idx c:order c:tx c:spPr c:marker c:dLbls c:cat c:val c:smooth",
            )?;
        }
        // Resolve by name in schema order, including full validation of both nodes.
        let marker = child(s, "c:marker", "c:symbol c:size c:spPr")?;
        expect(marker, "c:symbol", "circle")?;
        expect(marker, "c:size", "8")?;
        expect(s, "c:smooth", "0")?;
        line_labels(s)?;
        let color = paint(s.one("c:spPr")?)?;
        require(color != "12141C" && !colors.contains(&color))?;
        for (node, w) in [(s, "38100"), (marker, "9525")] {
            let p = child(node, "c:spPr", "a:solidFill a:ln a:effectLst")?;
            fixed_paint(p, &color)?;
            line(p, w, &color)?;
            child(p, "a:effectLst", "")?;
        }
        colors.push(color);
        series.push(data(s, false, 5)?);
    }
    let [(a, left), (b, right)] = series.as_slice() else {
        return Err(INVALID);
    };
    require(left.iter().zip(right).all(|(l, r)| l.0 == r.0))?;
    let mut low = f64::MAX;
    let mut high = 0_f64;
    for (_, v) in left.iter().chain(right) {
        low = low.min(*v);
        high = high.max(*v);
    }
    let [step, min, max] = charts::line_axis(low, high)?;
    let mut out = vec![
        json!("ppt-line"),
        json!(x),
        json!(y),
        json!(step),
        json!(min),
        json!(max),
        json!(colors[0]),
        json!(colors[1]),
        json!(a),
        json!(b),
    ];
    for ((name, v), (_, u)) in left.iter().zip(right) {
        out.extend([json!(name), json!(v), json!(u)]);
    }
    Ok(out)
}

pub(super) fn series(
    chart: &Node,
    plot: &Node,
    width: f64,
    repair_line: bool,
) -> Checked<Vec<Value>> {
    if plot.child("c:lineChart").is_some() {
        return line_profile(chart, plot, width, repair_line);
    }
    let title = decorations(chart)?;
    if title.chars().count() as f64 * 20. + 12. > width {
        return Err(chart.err(Fault::Unsupported));
    }
    child(plot, "c:layout", "")?;
    clear(plot)?;
    let ring = plot.child("c:doughnutChart").is_some();
    let (kind, group, x, y) = if ring {
        shape(plot, "c:layout c:doughnutChart c:spPr")?;
        let g = child(
            plot,
            "c:doughnutChart",
            "c:varyColors c:ser c:firstSliceAng c:holeSize",
        )?;
        expect(g, "c:varyColors", "1")?;
        expect(g, "c:firstSliceAng", "0")?;
        expect(g, "c:holeSize", "55")?;
        ("doughnut", g, 0, 0)
    } else {
        shape(plot, "c:layout c:barChart c:catAx c:valAx c:spPr")?;
        let g = child(plot, "c:barChart", "c:barDir c:grouping c:varyColors c:ser c:ser c:dLbls c:gapWidth c:overlap c:axId c:axId c:axId?")?;
        expect(g, "c:barDir", "col")?;
        expect(g, "c:grouping", "clustered")?;
        expect(g, "c:varyColors", "0")?;
        expect(g, "c:gapWidth", "150")?;
        expect(g, "c:overlap", "0")?;
        labels(g, false)?;
        let (x, y, _) = axes(plot)?;
        ("bar", g, x, y)
    };
    let mut colors = Vec::new();
    let mut series = Vec::new();
    for s in group.children.iter().filter(|n| n.name == "c:ser") {
        color_list(s, ring, &mut colors)?;
        let index = series.len().to_string();
        expect(s, "c:idx", &index)?;
        expect(s, "c:order", &index)?;
        series.push(data(s, ring, 4)?);
    }
    let [step, min, max] = if ring {
        [0.; 3]
    } else {
        let [(_, left), (_, right)] = series.as_slice() else {
            return Err(INVALID);
        };
        require(left.iter().zip(right).all(|(a, b)| a.0 == b.0))?;
        let high = series
            .iter()
            .flat_map(|s| &s.1)
            .map(|p| p.1)
            .fold(0., f64::max);
        charts::bar_axis(high)?
    };
    let mut out = vec![json!("ppt-cache"), json!(colors.len())];
    out.extend(colors.into_iter().map(Value::String));
    out.extend([json!("cache"), json!(title), json!(""), json!("")]);
    for (index, (label, pairs)) in series.into_iter().enumerate() {
        out.extend([
            json!(kind),
            json!(index),
            json!(index),
            json!(x),
            json!(y),
            json!(0),
            json!(step),
            json!(min),
            json!(max),
            json!(pairs.len()),
            json!(label),
        ]);
        for (category, value) in pairs {
            out.extend([json!(category), json!(value)]);
        }
    }
    Ok(out)
}
