//! ISO/IEC 29500-1 §21.2.2. Only local absolute, single-row/column
//! references. Check the cache against visible worksheet values, never
//! evaluate c:f or x:f. Full sheet/style validation still precedes output.
use super::*;

fn shape(n: &Node, pattern: &str) -> Checked<()> {
    n.check(&n.name, &[])?;
    order(n, pattern)
}

fn property(n: &Node, k: &str, v: &str) -> Checked<()> {
    supported(val(n.one(k)?, k)? == v)
}

fn label(n: &Node, cap: usize) -> Checked<&str> {
    let s = plain(n)?;
    supported(!s.is_empty() && s.len() <= cap && !s.chars().any(char::is_control))?;
    Ok(s)
}

type Address = (u32, u32);

fn absolute(s: &str) -> Checked<Address> {
    let (col, row) = s
        .strip_prefix('$')
        .and_then(|x| x.split_once('$'))
        .ok_or(UNSUPPORTED)?;
    supported(col.bytes().all(|x| x.is_ascii_uppercase()) && !row.starts_with('0'))?;
    let r = uint(row)?;
    require((1..=1048576).contains(&r))?;
    Ok((r, sheets::column(s, r)?))
}

struct Source<'a> {
    name: &'a str,
    cells: BTreeMap<Address, &'a Node>,
    shared: Option<&'a Node>,
}

impl<'a> Source<'a> {
    fn read(doc: &'a Input, sheet: &'a Node) -> Checked<Self> {
        let mut name = None;
        for s in &doc.root(&doc.main)?.one("x:sheets")?.children {
            if doc
                .root(doc.resolve(&doc.main, s.get("r:id")?, "worksheet")?)?
                .part
                == sheet.part
            {
                supported(s.attr("state").unwrap_or("visible") == "visible")?;
                require(name.replace(s.get("name")?).is_none())?;
            }
        }
        let name = name.ok_or(INVALID)?;
        supported(name.chars().all(|c| c.is_alphanumeric() || c == '_'))?;
        supported(sheet.child("x:mergeCells").is_none())?;
        if let Some(format) = sheet.child("x:sheetFormatPr") {
            supported(!sheets::flag(format, "zeroHeight", false)?)?;
        }
        if let Some(cols) = sheet.child("x:cols") {
            for col in &cols.children {
                supported(
                    !sheets::flag(col, "hidden", false)?
                        && number(col.attr("width").unwrap_or("1"))? > 0.,
                )?;
            }
        }
        if let Some(views) = sheet.child("x:sheetViews") {
            for v in &views.children {
                supported(sheets::flag(v, "showZeros", true)?)?;
            }
        }
        let mut cells = BTreeMap::new();
        for row in &sheet.one("x:sheetData")?.children {
            supported(
                !sheets::flag(row, "hidden", false)? && number(row.attr("ht").unwrap_or("1"))? > 0.,
            )?;
            let r = uint(row.get("r")?)?;
            for c in &row.children {
                let k = (r, sheets::column(c.get("r")?, r)?);
                require(cells.insert(k, c).is_none())?;
            }
        }
        let shared = match doc.related(&doc.main, "sharedStrings").as_slice() {
            [] => None,
            [(_, path)] => Some(doc.root(path)?),
            _ => return Err(INVALID),
        };
        Ok(Self {
            name,
            cells,
            shared,
        })
    }

    // A visible chart cell can itself reference a hidden sheet. Only a
    // direct local SUM over visible numeric literals is eligible. Do not
    // recalculate: the stored value still has to match the series cache.
    fn sum_sources(&self, formula: &Node) -> Checked<()> {
        fn address(s: &str) -> Checked<Address> {
            let digits = s.trim_start_matches(|c: char| c.is_ascii_uppercase());
            supported(!digits.starts_with('0') && !s.contains('$'))?;
            let row = uint(digits)?;
            require((1..=1048576).contains(&row))?;
            Ok((row, sheets::column(s, row)?))
        }
        let (first, last) = plain(formula)?
            .strip_prefix("SUM(")
            .and_then(|s| s.strip_suffix(')'))
            .and_then(|s| s.split_once(':'))
            .ok_or(UNSUPPORTED)?;
        let (r, c) = address(first)?;
        let (y, x) = address(last)?;
        supported(y >= r && x >= c && (y == r || x == c) && y - r + x - c < 16)?;
        for row in r..=y {
            for col in c..=x {
                let cell = self.cells.get(&(row, col)).ok_or(UNSUPPORTED)?;
                supported(cell.attr("t").unwrap_or("n") == "n" && cell.child("x:f").is_none())?;
                sheets::number(plain(cell.one("x:v")?)?)?;
            }
        }
        Ok(())
    }

