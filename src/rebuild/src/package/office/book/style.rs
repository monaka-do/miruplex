//! §18.8.45. Resolve parent and cell XFs once, including references on unused styles.
use super::*;

#[derive(Clone, Copy)]
pub(super) enum Format {
    General,
    Date,
    Time,
    Percent,
    WholePercent,
    Grouped,
    YenRed,
}

#[derive(Clone)]
pub(super) struct Style {
    pub px: f64,
    pub bold: bool,
    pub italic: bool,
    pub ink: String,
    pub stripe: Option<String>,
    pub fill: Option<String>,
    pub border: Border,
    pub indent: Option<(f64, bool, bool)>,
    pub align: Option<u8>,
    pub rotation: u8,
    pub wrap: bool,
    pub fmt: Format,
    pub origins: BTreeMap<String, Origin>,
}
impl Default for Style {
    fn default() -> Self {
        Self {
            px: 11. * 4. / 3.,
            bold: false,
            italic: false,
            ink: "000000".into(),
            stripe: None,
            fill: None,
            border: Border::default(),
            indent: None,
            align: None,
            rotation: 0,
            wrap: false,
            fmt: Format::General,
            origins: BTreeMap::new(),
        }
    }
}

fn list<'a>(root: &'a Node, key: &str, child: &str) -> Checked<&'a [Node]> {
    let n = root.one(key)?;
    n.check(key, &["count"])?;
    count(n)?;
    require(n.children.iter().all(|v| v.name == child))?;
    Ok(&n.children)
}
pub(super) fn color(c: &Node) -> Checked<String> {
    c.leaf(&c.name, &["rgb"])?;
    let argb = c.get("rgb")?;
    require(argb.len() == 8 && argb.bytes().all(|v| v.is_ascii_hexdigit()))?;
    if !argb.starts_with("FF") {
        return Err(UNSUPPORTED);
    }
    Ok(argb[2..].to_ascii_uppercase())
}

fn font(n: &Node, theme: Option<&Node>) -> Checked<Style> {
    n.check("x:font", &[])?;
    let mut s = Style::default();
    s.origins.insert("font".into(), explicit(n));
    let mut keys = BTreeSet::new();
    for p in &n.children {
        require(keys.insert(&p.name))?;
        if p.name == "x:color" {
            // A private note font may use an indexed colour. No
            // cell XF may consume it until we have a screen mapping.
            if p.attr("indexed") == Some("81") {
                p.leaf("x:color", &["indexed"])?;
                s.origins.insert("privateColor".into(), explicit(p));
                continue;
            }
            s.ink = if p.attr("theme").is_some() {
                p.leaf("x:color", &["theme"])?;
                if index(p, "theme")? != 1 {
                    return Err(UNSUPPORTED);
                }
                let dark = theme
                    .ok_or(INVALID)?
                    .one("a:themeElements")?
                    .one("a:clrScheme")?
                    .one("a:dk1")?;
                require(dark.children.len() == 1)?;
                let sys = dark.one("a:sysClr")?;
                sys.leaf("a:sysClr", &["val", "lastClr"])?;
                if sys.get("val")? != "windowText" {
                    return Err(UNSUPPORTED);
                }
                let hex = sys.get("lastClr")?;
                require(hex.len() == 6 && hex.bytes().all(|b| b.is_ascii_hexdigit()))?;
                s.origins.insert("theme".into(), explicit(sys));
                hex.to_ascii_uppercase()
            } else {
                color(p)?
            };
            continue;
        }
        p.leaf(&p.name, &["val"])?;
        match p.name.as_str() {
            "x:b" => s.bold = flag(p, "val", true)?,
            "x:i" => s.italic = flag(p, "val", true)?,
            "x:sz" => {
                s.px = number(p.get("val")?)? * 4. / 3.;
                require((1.0..=512.).contains(&s.px))?;
            }
            "x:name" => require(!p.get("val")?.is_empty())?,
            "x:family" => {
                p.get("val")?.parse::<i32>().map_err(|_| INVALID)?;
            }
            "x:scheme" => require(matches!(p.get("val")?, "minor" | "major" | "none"))?,
            _ => return Err(UNSUPPORTED),
        }
    }
    Ok(s)
}

