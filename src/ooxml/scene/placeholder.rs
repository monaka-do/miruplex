//! Title slides. Resolve effective properties without copying template text.
//! Slide→layout matches by idx, layout→master by placeholder role (§19.7.10).
use super::*;
use serde_json::json;

fn optional<'a>(n: N<'a>, ns: &str, name: &str) -> Result<Option<N<'a>>> {
    let mut it = n.children().filter(|v| v.has_tag_name((ns, name)));
    let result = it.next();
    if it.next().is_some() {
        return Err(Error::Broken);
    }
    Ok(result)
}
fn role<'a>(shape: N<'a>, p: &str) -> Result<Option<&'a str>> {
    let Some(nv) = optional(shape, p, "nvSpPr")? else {
        return Ok(None);
    };
    let Some(props) = optional(nv, p, "nvPr")? else {
        return Ok(None);
    };
    Ok(optional(props, p, "ph")?.map(|ph| ph.attribute("type").unwrap_or("obj")))
}
pub(super) fn title_kind<'a>(n: N<'a>, p: &str) -> Result<Option<&'a str>> {
    Ok(role(n, p)?.filter(|k| matches!(*k, "title" | "ctrTitle" | "subTitle")))
}

fn safe(n: N) -> Result<()> {
    if n.descendants().filter(|v| v.is_element()).any(|v| {
        let name = v.tag_name().name();
        name.starts_with("alpha")
            || matches!(
                name,
                "hlinkClick" | "hlinkMouseOver" | "hlinkHover" | "timing" | "fld"
            )
            || v.attributes()
                .any(|x| matches!(x.name(), "action" | "href" | "vanish"))
    }) {
        return Err(Error::Unsupported);
    }
    Ok(())
}
fn allowed_attrs(n: N, keys: &[&str]) -> Result<()> {
    if n.attributes()
        .any(|x| x.namespace().is_some() || !keys.contains(&x.name()))
    {
        return Err(Error::Unsupported);
    }
    Ok(())
}

fn hex(value: &str) -> Result<[u8; 3]> {
    if value.len() != 6 || !value.bytes().all(|v| v.is_ascii_hexdigit()) {
        return Err(Error::Broken);
    }
    let mut rgb = [0; 3];
    for (i, c) in rgb.iter_mut().enumerate() {
        *c = u8::from_str_radix(&value[i * 2..i * 2 + 2], 16).map_err(|_| Error::Broken)?;
    }
    Ok(rgb)
}

// §20.1.2.3.34: mix white in linear light (50% tint of green → BCFFBC).
fn tint(rgb: &mut [u8; 3], value: &str) -> Result<()> {
    let part = if let Some(v) = value.strip_suffix('%') {
        if !v.bytes().all(|c| c.is_ascii_digit() || c == b'.') {
            return Err(Error::Broken);
        }
        v.parse::<f64>().map_err(|_| Error::Broken)? / 100.
    } else {
        value.parse::<u32>().map_err(|_| Error::Broken)? as f64 / 100000.
    };
    if !(0.0..=1.0).contains(&part) {
        return Err(Error::Broken);
    }
    for component in rgb {
        let s = *component as f64 / 255.;
        let linear = if s <= 0.04045 {
            s / 12.92
        } else {
            ((s + 0.055) / 1.055).powf(2.4)
        };
        let y = 1. - (1. - linear) * part;
        let out = if y <= 0.0031308 {
            12.92 * y
        } else {
            1.055 * y.powf(1. / 2.4) - 0.055
        };
        *component = (out * 255.).round() as u8;
    }
    Ok(())
}
fn only(n: N) -> Result<N> {
    let c = n.first_element_child().ok_or(Error::Broken)?;
    if c.next_sibling_element().is_some() {
        return Err(Error::Broken);
    }
    Ok(c)
}

#[derive(Clone, PartialEq)]
struct Style {
    size: Option<u32>,
    color: Option<String>,
    bold: bool,
    italic: bool,
    latin: &'static str,
    ea: &'static str,
    align: &'static str,
    anchor: &'static str,
    insets: [i32; 4],
    bullets: bool,
    margins: [i32; 2],
}
impl Default for Style {
    fn default() -> Self {
        Self {
            size: None,
            color: None,
            bold: false,
            italic: false,
            latin: "system",
            ea: "system",
            align: "l",
            anchor: "t",
            insets: [91440, 91440, 45720, 45720],
            bullets: false,
            margins: [0, 0],
        }
    }
}

