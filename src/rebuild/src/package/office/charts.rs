//! ISO/IEC 29500-1 §§12.3.8, 18.3.1.36, 20.5.2.33, 21.2.2.
//! Literal and checked cached series in visible sheets. Unknown decorations, hidden
//! data, formulas and embedded packages are never used as plotting inputs.
use super::*;
use sheets::uint;

mod cached;

pub(super) fn line_axis(low: f64, high: f64) -> Checked<[f64; 3]> {
    cached::line_axis(low, high)
}

pub(super) fn bar_axis(high: f64) -> Checked<[f64; 3]> {
    cached::bar_axis(high)
}

fn supported(ok: bool) -> Checked<()> {
    ok.then_some(()).ok_or(UNSUPPORTED)
}
pub(super) struct Frame {
    owner: String,
    path: String,
    drawing: u64,
    chart: u64,
    byte: usize,
    anchor: Anchor,
}
impl Frame {
    pub(super) fn owns(&self, path: &str) -> bool {
        self.owner == path
    }
    pub(super) fn witness(&self) -> Value {
        json!([self.drawing, self.byte, self.chart])
    }
}

fn plain(n: &Node) -> Checked<&str> {
    require(n.attrs.is_empty() && n.children.is_empty())?;
    Ok(&n.text)
}
#[derive(Debug, PartialEq)]
struct Marker {
    col: u32,
    row: u32,
    dx: f64,
    dy: f64,
}

fn marker(n: &Node) -> Checked<Marker> {
    n.check(&n.name, &[])?;
    order(n, "!xdr:col !xdr:colOff !xdr:row !xdr:rowOff")?;
    let value = |i: usize| uint(plain(&n.children[i])?);
    let (col, row) = (value(0)?, value(2)?);
    require(col < 16384 && row < 1048576)?;
    Ok(Marker {
        col,
        row,
        dx: f64::from(value(1)?) / 9525.,
        dy: f64::from(value(3)?) / 9525.,
    })
}

// §20.5.2.33. Keep zero-based cell indices until the grid has been sized.
// Preserve drawing order. Do not use the zero graphicFrame transform as size.
#[derive(Debug, PartialEq)]
pub(super) struct Anchor(Marker, Marker);
impl Anchor {
    pub(super) fn bounds(&self) -> [u32; 2] {
        [self.0.col.max(self.1.col), self.0.row.max(self.1.row)]
    }
    pub(super) fn resolve(&self, cell: impl Fn(u32, u32) -> [f64; 2]) -> Checked<[f64; 4]> {
        let at = |m: &Marker| {
            let [x, y] = cell(m.col, m.row);
            [x + m.dx, y + m.dy]
        };
        let [x, y] = at(&self.0);
        let [r, b] = at(&self.1);
        supported(r - x >= 96. && b - y >= 96.)?;
        Ok([x, y, r - x, b - y])
    }
}

fn reference(frame: &Node) -> Checked<(&str, u32)> {
    frame.check("xdr:graphicFrame", &["macro"])?;
    require(frame.attr("macro").unwrap_or("").is_empty())?;
    order(frame, "!xdr:nvGraphicFramePr !xdr:xfrm !a:graphic")?;
    let nv = &frame.children[0];
    nv.check(&nv.name, &[])?;
    order(nv, "!xdr:cNvPr !xdr:cNvGraphicFramePr")?;
    let props = &nv.children[0];
    props.leaf("xdr:cNvPr", &["id", "name"])?;
    props.get("name")?;
    nv.children[1].leaf("xdr:cNvGraphicFramePr", &[])?;
    let xf = &frame.children[1];
    xf.check("xdr:xfrm", &[])?;
    order(xf, "!a:off !a:ext")?;
    for (n, attrs) in xf.children.iter().zip([["x", "y"], ["cx", "cy"]]) {
        n.leaf(&n.name, &attrs)?;
        for a in attrs {
            supported(uint(n.get(a)?)? == 0)?;
        }
    }
    let graphic = &frame.children[2];
    graphic.check("a:graphic", &[])?;
    order(graphic, "!a:graphicData")?;
    let data = &graphic.children[0];
    data.check("a:graphicData", &["uri"])?;
    require(extended::prefix(Profile::Transitional, data.get("uri")?) == Some("c"))?;
    order(data, "c:chart")?;
    let chart = &data.children[0];
    chart.leaf("c:chart", &["r:id"])?;
    Ok((chart.get("r:id")?, uint(props.get("id")?)?))
}

