//! ISO/IEC 29500-1 §§18.3.1.10–11,16,18,28 and MS-OI29500
//! §§2.1.595–596,601–602,611. Closed profile: bounded, dense numeric ranges.
//! No formula evaluation and no use of unprojected values in aggregates.
use super::*;

const EXT_ID: &str = "{B025F937-C7B1-47D3-B67F-A62EFF666E3E}";
const EXT_RULES: &str = "{78C0D931-6437-407d-A8EE-F0AAD7539E65}";

fn only<'a>(n: &'a Node, name: &str) -> Checked<&'a Node> {
    let child = n.one(name)?;
    if n.children.len() != 1 {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(child)
}

fn rgb(n: &Node, name: &str) -> Checked<String> {
    n.leaf(name, &["rgb"])?;
    let argb = n.get("rgb")?;
    require(argb.len() == 8 && argb.bytes().all(|b| b.is_ascii_hexdigit()))?;
    if !argb.starts_with("FF") {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(argb[2..].to_ascii_uppercase())
}

fn fill(d: &Node) -> Checked<String> {
    d.check("x:dxf", &[])?;
    let f = only(d, "x:fill")?;
    f.check("x:fill", &[])?;
    let pattern = only(f, "x:patternFill")?;
    pattern.check("x:patternFill", &[])?;
    rgb(only(pattern, "x:bgColor")?, "x:bgColor")
}

pub(super) fn dxfs(n: &Node) -> Checked<()> {
    n.check("x:dxfs", &["count"])?;
    count(n)?;
    for d in &n.children {
        fill(d)?;
    }
    Ok(())
}

fn guid(s: &str) -> Checked<&str> {
    require(
        s.len() == 38
            && s.bytes().enumerate().all(|(i, b)| match i {
                0 => b == b'{',
                37 => b == b'}',
                9 | 14 | 19 | 24 => b == b'-',
                _ => b.is_ascii_digit() || (b'A'..=b'F').contains(&b),
            }),
    )?;
    Ok(s)
}

fn extension<'a>(list: &'a Node, uri: &str) -> Checked<&'a Node> {
    list.check("x:extLst", &[])?;
    let ext = only(list, "x:ext")?;
    ext.check("x:ext", &["uri"])?;
    if ext.get("uri")? != uri {
        return Err(ext.err(Fault::Unsupported));
    }
    Ok(ext)
}

type Range = (Address, Address);
type Extensions<'a> = BTreeMap<&'a str, (Range, &'a Node)>;

fn extensions(root: &Node) -> Checked<Extensions<'_>> {
    let mut result = BTreeMap::new();
    if let Some(list) = root.child("x:extLst") {
        let many = only(extension(list, EXT_RULES)?, "x14:conditionalFormattings")?;
        many.check("x14:conditionalFormattings", &[])?;
        require(!many.children.is_empty())?;
        for cf in &many.children {
            cf.check("x14:conditionalFormatting", &[])?;
            sequence(cf, &["x14:cfRule", "xm:sqref"])?;
            let reference = cf.one("xm:sqref")?;
            let range = area(text(reference, &[])?).map_err(|e| reference.err(e.kind))?;
            let r = cf.one("x14:cfRule")?;
            r.check("x14:cfRule", &["type", "id"])?;
            require(r.get("type")? == "dataBar")?;
            let id = guid(r.get("id")?).map_err(|e| r.err(e.kind))?;
            require(result.insert(id, (range, r)).is_none()).map_err(|e| r.err(e.kind))?;
        }
    }
    Ok(result)
}

enum Format {
    Bar {
        color: String,
        min: f64,
        max: f64,
        extended: bool,
    },
    Scale([String; 3]),
    Lights(f64, f64),
    LessThan(f64, String),
}

struct Rule {
    format: Format,
    range: Range,
    sources: BTreeMap<String, Origin>,
}

