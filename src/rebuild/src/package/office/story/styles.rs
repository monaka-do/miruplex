//! Resolve doc defaults → conditional table style → paragraph style →
//! character style → direct run properties. No inference from style names.
use super::*;
#[derive(Clone)]
pub(super) struct Format {
    pub(super) palette: Option<std::rc::Rc<palette::Palette>>,
    pub px: f64,
    pub bold: bool,
    pub italic: bool,
    pub hidden: bool,
    pub ink: String,
    pub fill: Option<String>,
    pub line: f64,
    pub before: f64,
    pub after: f64,
    pub align: u8,
    pub left: f64,
    pub right: f64,
    pub indent: f64,
    pub page: bool,
    pub widow_control: bool,
    pub keep_lines: bool,
    pub keep_next: bool,
    pub origin: BTreeMap<String, (u64, usize, bool)>,
}
impl Format {
    fn new() -> Self {
        Self {
            palette: None,
            px: 44. / 3.,
            bold: false,
            italic: false,
            hidden: false,
            ink: "000000".into(),
            fill: None,
            line: 1.,
            before: 0.,
            after: 0.,
            align: 0,
            left: 0.,
            right: 0.,
            indent: 0.,
            page: false,
            widow_control: true,
            keep_lines: false,
            keep_next: false,
            origin: BTreeMap::new(),
        }
    }
    pub(super) fn trace_run(&mut self, r: usize, t: usize, n: &Node, f: &Self) {
        self.origin.insert(format!("run{r}.{t}"), at_node(n));
        if self.px != f.px || self.bold != f.bold || self.italic != f.italic || self.ink != f.ink {
            self.origin.entry("mixedRun".into()).or_insert(at_node(n));
        }
        for (k, &v) in &f.origin {
            if self.origin.get(k) != Some(&v) {
                self.origin.insert(format!("run{r}.{k}"), v);
            }
        }
    }
    fn record(&mut self, k: &str, n: &Node) {
        let at = if n.attr("w:val").is_some() {
            n.origin("w:val")
        } else {
            at_node(n)
        };
        self.origin.insert(k.into(), at);
    }
    // ISO/IEC 29500-1 §17.3.1.12. Apply only specified attributes.
    // Character units (MS-OI29500 §2.1.44) need a separate cascade.
    fn indentation(&mut self, p: &Node, mode: Mode) -> Checked<()> {
        p.leaf("w:ind", &["w:firstLine", "w:left", "w:right", "w:hanging"])?;
        let read = |k: &str| p.attr(k).map(|_| twips(p, k)).transpose();
        // Signed side indents can extend into margins. Do not project
        // negative values as a positive inset or classify them as corrupt.
        for side in ["w:left", "w:right"] {
            if let Some(magnitude) = p.attr(side).and_then(|s| s.strip_prefix('-')) {
                number(magnitude)?;
                return Err(p.err(Fault::Unsupported));
            }
        }
        let (left, right) = (read("w:left")?, read("w:right")?);
        let first = read("w:firstLine")?;
        let hanging = read("w:hanging")?;
        if mode != Mode::Inactive {
            if let Some(n) = left {
                self.left = n;
                self.record("indentLeft", p);
            }
            if let Some(n) = right {
                self.right = n;
                self.record("indentRight", p);
            }
            if let Some(n) = hanging.map(|h| -h).or(first) {
                self.indent = n;
                self.record("indent", p);
            }
        }
        Ok(())
    }
    fn paragraph(&mut self, n: &Node, mode: Mode) -> Checked<()> {
        n.check("w:pPr", &[])?;
        ordered(
            n,
            &[
                "w:pStyle",
                "w:keepNext",
                "w:keepLines",
                "w:pageBreakBefore",
                "w:widowControl",
                "w:numPr",
                "w:pBdr",
                "w:tabs",
                "w:spacing",
                "w:ind",
                "w:contextualSpacing",
                "w:jc",
                "w:outlineLvl",
            ],
        )?;
        for p in &n.children {
            match p.name.as_str() {
                "w:pStyle" if mode == Mode::Direct => {
                    value(p)?;
                    self.record("paragraphStyle", p);
                }
                // §§17.3.1.14–15, .44 are inherited paragraph switches.
                // Unlike run toggles a repeated true does not cancel the parent.
                "w:keepNext" => {
                    self.keep_next = on(p)?;
                    self.record("keepNext", p);
                }
                "w:keepLines" => {
                    self.keep_lines = on(p)?;
                    self.record("keepLines", p);
                }
                "w:widowControl" => {
                    self.widow_control = on(p)?;
                    self.record("widowControl", p);
                }
                "w:pageBreakBefore" => {
                    self.page = on(p)?;
                    self.record("pageBreakBefore", p);
                }
                "w:spacing" => {
                    p.leaf(
                        "w:spacing",
                        &["w:before", "w:after", "w:line", "w:lineRule"],
                    )?;
                    supported(matches!(p.attr("w:lineRule"), None | Some("auto")))?;
                    if p.attr("w:before").is_some() {
                        self.before = twips(p, "w:before")?;
                    }
                    if p.attr("w:after").is_some() {
                        self.after = twips(p, "w:after")?;
                    }
                    if let Some(line) = p.attr("w:line") {
                        self.line = f64::from(number(line)?) / 240.;
                        supported(self.line >= 1.)?;
                    }
                    self.record("spacing", p);
                }
                "w:ind" => self.indentation(p, mode)?,
                "w:jc" => {
                    self.align = match value(p)? {
                        "left" => 0,
                        "center" => 1,
                        "right" => 2,
                        _ => return Err(UNSUPPORTED),
                    };
                    self.record("align", p);
                }
                "w:outlineLvl" => require(number(value(p)?)? <= 9)?,
                "w:contextualSpacing" if mode == Mode::Inactive => {
                    on(p)?;
                }
                "w:numPr" if mode == Mode::Inactive => {
                    p.check("w:numPr", &[])?;
                    ordered(p, &["w:ilvl", "w:numId"])?;
                    for c in &p.children {
                        number(value(c)?)?;
                    }
                }
                "w:pBdr" if mode == Mode::Inactive => {
                    exact(p, "w:pBdr", &["w:bottom"])?;
                    border(p.one("w:bottom")?)?;
                }
                "w:tabs" if mode == Mode::Inactive => {
                    p.check("w:tabs", &[])?;
                    for c in &p.children {
                        c.leaf("w:tab", &["w:pos", "w:val"])?;
                        number(c.get("w:pos")?)?;
                        supported(matches!(c.get("w:val")?, "left" | "center" | "right"))?;
                    }
                }
                _ => return Err(p.err(Fault::Unsupported)),
            }
        }
        Ok(())
    }
    fn run(&mut self, n: &Node, mode: Mode) -> Checked<()> {
        n.check("w:rPr", &[])?;
        // CT_RPr permits a choice. Duplicate property resolution is out of scope.
        let mut seen = BTreeSet::new();
        for p in &n.children {
            supported(seen.insert(p.name.as_str()))?;
            match p.name.as_str() {
                "w:rStyle" if mode == Mode::Direct => {
                    value(p)?;
                    self.record("runStyle", p);
                }
                "w:b" | "w:i" | "w:vanish" => {
                    let b = on(p)?;
                    let (key, current) = match p.name.as_str() {
                        "w:b" => ("bold", &mut self.bold),
                        "w:i" => ("italic", &mut self.italic),
                        _ => ("vanish", &mut self.hidden),
                    };
                    *current = b;
                    self.record(key, p);
                }
                "w:sz" => {
                    self.px = f64::from(number(value(p)?)?) * 2. / 3.;
                    supported((1.0..=512.).contains(&self.px))?;
                    self.record("size", p);
                }
                "w:color" => {
                    p.leaf(
                        "w:color",
                        &["w:val", "w:themeColor", "w:themeTint", "w:themeShade"],
                    )?;
                    theme(p)?;
                    self.ink = match p.get("w:val")? {
                        "auto" => "000000".into(),
                        v => hex(v, 6)?.to_ascii_uppercase(),
                    };
                    self.record("color", p);
                    if mode != Mode::Inactive {
                        if let Some(ink) = self.resolved(p, false)? {
                            self.ink = ink;
                        }
                    }
                }
                // Latin/CJK projection uses the viewer's fallback font. Validate and
                // retain sources of requests, including complex-script-only properties.
                "w:rFonts" => {
                    p.leaf(
                        "w:rFonts",
                        &[
                            "w:ascii",
                            "w:hAnsi",
                            "w:eastAsia",
                            "w:asciiTheme",
                            "w:eastAsiaTheme",
                            "w:hAnsiTheme",
                            "w:cstheme",
                        ],
                    )?;
                    for (k, (v, _)) in &p.attrs {
                        if k.ends_with("Theme") || k == "w:cstheme" {
                            supported(matches!(
                                v.as_str(),
                                "majorHAnsi"
                                    | "majorEastAsia"
                                    | "majorBidi"
                                    | "minorHAnsi"
                                    | "minorEastAsia"
                                    | "minorBidi"
                            ))?;
                        }
                    }
                    self.record("font", p);
                }
                "w:bCs" | "w:iCs" => {
                    on(p)?;
                    self.record(&p.name, p);
                }
                "w:szCs" => {
                    number(value(p)?)?;
                    self.record(&p.name, p);
                }
                "w:lang" => {
                    p.leaf("w:lang", &["w:val", "w:eastAsia", "w:bidi"])?;
                    self.record("lang", p);
                }
                // §§17.3.2.42, 22.9.2.17. A selected run still needs baseline
                // positioning support, so only validate unused definitions.
                "w:vertAlign" if mode == Mode::Inactive => {
                    require(matches!(
                        value(p)?,
                        "baseline" | "superscript" | "subscript"
                    ))?;
                }
                "w:kern" | "w:spacing" if mode == Mode::Inactive => {
                    number(value(p)?)?;
                }
                "w:smallCaps" if mode == Mode::Inactive => {
                    on(p)?;
                }
                "w:u" if mode == Mode::Inactive => supported(value(p)? == "single")?,
                _ => return Err(p.err(Fault::Unsupported)),
            }
        }
        Ok(())
    }
    fn properties(&mut self, n: &Node, mode: Mode) -> Checked<()> {
        if let Some(p) = n.child("w:pPr") {
            self.paragraph(p, mode)?;
        }
        if let Some(r) = n.child("w:rPr") {
            self.run(r, mode)?;
        }
        for p in n
            .children
            .iter()
            .filter(|c| matches!(c.name.as_str(), "w:tblPr" | "w:tcPr"))
        {
            p.check(&p.name, &[])?;
            if p.name == "w:tblPr" {
                ordered(
                    p,
                    &[
                        "w:tblStyleRowBandSize",
                        "w:tblStyleColBandSize",
                        "w:tblInd",
                        "w:tblBorders",
                        "w:tblCellMar",
                    ],
                )?;
            } else {
                ordered(p, &["w:tcBorders", "w:shd"])?;
            }
            for c in &p.children {
                match c.name.as_str() {
                    "w:tblStyleRowBandSize" | "w:tblStyleColBandSize" => {
                        supported(number(value(c)?)? == 1)?
                    }
                    "w:tblInd" => supported(dxa(c)? == 0)?,
                    "w:tblBorders" | "w:tcBorders" => {
                        c.check(&c.name, &[])?;
                        ordered(
                            c,
                            &[
                                "w:top",
                                "w:left",
                                "w:bottom",
                                "w:right",
                                "w:insideH",
                                "w:insideV",
                            ],
                        )?;
                        for side in &c.children {
                            border(side)?;
                        }
                        self.record(&c.name, c);
                    }
                    "w:tblCellMar" => {
                        c.check(&c.name, &[])?;
                        ordered(c, &["w:top", "w:left", "w:bottom", "w:right"])?;
                        for side in &c.children {
                            dxa(side)?;
                        }
                        self.record("cellMargin", c);
                    }
                    "w:shd" => {
                        c.leaf(
                            "w:shd",
                            &[
                                "w:val",
                                "w:color",
                                "w:fill",
                                "w:themeFill",
                                "w:themeFillTint",
                                "w:themeFillShade",
                            ],
                        )?;
                        supported(c.get("w:val")? == "clear")?;
                        theme(c)?;
                        self.fill = Some(hex(c.get("w:fill")?, 6)?.to_ascii_uppercase());
                        self.origin.insert("fill".into(), c.origin("w:fill"));
                        if mode != Mode::Inactive {
                            if let Some(fill) = self.resolved(c, true)? {
                                self.fill = Some(fill);
                            }
                        }
                    }
                    _ => return Err(c.err(Fault::Unsupported)),
                }
            }
        }
        Ok(())
    }
}
#[derive(Clone, Copy, PartialEq)]
enum Mode {
    Inactive,
    Style,
    Direct,
    Default,
}
pub(super) fn dxa(n: &Node) -> Checked<u32> {
    n.leaf(&n.name, &["w:w", "w:type"])?;
    supported(n.get("w:type")? == "dxa")?;
    number(n.get("w:w")?)
}
// Validate the theme vocabulary even on unused templates.
fn theme(n: &Node) -> Checked<()> {
    for (k, (v, _)) in &n.attrs {
        match k.as_str() {
            // §17.18.97. Run colors are resolved against the palette when
            // applied. Do not broaden border or shading projection here.
            "w:themeColor"
                if n.name == "w:color"
                    && matches!(
                        v.as_str(),
                        "dark1"
                            | "dark2"
                            | "light1"
                            | "light2"
                            | "background2"
                            | "hyperlink"
                            | "followedHyperlink"
                            | "none"
                    ) => {}
            "w:themeColor" | "w:themeFill" => supported(matches!(
                v.as_str(),
                "accent1"
                    | "accent2"
                    | "accent3"
                    | "accent4"
                    | "accent5"
                    | "accent6"
                    | "background1"
                    | "text1"
                    | "text2"
            ))?,
            "w:themeTint" | "w:themeShade" | "w:themeFillTint" | "w:themeFillShade" => {
                hex(v, 2)?;
            }
            "w:color" if v != "auto" => {
                hex(v, 6)?;
            }
            _ => {}
        }
    }
    Ok(())
}
fn border(n: &Node) -> Checked<()> {
    n.leaf(
        &n.name,
        &[
            "w:val",
            "w:sz",
            "w:space",
            "w:color",
            "w:themeColor",
            "w:themeTint",
            "w:themeShade",
        ],
    )?;
    supported(matches!(n.get("w:val")?, "nil" | "single" | "double"))?;
    for k in ["w:sz", "w:space"] {
        if let Some(v) = n.attr(k) {
            number(v)?;
        }
    }
    theme(n)
}
fn latent(n: &Node) -> Checked<()> {
    n.check(
        "w:latentStyles",
        &[
            "w:defLockedState",
            "w:defUIPriority",
            "w:defSemiHidden",
            "w:defUnhideWhenUsed",
            "w:defQFormat",
            "w:count",
        ],
    )?;
    for (index, c) in std::iter::once(n).chain(n.children.iter()).enumerate() {
        if index > 0 {
            c.leaf(
                "w:lsdException",
                &[
                    "w:name",
                    "w:semiHidden",
                    "w:uiPriority",
                    "w:unhideWhenUsed",
                    "w:qFormat",
                ],
            )?;
            c.get("w:name")?;
        }
        for (k, (v, _)) in &c.attrs {
            match k.as_str() {
                "w:count" | "w:defUIPriority" | "w:uiPriority" => {
                    number(v)?;
                }
                "w:name" => {}
                _ => {
                    flag(v)?;
                }
            }
        }
    }
    Ok(())
}
pub(super) struct Styles<'a> {
    pub base: Format,
    ids: BTreeMap<&'a str, &'a Node>,
    defaults: BTreeMap<&'a str, &'a str>,
}
impl<'a> Styles<'a> {
    pub fn read(n: &'a Node, theme: Option<&Node>) -> Checked<Self> {
        n.check("w:styles", &[])?;
        let mut out = Self {
            base: Format::new(),
            ids: BTreeMap::new(),
            defaults: BTreeMap::new(),
        };
        out.base.palette = theme
            .map(palette::Palette::read)
            .transpose()?
            .map(std::rc::Rc::new);
        let mut nodes = n.children.as_slice();
        if let Some((d, rest)) = nodes
            .split_first()
            .filter(|(c, _)| c.name == "w:docDefaults")
        {
            // §§17.7.5.1–5. Either wrapper and either inner property
            // element may be absent. Never infer the slot by position.
            d.check("w:docDefaults", &[])?;
            ordered(d, &["w:rPrDefault", "w:pPrDefault"])?;
            for (name, slot) in [("w:rPrDefault", "w:rPr"), ("w:pPrDefault", "w:pPr")] {
                if let Some(c) = d.child(name) {
                    c.check(name, &[])?;
                    ordered(c, &[slot])?;
                    out.base.properties(c, Mode::Default)?;
                }
            }
            nodes = rest;
        }
        if let Some((l, rest)) = nodes
            .split_first()
            .filter(|(c, _)| c.name == "w:latentStyles")
        {
            latent(l)?;
            nodes = rest;
        }
        for c in nodes {
            c.check(
                "w:style",
                &["w:type", "w:styleId", "w:default", "w:customStyle"],
            )?;
            let id = c.get("w:styleId")?;
            require(!id.is_empty() && out.ids.insert(id, c).is_none())?;
            let kind = c.get("w:type")?;
            supported(matches!(
                kind,
                "paragraph" | "character" | "numbering" | "table"
            ))?;
            if flag(c.attr("w:default").unwrap_or("0"))? {
                require(out.defaults.insert(kind, id).is_none())?;
            }
            if let Some(v) = c.attr("w:customStyle") {
                flag(v)?;
            }
            let names = [
                "w:name",
                "w:basedOn",
                "w:next",
                "w:link",
                "w:uiPriority",
                "w:semiHidden",
                "w:unhideWhenUsed",
                "w:qFormat",
                "w:rsid",
                "w:pPr",
                "w:rPr",
                "w:tblPr",
                "w:tcPr",
                "w:tblStylePr",
            ];
            let mut next = 0;
            let mut conditions = BTreeSet::new();
            for p in &c.children {
                let i = names
                    .iter()
                    .position(|&s| s == p.name)
                    .ok_or(p.err(Fault::Unsupported))?;
                require(i >= next)?;
                next = (i + 1).min(names.len() - 1);
                match p.name.as_str() {
                    "w:name" | "w:basedOn" | "w:next" | "w:link" => {
                        value(p)?;
                    }
                    "w:uiPriority" => {
                        number(value(p)?)?;
                    }
                    "w:rsid" => {
                        hex(value(p)?, 8)?;
                    }
                    "w:qFormat" | "w:semiHidden" | "w:unhideWhenUsed" => {
                        on(p)?;
                    }
                    "w:tblStylePr" => {
                        require(kind == "table")?;
                        p.check("w:tblStylePr", &["w:type"])?;
                        let k = p.get("w:type")?;
                        require(conditions.insert(k))?;
                        supported(matches!(
                            k,
                            "firstRow"
                                | "lastRow"
                                | "firstCol"
                                | "lastCol"
                                | "band1Vert"
                                | "band1Horz"
                                | "band2Vert"
                                | "band2Horz"
                                | "nwCell"
                                | "neCell"
                                | "swCell"
                                | "seCell"
                        ))?;
                        ordered(p, &["w:pPr", "w:rPr", "w:tblPr", "w:tcPr"])?;
                        Format::new().properties(p, Mode::Inactive)?;
                    }
                    "w:tblPr" | "w:tcPr" => require(kind == "table")?,
                    "w:pPr" => require(kind != "character")?,
                    _ => {}
                }
            }
            Format::new().properties(c, Mode::Inactive)?;
        }
        for (&id, n) in &out.ids {
            out.chain(n.get("w:type")?, Some(id))?;
            for key in ["w:link", "w:next"] {
                if let Some(c) = n.child(key) {
                    let other = out.ids.get(value(c)?).ok_or(INVALID)?;
                    let (kind, target) = (n.get("w:type")?, other.get("w:type")?);
                    require(matches!(
                        (key, kind, target),
                        ("w:next", "paragraph", "paragraph")
                            | ("w:link", "character", "paragraph")
                            | ("w:link", "paragraph", "character")
                    ))?;
                }
            }
        }
        Ok(out)
    }
    fn chain(&self, kind: &str, id: Option<&str>) -> Checked<Vec<&'a Node>> {
        let mut current = id.or_else(|| self.defaults.get(kind).copied());
        let mut chain = Vec::new();
        let mut seen = BTreeSet::new();
        while let Some(key) = current {
            require(seen.insert(key))?;
            if chain.len() >= 24 {
                return Err(LIMIT);
            }
            let n = *self.ids.get(key).ok_or(INVALID)?;
            require(n.get("w:type")? == kind)?;
            chain.push(n);
            // §17.7.4.3. A missing parent makes this style the root.
            // Only filter the parent edge, never the originally selected ID.
            current = n
                .child("w:basedOn")
                .map(value)
                .transpose()?
                .filter(|parent| self.ids.contains_key(*parent));
        }
        chain.reverse();
        Ok(chain)
    }
    // §17.7.3: resolve each style hierarchy to one value per property.
    // Within a level the nearest explicit value wins (including false).
    // Between levels toggle once; document defaults stay in force until
    // direct formatting. Conditional table properties belong to one level.
    fn layer(&self, f: &mut Format, nodes: impl IntoIterator<Item = &'a Node>) -> Checked<()> {
        let (bold, italic, hidden) = (f.bold, f.italic, f.hidden);
        f.bold = false;
        f.italic = false;
        f.hidden = false;
        for n in nodes {
            f.properties(n, Mode::Style)?;
        }
        f.bold = self.base.bold || (bold ^ f.bold);
        f.italic = self.base.italic || (italic ^ f.italic);
        f.hidden = self.base.hidden || (hidden ^ f.hidden);
        Ok(())
    }
    pub fn paragraph(&self, f: &mut Format, n: Option<&Node>) -> Checked<()> {
        let key = n.and_then(|c| c.child("w:pStyle")).map(value).transpose()?;
        self.layer(f, self.chain("paragraph", key)?)?;
        if let Some(p) = n {
            f.paragraph(p, Mode::Direct)?;
        }
        Ok(())
    }
    pub fn run(&self, f: &mut Format, n: Option<&Node>) -> Checked<()> {
        let key = n.and_then(|c| c.child("w:rStyle")).map(value).transpose()?;
        self.layer(f, self.chain("character", key)?)?;
        if let Some(r) = n {
            f.run(r, Mode::Direct)?;
        }
        Ok(())
    }
    pub fn table(&self, key: Option<&Node>, conditions: &[&str]) -> Checked<Format> {
        let mut f = self.base.clone();
        let chain = self.chain("table", key.map(value).transpose()?)?;
        if let Some(key) = key {
            f.record("tableStyle", key);
        }
        let mut layers = chain.clone();
        for &k in conditions {
            for s in &chain {
                if let Some(c) = s
                    .children
                    .iter()
                    .find(|c| c.name == "w:tblStylePr" && c.attr("w:type") == Some(k))
                {
                    layers.push(c);
                }
            }
        }
        self.layer(&mut f, layers)?;
        Ok(f)
    }
}