    fn points(&self, n: &Node, numeric: bool, single: bool) -> Checked<Vec<Value>> {
        let (kind, cache) = if numeric {
            ("c:numRef", "c:numCache")
        } else {
            ("c:strRef", "c:strCache")
        };
        shape(n, kind)?;
        let reference = n.one(kind)?;
        shape(
            reference,
            if numeric {
                "!c:f c:numCache"
            } else {
                "!c:f c:strCache"
            },
        )?;
        let (name, range) = plain(reference.one("c:f")?)?
            .split_once('!')
            .ok_or(UNSUPPORTED)?;
        supported(name == self.name)?;
        let (start, end) = range.split_once(':').unwrap_or((range, range));
        let (r, c) = absolute(start)?;
        let (y, x) = absolute(end)?;
        require(y >= r && x >= c && (r == y || c == x))?;
        let count = (y - r + x - c + 1) as usize;
        supported(if single {
            count == 1
        } else {
            (2..=16).contains(&count)
        })?;
        let points = reference.one(cache)?;
        shape(
            points,
            if numeric {
                "c:formatCode? c:ptCount c:pt+"
            } else {
                "c:ptCount c:pt+"
            },
        )?;
        if let Some(fmt) = points.child("c:formatCode") {
            supported(plain(fmt)? == "General")?;
        }
        require(id(points.one("c:ptCount")?, "c:ptCount")? as usize == count)?;
        let mut values = vec![];
        for (i, p) in points
            .children
            .iter()
            .filter(|p| p.name == "c:pt")
            .enumerate()
        {
            p.check("c:pt", &["idx"])?;
            order(p, "!c:v")?;
            require(i < count && uint(p.get("idx")?)? as usize == i)?;
            let k = (
                r + if r == y { 0 } else { i as u32 },
                c + if c == x { 0 } else { i as u32 },
            );
            let cell = self.cells.get(&k).ok_or(INVALID)?;
            if let Some(formula) = cell.child("x:f") {
                supported(numeric)?;
                self.sum_sources(formula)?;
            }
            let value = p.one("c:v")?;
            let ty = cell.attr("t").unwrap_or("n");
            if numeric {
                supported(ty == "n")?;
                let raw = plain(cell.one("x:v")?)?;
                let num = sheets::number(raw)?;
                // Avoid publishing unverified cache digits or negative zero.
                require(raw == plain(value)?)?;
                supported((0.0..=1e12).contains(&num) && !num.is_sign_negative())?;
                values.push(json!(num));
            } else {
                let text = match ty {
                    "inlineStr" => cell.one("x:is")?.one("x:t")?,
                    "s" => self
                        .shared
                        .ok_or(INVALID)?
                        .children
                        .get(uint(plain(cell.one("x:v")?)?)? as usize)
                        .ok_or(INVALID)?
                        .one("x:t")?,
                    _ => return Err(UNSUPPORTED),
                };
                let s = label(value, 64)?;
                require(text.text == s)?;
                values.push(json!(s));
            }
        }
        require(values.len() == count)?;
        Ok(values)
    }
}

fn title(node: &Node) -> Checked<&str> {
    let Some(t) = node.child("c:title") else {
        return Ok("");
    };
    shape(t, "c:tx c:layout?")?;
    if let Some(layout) = t.child("c:layout") {
        layout.leaf("c:layout", &[])?;
    }
    let tx = t.one("c:tx")?;
    shape(tx, "c:rich")?;
    let body = tx.one("c:rich")?;
    shape(body, "a:bodyPr a:lstStyle a:p")?;
    let prop = body.one("a:bodyPr")?;
    prop.leaf("a:bodyPr", &["rot", "vert"])?;
    supported(
        matches!(prop.attr("rot"), None | Some("-5400000"))
            && prop.attr("vert").unwrap_or("horz") == "horz",
    )?;
    body.one("a:lstStyle")?.leaf("a:lstStyle", &[])?;
    let p = body.one("a:p")?;
    shape(p, "a:pPr a:r")?;
    shape(p.one("a:pPr")?, "a:defRPr")?;
    p.one("a:pPr")?.one("a:defRPr")?.leaf("a:defRPr", &[])?;
    let run = p.one("a:r")?;
    shape(run, "a:rPr a:t")?;
    run.one("a:rPr")?.leaf("a:rPr", &["lang"])?;
    label(run.one("a:t")?, 128)
}