// Background and optional foreground for darkVertical (§18.8.32).
type Fill = (Option<String>, Option<String>);
fn fill(n: &Node) -> Checked<Fill> {
    n.check("x:fill", &[])?;
    sequence(n, &["x:patternFill"])?;
    let p = n.one("x:patternFill")?;
    p.check("x:patternFill", &["patternType"])?;
    match p.attr("patternType").unwrap_or("none") {
        "none" | "gray125" => {
            require(p.children.is_empty())?;
            Ok((None, None))
        }
        "darkVertical" => {
            sequence(p, &["x:fgColor", "x:bgColor"])?;
            Ok((
                Some(color(p.one("x:bgColor")?)?),
                Some(color(p.one("x:fgColor")?)?),
            ))
        }
        "solid" => {
            sequence(p, &["x:fgColor", "x:bgColor"])?;
            if let Some(b) = p.child("x:bgColor") {
                b.leaf("x:bgColor", &["indexed"])?;
                if index(b, "indexed")? != 64 {
                    return Err(UNSUPPORTED);
                }
            }
            Ok((Some(color(p.one("x:fgColor")?)?), None))
        }
        _ => Err(UNSUPPORTED),
    }
}
#[derive(Clone, Copy, Default)]
pub(super) struct Border {
    pub frame: bool,
    pub auto: bool,
    pub medium_top: bool,
    pub diagonal: u8,
}
fn border(n: &Node) -> Checked<Border> {
    n.check("x:border", &["diagonalUp", "diagonalDown"])?;
    let mut result = Border::default();
    let mut automatic = 0;
    let flags =
        u8::from(flag(n, "diagonalUp", false)?) + 2 * u8::from(flag(n, "diagonalDown", false)?);
    sequence(n, &["x:left", "x:right", "x:top", "x:bottom", "x:diagonal"])?;
    let mut edges = 0;
    for s in &n.children {
        s.check(&s.name, &["style"])?;
        match s.attr("style").unwrap_or("none") {
            "none" => require(s.children.is_empty())?,
            "thin" | "medium" => {
                if s.attr("style") == Some("medium") {
                    if s.name != "x:top" {
                        return Err(UNSUPPORTED);
                    }
                    result.medium_top = true;
                }
                sequence(s, &["x:color"])?;
                let mut auto = false;
                if let Some(c) = s.child("x:color") {
                    if c.attr("auto").is_some() {
                        c.leaf("x:color", &["auto"])?;
                        auto = flag(c, "auto", false)?;
                        if !auto {
                            return Err(UNSUPPORTED);
                        }
                    } else {
                        color(c)?;
                    }
                }
                if s.name == "x:diagonal" {
                    if !auto || flags == 0 {
                        return Err(UNSUPPORTED);
                    }
                    result.diagonal = flags;
                } else {
                    automatic += usize::from(auto);
                    edges += 1;
                }
            }
            _ => return Err(UNSUPPORTED),
        }
    }
    if edges != 0 && edges != 4 {
        return Err(UNSUPPORTED);
    }
    if flags != result.diagonal || !matches!(automatic, 0 | 4) {
        return Err(UNSUPPORTED);
    }
    result.frame = edges == 4;
    result.auto = automatic == 4;
    if result.medium_top && !result.auto {
        return Err(UNSUPPORTED);
    }
    Ok(result)
}

struct Tables<'a> {
    formats: BTreeMap<usize, (Format, Origin)>,
    fonts: Vec<Style>,
    fills: Vec<Fill>,
    borders: Vec<Border>,
    parts: [&'a [Node]; 3],
}

