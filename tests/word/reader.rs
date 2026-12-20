//! Isolated DOCX experiment. Return only structured text; never resolve
//! document links, load resources or pass markup through to the renderer.
use crate::{
    error::PreviewError::UnsupportedDocument,
    opc::{relationships, OfficeDocument, Relationship},
    package::{parse, Package, Result, BROKEN, LIMIT},
};
use roxmltree::Node;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const MAIN: &str =
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml";
const WORD: [&str; 2] = [
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
];

// Read only direct, unique properties; a descendant search would include
// previous formatting in rPrChange, or an unrelated nested paragraph.
fn child<'a, 'i>(parent: Node<'a, 'i>, ns: &str, name: &str) -> Result<Option<Node<'a, 'i>>> {
    let mut nodes = parent.children().filter(|n| n.has_tag_name((ns, name)));
    let node = nodes.next();
    if nodes.next().is_some() {
        return Err(BROKEN);
    }
    Ok(node)
}

fn val<'a>(parent: Node<'a, '_>, ns: &str, name: &str) -> Result<Option<&'a str>> {
    child(parent, ns, name)?
        .map(|n| n.attribute((ns, "val")).ok_or(BROKEN))
        .transpose()
}

fn flag(value: Option<&str>) -> Result<bool> {
    match value {
        None | Some("true" | "on" | "1") => Ok(true),
        Some("false" | "off" | "0") => Ok(false),
        _ => Err(BROKEN),
    }
}

// This reader cannot negotiate markup compatibility. A branch can change
// effective properties even when the text itself is outside the branch.
// Walk once, including nested alternatives, without selecting either branch.
fn check_alternatives(root: Node<'_, '_>, ns: &str) -> Result<()> {
    const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
    let mut alternative_end = 0;
    for n in root.descendants().filter(Node::is_element) {
        // Screen-specific hiding is not covered by the ordinary vanish cascade.
        if (n.has_tag_name((ns, "webHidden")) || n.has_tag_name((ns, "specVanish")))
            && flag(n.attribute((ns, "val")))?
        {
            return Err(UnsupportedDocument);
        }
        if n.has_tag_name((MC, "AlternateContent")) {
            alternative_end = alternative_end.max(n.range().end);
        } else if n.range().start < alternative_end
            && n.tag_name().namespace() == Some(ns)
            && matches!(
                n.tag_name().name(),
                "vanish"
                    | "rStyle"
                    | "pStyle"
                    | "style"
                    | "basedOn"
                    | "numPr"
                    | "numId"
                    | "ilvl"
                    | "gridSpan"
                    | "vMerge"
                    | "hMerge"
                    | "del"
                    | "cellDel"
                    | "fldChar"
            )
        {
            return Err(UnsupportedDocument);
        }
    }
    Ok(())
}

fn vanish(props: Node<'_, '_>, ns: &str) -> Result<Option<bool>> {
    child(props, ns, "vanish")?
        .map(|n| flag(n.attribute((ns, "val"))))
        .transpose()
}

#[derive(Default)]
struct Styles {
    base: bool,
    paragraph: Option<String>,
    character: Option<String>,
    by_id: BTreeMap<String, Style>,
}

struct Style {
    parent: Option<String>,
    paragraph: bool,
    toggle: Option<bool>,
    list: StyleList,
}

fn style_id(id: &str) -> Result<String> {
    if id.is_empty() || id.len() > 256 {
        return Err(BROKEN);
    }
    Ok(id.to_owned())
}