fn threshold(n: &Node, kind: &str) -> Checked<()> {
    n.leaf("x:cfvo", &["type", "val"])?;
    if n.get("type")? != kind || n.attr("val").is_some_and(|v| v != "0") {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(())
}

fn length(n: &Node, k: &str, d: u32) -> Checked<f64> {
    let v = n.attr(k).map(uint).transpose()?.unwrap_or(d);
    require(v <= 100).map_err(|e| n.err(e.kind))?;
    Ok(f64::from(v) / 100.)
}

fn bar(n: &Node, color: String) -> Checked<Format> {
    let b = only(n, "x14:dataBar")?;
    b.check(
        "x14:dataBar",
        &[
            "minLength",
            "maxLength",
            "border",
            "gradient",
            "negativeBarBorderColorSameAsPositive",
        ],
    )?;
    if !flag(b, "border", false)?
        || flag(b, "gradient", true)?
        || flag(b, "negativeBarBorderColorSameAsPositive", true)?
    {
        return Err(b.err(Fault::Unsupported));
    }
    let [low, high, border, negative, negative_border, axis] = b.children.as_slice() else {
        return Err(b.err(Fault::Unsupported));
    };
    for (v, t) in [(low, "autoMin"), (high, "autoMax")] {
        v.leaf("x14:cfvo", &["type"])?;
        require(v.get("type")? == t)?;
    }
    if rgb(border, "x14:borderColor")? != color {
        return Err(border.err(Fault::Unsupported));
    }
    // Negative bars and mixed-sign axes are excluded before projection.
    rgb(negative, "x14:negativeFillColor")?;
    rgb(negative_border, "x14:negativeBorderColor")?;
    rgb(axis, "x14:axisColor")?;
    let min = length(b, "minLength", 10)?;
    let max = length(b, "maxLength", 90)?;
    require(min <= max)?;
    Ok(Format::Bar {
        color,
        min,
        max,
        extended: true,
    })
}

fn format(
    r: &Node,
    range: Range,
    dxfs: Option<&Node>,
    ext: &mut Extensions<'_>,
    sources: &mut BTreeMap<String, Origin>,
) -> Checked<Format> {
    match r.get("type")? {
        "dataBar" => {
            r.check("x:cfRule", &["type", "priority"])?;
            sequence(r, &["x:dataBar", "x:extLst"])?;
            let b = r.one("x:dataBar")?;
            b.check("x:dataBar", &["minLength", "maxLength"])?;
            let [low, high, c] = b.children.as_slice() else {
                return Err(b.err(Fault::Invalid));
            };
            threshold(low, "min")?;
            threshold(high, "max")?;
            let color = rgb(c, "x:color")?;
            let min = length(b, "minLength", 10)?;
            let max = length(b, "maxLength", 90)?;
            require(min <= max)?;
            if let Some(list) = r.child("x:extLst") {
                let id = only(extension(list, EXT_ID)?, "x14:id")?;
                let (scope, x) = ext
                    .remove(guid(text(id, &[])?)?)
                    .ok_or_else(|| id.err(Fault::Invalid))?;
                require(scope == range).map_err(|e| x.err(e.kind))?;
                sources.insert("conditionalExtension".into(), explicit(x));
                bar(x, color)
            } else {
                Ok(Format::Bar {
                    color,
                    min,
                    max,
                    extended: false,
                })
            }
        }
        "colorScale" => {
            r.check("x:cfRule", &["type", "priority"])?;
            let scale = only(r, "x:colorScale")?;
            scale.check("x:colorScale", &[])?;
            let [low, mid, high, c1, c2, c3] = scale.children.as_slice() else {
                return Err(scale.err(Fault::Unsupported));
            };
            threshold(low, "min")?;
            threshold(high, "max")?;
            mid.leaf("x:cfvo", &["type", "val"])?;
            if mid.get("type")? != "percentile" || mid.get("val")? != "50" {
                return Err(mid.err(Fault::Unsupported));
            }
            Ok(Format::Scale([
                rgb(c1, "x:color")?,
                rgb(c2, "x:color")?,
                rgb(c3, "x:color")?,
            ]))
        }
        "iconSet" => {
            r.check("x:cfRule", &["type", "priority"])?;
            let icons = only(r, "x:iconSet")?;
            icons.check("x:iconSet", &["iconSet"])?;
            if icons.attr("iconSet").unwrap_or("3TrafficLights1") != "3TrafficLights1" {
                return Err(icons.err(Fault::Unsupported));
            }
            let [low, a, b] = icons.children.as_slice() else {
                return Err(icons.err(Fault::Invalid));
            };
            threshold(low, "percent")?;
            require(low.get("val")? == "0")?;
            let bound = |n: &Node| {
                n.leaf("x:cfvo", &["type", "val"])?;
                if n.get("type")? != "num" {
                    return Err(n.err(Fault::Unsupported));
                }
                number(n.get("val")?)
            };
            let (a, b) = (bound(a)?, bound(b)?);
            require(a <= b)?;
            Ok(Format::Lights(a, b))
        }
        "cellIs" => {
            r.check("x:cfRule", &["type", "priority", "dxfId", "operator"])?;
            if r.get("operator")? != "lessThan" {
                return Err(r.err(Fault::Unsupported));
            }
            let d = dxfs
                .ok_or(INVALID)?
                .children
                .get(index(r, "dxfId")?)
                .ok_or(INVALID)?;
            sources.insert("conditionalStyle".into(), explicit(d));
            let formula = only(r, "x:formula")?;
            let value = number(text(formula, &[])?).map_err(|_| formula.err(Fault::Unsupported))?;
            Ok(Format::LessThan(value, fill(d)?))
        }
        _ => Err(r.err(Fault::Unsupported)),
    }
}

pub(super) struct Rules {
    rules: BTreeMap<u32, Rule>,
    numbers: BTreeMap<Address, f64>,
}

pub(super) fn parse(root: &Node, dxfs: Option<&Node>) -> Checked<Rules> {
    let mut ext = extensions(root)?;
    let mut rules = BTreeMap::new();
    let mut remaining = 4096u64; // same bound as grid::parse; count overlaps too
    for cf in root
        .children
        .iter()
        .filter(|n| n.name == "x:conditionalFormatting")
    {
        cf.check("x:conditionalFormatting", &["sqref"])?;
        let range @ ((r1, c1), (r2, c2)) = area(cf.get("sqref")?).map_err(|e| cf.err(e.kind))?;
        require(!cf.children.is_empty()).map_err(|e| cf.err(e.kind))?;
        for r in &cf.children {
            remaining = remaining
                .checked_sub(u64::from(r2 - r1 + 1) * u64::from(c2 - c1 + 1))
                .ok_or_else(|| cf.err(Fault::Limit))?;
            if rules.len() >= 64 {
                return Err(r.err(Fault::Limit));
            }
            let priority = uint(r.get("priority")?).map_err(|e| r.err(e.kind))?;
            require((1..=i32::MAX as u32).contains(&priority)).map_err(|e| r.err(e.kind))?;
            let mut sources = BTreeMap::from([
                ("conditionalFormatting".into(), explicit(r)),
                ("conditionalRange".into(), cf.origin("sqref")),
            ]);
            let format = format(r, range, dxfs, &mut ext, &mut sources).map_err(|e| {
                if e.part_id == 0 {
                    r.err(e.kind)
                } else {
                    e
                }
            })?;
            require(
                rules
                    .insert(
                        priority,
                        Rule {
                            range,
                            format,
                            sources,
                        },
                    )
                    .is_none(),
            )
            .map_err(|e| r.err(e.kind))?;
        }
    }
    if let Some((_, r)) = ext.values().next() {
        return Err(r.err(Fault::Invalid));
    }
    let mut numbers = BTreeMap::new();
    if !rules.is_empty() {
        // Read numeric caches only. Never reconstruct a numeric value from formatted text.
        let mut row = 0;
        for r in &root.one("x:sheetData")?.children {
            row = r.attr("r").map(uint).transpose()?.unwrap_or(row + 1);
            require((1..=MAX_ROW).contains(&row))?;
            let mut col = 0;
            for c in &r.children {
                col = match c.attr("r") {
                    Some(s) => column(s, row)?,
                    None => col + 1,
                };
                require(col <= MAX_COL)?;
                if c.attr("t").unwrap_or("n") == "n" {
                    if let Some(v) = c.child("x:v").filter(|v| !v.text.is_empty()) {
                        if numbers.len() >= 4096 {
                            return Err(LIMIT);
                        }
                        require(numbers.insert((row, col), number(text(v, &[])?)?).is_none())?;
                    }
                }
            }
        }
    }
    Ok(Rules { rules, numbers })
}

fn mix(a: &str, b: &str, t: f64) -> Checked<String> {
    if !(0.0..=1.).contains(&t) {
        return Err(UNSUPPORTED);
    }
    let mut rgb = String::new();
    for k in [0, 2, 4] {
        let channel = |s: &str| {
            u8::from_str_radix(&s[k..k + 2], 16)
                .map(f64::from)
                .map_err(|_| INVALID)
        };
        let (x, y) = (channel(a)?, channel(b)?);
        rgb.push_str(&format!("{:02X}", (x + (y - x) * t).round() as u8));
    }
    Ok(rgb)
}

impl Rules {
    pub(super) fn apply(self, page: &mut Page) -> Checked<()> {
        if self.rules.is_empty() {
            return Ok(());
        }
        if page.hidden {
            return Err(UNSUPPORTED);
        }
        let cells: BTreeMap<_, _> = page
            .items
            .iter()
            .enumerate()
            .filter(|(_, item)| !item.text.is_empty() && item.row_span == 0 && item.span == 1)
            .map(|(i, item)| ((item.row, item.col), i))
            .collect();
        let mut filled = BTreeSet::new();
        // Ascending priority: only the first matching background wins. We cannot
        // safely compose other overlapping effects in this projection profile.
        for rule in self.rules.into_values() {
            let ((r1, c1), (r2, c2)) = rule.range;
            let mut values = Vec::new();
            for r in r1..=r2 {
                for c in c1..=c2 {
                    let idx = *cells.get(&(r, c)).ok_or(UNSUPPORTED)?;
                    let val = *self.numbers.get(&(r, c)).ok_or(UNSUPPORTED)?;
                    values.push((idx, val));
                }
            }
            values.sort_by(|a, b| a.1.total_cmp(&b.1));
            let lo = values[0].1;
            let hi = values[values.len() - 1].1;
            let lower = values[(values.len() - 1) / 2].1;
            let upper = values[values.len() / 2].1;
            let mid = lower + (upper - lower) * 0.5;
            for (index, v) in values {
                let item = &mut page.items[index];
                if item.stripe.is_some() || item.conditional.is_some() {
                    return Err(UNSUPPORTED);
                }
                if matches!(&rule.format, Format::Bar { .. } | Format::Lights(..))
                    && (item.excel != Some((false, false))
                        || item.diagonal != 0
                        || item.rotation != 0
                        || item.indent.is_some()
                        || item.rect[3] < 8.)
                {
                    return Err(UNSUPPORTED);
                }
                match &rule.format {
                    Format::Bar {
                        color,
                        min,
                        max,
                        extended,
                    } => {
                        if lo <= 0. || filled.contains(&index) {
                            return Err(UNSUPPORTED);
                        }
                        let ratio = if *extended {
                            v / hi
                        } else if lo == hi {
                            1.
                        } else {
                            (v - lo) / (hi - lo)
                        };
                        let fraction = min + (max - min) * ratio;
                        if !(0.0..=1.).contains(&fraction) {
                            return Err(UNSUPPORTED);
                        }
                        item.conditional =
                            Some(json!(["bar", fraction, color, !extended, extended]));
                    }
                    Format::Lights(a, b) => {
                        if filled.contains(&index) || item.rect[2] <= 24. || item.rect[3] < 14. {
                            return Err(UNSUPPORTED);
                        }
                        let level = u8::from(v >= *a) + u8::from(v >= *b);
                        item.conditional = Some(json!(["light", level]));
                    }
                    Format::Scale([first, second, third]) => {
                        if !filled.insert(index) {
                            continue;
                        }
                        if !(lo < mid && mid < hi && (hi - lo).is_finite()) {
                            return Err(UNSUPPORTED);
                        }
                        item.fill = Some(if v <= mid {
                            mix(first, second, (v - lo) / (mid - lo))?
                        } else {
                            mix(second, third, (v - mid) / (hi - mid))?
                        });
                    }
                    Format::LessThan(limit, color) => {
                        if v >= *limit || !filled.insert(index) {
                            continue;
                        }
                        item.fill = Some(color.clone());
                    }
                }
                for (key, &origin) in &rule.sources {
                    item.origin.insert(key.clone(), origin);
                    if !item.sources.contains(&origin.0) {
                        item.sources.push(origin.0);
                    }
                }
            }
        }
        Ok(())
    }
}