fn decorations(space: &Node, root: &Node, donut: bool) -> Checked<()> {
    if let Some(print) = space.child("c:printSettings") {
        shape(print, "c:headerFooter c:pageMargins c:pageSetup")?;
        print.one("c:headerFooter")?.leaf("c:headerFooter", &[])?;
        print.one("c:pageSetup")?.leaf("c:pageSetup", &[])?;
        let margins = print.one("c:pageMargins")?;
        let attrs = ["b", "l", "r", "t", "header", "footer"];
        margins.leaf("c:pageMargins", &attrs)?;
        for a in attrs {
            require(number(margins.get(a)?)? >= 0.)?;
        }
    }
    if let Some(legend) = root.child("c:legend") {
        shape(legend, "c:legendPos c:layout c:txPr?")?;
        property(legend, "c:legendPos", if donut { "r" } else { "b" })?;
        legend.one("c:layout")?.leaf("c:layout", &[])?;
        if let Some(tx) = legend.child("c:txPr") {
            shape(tx, "a:bodyPr a:lstStyle a:p")?;
            tx.one("a:bodyPr")?.leaf("a:bodyPr", &[])?;
            tx.one("a:lstStyle")?.leaf("a:lstStyle", &[])?;
            let p = tx.one("a:p")?;
            shape(p, "a:pPr a:endParaRPr")?;
            let pp = p.one("a:pPr")?;
            pp.check("a:pPr", &["rtl"])?;
            order(pp, "a:defRPr")?;
            supported(pp.get("rtl")? == "0")?;
            pp.one("a:defRPr")?.leaf("a:defRPr", &[])?;
            p.one("a:endParaRPr")?.leaf("a:endParaRPr", &["lang"])?;
        }
    }
    Ok(())
}

fn axes<'a>(area: &'a Node, group: &Node, secondary: bool) -> Checked<(u32, u32, &'a str)> {
    let len = group.children.len();
    let x = id(&group.children[len - 2], "c:axId")?;
    let y = id(&group.children[len - 1], "c:axId")?;
    let mut name = "";
    for (key, other, cat) in [(x, y, true), (y, x, false)] {
        let n = area
            .children
            .iter()
            .find(|n| {
                n.name == if cat { "c:catAx" } else { "c:valAx" }
                    && n.child("c:axId")
                        .is_some_and(|i| id(i, "c:axId") == Ok(key))
            })
            .ok_or(INVALID)?;
        shape(
            n,
            if cat {
                "c:axId c:scaling c:delete? c:axPos c:tickLblPos c:crossAx c:crosses c:auto c:lblAlgn c:lblOffset"
            } else {
                "c:axId c:scaling c:axPos c:majorGridlines? c:title? c:numFmt c:tickLblPos c:crossAx c:crosses c:crossBetween"
            },
        )?;
        let scaling = n.one("c:scaling")?;
        shape(scaling, "c:orientation")?;
        property(scaling, "c:orientation", "minMax")?;
        property(
            n,
            "c:axPos",
            if cat {
                "b"
            } else if secondary {
                "r"
            } else {
                "l"
            },
        )?;
        require(id(n.one("c:crossAx")?, "c:crossAx")? == other)?;
        property(
            n,
            "c:crosses",
            if secondary && !cat { "max" } else { "autoZero" },
        )?;
        property(
            n,
            "c:tickLblPos",
            if cat && secondary { "none" } else { "nextTo" },
        )?;
        if cat {
            supported(n.child("c:delete").is_some() == secondary)?;
            if secondary {
                property(n, "c:delete", "1")?;
            }
            property(n, "c:auto", "1")?;
            property(n, "c:lblAlgn", "ctr")?;
            property(n, "c:lblOffset", "100")?;
        } else {
            if let Some(lines) = n.child("c:majorGridlines") {
                lines.leaf("c:majorGridlines", &[])?;
            }
            property(n, "c:crossBetween", "between")?;
            let fmt = n.one("c:numFmt")?;
            fmt.leaf("c:numFmt", &["formatCode", "sourceLinked"])?;
            supported(matches!(
                (fmt.get("formatCode")?, fmt.get("sourceLinked")?),
                ("#,##0", "0") | ("General", "1")
            ))?;
            name = title(n)?;
        }
    }
    Ok((x, y, name))
}

fn line_style(ser: &Node) -> Checked<()> {
    let style = ser.one("c:spPr")?;
    shape(style, "a:ln")?;
    let line = style.one("a:ln")?;
    line.check("a:ln", &["w"])?;
    supported(line.get("w")? == "28575")?;
    order(line, "a:solidFill")?;
    let fill = line.one("a:solidFill")?;
    shape(fill, "a:srgbClr")?;
    property(fill, "a:srgbClr", "C00000")?;
    let marker = ser.one("c:marker")?;
    shape(marker, "c:symbol")?;
    property(marker, "c:symbol", "circle")
}

fn upper(max: f64) -> Checked<f64> {
    supported(max > 0.)?;
    let base = 10_f64.powi(max.log10().floor() as i32);
    supported(base.is_finite() && base > 0.)?;
    let step = base * if max < base * 2. { 0.2 } else { 0.5 };
    let limit = (max / step).ceil() * step;
    supported(limit.is_finite() && limit >= max)?;
    Ok(limit)
}