// A level alone does not select a list. A paragraph style can select a
// bullet only if numbering.xml links the same style back to level zero.
enum StyleList {
    None,
    Bullet(&'static str),
    Unsupported,
}

fn style_list(style: Node<'_, '_>, ns: &str, id: &str, lists: &Lists) -> Result<StyleList> {
    let mut all = style
        .descendants()
        .filter(|n| n.has_tag_name((ns, "numPr")));
    let Some(num) = all.next() else {
        return Ok(StyleList::None);
    };
    let props = num.parent_element().ok_or(BROKEN)?;
    if all.next().is_some()
        || props.parent_element() != Some(style)
        || !props.has_tag_name((ns, "pPr"))
        || num
            .children()
            .filter(Node::is_element)
            .any(|n| !n.has_tag_name((ns, "numId")) && !n.has_tag_name((ns, "ilvl")))
    {
        return Ok(StyleList::Unsupported);
    }
    match (val(num, ns, "numId")?, val(num, ns, "ilvl")?) {
        (None, Some(level)) if number(level)? <= 8 => Ok(StyleList::None),
        (Some(key), None) => match lists.bullets.get(&number(key)?) {
            Some((style, suffix)) if style == id => Ok(StyleList::Bullet(suffix)),
            _ => Ok(StyleList::Unsupported),
        },
        _ => Ok(StyleList::Unsupported),
    }
}

impl Styles {
    fn read(&mut self, root: Node<'_, '_>, ns: &str, lists: &Lists) -> Result<()> {
        if let Some(defaults) = child(root, ns, "docDefaults")? {
            if defaults
                .descendants()
                .any(|n| n.has_tag_name((ns, "numPr")))
            {
                return Err(UnsupportedDocument);
            }
            if let Some(run) = child(defaults, ns, "rPrDefault")? {
                if let Some(props) = child(run, ns, "rPr")? {
                    self.base = vanish(props, ns)?.unwrap_or(false);
                }
            }
        }
        // Conditional table styles, alternate content, etc. may also hide text.
        // Reject unsupported sources instead of showing uncertain content.
        for node in root
            .descendants()
            .filter(|n| n.has_tag_name((ns, "vanish")))
        {
            let props = node.parent_element().ok_or(BROKEN)?;
            let owner = props.parent_element().ok_or(BROKEN)?;
            let direct = owner.parent_element() == Some(root)
                && owner.has_tag_name((ns, "style"))
                && matches!(
                    owner.attribute((ns, "type")),
                    Some("paragraph" | "character")
                );
            let default = owner.has_tag_name((ns, "rPrDefault"))
                && owner.parent_element().is_some_and(|n| {
                    n.has_tag_name((ns, "docDefaults")) && n.parent_element() == Some(root)
                });
            if !props.has_tag_name((ns, "rPr")) || !(direct || default) {
                return Err(UnsupportedDocument);
            }
        }
        for style in root.children().filter(|n| n.has_tag_name((ns, "style"))) {
            let paragraph = match style.attribute((ns, "type")) {
                Some("character") => false,
                Some("paragraph") => true,
                _ => continue,
            };
            let id = style_id(style.attribute((ns, "styleId")).ok_or(BROKEN)?)?;
            if let Some(value) = style.attribute((ns, "default")) {
                let slot = if paragraph {
                    &mut self.paragraph
                } else {
                    &mut self.character
                };
                if flag(Some(value))? && slot.replace(id.clone()).is_some() {
                    return Err(BROKEN);
                }
            }
            let toggle = match child(style, ns, "rPr")? {
                Some(props) => vanish(props, ns)?,
                None => None,
            };
            let list = style_list(style, ns, &id, lists)?;
            let parent = val(style, ns, "basedOn")?.map(style_id).transpose()?;
            if self.by_id.len() >= 4096 {
                return Err(LIMIT);
            }
            if self
                .by_id
                .insert(
                    id,
                    Style {
                        parent,
                        paragraph,
                        toggle,
                        list,
                    },
                )
                .is_some()
            {
                return Err(BROKEN);
            }
        }
        Ok(())
    }

    // In styles vanish is a toggle, while direct run formatting is absolute.
    fn resolve<'a>(
        &'a self,
        explicit: Option<&'a str>,
        paragraph: bool,
    ) -> Result<(bool, Option<&'static str>)> {
        let default = if paragraph {
            &self.paragraph
        } else {
            &self.character
        };
        let mut id = explicit.or(default.as_deref());
        let mut hidden = None;
        let mut bullet = None;
        for _ in 0..64 {
            let Some(name) = id else {
                return Ok((hidden.unwrap_or(false), bullet));
            };
            let Some(style) = self.by_id.get(name) else {
                // Built-in headings also occur without a styles part.
                if paragraph
                    && explicit == Some(name)
                    && matches!(name, "Heading1" | "Heading2" | "Normal")
                    && self.by_id.is_empty()
                {
                    return Ok((false, None));
                }
                return Err(BROKEN);
            };
            if style.paragraph != paragraph {
                return Err(BROKEN);
            }
            match style.list {
                StyleList::None => {}
                StyleList::Bullet(suffix) if paragraph && explicit == Some(name) => {
                    bullet = Some(suffix)
                }
                _ => return Err(UnsupportedDocument),
            }
            // §17.7.3: nearest explicit value wins within one style chain.
            hidden = hidden.or(style.toggle);
            id = style.parent.as_deref();
        }
        Err(LIMIT)
    }
}