impl Scene<'_> {
    fn title_color(&self, fill: N) -> Result<String> {
        let a = self.a;
        let node = only(fill)?;
        let base = if node.has_tag_name((a, "schemeClr")) {
            let key = attr(node, "val")?;
            let slot = match key {
                "dk1" | "dk2" | "lt1" | "lt2" => key,
                "tx1" | "tx2" | "bg1" | "bg2" | "accent1" | "accent2" | "accent3" | "accent4"
                | "accent5" | "accent6" | "hlink" | "folHlink" => attr(self.mapping, key)?,
                _ => return Err(Error::Unsupported),
            };
            let base = only(child(self.scheme, a, slot)?)?;
            if base.first_element_child().is_some() {
                return Err(Error::Unsupported);
            }
            base
        } else {
            node
        };
        let mut color = if base.has_tag_name((a, "srgbClr")) {
            hex(attr(base, "val")?)?
        } else if base.has_tag_name((a, "sysClr")) {
            attr(base, "val")?;
            hex(attr(base, "lastClr")?)?
        } else {
            return Err(Error::Unsupported);
        };
        for x in node.children().filter(|x| x.is_element()) {
            if !x.has_tag_name((a, "tint")) || x.first_element_child().is_some() {
                return Err(Error::Unsupported);
            }
            tint(&mut color, attr(x, "val")?)?;
        }
        Ok(format!("{:02X}{:02X}{:02X}", color[0], color[1], color[2]))
    }

    // Only fixed family identifiers cross the ABI, never arbitrary XML names.
    fn title_font(&self, face: &str, ea: bool) -> Result<&'static str> {
        let a = self.a;
        let face = if face.starts_with('+') {
            let which = match (face, ea) {
                ("+mj-lt", false) | ("+mj-ea", true) => "majorFont",
                ("+mn-lt", false) | ("+mn-ea", true) => "minorFont",
                _ => return Err(Error::Unsupported),
            };
            let elements = self.scheme.parent_element().ok_or(Error::Broken)?;
            let font = child(child(elements, a, "fontScheme")?, a, which)?;
            let name = attr(child(font, a, if ea { "ea" } else { "latin" })?, "typeface")?;
            if name.is_empty() && ea {
                let mut matches = font.children().filter(|x| {
                    x.has_tag_name((a, "font")) && x.attribute("script") == Some("Jpan")
                });
                let jp = matches.next();
                if matches.next().is_some() {
                    return Err(Error::Broken);
                }
                jp.map(|x| attr(x, "typeface")).transpose()?.unwrap_or("")
            } else {
                name
            }
        } else {
            face
        };
        Ok(match face {
            "Calibri" => "calibri",
            "Arial" => "arial",
            "Aptos" => "aptos",
            "Times New Roman" => "times",
            "ＭＳ Ｐゴシック" | "MS PGothic" => "pgothic",
            "ＭＳ Ｐ明朝" | "MS PMincho" => "pmincho",
            "Meiryo" | "メイリオ" => "meiryo",
            _ => "system",
        })
    }
    fn title_run(&self, n: N, style: &mut Style) -> Result<()> {
        allowed_attrs(
            n,
            &[
                "b", "i", "sz", "kern", "lang", "altLang", "dirty", "smtClean", "noProof",
            ],
        )?;
        if n.has_attribute("b") {
            style.bold = flag(n, "b")?;
        }
        if n.has_attribute("i") {
            style.italic = flag(n, "i")?;
        }
        if n.has_attribute("sz") {
            let size = number(n, "sz")?;
            if !(100.0..=400000.0).contains(&size) {
                return Err(Error::Broken);
            }
            style.size = Some(size as u32);
        }
        let a = self.a;
        let mut seen = BTreeSet::new();
        for v in n.children().filter(|v| v.is_element()) {
            let key = v.tag_name().name();
            if v.tag_name().namespace() != Some(a) || !seen.insert(key) {
                return Err(Error::Unsupported);
            }
            match key {
                "solidFill" => style.color = Some(self.title_color(v)?),
                "latin" => style.latin = self.title_font(attr(v, "typeface")?, false)?,
                "ea" => style.ea = self.title_font(attr(v, "typeface")?, true)?,
                "cs" => {}
                _ => return Err(Error::Unsupported),
            }
        }
        Ok(())
    }
    fn title_paragraph(&self, n: N, style: &mut Style) -> Result<()> {
        allowed_attrs(
            n,
            &[
                "algn",
                "marL",
                "indent",
                "defTabSz",
                "rtl",
                "eaLnBrk",
                "latinLnBrk",
                "hangingPunct",
                "lvl",
            ],
        )?;
        if flag(n, "rtl")? || !matches!(n.attribute("lvl"), None | Some("0")) {
            return Err(Error::Unsupported);
        }
        for (i, name) in ["marL", "indent"].iter().enumerate() {
            if let Some(value) = n.attribute(*name) {
                style.margins[i] = value.parse().map_err(|_| Error::Broken)?;
            }
        }
        if let Some(align) = n.attribute("algn") {
            style.align = match align {
                "ctr" => "ctr",
                "l" => "l",
                "r" => "r",
                _ => return Err(Error::Unsupported),
            };
        }
        let a = self.a;
        let mut seen = BTreeSet::new();
        for v in n.children().filter(|v| v.is_element()) {
            let key = v.tag_name().name();
            if v.tag_name().namespace() != Some(a) || !seen.insert(key) {
                return Err(Error::Unsupported);
            }
            match key {
                "defRPr" => self.title_run(v, style)?,
                "buNone" => style.bullets = false,
                "buChar" | "buAutoNum" => style.bullets = true,
                // §21.1.2.1.1: single paragraph, spcFirstLastPara is
                // absent/false, hence no before-space at the edge.
                "spcBef" | "buFont" => {}
                _ => return Err(Error::Unsupported),
            }
        }
        Ok(())
    }

    fn title_defaults(&self, n: N, style: &mut Style) -> Result<()> {
        for key in ["defPPr", "lvl1pPr"] {
            if let Some(props) = optional(n, self.a, key)? {
                self.title_paragraph(props, style)?;
            }
        }
        Ok(())
    }
    fn title_body(&self, n: N, style: &mut Style) -> Result<()> {
        // CT_TextBody sequence, with no borrowed guide paragraphs.
        allowed_attrs(n, &[])?;
        let p = child(n, self.a, "bodyPr")?;
        let list = optional(n, self.a, "lstStyle")?;
        if n.first_element_child() != Some(p)
            || list.is_some_and(|v| v.prev_sibling_element() != Some(p))
            || n.children()
                .filter(|v| v.is_element())
                .any(|v| v != p && Some(v) != list && !v.has_tag_name((self.a, "p")))
            || !n.children().any(|v| v.has_tag_name((self.a, "p")))
        {
            return Err(Error::Broken);
        }
        allowed_attrs(
            p,
            &[
                "vert",
                "rtlCol",
                "lIns",
                "rIns",
                "tIns",
                "bIns",
                "anchor",
                "spcFirstLastPara",
            ],
        )?;
        if flag(p, "spcFirstLastPara")?
            || flag(p, "rtlCol")?
            || !matches!(p.attribute("vert"), None | Some("horz"))
        {
            return Err(Error::Unsupported);
        }
        if let Some(x) = p.attribute("anchor") {
            style.anchor = match x {
                "ctr" => "ctr",
                "t" => "t",
                "b" => "b",
                _ => return Err(Error::Unsupported),
            };
        }
        for (i, key) in ["lIns", "rIns", "tIns", "bIns"].iter().enumerate() {
            if let Some(val) = p.attribute(*key) {
                let inset = val.parse::<i32>().map_err(|_| Error::Broken)?;
                if inset < 0 {
                    return Err(Error::Unsupported);
                }
                style.insets[i] = inset;
            }
        }
        if p.first_element_child().is_some() {
            let fit = only(p)?;
            if !(fit.has_tag_name((self.a, "normAutofit"))
                || fit.has_tag_name((self.a, "noAutofit")))
                || fit.attributes().len() != 0
                || fit.first_element_child().is_some()
            {
                return Err(Error::Unsupported);
            }
        }
        if let Some(list) = list {
            allowed_attrs(list, &[])?;
            self.title_defaults(list, style)?;
        }
        Ok(())
    }

    fn title_text(&self, body: N, mut style: Style) -> Result<(String, Style)> {
        let a = self.a;
        let para = child(body, a, "p")?;
        allowed_attrs(para, &[])?;
        if body.descendants().any(|v| {
            v.is_text()
                && !v.text().unwrap_or("").trim().is_empty()
                && !v.parent().is_some_and(|u| u.has_tag_name((a, "t")))
        }) {
            return Err(Error::Broken);
        }
        if let Some(props) = optional(para, a, "pPr")? {
            if para.first_element_child() != Some(props) {
                return Err(Error::Broken);
            }
            self.title_paragraph(props, &mut style)?;
        }
        if style.bullets || style.margins != [0, 0] {
            return Err(Error::Unsupported);
        }
        let mut text = String::new();
        let mut uniform = None;
        let mut lines = 1;
        for (i, item) in para.children().filter(|n| n.is_element()).enumerate() {
            if i >= 512 {
                return Err(Error::Limit);
            }
            if item.has_tag_name((a, "pPr")) {
                continue;
            }
            if item.has_tag_name((a, "br")) && item.first_element_child().is_none() {
                allowed_attrs(item, &[])?;
                text.push('\n');
                lines += 1;
                continue;
            }
            if item.has_tag_name((a, "endParaRPr")) && item.next_sibling_element().is_none() {
                self.title_run(item, &mut style.clone())?;
                continue;
            }
            if !item.has_tag_name((a, "r")) {
                return Err(Error::Unsupported);
            }
            allowed_attrs(item, &[])?;
            let mut current = style.clone();
            if let Some(props) = optional(item, a, "rPr")? {
                if item.first_element_child() != Some(props) {
                    return Err(Error::Broken);
                }
                self.title_run(props, &mut current)?;
            }
            if uniform
                .replace(current.clone())
                .is_some_and(|old| old != current)
            {
                return Err(Error::Unsupported);
            }
            let t = child(item, a, "t")?;
            if item
                .children()
                .filter(|x| x.is_element())
                .any(|x| x != t && !x.has_tag_name((a, "rPr")))
                || t.first_element_child().is_some()
                || t.attributes().any(|x| {
                    x.namespace() != Some("http://www.w3.org/XML/1998/namespace")
                        || x.name() != "space"
                        || !matches!(x.value(), "preserve" | "default")
                })
            {
                return Err(Error::Unsupported);
            }
            for value in t
                .children()
                .filter(|v| v.is_text())
                .filter_map(|v| v.text())
            {
                if value
                    .chars()
                    .any(|c| matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
                {
                    return Err(Error::Unsupported);
                }
                if text.len() + value.len() > LABEL_BYTES {
                    return Err(Error::Limit);
                }
                lines += value.bytes().filter(|b| *b == b'\n').count();
                text.push_str(value);
            }
        }
        if text.len() > LABEL_BYTES || lines > 256 {
            return Err(Error::Limit);
        }
        Ok((text, uniform.unwrap_or(style)))
    }

    pub(super) fn title(&mut self, shape: N, kind: &str) -> Result<()> {
        let (a, p) = (self.a, self.p);
        let idx = placeholder_id(shape, p)?.ok_or(Error::Broken)?;
        if !self.title_ids.insert(idx) {
            return Err(Error::Broken);
        }
        // Bound all scans of shared masters and defaults independently of the
        // number of slide shapes. Only a title and subtitle are in scope.
        if self.title_ids.len() > 2 {
            return Err(Error::Limit);
        }
        // Bound theme lookups repeated by per-run overrides. Count all
        // siblings including whitespace, and attributes on lookup targets.
        let theme = self.scheme.parent_element().ok_or(Error::Broken)?;
        if theme.children().nth(128).is_some() || self.mapping.attributes().len() > 32 {
            return Err(Error::Limit);
        }
        for group in [Some(self.scheme), optional(theme, a, "fontScheme")?]
            .into_iter()
            .flatten()
        {
            let mut budget = 2048usize;
            for node in group.descendants() {
                budget = budget
                    .checked_sub(1 + node.attributes().len())
                    .ok_or(Error::Limit)?;
            }
        }
        let layout = *self.layout.get(&idx).ok_or(Error::Broken)?;
        // §19.3.1.48 timing on templates may suppress slide content.
        for root in [self.master, layout.document().root_element()] {
            if optional(root, p, "timing")?.is_some() {
                return Err(Error::Unsupported);
            }
        }
        if role(layout, p)? != Some(kind) {
            return Err(Error::Broken);
        }
        let (master_kind, key) = if kind == "subTitle" {
            ("body", "bodyStyle")
        } else {
            ("title", "titleStyle")
        };
        let tree = child(child(self.master, p, "cSld")?, p, "spTree")?;
        if let Some(props) = optional(tree, p, "grpSpPr")? {
            root_coordinates(props, a)?;
        }
        let mut found = None;
        for candidate in tree.children().filter(|s| s.has_tag_name((p, "sp"))) {
            if role(candidate, p)? == Some(master_kind) && found.replace(candidate).is_some() {
                return Err(Error::Broken);
            }
        }
        let master = found.ok_or(Error::Broken)?;
        let mut style = Style::default();
        let doc = parse(self.doc.main_xml())?;
        if let Some(defaults) = optional(doc.root_element(), p, "defaultTextStyle")? {
            self.title_defaults(defaults, &mut style)?;
        }
        if let Some(styles) = optional(self.master, p, "txStyles")? {
            if let Some(group) = optional(styles, p, key)? {
                self.title_defaults(group, &mut style)?;
            }
        }
        let mut transform = None;
        let mut rect = false;
        let mut background = None;
        for layer in [master, layout, shape] {
            safe(layer)?;
            // CT_Shape. Reject foreign lookalikes (notably a second
            // txBody), unsupported styles and out-of-order properties.
            let mut children = layer.children().filter(|v| v.is_element());
            for key in ["nvSpPr", "spPr"] {
                if !children.next().is_some_and(|n| n.has_tag_name((p, key))) {
                    return Err(Error::Broken);
                }
            }
            if children
                .next()
                .is_some_and(|n| !n.has_tag_name((p, "txBody")))
                || children.next().is_some()
            {
                return Err(Error::Unsupported);
            }
            if let Some(body) = optional(layer, p, "txBody")? {
                self.title_body(body, &mut style)?;
            }
            let props = child(layer, p, "spPr")?;
            let mut seen = BTreeSet::new();
            for v in props.children().filter(|v| v.is_element()) {
                let tag = v.tag_name().name();
                let key = if matches!(tag, "solidFill" | "noFill") {
                    "fill"
                } else {
                    tag
                };
                if v.tag_name().namespace() != Some(a) || !seen.insert(key) {
                    return Err(Error::Unsupported);
                }
                match tag {
                    "xfrm" => transform = Some(v),
                    "prstGeom" => {
                        if attr(v, "prst")? != "rect" {
                            return Err(Error::Unsupported);
                        }
                        rect = true;
                    }
                    "solidFill" => background = Some(self.title_color(v)?),
                    "noFill" if v.first_element_child().is_none() => background = None,
                    "ln" if only(v)?.has_tag_name((a, "noFill")) => {}
                    "effectLst" if v.first_element_child().is_none() => {}
                    _ => return Err(Error::Unsupported),
                }
            }
        }
        if !rect {
            return Err(Error::Unsupported);
        }
        let (matrix, points) = place(transform.ok_or(Error::Broken)?, a, Matrix::ID)?;
        if !self.surface.includes(&points)? {
            return Ok(());
        }
        let (text, style) = self.title_text(child(shape, p, "txBody")?, style)?;
        if text.trim().is_empty() {
            if background.is_none() {
                return Ok(());
            }
            return Err(Error::Unsupported);
        }
        self.label_budget = self
            .label_budget
            .checked_sub(text.len())
            .ok_or(Error::Limit)?;
        let size = style.size.ok_or(Error::Unsupported)?;
        let color = style.color.ok_or(Error::Unsupported)?;
        let [left, right, top, bottom] = style.insets;
        let ink = json!({"color":color,"bold":style.bold,"italic":style.italic,"align":style.align,"anchor":style.anchor,
          "size":size,"left":left,"right":right,"top":top,"bottom":bottom,"latin":style.latin,"ea":style.ea});
        self.items.push(SceneItem::Rect(Rectangle {
            matrix,
            points,
            text,
            ink: Some(ink),
            color: background
                .map(|v| format!("#{}", v.to_ascii_lowercase()))
                .unwrap_or_else(|| "none".into()),
        }));
        Ok(())
    }
}