pub(super) fn plot(doc: &Input, sheet: &Node, chart: &Node) -> Checked<(Vec<Value>, usize)> {
    chart.check("c:chartSpace", &[])?;
    order(chart, "c:lang !c:chart c:printSettings?")?;
    supported(!val(chart.one("c:lang")?, "c:lang")?.is_empty())?;
    let root = chart.one("c:chart")?;
    shape(root, "c:title? !c:plotArea c:legend? c:plotVisOnly")?;
    property(root, "c:plotVisOnly", "1")?;
    let area = root.one("c:plotArea")?;
    let donut = area.child("c:doughnutChart").is_some();
    decorations(chart, root, donut)?;
    if let Some(layout) = area.child("c:layout") {
        layout.leaf("c:layout", &[])?;
    }
    let (groups, left, right) = if donut {
        shape(area, "c:layout? c:doughnutChart")?;
        let ring = area.one("c:doughnutChart")?;
        shape(ring, "c:varyColors c:ser c:firstSliceAng c:holeSize")?;
        property(ring, "c:varyColors", "1")?;
        property(ring, "c:firstSliceAng", "0")?;
        property(ring, "c:holeSize", "50")?;
        (vec![("doughnut", ring, 0, 0)], "", "")
    } else {
        shape(
            area,
            "c:layout? c:barChart c:lineChart c:catAx c:valAx c:valAx c:catAx",
        )?;
        let bar = area.one("c:barChart")?;
        shape(bar, "c:barDir c:grouping c:ser+ c:axId c:axId")?;
        supported(bar.children.len() <= 8)?;
        property(bar, "c:barDir", "col")?;
        property(bar, "c:grouping", "clustered")?;
        let line = area.one("c:lineChart")?;
        shape(line, "c:grouping c:ser c:marker c:axId c:axId")?;
        property(line, "c:grouping", "standard")?;
        property(line, "c:marker", "1")?;
        let (x, y, left) = axes(area, bar, false)?;
        let (u, v, right) = axes(area, line, true)?;
        require(BTreeSet::from([x, y, u, v]).len() == 4)?;
        (vec![("bar", bar, x, y), ("line", line, u, v)], left, right)
    };
    let source = Source::read(doc, sheet)?;
    let mut data = vec![
        json!("cache"),
        json!(title(root)?),
        json!(left),
        json!(right),
    ];
    let mut seq = 0;
    let mut categories = vec![];
    for (kind, group, x, y) in groups {
        let mut indices = vec![];
        let mut high = 0_f64;
        for ser in group.children.iter().filter(|n| n.name == "c:ser") {
            shape(
                ser,
                match kind {
                    "bar" => "!c:idx !c:order c:tx c:cat c:val",
                    "line" => "!c:idx !c:order c:tx c:spPr c:marker c:cat c:val",
                    _ => "!c:idx !c:order c:tx c:dLbls c:cat c:val",
                },
            )?;
            if donut {
                let labels = ser.one("c:dLbls")?;
                shape(labels, "c:showPercent")?;
                property(labels, "c:showPercent", "1")?;
            } else if kind == "line" {
                line_style(ser)?;
            }
            require(
                id(ser.one("c:idx")?, "c:idx")? == seq
                    && id(ser.one("c:order")?, "c:order")? == seq,
            )?;
            let tx = ser.one("c:tx")?;
            let name = if tx.child("c:v").is_some() {
                shape(tx, "c:v")?;
                json!(label(tx.one("c:v")?, 64)?)
            } else {
                source.points(tx, false, true)?.pop().ok_or(INVALID)?
            };
            let labels = source.points(ser.one("c:cat")?, false, false)?;
            let values = source.points(ser.one("c:val")?, true, false)?;
            require(labels.len() == values.len())?;
            if seq == 0 {
                categories = labels.clone();
            } else {
                supported(labels == categories)?;
            }
            indices.push(data.len() + 8);
            data.extend([
                json!(kind),
                json!(seq),
                json!(seq),
                json!(x),
                json!(y),
                json!(0),
                json!(0),
                json!(0),
                json!(0),
                json!(labels.len()),
                name,
            ]);
            let total: f64 = values.iter().filter_map(Value::as_f64).sum();
            for (key, value) in labels.into_iter().zip(values) {
                let v = value.as_f64().ok_or(INVALID)?;
                if donut {
                    supported(v > 0. && v < total)?;
                }
                high = high.max(v);
                data.extend([key, value]);
            }
            seq += 1;
        }
        if !donut {
            let limit = upper(high)?;
            for at in indices {
                data[at] = json!(limit);
            }
        }
    }
    Ok((data, area.byte))
}