fn number(value: &str) -> Result<u32> {
    value.parse().map_err(|_| BROKEN)
}

#[derive(Default)]
struct Lists {
    counters: BTreeMap<u32, (u32, &'static str)>,
    bullets: BTreeMap<u32, (String, &'static str)>,
}

fn round_bullet(level: Node<'_, '_>, ns: &str) -> Result<bool> {
    if val(level, ns, "numFmt")? != Some("bullet") {
        return Ok(false);
    }
    match val(level, ns, "lvlText")? {
        Some("•") => Ok(true),
        Some("\u{f0b7}") => {
            let Some(props) = child(level, ns, "rPr")? else {
                return Ok(false);
            };
            Ok(
                child(props, ns, "rFonts")?.and_then(|n| n.attribute((ns, "ascii")))
                    == Some("Symbol"),
            )
        }
        _ => Ok(false),
    }
}

// Keep separate counters even when several num instances share a definition.
fn numbering(root: Node<'_, '_>, ns: &str) -> Result<Lists> {
    let mut starts = BTreeMap::new();
    let mut bullets = BTreeMap::new();
    for def in root
        .children()
        .filter(|n| n.has_tag_name((ns, "abstractNum")))
    {
        let id = number(def.attribute((ns, "abstractNumId")).ok_or(BROKEN)?)?;
        let mut start = None;
        for level in def.children().filter(|n| n.has_tag_name((ns, "lvl"))) {
            if number(level.attribute((ns, "ilvl")).ok_or(BROKEN)?)? != 0 {
                continue;
            }
            if start.is_some() {
                return Err(BROKEN);
            }
            let suffix = match val(level, ns, "suff")?.unwrap_or("tab") {
                "space" => " ",
                "nothing" => "",
                "tab" => "\t",
                _ => return Err(BROKEN),
            };
            if round_bullet(level, ns)? {
                if let Some(style) = val(level, ns, "pStyle")? {
                    let unique = def
                        .descendants()
                        .filter(|n| {
                            n.has_tag_name((ns, "pStyle"))
                                && n.attribute((ns, "val")) == Some(style)
                        })
                        .count()
                        == 1;
                    if unique && child(level, ns, "lvlPicBulletId")?.is_none() {
                        bullets.insert(id, (style_id(style)?, suffix));
                    }
                }
            }
            start = Some(
                if val(level, ns, "numFmt")?.unwrap_or("decimal") == "decimal"
                    && val(level, ns, "lvlText")? == Some("%1.")
                {
                    Some((number(val(level, ns, "start")?.unwrap_or("0"))?, suffix))
                } else {
                    None
                },
            );
        }
        if starts.insert(id, start.flatten()).is_some() {
            return Err(BROKEN);
        }
    }
    let mut lists = Lists::default();
    let mut seen = std::collections::BTreeSet::new();
    for instance in root.children().filter(|n| n.has_tag_name((ns, "num"))) {
        let id = number(instance.attribute((ns, "numId")).ok_or(BROKEN)?)?;
        if !seen.insert(id) {
            return Err(BROKEN);
        }
        let def = number(val(instance, ns, "abstractNumId")?.ok_or(BROKEN)?)?;
        if let Some(style) = bullets.get(&def) {
            if id != 0
                && !instance
                    .children()
                    .any(|n| n.has_tag_name((ns, "lvlOverride")))
            {
                lists.bullets.insert(id, style.clone());
            }
        }
        let Some(&Some((mut start, suffix))) = starts.get(&def) else {
            continue;
        };
        let mut overridden = false;
        for level in instance
            .children()
            .filter(|n| n.has_tag_name((ns, "lvlOverride")))
        {
            if number(level.attribute((ns, "ilvl")).ok_or(BROKEN)?)? != 0 {
                continue;
            }
            if overridden || child(level, ns, "lvl")?.is_some() {
                return Err(UnsupportedDocument);
            }
            start = number(val(level, ns, "startOverride")?.ok_or(BROKEN)?)?;
            overridden = true;
        }
        lists.counters.insert(id, (start, suffix));
    }
    Ok(lists)
}

pub fn read(input: Vec<u8>) -> Result<Value> {
    let mut package = Package::resume(input, 0)?;
    let office = OfficeDocument::read(&mut package)?;
    if office.content_type(&office.main) != Some(MAIN) {
        return Err(UnsupportedDocument);
    }
    let xml = package.small_xml(&office.main, 4 << 20)?;
    let doc = parse(&xml)?;
    let root = doc.root_element();
    let ns = root.tag_name().namespace().ok_or(BROKEN)?;
    if !WORD.contains(&ns) || !root.has_tag_name((ns, "document")) {
        return Err(BROKEN);
    }
    check_alternatives(root, ns)?;
    let mut reader = Reader {
        ns,
        omissions: BTreeSet::new(),
        block: 0,
        fields: Vec::new(),
        nodes: 0,
        bytes: 0,
        styles: Styles::default(),
        lists: Lists::default(),
    };
    let rels = relationships::<Relationship>(&mut package, &office.main, true)?;
    for kind in ["numbering", "styles"] {
        let mut matching = rels.values().filter(|rel| rel.kind == kind);
        let Some(rel) = matching.next() else { continue };
        let target = rel.target.as_deref().ok_or(BROKEN)?;
        let mime =
            format!("application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml");
        if matching.next().is_some() || office.content_type(target) != Some(mime.as_str()) {
            return Err(BROKEN);
        }
        let part = package.small_xml(target, 2 << 20)?;
        let tree = parse(&part)?;
        let definition = tree.root_element();
        if !definition.has_tag_name((ns, kind)) {
            return Err(BROKEN);
        }
        check_alternatives(definition, ns)?;
        if kind == "styles" {
            reader.styles.read(definition, ns, &reader.lists)?
        } else {
            reader.lists = numbering(definition, ns)?
        }
    }
    let mut body = None;
    for child in root.children().filter(Node::is_element) {
        if child.has_tag_name((ns, "body")) {
            if body.replace(child).is_some() {
                return Err(BROKEN);
            }
        } else {
            reader.omit("content")?;
        }
    }
    let mut blocks = Vec::new();
    for item in body.ok_or(BROKEN)?.children().filter(Node::is_element) {
        reader.block = 0;
        for node in reader.contents(item)? {
            if node.has_tag_name((ns, "p")) {
                reader.block = blocks.len() + 1;
                blocks.push(reader.paragraph(node)?);
            } else if node.has_tag_name((ns, "tbl")) {
                reader.block = blocks.len() + 1;
                blocks.push(reader.table(node)?);
            } else if node.has_tag_name((ns, "sectPr")) {
                reader.block = 0;
                if node
                    .children()
                    .filter(Node::is_element)
                    .any(|n| !n.has_tag_name((ns, "pgSz")) && !n.has_tag_name((ns, "pgMar")))
                {
                    reader.omit("format")?;
                }
            } else {
                reader.block = 0;
                reader.omit_element(node)?;
            }
        }
    }
    let omissions: Vec<_> = reader
        .omissions
        .into_iter()
        .map(|(block, kind)| json!({"block":block, "kind":kind}))
        .collect();
    Ok(json!({"blocks":blocks, "partial":!omissions.is_empty(), "omissions":omissions}))
}

struct Reader<'a> {
    ns: &'a str,
    omissions: BTreeSet<(usize, &'static str)>,
    block: usize,
    // Each nested field starts in instruction mode, then optional cached result.
    fields: Vec<bool>,
    nodes: usize,
    bytes: usize,
    styles: Styles,
    lists: Lists,
}

impl Reader<'_> {
    fn omit(&mut self, kind: &'static str) -> Result<()> {
        self.omissions.insert((self.block, kind));
        if self.omissions.len() > 256 {
            return Err(LIMIT);
        }
        Ok(())
    }

    // Read the cached visible content, never placeholder definitions, bindings
    // or other control metadata. Keep processing at the current structural level.
    fn contents<'a, 'i>(
        &mut self,
        node: Node<'a, 'i>,
    ) -> Result<impl Iterator<Item = Node<'a, 'i>>> {
        let ns = self.ns;
        let wrapped = node.has_tag_name((ns, "sdt"));
        let mut content = None;
        if wrapped {
            self.omit("format")?;
            content = Some(child(node, ns, "sdtContent")?.ok_or(BROKEN)?);
            for meta in node
                .children()
                .filter(Node::is_element)
                .filter(|n| Some(*n) != content)
            {
                if !(meta.has_tag_name((ns, "sdtPr")) || meta.has_tag_name((ns, "sdtEndPr")))
                    || meta.descendants().any(|n| {
                        n.has_tag_name((ns, "fldChar"))
                            || n.has_tag_name((ns, "vanish"))
                            || n.has_tag_name((ns, "rStyle"))
                            || n.has_tag_name((ns, "dataBinding"))
                    })
                {
                    return Err(UnsupportedDocument);
                }
            }
        }
        Ok((!wrapped).then_some(node).into_iter().chain(
            content
                .into_iter()
                .flat_map(|n| n.children().filter(Node::is_element)),
        ))
    }

    fn omit_element(&mut self, node: Node<'_, '_>) -> Result<()> {
        let mut specific = false;
        for n in node.descendants().filter(Node::is_element) {
            if n.tag_name().namespace() == Some(self.ns) {
                match n.tag_name().name() {
                    "drawing" | "pict" => self.omit("image")?,
                    "instrText" | "delInstrText" | "fldSimple" => self.omit("field")?,
                    "fldChar" => return Err(UnsupportedDocument),
                    _ => continue,
                }
                specific = true;
            }
        }
        if !specific {
            self.omit("content")?;
        }
        Ok(())
    }

    fn field_boundary(&mut self, node: Node<'_, '_>) -> Result<()> {
        self.omit("field")?;
        match node.attribute((self.ns, "fldCharType")) {
            Some("begin") if self.fields.len() < 16 => self.fields.push(true),
            Some("separate") => match self.fields.last_mut() {
                Some(instruction) if *instruction => *instruction = false,
                _ => return Err(UnsupportedDocument),
            },
            Some("end") if self.fields.pop().is_some() => {}
            _ => return Err(UnsupportedDocument),
        }
        Ok(())
    }

    fn charge(&mut self) -> Result<()> {
        self.nodes += 1;
        if self.nodes > 10_000 {
            return Err(LIMIT);
        }
        Ok(())
    }

    fn paragraph(&mut self, p: Node<'_, '_>) -> Result<Value> {
        self.charge()?;
        let mut heading = 0;
        let mut runs = Vec::new();
        let ns = self.ns;
        let props = child(p, ns, "pPr")?;
        let style = props.map(|pr| val(pr, ns, "pStyle")).transpose()?.flatten();
        let (hidden, bullet) = self.styles.resolve(style, true)?;
        if let Some(suffix) = bullet {
            self.charge()?;
            let mut text = String::new();
            self.append(&mut text, "•")?;
            self.append(&mut text, suffix)?;
            runs.push(json!({"text":text,"bold":false,"italic":false}));
        }
        if let Some(pr) = props {
            if let Some(num) = child(pr, ns, "numPr")? {
                if bullet.is_some() {
                    return Err(UnsupportedDocument);
                }
                let id = number(val(num, ns, "numId")?.ok_or(BROKEN)?)?;
                if id != 0 {
                    if number(val(num, ns, "ilvl")?.unwrap_or("0"))? != 0 {
                        return Err(UnsupportedDocument);
                    }
                    let (counter, suffix) = self
                        .lists
                        .counters
                        .get_mut(&id)
                        .ok_or(UnsupportedDocument)?;
                    let prefix = format!("{counter}.{suffix}");
                    *counter = counter.checked_add(1).ok_or(LIMIT)?;
                    self.charge()?;
                    let mut text = String::new();
                    self.append(&mut text, &prefix)?;
                    runs.push(json!({"text":text,"bold":false,"italic":false}));
                }
            }
        }
        for n in p.children().filter(Node::is_element) {
            if n.has_tag_name((ns, "pPr")) {
                for prop in n.children().filter(Node::is_element) {
                    if prop.has_tag_name((ns, "pStyle")) {
                        match prop.attribute((ns, "val")) {
                            Some("Heading1") => heading = 1,
                            Some("Heading2") => heading = 2,
                            Some("Normal") => heading = 0,
                            _ => self.omit("format")?,
                        }
                    } else if !prop.has_tag_name((ns, "numPr")) {
                        self.omit("format")?;
                    }
                }
            } else {
                self.inline(n, hidden, &mut runs, 0)?;
            }
        }
        // Do not carry ambiguous field state between paragraphs or cells.
        if !self.fields.is_empty() {
            return Err(UnsupportedDocument);
        }
        Ok(json!({"heading":heading,"runs":runs}))
    }

    fn inline(
        &mut self,
        n: Node<'_, '_>,
        hidden: bool,
        runs: &mut Vec<Value>,
        depth: usize,
    ) -> Result<()> {
        let ns = self.ns;
        if n.has_tag_name((ns, "r")) {
            self.run(n, hidden, runs)?;
        } else if n.has_tag_name((ns, "sdt")) {
            if depth >= 16 {
                return Err(LIMIT);
            }
            for item in self.contents(n)? {
                self.inline(item, hidden, runs, depth + 1)?;
            }
        } else if n.has_tag_name((ns, "ins"))
            || n.has_tag_name((ns, "hyperlink"))
            || n.has_tag_name((ns, "fldSimple"))
        {
            if depth >= 16 {
                return Err(LIMIT);
            }
            if n.has_tag_name((ns, "hyperlink")) {
                self.omit("link")?;
            } else if n.has_tag_name((ns, "fldSimple")) {
                self.omit("field")?;
            }
            for item in n.children().filter(Node::is_element) {
                self.inline(item, hidden, runs, depth + 1)?;
            }
        } else if !n.has_tag_name((ns, "del")) && !n.has_tag_name((ns, "moveFrom")) {
            self.omit_element(n)?;
        }
        Ok(())
    }

    fn run(&mut self, run: Node<'_, '_>, inherited: bool, runs: &mut Vec<Value>) -> Result<()> {
        let ns = self.ns;
        let props = child(run, ns, "rPr")?;
        let style = props.map(|pr| val(pr, ns, "rStyle")).transpose()?.flatten();
        let direct = props.map(|pr| vanish(pr, ns)).transpose()?.flatten();
        // Decide visibility before touching any text, including out-of-order rPr.
        let character = self.styles.resolve(style, false)?.0;
        let hidden = direct.unwrap_or(self.styles.base || (inherited ^ character));
        let (mut bold, mut italic) = (false, false);
        let mut text = String::new();
        for node in run.children().filter(Node::is_element) {
            if node.has_tag_name((ns, "fldChar")) {
                self.field_boundary(node)?;
                continue;
            }
            if hidden || self.fields.contains(&true) {
                continue;
            }
            if node.has_tag_name((ns, "rPr")) {
                for prop in node.children().filter(Node::is_element) {
                    if prop.has_tag_name((ns, "vanish")) {
                        continue;
                    }
                    let target = if prop.has_tag_name((ns, "b")) {
                        &mut bold
                    } else if prop.has_tag_name((ns, "i")) {
                        &mut italic
                    } else {
                        self.omit("format")?;
                        continue;
                    };
                    *target = flag(prop.attribute((ns, "val")))?;
                }
                continue;
            }
            let piece = if node.has_tag_name((ns, "t")) {
                if node.children().any(|n| n.is_element()) {
                    return Err(BROKEN);
                }
                for t in node.children().filter(Node::is_text) {
                    self.append(&mut text, t.text().unwrap_or_default())?;
                }
                continue;
            } else if node.has_tag_name((ns, "br")) || node.has_tag_name((ns, "cr")) {
                if !matches!(node.attribute((ns, "type")), None | Some("textWrapping")) {
                    self.omit("format")?;
                }
                "\n"
            } else if node.has_tag_name((ns, "tab")) {
                "\t"
            } else {
                self.omit_element(node)?;
                continue;
            };
            self.append(&mut text, piece)?;
        }
        if !text.is_empty() {
            self.charge()?;
            runs.push(json!({"text":text, "bold":bold, "italic":italic}));
        }
        Ok(())
    }

    fn append(&mut self, text: &mut String, piece: &str) -> Result<()> {
        self.bytes += piece.len();
        if self.bytes > 1 << 20 {
            return Err(LIMIT);
        }
        text.push_str(piece);
        Ok(())
    }

    fn table(&mut self, table: Node<'_, '_>) -> Result<Value> {
        self.charge()?;
        let ns = self.ns;
        let mut rows = Vec::new();
        let mut header_rows = 0;
        let grid = child(table, ns, "tblGrid")?
            .map(|g| {
                g.children()
                    .filter(|c| c.has_tag_name((ns, "gridCol")))
                    .count()
            })
            .unwrap_or(0);
        if grid > 64 {
            return Err(LIMIT);
        }
        for row in table.children().filter(Node::is_element) {
            if row.has_tag_name((ns, "tblGrid")) {
                continue;
            }
            if !row.has_tag_name((ns, "tr")) {
                if row.has_tag_name((ns, "tblPr")) {
                    self.omit("format")?;
                } else {
                    self.omit_element(row)?;
                }
                continue;
            }
            if let Some(props) = child(row, ns, "trPr")? {
                if child(props, ns, "del")?.is_some() {
                    continue;
                }
                // Word only repeats contiguous header rows starting at the top.
                if let Some(header) = child(props, ns, "tblHeader")? {
                    if flag(header.attribute((ns, "val")))? && rows.len() == header_rows {
                        header_rows += 1;
                    }
                }
                if props
                    .children()
                    .filter(Node::is_element)
                    .any(|n| !n.has_tag_name((ns, "tblHeader")))
                {
                    self.omit("format")?;
                }
                if child(props, ns, "gridBefore")?.is_some()
                    || child(props, ns, "gridAfter")?.is_some()
                {
                    return Err(UnsupportedDocument);
                }
            }
            if rows.len() >= 256 {
                return Err(LIMIT);
            }
            self.charge()?;
            let mut cells = Vec::new();
            let mut columns = 0;
            for item in row.children().filter(Node::is_element) {
                for cell in self.contents(item)? {
                    if !cell.has_tag_name((ns, "tc")) {
                        if !cell.has_tag_name((ns, "trPr")) {
                            self.omit_element(cell)?;
                        }
                        continue;
                    }
                    let mut span = 1;
                    if let Some(props) = child(cell, ns, "tcPr")? {
                        if child(props, ns, "cellDel")?.is_some()
                            || child(props, ns, "cellMerge")?.is_some()
                            || child(props, ns, "vMerge")?.is_some()
                            || child(props, ns, "hMerge")?.is_some()
                        {
                            return Err(UnsupportedDocument);
                        }
                        span = number(val(props, ns, "gridSpan")?.unwrap_or("1"))?;
                        if span == 0 {
                            return Err(BROKEN);
                        }
                        if props
                            .children()
                            .any(|n| n.is_element() && !n.has_tag_name((ns, "gridSpan")))
                        {
                            self.omit("format")?;
                        }
                    }
                    if span > 64 - columns {
                        return Err(LIMIT);
                    }
                    self.charge()?;
                    columns += span;
                    let mut paragraphs = Vec::new();
                    for p in cell.children().filter(Node::is_element) {
                        if p.has_tag_name((ns, "p")) {
                            paragraphs.push(self.paragraph(p)?);
                        } else if !p.has_tag_name((ns, "tcPr")) {
                            self.omit_element(p)?;
                        }
                    }
                    cells.push(json!({"span":span,"paragraphs":paragraphs}));
                }
            }
            if grid != 0 && columns as usize != grid {
                return Err(BROKEN);
            }
            rows.push(cells);
        }
        let mut table = json!({"rows":rows});
        if header_rows > 0 {
            table["headerRows"] = json!(header_rows);
        }
        Ok(table)
    }
}