pub(super) fn bind(
    doc: &Input,
    files: &Files,
    drawing: &str,
    root: &Node,
    frames: &mut Vec<Frame>,
) -> Checked<()> {
    supported(doc.profile == Profile::Transitional && doc.related(drawing, "image").is_empty())?;
    let mut owners = doc.links.keys().filter(|owner| {
        doc.related(owner, "drawing")
            .iter()
            .any(|(_, p)| *p == drawing)
    });
    let owner = owners.next().ok_or(INVALID)?;
    require(owners.next().is_none())?;
    root.check("xdr:wsDr", &[])?;
    order(root, "xdr:twoCellAnchor+")?;
    let mut ids = BTreeSet::new();
    let mut targets = BTreeSet::new();
    for n in &root.children {
        if frames.len() >= 32 {
            return Err(LIMIT);
        }
        n.check("xdr:twoCellAnchor", &["editAs"])?;
        supported(n.attr("editAs").unwrap_or("twoCell") == "twoCell")?;
        order(n, "!xdr:from !xdr:to xdr:graphicFrame !xdr:clientData")?;
        let [from, to, frame, client] = n.children.as_slice() else {
            return Err(INVALID);
        };
        client.leaf("xdr:clientData", &[])?;
        let anchor = Anchor(marker(from)?, marker(to)?);
        let (id, shape) = reference(frame)?;
        let path = doc.resolve(drawing, id, "chart")?;
        require(ids.insert(shape) && targets.insert(path))?;
        frames.push(Frame {
            owner: owner.clone(),
            path: path.into(),
            drawing: root.part,
            byte: n.byte,
            chart: files[path].id,
            anchor,
        });
    }
    require(targets.len() == doc.related(drawing, "chart").len())
}

fn val<'a>(n: &'a Node, name: &str) -> Checked<&'a str> {
    n.leaf(name, &["val"])?;
    n.get("val")
}
fn id(n: &Node, name: &str) -> Checked<u32> {
    uint(val(n, name)?)
}
fn number(s: &str) -> Checked<f64> {
    let n = s
        .trim_matches([' ', '\t', '\n', '\r'])
        .parse::<f64>()
        .map_err(|_| INVALID)?;
    require(n.is_finite())?;
    Ok(n)
}
fn axis(axis: &Node, category: bool, pos: &str, cross: u32) -> Checked<[f64; 2]> {
    axis.check(if category { "c:catAx" } else { "c:valAx" }, &[])?;
    order(axis, "!c:axId !c:scaling !c:axPos !c:crossAx")?;
    supported(val(&axis.children[2], "c:axPos")? == pos)?;
    require(id(&axis.children[3], "c:crossAx")? == cross)?;
    let scale = &axis.children[1];
    scale.check("c:scaling", &[])?;
    if category {
        scale.leaf("c:scaling", &[])?;
        return Ok([0., 0.]); // no numeric bounds on a category axis
    }
    order(scale, "c:max c:min")?;
    let max = number(val(&scale.children[0], "c:max")?)?;
    let min = number(val(&scale.children[1], "c:min")?)?;
    supported(min == 0. && max > 0.)?;
    Ok([min, max])
}

fn points(n: &Node, category: bool) -> Checked<Vec<Value>> {
    n.check(&n.name, &[])?;
    order(n, if category { "c:strLit" } else { "c:numLit" })?;
    let lit = &n.children[0];
    lit.check(&lit.name, &[])?;
    order(lit, "c:ptCount c:pt+")?;
    let count = id(&lit.children[0], "c:ptCount")? as usize;
    require(count == lit.children.len() - 1)?;
    supported((2..=16).contains(&count))?;
    lit.children[1..]
        .iter()
        .enumerate()
        .map(|(i, pt)| {
            pt.check("c:pt", &["idx"])?;
            require(uint(pt.get("idx")?)? as usize == i)?;
            order(pt, "!c:v")?;
            let v = plain(&pt.children[0])?;
            if category {
                supported(
                    !v.is_empty() && v.len() <= 8 && v.bytes().all(|c| c.is_ascii_alphanumeric()),
                )?;
                Ok(json!(v))
            } else {
                Ok(json!(number(v)?))
            }
        })
        .collect()
}

