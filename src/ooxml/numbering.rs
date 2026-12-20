//! CT-159. Level-zero decimal labels and style-linked Symbol bullets. Unknown overrides or label
//! formats cannot silently change list identity, order or starting number.
use super::{mce::CheckedXml, Document, Error, Result};
use roxmltree::Node;
use std::collections::{BTreeMap, BTreeSet};

const MIME: &str = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml";
#[derive(Clone)]
enum Counter {
    Decimal(u32, &'static str),
    Bullet(String, &'static str),
    Unavailable,
}
type Map = BTreeMap<u32, Counter>;

fn number(s: Option<&str>) -> Result<u32> {
    let s = s.ok_or(Error::Broken)?;
    if !s.bytes().all(|b| b.is_ascii_digit()) {
        return Err(Error::Broken);
    }
    s.parse().map_err(|_| Error::Broken)
}

// Only extension attributes explicitly made ignorable at the root may be
// skipped. Never walk raw descendants of AlternateContent or hidden wrappers.
const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";

fn validate(doc: &CheckedXml<'_>, ns: &str) -> Result<()> {
    let root = doc.root();
    if !root.has_tag_name((ns, "numbering")) {
        return Err(Error::Broken);
    }
    for n in root.descendants().filter(Node::is_element) {
        if n.tag_name().namespace() != Some(ns)
            || n.attributes()
                .any(|a| a.namespace() == Some(MC) && (n != root || a.name() != "Ignorable"))
        {
            return Err(Error::Unsupported);
        }
    }
    // Shared MCE handling resolves prefix bindings and rejects undeclared extensions.
    doc.walk(&[ns], |event| {
        if let super::Event::Start { name, attrs, .. } = event {
            let allowed: &[&str] = match name.local {
                "numbering" | "rPr" | "pPr" | "tabs" => &[],
                "abstractNum" => &["abstractNumId"],
                "lvl" => &["ilvl", "tplc", "tentative"],
                "num" => &["numId"],
                "lvlOverride" => &["ilvl"],
                "rFonts" => &["ascii", "hAnsi", "cs", "hint"],
                "color" => &["val", "themeColor"],
                "ind" => &["left", "firstLine", "hanging", "start"],
                "tab" => &["val", "pos"],
                _ => &["val"],
            };
            if attrs
                .iter()
                .any(|a| a.name.uri != ns || !allowed.contains(&a.name.local))
            {
                return Err(Error::Unsupported);
            }
        } else if let super::Event::Text { value, .. } = event {
            if !value.trim().is_empty() {
                return Err(Error::Broken);
            }
        }
        Ok(())
    })
}

fn leaf(n: Node<'_, '_>) -> Result<()> {
    if n.first_element_child().is_some() {
        return Err(Error::Unsupported);
    }
    Ok(())
}

fn unique<'a>(node: Node<'a, 'a>) -> Result<BTreeMap<&'a str, Node<'a, 'a>>> {
    let mut result = BTreeMap::new();
    for n in node.children().filter(Node::is_element) {
        if result.insert(n.tag_name().name(), n).is_some() {
            return Err(Error::Broken);
        }
    }
    Ok(result)
}

fn definition(n: Node<'_, '_>, ns: &str) -> Result<Counter> {
    let mut metadata = BTreeSet::new();
    let mut levels = BTreeSet::new();
    let mut styles = BTreeSet::new();
    let mut result = None;
    for lvl in n.children().filter(Node::is_element) {
        let name = lvl.tag_name().name();
        if matches!(name, "nsid" | "multiLevelType" | "tmpl") {
            leaf(lvl)?;
            if !metadata.insert(name) || lvl.attribute((ns, "val")).is_none() {
                return Err(Error::Broken);
            }
            continue;
        }
        if name != "lvl" {
            return Err(Error::Unsupported);
        }
        let i = number(lvl.attribute((ns, "ilvl")))?;
        if i > 8 || !levels.insert(i) {
            return Err(Error::Broken);
        }
        let mut props = BTreeMap::new();
        let mut symbol = false;
        let mut run_props = false;
        for (key, p) in unique(lvl)? {
            match key {
                "pPr" => {
                    for (prop, layout) in unique(p)? {
                        match prop {
                            "ind" => leaf(layout)?,
                            "tabs" => {
                                for t in layout.children().filter(Node::is_element) {
                                    if !t.has_tag_name((ns, "tab")) {
                                        return Err(Error::Unsupported);
                                    }
                                    leaf(t)?;
                                }
                            }
                            _ => return Err(Error::Unsupported),
                        }
                    }
                }
                "rPr" => {
                    run_props = true;
                    for (prop, r) in unique(p)? {
                        leaf(r)?;
                        match prop {
                            "rFonts" => {
                                symbol = r.attribute((ns, "ascii")) == Some("Symbol")
                                    && r.attribute((ns, "hAnsi")).is_none_or(|s| s == "Symbol")
                            }
                            "color" => {}
                            "w" if r.attribute((ns, "val")) == Some("100") => {}
                            _ => return Err(Error::Unsupported),
                        }
                    }
                }
                "start" | "numFmt" | "lvlText" | "pStyle" | "suff" | "lvlJc" => {
                    leaf(p)?;
                    props.insert(key, p.attribute((ns, "val")).ok_or(Error::Broken)?);
                }
                _ => return Err(Error::Unsupported),
            }
        }
        // §17.9.23: a paragraph style must identify a unique level within
        // the selected definition, not merely the first matching level.
        let style = props.get("pStyle").copied();
        if let Some(key) = style {
            if key.is_empty() || key.len() > 256 || !styles.insert(key) {
                return Err(Error::Broken);
            }
        }
        // §17.9.25: only an absent element defaults to zero. A present
        // element must already have supplied its qualified val above.
        let start = number(Some(props.get("start").copied().unwrap_or("0")))?;
        // §17.9.28: absence means a tab. Existing space fixtures now specify it explicitly.
        let suffix = match props.get("suff").copied() {
            None | Some("tab") => "\t",
            Some("space") => " ",
            Some("nothing") => "",
            _ => return Err(Error::Unsupported),
        };
        // §17.9.17: the same distinction applies to the default decimal format.
        let fmt = props.get("numFmt").copied().unwrap_or("decimal");
        let label = props.get("lvlText").copied().ok_or(Error::Broken)?;
        if i != 0 {
            // These levels participate in style disambiguation only.
            if !matches!(fmt, "bullet" | "decimal" | "lowerLetter" | "lowerRoman") {
                return Err(Error::Unsupported);
            }
            continue;
        }
        result = Some(match (fmt, label, style) {
            ("decimal", "%1.", None) if !run_props => Counter::Decimal(start, suffix),
            ("bullet", "\u{f0b7}", Some(key)) if symbol => Counter::Bullet(key.to_owned(), suffix),
            // Other lists in the same part cannot be selected by either API.
            ("bullet", label, None) if label.chars().count() == 1 => Counter::Unavailable,
            ("decimal", "%1.", _) => Counter::Unavailable,
            _ => return Err(Error::Unsupported),
        });
    }
    result.ok_or(Error::Unsupported)
}

fn decode(bytes: &[u8], ns: &str) -> Result<Map> {
    let doc = CheckedXml::parse(std::str::from_utf8(bytes).map_err(|_| Error::Broken)?)?;
    validate(&doc, ns)?;
    let mut defs = Map::new();
    let mut instances = BTreeMap::new();
    for n in doc.root().children().filter(Node::is_element) {
        if defs.len() + instances.len() >= 4096 {
            return Err(Error::Limit);
        }
        if n.has_tag_name((ns, "abstractNum")) {
            let id = number(n.attribute((ns, "abstractNumId")))?;
            if defs.insert(id, definition(n, ns)?).is_some() {
                return Err(Error::Broken);
            }
        } else if n.has_tag_name((ns, "num")) {
            let id = number(n.attribute((ns, "numId")))?;
            let mut nodes = n.children().filter(Node::is_element);
            let def = nodes.next().ok_or(Error::Broken)?;
            if !def.has_tag_name((ns, "abstractNumId")) {
                return Err(Error::Unsupported);
            }
            leaf(def)?;
            let mut start = None;
            if let Some(level) = nodes.next() {
                if !level.has_tag_name((ns, "lvlOverride"))
                    || nodes.next().is_some()
                    || number(level.attribute((ns, "ilvl")))? != 0
                {
                    return Err(Error::Unsupported);
                }
                let mut children = level.children().filter(Node::is_element);
                let value = children.next().ok_or(Error::Unsupported)?;
                if !value.has_tag_name((ns, "startOverride")) || children.next().is_some() {
                    return Err(Error::Unsupported);
                }
                leaf(value)?;
                start = Some(number(value.attribute((ns, "val")))?);
            }
            if id == 0
                || instances
                    .insert(id, (number(def.attribute((ns, "val")))?, start))
                    .is_some()
            {
                return Err(Error::Broken);
            }
        } else {
            return Err(Error::Unsupported);
        }
    }
    instances
        .into_iter()
        .map(|(id, (target, start))| {
            let mut counter = defs.get(&target).ok_or(Error::Broken)?.clone();
            if let Some(value) = start {
                let Counter::Decimal(current, _) = &mut counter else {
                    return Err(Error::Unsupported);
                };
                *current = value;
            }
            Ok((id, counter))
        })
        .collect()
}

#[derive(Default)]
pub(super) struct Lists {
    raw: Option<Vec<u8>>,
    counters: Map,
    active: bool,
    level: Option<u32>,
    selected: Option<u32>,
}
impl Lists {
    pub fn load(doc: &mut Document) -> Result<Self> {
        let raw = doc
            .optional_part(&doc.main().clone(), "numbering", MIME)?
            .map(|p| doc.bytes(&p, 2 << 20))
            .transpose()?;
        if raw.is_none() && doc.has_content_type(MIME) {
            return Err(Error::Broken);
        }
        Ok(Self {
            raw,
            ..Self::default()
        })
    }
    pub fn begin(&mut self, ns: &str) -> Result<()> {
        if self.active {
            return Err(Error::Broken);
        }
        if let Some(raw) = self.raw.take() {
            self.counters = decode(&raw, ns)?;
        }
        self.active = true;
        Ok(())
    }
    pub fn style(&mut self, ns: &str, style: &str, id: u32) -> Result<()> {
        self.begin(ns)?;
        if !matches!(self.counters.get(&id), Some(Counter::Bullet(key,_)) if key == style) {
            return Err(Error::Unsupported);
        }
        self.selected = Some(id);
        self.level = Some(0);
        Ok(())
    }
    pub fn select(&mut self, local: &str, val: Option<&str>) -> Result<()> {
        match local {
            "ilvl" if self.level.is_none() && self.selected.is_none() => {
                self.level = Some(number(val)?)
            }
            "numId" if self.selected.is_none() => {
                let id = number(val)?;
                if matches!(
                    self.counters.get(&id),
                    Some(Counter::Bullet(..) | Counter::Unavailable)
                ) {
                    return Err(Error::Unsupported);
                }
                self.selected = Some(id);
            }
            _ => return Err(Error::Unsupported),
        }
        Ok(())
    }
    pub fn finish(&mut self, deleted: bool) -> Result<Option<String>> {
        if !std::mem::take(&mut self.active) {
            return Ok(None);
        }
        if self.level.take() != Some(0) {
            return Err(Error::Unsupported);
        }
        let id = self.selected.take().ok_or(Error::Broken)?;
        let counter = self.counters.get_mut(&id).ok_or(Error::Broken)?;
        if deleted {
            return Ok(None);
        }
        let (counter, suffix) = match counter {
            Counter::Bullet(_, suffix) => return Ok(Some(format!("•{suffix}"))),
            Counter::Decimal(value, suffix) => (value, suffix),
            Counter::Unavailable => return Err(Error::Unsupported),
        };
        let label = format!("{}.{suffix}", *counter);
        *counter = counter.checked_add(1).ok_or(Error::Limit)?;
        Ok(Some(label))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::{Conformance, Format};
    #[test]
    fn interop_docx_style_bullet_requires_matching_level_and_font() {
        for class in [Conformance::Strict, Conformance::Transitional] {
            let ns = Format::Word.namespace(class);
            let xml = format!(
                "<numbering xmlns='{ns}' xmlns:w='{ns}'><abstractNum w:abstractNumId='0'>
                <lvl w:ilvl='0'><start w:val='1'/><numFmt w:val='bullet'/><pStyle w:val='List'/>
                <suff w:val='space'/><lvlText w:val='&#xF0B7;'/><rPr><rFonts w:ascii='Symbol'/></rPr></lvl></abstractNum>
                <num w:numId='1'><abstractNumId w:val='0'/></num></numbering>"
            );
            let mut lists = Lists {
                raw: Some(xml.as_bytes().to_vec()),
                ..Lists::default()
            };
            lists.style(ns, "List", 1).unwrap();
            assert_eq!(lists.finish(false).unwrap().as_deref(), Some("• "));
            assert!(lists.style(ns, "Other", 1).is_err());
            let mut direct = Lists {
                raw: Some(xml.as_bytes().to_vec()),
                ..Lists::default()
            };
            direct.begin(ns).unwrap();
            direct.select("ilvl", Some("0")).unwrap();
            assert_eq!(direct.select("numId", Some("1")), Err(Error::Unsupported));
            for bad in [
                xml.replace("Symbol", "Other"),
                xml.replace("F0B7", "F0B8"),
                xml.replace("ilvl='0'", "ilvl='1'"),
                xml.replace("</rPr>", "<vanish/></rPr>"),
            ] {
                assert!(decode(bad.as_bytes(), ns).is_err());
            }
        }
    }

    #[test]
    fn lists_decimal_suffix_and_default() {
        for class in [Conformance::Strict, Conformance::Transitional] {
            let ns = Format::Word.namespace(class);
            for (suff, expected) in [
                ("", "3.\t"),
                ("tab", "3.\t"),
                ("nothing", "3."),
                ("space", "3. "),
            ] {
                let prop = if suff.is_empty() {
                    String::new()
                } else {
                    format!("<suff w:val='{suff}'/>")
                };
                let xml=format!("<numbering xmlns='{ns}' xmlns:w='{ns}'><abstractNum w:abstractNumId='0'><lvl w:ilvl='0'><start w:val='3'/><numFmt w:val='decimal'/>{prop}<lvlText w:val='%1.'/></lvl></abstractNum><num w:numId='1'><abstractNumId w:val='0'/></num></numbering>");
                let mut lists = Lists {
                    raw: Some(xml.as_bytes().to_vec()),
                    ..Lists::default()
                };
                lists.begin(ns).unwrap();
                lists.select("ilvl", Some("0")).unwrap();
                lists.select("numId", Some("1")).unwrap();
                assert_eq!(lists.finish(false).unwrap().as_deref(), Some(expected));
                assert!(decode(
                    xml.replace("<lvlText", "<suff w:val='unknown'/><lvlText")
                        .as_bytes(),
                    ns
                )
                .is_err());
            }
        }
    }

    #[test]
    fn lists_unique_style_across_levels_ignorable_attributes() {
        for class in [Conformance::Strict, Conformance::Transitional] {
            let ns = Format::Word.namespace(class);
            let xml=format!("<numbering xmlns='{ns}' xmlns:w='{ns}' xmlns:m='{MC}' xmlns:x='urn:future' m:Ignorable='x'>
            <abstractNum w:abstractNumId='1'><lvl w:ilvl='0'><start w:val='1'/><numFmt w:val='bullet'/><lvlText w:val='o'/></lvl></abstractNum>
            <abstractNum w:abstractNumId='2' x:ext='0'><nsid w:val='00000000'/><multiLevelType w:val='hybridMultilevel'/><tmpl w:val='00000000'/>
            <lvl w:ilvl='0' w:tplc='00000000'><start w:val='1'/><numFmt w:val='bullet'/><pStyle w:val='List'/><lvlText w:val='&#xF0B7;'/><lvlJc w:val='left'/>
            <pPr><tabs><tab w:val='num' w:pos='720'/></tabs><ind w:left='720' w:hanging='360'/></pPr>
            <rPr><rFonts w:ascii='Symbol' w:hAnsi='Symbol' w:hint='default'/><color w:val='auto'/><w w:val='100'/></rPr></lvl>
            <lvl w:ilvl='1' w:tentative='1'><start w:val='1'/><numFmt w:val='lowerRoman'/><lvlText w:val='%2.'/></lvl>
            </abstractNum><num w:numId='1'><abstractNumId w:val='1'/></num><num w:numId='2' x:extra='1'><abstractNumId w:val='2'/></num></numbering>");
            let fresh = || Lists {
                raw: Some(xml.as_bytes().to_vec()),
                ..Lists::default()
            };
            let mut lists = fresh();
            for _ in 0..2 {
                lists.style(ns, "List", 2).unwrap();
                assert_eq!(lists.finish(false).unwrap().as_deref(), Some("•\t"));
            }
            for id in [1, 2, 3] {
                let mut direct = fresh();
                direct.begin(ns).unwrap();
                direct.select("ilvl", Some("0")).unwrap();
                assert!(direct
                    .select("numId", Some(&id.to_string()))
                    .and_then(|_| direct.finish(false))
                    .is_err());
            }
            assert!(fresh().style(ns, "List", 1).is_err());
            for bad in [
                xml.replace("lowerRoman", "unknown"),
                xml.replace("m:Ignorable='x'", ""),
                xml.replace("m:Ignorable='x'", "m:MustUnderstand='x'"),
                xml.replace("m:Ignorable='x'", "m:Ignorable='unbound'"),
                xml.replace(
                    "<lvlText w:val='%2.'",
                    "<pStyle w:val='List'/><lvlText w:val='%2.'",
                ),
                xml.replace("w:ilvl='1'", "w:ilvl='0'"),
                xml.replace("w:numId='2'", "w:numId='1'"),
                xml.replace("<abstractNumId w:val='2'", "<abstractNumId w:val='3'"),
                xml.replace("<color ", "<vanish/><color "),
                xml.replace("<color ", "<x:unknown/><color "),
                xml.replace("<color ", "<m:AlternateContent/><color "),
            ] {
                assert!(decode(bad.as_bytes(), ns).is_err());
            }
        }
    }

    #[test]
    fn numbering_instances_and_rejections() {
        for class in [Conformance::Strict, Conformance::Transitional] {
            let ns = Format::Word.namespace(class);
            let xml = format!(
                r#"<numbering xmlns="{ns}" xmlns:w="{ns}"><abstractNum w:abstractNumId="0"><lvl w:ilvl="0"><start w:val="3"/><numFmt w:val="decimal"/><suff w:val="space"/><lvlText w:val="%1."/></lvl></abstractNum><num w:numId="1"><abstractNumId w:val="0"/></num><num w:numId="2"><abstractNumId w:val="0"/></num></numbering>"#
            );
            let mut lists = Lists {
                raw: Some(xml.as_bytes().to_owned()),
                ..Lists::default()
            };
            for (id, deleted, want) in [
                ("1", false, Some("3. ")),
                ("1", true, None),
                ("2", false, Some("3. ")),
                ("1", false, Some("4. ")),
            ] {
                lists.begin(ns).unwrap();
                lists.select("ilvl", Some("0")).unwrap();
                lists.select("numId", Some(id)).unwrap();
                assert_eq!(lists.finish(deleted).unwrap().as_deref(), want);
            }
            let over = r#"<lvlOverride w:ilvl="0"><startOverride w:val="8"/></lvlOverride>"#;
            let changed = xml.replace(
                r#"<num w:numId="2"><abstractNumId w:val="0"/>"#,
                &format!(r#"<num w:numId="2"><abstractNumId w:val="0"/>{over}"#),
            );
            let mut other = Lists {
                raw: Some(changed.as_bytes().to_vec()),
                ..Lists::default()
            };
            for (id, want) in [("1", "3. "), ("2", "8. "), ("1", "4. "), ("2", "9. ")] {
                other.begin(ns).unwrap();
                other.select("ilvl", Some("0")).unwrap();
                other.select("numId", Some(id)).unwrap();
                assert_eq!(other.finish(false).unwrap().as_deref(), Some(want));
            }
            for bad in [
                over.repeat(2),
                over.replace("ilvl=\"0", "ilvl=\"1"),
                over.replace("8", "bad"),
                over.replace("startOverride", "lvl"),
            ] {
                let mut invalid = Lists {
                    raw: Some(changed.replace(over, &bad).into_bytes()),
                    ..Lists::default()
                };
                assert!(invalid.begin(ns).is_err());
            }
            let no_start = xml.replace(r#"<start w:val="3"/>"#, "");
            let no_format = |s: &str| s.replace(r#"<numFmt w:val="decimal"/>"#, "");
            for (input, expected) in [
                (no_format(&xml), "3. "),
                (no_format(&no_start), "0. "),
                (no_start, "0. "),
            ] {
                let mut defaults = Lists {
                    raw: Some(input.into_bytes()),
                    ..Lists::default()
                };
                defaults.begin(ns).unwrap();
                defaults.select("ilvl", Some("0")).unwrap();
                defaults.select("numId", Some("1")).unwrap();
                assert_eq!(defaults.finish(false).unwrap().as_deref(), Some(expected));
            }
            for bad in [
                xml.replace(r#"<numFmt w:val="decimal"/>"#,"<numFmt/>"),
                xml.replace("decimal",""),
                xml.replace("decimal","unknown"),
                xml.replace(r#"<start w:val="3"/>"#,"<start w:val=''/>"),
                xml.replace(r#"<start w:val="3"/>"#,"<start/>"),
                xml.replace(r#"<start w:val="3"/>"#,"<start w:val='oops'/>"),
                xml.replace("<numbering ", r#"<numbering xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:x="urn:unknown" mc:MustUnderstand="x" "#),
                xml.replace("decimal", "bullet"),
                xml.replace("%1.", "%2"),
                xml.replace("numId=\"2\"", "numId=\"1\""),
                xml.replace("</num>", "<lvlOverride/></num>"),
            ] {
                assert!(decode(bad.as_bytes(), ns).is_err());
            }
        }
    }
}