impl Tables<'_> {
    fn xf(&self, n: &Node, parents: Option<&[Style]>) -> Checked<Style> {
        n.check(
            "x:xf",
            &[
                "xfId",
                "numFmtId",
                "fontId",
                "fillId",
                "borderId",
                "applyFont",
                "applyFill",
                "applyBorder",
                "applyAlignment",
                "applyNumberFormat",
            ],
        )?;
        sequence(n, &["x:alignment"])?;
        let base = if n.attr("xfId").is_some() {
            Some(
                parents
                    .ok_or(INVALID)?
                    .get(index(n, "xfId")?)
                    .ok_or(INVALID)?,
            )
        } else {
            None
        };
        // Validate the local value even if the group inherits from the parent.
        let id = |key: &str| {
            n.attr(key)
                .map(uint)
                .transpose()
                .map(|v| v.unwrap_or(0) as usize)
        };
        let local = |key: &str, apply: &str| -> Checked<bool> {
            let set = flag(n, apply, n.attr(key).is_some())?;
            if n.attr(apply).is_some() && (parents.is_none() || (base.is_none() && !set)) {
                return Err(UNSUPPORTED);
            }
            Ok(base.is_none() || set)
        };
        let f = id("fontId")?;
        let mut s = self.fonts.get(f).ok_or(INVALID)?.clone();
        if s.origins.contains_key("privateColor") {
            return Err(UNSUPPORTED);
        }
        if let Some(b) = base {
            if !local("fontId", "applyFont")? {
                s.px = b.px;
                s.bold = b.bold;
                s.italic = b.italic;
                s.ink = b.ink.clone();
                s.origins.clear();
                for k in ["font", "theme"] {
                    if let Some(v) = b.origins.get(k) {
                        s.origins.insert(k.into(), *v);
                    }
                }
            }
            s.origins.insert("parentXf".into(), b.origins["xf"]);
        } else {
            local("fontId", "applyFont")?;
        }
        s.origins.insert("xf".into(), explicit(n));
        let fill_id = id("fillId")?;
        (s.fill, s.stripe) = self.fills.get(fill_id).ok_or(INVALID)?.clone();
        s.origins
            .insert("fill".into(), explicit(&self.parts[1][fill_id]));
        if !local("fillId", "applyFill")? {
            let b = base.ok_or(INVALID)?;
            s.fill = b.fill.clone();
            s.stripe = b.stripe.clone();
            s.origins.insert("fill".into(), b.origins["fill"]);
        } else if self.parts[1][fill_id]
            .one("x:patternFill")?
            .attr("patternType")
            == Some("gray125")
        {
            return Err(UNSUPPORTED);
        }
        let border_id = id("borderId")?;
        s.border = *self.borders.get(border_id).ok_or(INVALID)?;
        s.origins
            .insert("border".into(), explicit(&self.parts[2][border_id]));
        if !local("borderId", "applyBorder")? {
            let b = base.ok_or(INVALID)?;
            s.border = b.border;
            s.origins.insert("border".into(), b.origins["border"]);
        }
        let fmt_id = id("numFmtId")?;
        let (fmt, origin) = match fmt_id {
            0 => (Format::General, n.origin("numFmtId")),
            3 => (Format::Grouped, n.origin("numFmtId")),
            1..=163 => return Err(UNSUPPORTED),
            _ => *self.formats.get(&fmt_id).ok_or(INVALID)?,
        };
        s.fmt = fmt;
        s.origins.insert("format".into(), origin);
        if !local("numFmtId", "applyNumberFormat")? {
            let b = base.ok_or(INVALID)?;
            s.fmt = b.fmt;
            s.origins.insert("format".into(), b.origins["format"]);
        }
        let a = n.child("x:alignment");
        if let Some(p) = a {
            p.leaf(
                "x:alignment",
                &[
                    "vertical",
                    "horizontal",
                    "wrapText",
                    "textRotation",
                    "indent",
                ],
            )?;
            let angle = p.attr("textRotation").map(uint).transpose()?.unwrap_or(0);
            if !matches!(angle, 0 | 45 | 255) {
                return Err(UNSUPPORTED);
            }
            s.rotation = angle as u8;
            // §18.8.1: one indent unit is three spaces in the default font.
            if let Some(indent) = p.attr("indent") {
                let indent = uint(indent)?;
                if indent > 1
                    || (indent != 0 && (p.attr("horizontal") != Some("left") || angle != 0))
                {
                    return Err(p.err(Fault::Unsupported));
                }
                if indent == 1 {
                    // font 0 unless an explicit Normal style supplies the default.
                    let default = self.fonts.first().ok_or(INVALID)?;
                    s.indent = Some((default.px, default.bold, default.italic));
                }
            }
            if !matches!(p.attr("vertical"), None | Some("center")) {
                return Err(UNSUPPORTED);
            }
            s.wrap = flag(p, "wrapText", false)?;
            s.align = match p.attr("horizontal").unwrap_or("general") {
                "general" => None,
                "left" => Some(0),
                "center" => Some(1),
                "right" => Some(2),
                _ => return Err(UNSUPPORTED),
            };
        }
        let apply = flag(n, "applyAlignment", a.is_some())?;
        if n.attr("applyAlignment").is_some() && (parents.is_none() || (base.is_none() && !apply)) {
            return Err(UNSUPPORTED);
        }
        s.origins
            .insert("applyAlignment".into(), n.origin("applyAlignment"));
        let wrap_origin = if let Some(b) = base.filter(|_| !apply) {
            s.indent = b.indent;
            s.align = b.align;
            s.rotation = b.rotation;
            s.wrap = b.wrap;
            b.origins["wrapText"]
        } else {
            a.unwrap_or(n).origin("wrapText")
        };
        s.origins.insert("wrapText".into(), wrap_origin);
        Ok(s)
    }
}