fn series(
    n: &Node,
    seq: usize,
    axes: &mut BTreeMap<u32, &Node>,
    data: &mut Vec<Value>,
) -> Checked<u32> {
    n.check(&n.name, &[])?;
    let kind = match n.name.as_str() {
        "c:barChart" => {
            order(n, "!c:barDir c:grouping c:ser !c:axId !c:axId")?;
            supported(
                val(n.one("c:barDir")?, "c:barDir")? == "col"
                    && val(n.one("c:grouping")?, "c:grouping")? == "clustered",
            )?;
            "bar"
        }
        "c:lineChart" => {
            order(n, "!c:grouping c:ser !c:axId !c:axId")?;
            supported(val(n.one("c:grouping")?, "c:grouping")? == "standard")?;
            "line"
        }
        "c:scatterChart" => {
            order(n, "!c:scatterStyle c:ser !c:axId !c:axId")?;
            supported(val(n.one("c:scatterStyle")?, "c:scatterStyle")? == "marker")?;
            "scatter"
        }
        "c:doughnutChart" => {
            order(n, "c:ser c:firstSliceAng c:holeSize")?;
            supported(
                val(n.one("c:firstSliceAng")?, "c:firstSliceAng")? == "0"
                    && val(n.one("c:holeSize")?, "c:holeSize")? == "50",
            )?;
            "doughnut"
        }
        _ => return Err(UNSUPPORTED),
    };
    let ser = n.one("c:ser")?;
    ser.check("c:ser", &[])?;
    let scatter = kind == "scatter";
    order(
        ser,
        if scatter {
            "!c:idx !c:order c:xVal c:yVal"
        } else {
            "!c:idx !c:order c:cat c:val"
        },
    )?;
    let idx = id(&ser.children[0], "c:idx")?;
    require(id(&ser.children[1], "c:order")? as usize == seq)?;
    let xs = points(&ser.children[2], !scatter)?;
    let ys = points(&ser.children[3], false)?;
    require(xs.len() == ys.len())?;
    data.extend([json!(kind), json!(idx), json!(seq)]);
    if kind == "doughnut" {
        let sum: f64 = ys.iter().filter_map(Value::as_f64).sum();
        supported(
            sum.is_finite()
                && ys
                    .iter()
                    .all(|v| v.as_f64().is_some_and(|y| y > 0. && y < sum)),
        )?;
        data.extend((0..6).map(|_| json!(0)));
    } else {
        let last = n.children.len() - 1;
        let x = id(&n.children[last - 1], "c:axId")?;
        let y = id(&n.children[last], "c:axId")?;
        let xr = axis(
            axes.remove(&x).ok_or(INVALID)?,
            !scatter,
            if seq == 0 { "b" } else { "t" },
            y,
        )?;
        let yr = axis(
            axes.remove(&y).ok_or(INVALID)?,
            false,
            if seq == 0 { "l" } else { "r" },
            x,
        )?;
        supported(
            ys.iter()
                .all(|v| v.as_f64().is_some_and(|y| y >= yr[0] && y <= yr[1])),
        )?;
        if scatter {
            supported(
                xs.iter()
                    .all(|v| v.as_f64().is_some_and(|x| x >= xr[0] && x <= xr[1])),
            )?;
        }
        data.extend([
            json!(x),
            json!(y),
            json!(xr[0]),
            json!(xr[1]),
            json!(yr[0]),
            json!(yr[1]),
        ]);
    }
    data.push(json!(xs.len()));
    for (x, y) in xs.into_iter().zip(ys) {
        data.extend([x, y]);
    }
    Ok(idx)
}

fn plot(chart: &Node) -> Checked<(Vec<Value>, usize)> {
    chart.check("c:chartSpace", &[])?;
    order(chart, "!c:chart")?;
    let root = chart.one("c:chart")?;
    root.check("c:chart", &[])?;
    order(root, "!c:plotArea")?;
    let plot = root.one("c:plotArea")?;
    plot.check("c:plotArea", &[])?;
    order(
        plot,
        "c:barChart? c:lineChart|c:scatterChart|c:doughnutChart c:catAx|c:valAx*",
    )?;
    let mut axes = BTreeMap::new();
    let mut charts = Vec::new();
    for n in &plot.children {
        if matches!(n.name.as_str(), "c:catAx" | "c:valAx") {
            require(axes.insert(id(n.one("c:axId")?, "c:axId")?, n).is_none())?;
        } else {
            charts.push(n);
        }
    }
    supported(charts.len() == 1 || charts[1].name == "c:lineChart")?;
    let mut data = Vec::new();
    let mut ids = BTreeSet::new();
    for (i, chart) in charts.into_iter().enumerate() {
        require(ids.insert(series(chart, i, &mut axes, &mut data)?))?;
    }
    require(axes.is_empty())?;
    Ok((data, plot.byte))
}

// All plotted sheets reject hidden or zero-sized rows and columns. The
// simple projection uses fixed width and height overrides in points (§18.3.1.73).
fn row_heights(sheet: &Node) -> Checked<BTreeMap<u32, f64>> {
    for list in sheet.children.iter().filter(|n| n.name == "x:cols") {
        for col in &list.children {
            // Rounding a positive width to zero is also rejected by grid::Sheet::place_charts.
            if sheets::flag(col, "hidden", false)? {
                return Err(col.err(Fault::Unsupported));
            }
        }
    }
    if let Some(n) = sheet.child("x:sheetFormatPr") {
        if sheets::number(n.get("defaultRowHeight")?)? <= 0. {
            return Err(n.err(Fault::Unsupported));
        }
    }
    let mut overrides = BTreeMap::new();
    let mut index = 0_u32;
    for row in &sheet.one("x:sheetData")?.children {
        index = row.attr("r").map(uint).transpose()?.unwrap_or(index + 1);
        require((1..=1048576).contains(&index))?;
        let height = row.attr("ht").map(sheets::number).transpose()?;
        if sheets::flag(row, "hidden", false)? || height.is_some_and(|h| h <= 0. || h > 409.) {
            return Err(row.err(Fault::Unsupported));
        }
        if let Some(h) = height {
            overrides.insert(index, h * (96. / 72.) - sheets::HEIGHT);
        }
    }
    Ok(overrides)
}

pub(super) fn project(doc: &mut Input, frames: Vec<Frame>) -> Checked<placements::Layers> {
    let mut layers = placements::Layers::new();
    let detailed = !frames.is_empty()
        && (sheets::needs_grid(doc)
            || !doc.related(&doc.main, "styles").is_empty()
            || !doc.related(&doc.main, "sharedStrings").is_empty());
    let mut heights = BTreeMap::new();
    for frame in frames {
        let sheet = doc.root(&frame.owner)?;
        if !layers.contains_key(&sheet.part) {
            let d = sheet.one("x:drawing")?;
            d.leaf("x:drawing", &["r:id"])?;
            let drawing = doc.resolve(&frame.owner, d.get("r:id")?, "drawing")?;
            require(doc.root(drawing)?.part == frame.drawing)?;
            supported(
                sheet
                    .before_extensions()
                    .is_some_and(|i| sheet.children[i].name == "x:drawing"),
            )?;
            heights.insert(sheet.part, row_heights(sheet)?);
        }
        let root = doc.root(&frame.path)?;
        let cached = root.child("c:lang").is_some();
        let (data, byte) = if cached {
            supported(detailed)?;
            cached::plot(doc, sheet, root)?
        } else {
            plot(root)?
        };
        let mut chart = Item {
            chart_anchor: Some(frame.anchor),
            px: 1.,
            ink: "000000".into(),
            chart: Some(data),
            sources: vec![sheet.part, frame.drawing, frame.chart],
            origin: BTreeMap::from([
                ("anchor".into(), (frame.drawing, frame.byte, true)),
                ("plot".into(), (frame.chart, byte, true)),
            ]),
            ..Default::default()
        };
        if cached {
            chart
                .origin
                .insert("cache".into(), (frame.chart, byte, true));
        }
        if detailed {
            supported(sheet.child("x:mergeCells").is_none())?;
            chart.origin.insert(
                "element".into(),
                (sheet.part, sheet.one("x:drawing")?.byte, true),
            );
        } else {
            let overrides = &heights[&sheet.part];
            chart.rect = chart.chart_anchor.take().ok_or(INVALID)?.resolve(|c, r| {
                [
                    f64::from(c) * sheets::WIDTH,
                    f64::from(r) * sheets::HEIGHT
                        + overrides.range(..=r).map(|(_, d)| d).sum::<f64>(),
                ]
            })?;
        }
        layers.entry(sheet.part).or_default().push(chart);
    }
    for root in doc
        .roots
        .values_mut()
        .filter(|r| layers.contains_key(&r.part))
    {
        let i = root.before_extensions().ok_or(INVALID)?;
        root.children.remove(i);
    }
    Ok(layers)
}