pub(super) fn parse(doc: &Input, stop: &mut Stop) -> Checked<Vec<Style>> {
    let theme = related(doc, "theme")?;
    let Some(root) = related(doc, "styles")? else {
        return Ok(vec![Style::default()]);
    };
    root.check("x:styleSheet", &[])?;
    sequence(
        root,
        &[
            "x:numFmts",
            "x:fonts",
            "x:fills",
            "x:borders",
            "x:cellStyleXfs",
            "x:cellXfs",
            "x:cellStyles",
            "x:dxfs",
            "x:tableStyles",
        ],
    )?;
    let path = doc
        .roots
        .iter()
        .find(|(_, v)| v.part == root.part)
        .map_or("", |(p, _)| p.as_str());
    let mut mark = |rule, e: &Error| {
        if e.kind == Fault::Unsupported {
            stop.set("U18", rule, path, root.part, None);
        }
    };
    let mut formats = BTreeMap::new();
    if root.child("x:numFmts").is_some() {
        for n in list(root, "x:numFmts", "x:numFmt")? {
            n.leaf("x:numFmt", &["numFmtId", "formatCode"])?;
            let id = index(n, "numFmtId")?;
            if id < 164 {
                return Err(UNSUPPORTED);
            }
            let fmt = match n.get("formatCode")? {
                "yyyy-mm-dd" => Format::Date,
                "hh:mm" => Format::Time,
                "#,##0" => Format::Grouped,
                r##""¥"#,##0;[Red]-"¥"#,##0"## => Format::YenRed,
                "0.0%" => Format::Percent,
                "0%" => Format::WholePercent,
                "General" => Format::General,
                _ => {
                    mark("number-format", &UNSUPPORTED);
                    return Err(UNSUPPORTED);
                }
            };
            require(formats.insert(id, (fmt, explicit(n))).is_none())?;
        }
    }
    let parts = [
        list(root, "x:fonts", "x:font")?,
        list(root, "x:fills", "x:fill")?,
        list(root, "x:borders", "x:border")?,
    ];
    let tab = Tables {
        formats,
        fonts: parts[0]
            .iter()
            .map(|n| font(n, theme))
            .collect::<Checked<_>>()?,
        fills: parts[1]
            .iter()
            .map(fill)
            .collect::<Checked<_>>()
            .inspect_err(|e| mark("pattern-fill", e))?,
        borders: parts[2]
            .iter()
            .map(border)
            .collect::<Checked<_>>()
            .inspect_err(|e| mark("border", e))?,
        parts,
    };
    let parents = list(root, "x:cellStyleXfs", "x:xf")?
        .iter()
        .map(|n| tab.xf(n, None))
        .collect::<Checked<Vec<_>>>()?;
    let mut styles = list(root, "x:cellXfs", "x:xf")?
        .iter()
        .map(|n| {
            tab.xf(n, Some(&parents))
                .inspect_err(|e| mark("cell-xf", e))
        })
        .collect::<Checked<Vec<_>>>()?;
    require(!styles.is_empty())?;
    let mut normal = None;
    let indented = styles.iter().any(|s| s.indent.is_some());
    if root.child("x:cellStyles").is_some() {
        for n in list(root, "x:cellStyles", "x:cellStyle")? {
            n.leaf("x:cellStyle", &["name", "xfId", "builtinId"])?;
            require(index(n, "xfId")? < parents.len())?;
            if let Some(s) = n.attr("builtinId") {
                if uint(s)? == 0 && indented {
                    let xf = &parents[index(n, "xfId")?];
                    require(normal.replace((xf.px, xf.bold, xf.italic)).is_none())?;
                }
            }
        }
    }
    if let Some(font) = normal {
        for style in &mut styles {
            if style.indent.is_some() {
                style.indent = Some(font);
            }
        }
    }
    if let Some(n) = root.child("x:dxfs") {
        conditional::dxfs(n)?;
    }
    if let Some(n) = root.child("x:tableStyles") {
        n.leaf(
            "x:tableStyles",
            &["count", "defaultTableStyle", "defaultPivotStyle"],
        )?;
        count(n)?;
    }
    Ok(styles)
}
