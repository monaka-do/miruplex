//! W02. Paragraph and run visibility, shared by all W01 block contexts.
//! Unknown formatting is rejected; no unverified text leaves this module.
use super::word::paint::{Paint, TablePaint};
use super::{walk, Attr, Document, Error, Event, Format, Result};
use std::collections::{BTreeMap, BTreeSet};

const STYLES: &str = "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml";

fn attr<'a>(attrs: &[Attr<'a>], ns: &str, key: &str) -> Option<&'a str> {
    attrs
        .iter()
        .find(|a| a.name.uri == ns && a.name.local == key)
        .map(|a| a.value)
}

pub(super) fn revision(ns: &str, attrs: &[Attr<'_>]) -> Result<()> {
    let raw = attr(attrs, ns, "id").ok_or(Error::Broken)?;
    if raw.parse::<u32>().is_err() || attr(attrs, ns, "author").is_none_or(str::is_empty) {
        return Err(Error::Broken);
    }
    Ok(())
}

fn flag(raw: Option<&str>) -> Result<bool> {
    match raw {
        None | Some("true" | "on" | "1") => Ok(true),
        Some("false" | "off" | "0") => Ok(false),
        _ => Err(Error::Broken),
    }
}

fn id(value: Option<&str>) -> Result<String> {
    match value {
        None | Some("") => Err(Error::Broken),
        Some(s) if s.len() > 256 => Err(Error::Limit),
        Some(s) => Ok(s.to_owned()),
    }
}

fn once<T>(slot: &mut Option<T>, value: T) -> Result<()> {
    if slot.replace(value).is_some() {
        return Err(Error::Broken);
    }
    Ok(())
}

// Keep explicit false and outline level 9 distinct from omission.
#[derive(Clone, Copy, Default)]
struct Formatting {
    paint: Paint,
    vanish: Option<bool>,
    bold: Option<bool>,
    italic: Option<bool>,
    outline: Option<u8>,
}

impl Formatting {
    fn add_toggle(&mut self, name: &str, val: Option<&str>) -> Result<()> {
        let slot = match name {
            "b" => &mut self.bold,
            "i" => &mut self.italic,
            "vanish" => &mut self.vanish,
            _ => return Err(Error::Unsupported),
        };
        once(slot, flag(val)?)
    }

    fn add_outline(&mut self, val: Option<&str>) -> Result<()> {
        let level = val
            .ok_or(Error::Broken)?
            .parse::<u8>()
            .map_err(|_| Error::Broken)?;
        if level > 9 {
            return Err(Error::Broken);
        }
        once(&mut self.outline, level)
    }
}

#[derive(Default)]
struct Style {
    has_name: bool,
    paragraph: bool,
    parent: Option<String>,
    formatting: Formatting,
    caps: Option<bool>,
    properties: bool,
    paragraph_props: bool,
    num_props: bool,
    num_id: Option<u32>,
    level: Option<u32>,
}

#[derive(Default)]
struct Styles {
    base: Formatting,
    defaults: [Option<String>; 2],
    named: BTreeMap<String, Style>,
    tables: BTreeMap<String, TablePaint>,
    numbering: BTreeSet<String>,
}

impl Styles {
    fn parse(xml: &str, ns: &str) -> Result<Self> {
        use StyleTag::*;
        enum StyleTag {
            Root,
            Defaults,
            RunDefault,
            Named,
            Latent,
            PDefault,
            Paragraph,
            Number,
            Layout,
            Table,
            TableParagraph,
            TableRow,
            CellBorders,
            Props,
            Leaf,
        }
        let mut styles = Self::default();
        let mut keys = BTreeSet::new();
        let mut table_parents = BTreeMap::new();
        let mut table_key = None;
        let mut table_path = Vec::new();
        let mut current = None;
        let mut root = false;
        let mut stack = vec![];
        let (mut defaults, mut run_default, mut props) = (false, false, false);
        walk(xml, &[ns], |e| {
            match e {
                Event::Start { name, attrs, .. } if name.uri == ns => {
                    let val = attr(&attrs, ns, "val");
                    let tag = match (stack.last(), name.local) {
                        (None, "styles") if !root => {
                            root = true;
                            Root
                        }
                        (Some(Root), "docDefaults") if !defaults => {
                            defaults = true;
                            Defaults
                        }
                        (Some(Defaults), "rPrDefault") if !run_default => {
                            run_default = true;
                            RunDefault
                        }
                        (Some(RunDefault), "rPr") if !props => {
                            props = true;
                            Props
                        }
                        (Some(Root), "style") => {
                            if keys.len() >= 4096 {
                                return Err(Error::Limit);
                            }
                            let key = id(attr(&attrs, ns, "styleId"))?;
                            if !keys.insert(key.clone()) {
                                return Err(Error::Broken);
                            }
                            let paragraph = match attr(&attrs, ns, "type") {
                                Some("table" | "numbering") => {
                                    if attr(&attrs, ns, "type") == Some("table") {
                                        table_parents.insert(key.clone(), None);
                                        styles.tables.insert(key.clone(), TablePaint::default());
                                        table_key = Some(key);
                                    } else {
                                        styles.numbering.insert(key);
                                    }
                                    stack.push(Table);
                                    return Ok(());
                                }
                                Some("paragraph") => true,
                                Some("character") => false,
                                _ => return Err(Error::Unsupported),
                            };
                            if flag(Some(attr(&attrs, ns, "default").unwrap_or("0")))? {
                                once(&mut styles.defaults[usize::from(paragraph)], key.clone())?;
                            }
                            current = Some((
                                key,
                                Style {
                                    paragraph,
                                    ..Style::default()
                                },
                            ));
                            Named
                        }
                        (Some(Root), "latentStyles") => Latent,
                        (Some(Latent), "lsdException") => Leaf,
                        (Some(Defaults), "pPrDefault") => PDefault,
                        (Some(PDefault), "pPr") => Paragraph,
                        (Some(Named), "pPr") => {
                            let style = &mut current.as_mut().ok_or(Error::Broken)?.1;
                            if !style.paragraph || style.paragraph_props {
                                return Err(Error::Broken);
                            }
                            style.paragraph_props = true;
                            Paragraph
                        }
                        (Some(Paragraph), "numPr") => {
                            let style = &mut current.as_mut().ok_or(Error::Unsupported)?.1;
                            if style.num_props {
                                return Err(Error::Broken);
                            }
                            style.num_props = true;
                            Number
                        }
                        (Some(Number), "ilvl" | "numId") => {
                            let style = &mut current.as_mut().ok_or(Error::Broken)?.1;
                            let n = val
                                .ok_or(Error::Broken)?
                                .parse::<u32>()
                                .map_err(|_| Error::Broken)?;
                            if name.local == "numId" {
                                once(&mut style.num_id, n)?;
                            } else {
                                once(&mut style.level, n)?;
                            }
                            Leaf
                        }
                        // These formatting-only subtrees cannot supply story content.
                        // In particular, no conditional table style may hide runs.
                        (
                            Some(Table),
                            "tblPr" | "tcPr" | "tblStylePr" | "rPr" | "tblBorders" | "tblCellMar",
                        ) => Table,
                        (Some(Table), "pPr") => TableParagraph,
                        (Some(TableParagraph), "spacing" | "wordWrap" | "ind" | "jc") => Leaf,
                        (Some(Table), "trPr") => TableRow,
                        (Some(TableRow), "tblHeader") => Leaf,
                        (Some(Table), "tcBorders") => CellBorders,
                        (
                            Some(CellBorders),
                            "tl2br" | "tr2bl" | "top" | "bottom" | "left" | "right" | "insideH"
                            | "insideV",
                        ) => Leaf,
                        (Some(Table), "basedOn") if stack.len() == 2 => {
                            let key = table_key.as_ref().ok_or(Error::Unsupported)?;
                            once(table_parents.get_mut(key).ok_or(Error::Broken)?, id(val)?)?;
                            Leaf
                        }
                        (
                            Some(Table),
                            "name"
                            | "tblInd"
                            | "tblStyleColBandSize"
                            | "tblStyleRowBandSize"
                            | "shd"
                            | "insideH"
                            | "insideV"
                            | "top"
                            | "bottom"
                            | "left"
                            | "right",
                        ) => Leaf,
                        (
                            Some(Table | Named),
                            "uiPriority" | "unhideWhenUsed" | "semiHidden" | "rsid" | "link"
                            | "next" | "qFormat",
                        ) => Leaf,
                        (Some(Table), "b" | "i") => Leaf,
                        (Some(Props), "color" | "sz" | "rFonts") => {
                            let f = match &mut current {
                                Some((_, s)) => &mut s.formatting,
                                None => &mut styles.base,
                            };
                            f.paint.read(ns, name.local, &attrs)?;
                            Leaf
                        }
                        (
                            Some(Table | Props),
                            "bCs" | "iCs" | "smallCaps" | "u" | "color" | "kern" | "sz" | "szCs"
                            | "rFonts" | "lang" | "spacing",
                        ) => Leaf,
                        (
                            Some(Paragraph),
                            "spacing" | "keepNext" | "keepLines" | "contextualSpacing" | "ind",
                        ) => Leaf,
                        (Some(Paragraph), "tabs" | "pBdr") => Layout,
                        (Some(Layout), "bottom" | "tab") => Leaf,
                        (Some(Named), "name") => {
                            // The display name is metadata, never a lookup key or story text.
                            let style = &mut current.as_mut().ok_or(Error::Broken)?.1;
                            if style.has_name
                                || style.parent.is_some()
                                || style.properties
                                || val.is_none()
                            {
                                return Err(Error::Broken);
                            }
                            style.has_name = true;
                            Leaf
                        }
                        (Some(Named), "basedOn") => {
                            once(
                                &mut current.as_mut().ok_or(Error::Broken)?.1.parent,
                                id(val)?,
                            )?;
                            Leaf
                        }
                        (Some(Named), "rPr") => {
                            let style = &mut current.as_mut().ok_or(Error::Broken)?.1;
                            if style.properties {
                                return Err(Error::Broken);
                            }
                            style.properties = true;
                            Props
                        }
                        // §17.3.2.5 changes display, not stored text. Keep unused
                        // definitions, but never silently render a style using caps.
                        (Some(Props), "caps") => {
                            let style = &mut current.as_mut().ok_or(Error::Unsupported)?.1;
                            once(&mut style.caps, flag(val)?)?;
                            Leaf
                        }
                        (Some(Props), "vanish" | "b" | "i") | (Some(Paragraph), "outlineLvl") => {
                            let formatting = match &mut current {
                                Some((_, s)) => &mut s.formatting,
                                None => &mut styles.base,
                            };
                            if name.local == "outlineLvl" {
                                formatting.add_outline(val)?;
                            } else {
                                formatting.add_toggle(name.local, val)?;
                            }
                            Leaf
                        }
                        _ => return Err(Error::Unsupported),
                    };
                    if let Some(key) = &table_key {
                        let part = if name.local == "tblStylePr" {
                            if attr(&attrs, ns, "type") == Some("band1Horz") {
                                "band1Horz"
                            } else {
                                "other"
                            }
                        } else {
                            name.local
                        };
                        table_path.push(part.to_owned());
                        styles.tables.get_mut(key).ok_or(Error::Broken)?.read(
                            &table_path,
                            ns,
                            &attrs,
                        );
                    }
                    stack.push(tag);
                }
                Event::End { .. } => {
                    if stack.len() == 2 {
                        table_key = None;
                    } else if table_key.is_some() {
                        table_path.pop();
                    }
                    if matches!(stack.pop(), Some(Named)) {
                        let (name, style) = current.take().ok_or(Error::Broken)?;
                        if styles.named.insert(name, style).is_some() {
                            return Err(Error::Broken);
                        }
                    }
                }
                Event::Text { value, .. } if value.trim().is_empty() => {}
                _ => return Err(Error::Unsupported),
            }
            Ok(())
        })?;
        if !root {
            return Err(Error::Broken);
        }
        // Invalid parents and cycles are errors even in unused styles.
        for key in table_parents.keys() {
            let mut paint = TablePaint::default();
            let mut next = Some(key);
            let mut seen = BTreeSet::new();
            while let Some(id) = next {
                if !seen.insert(id) {
                    return Err(Error::Cycle);
                }
                if seen.len() > 64 {
                    return Err(Error::Limit);
                }
                paint = paint.over(*styles.tables.get(id).ok_or(Error::Broken)?);
                next = table_parents.get(id).ok_or(Error::Broken)?.as_ref();
            }
            styles.tables.insert(key.clone(), paint);
        }
        for (key, style) in &styles.named {
            styles.chain(Some(key), style.paragraph, false)?;
        }
        if let Some(key) = &styles.defaults[1] {
            if styles.list_id(key)?.is_some() {
                return Err(Error::Unsupported);
            }
        }
        Ok(styles)
    }

    // Only an explicit level-zero binding is supported. The complete style
    // chains have already been checked for invalid references and cycles.
    fn list_id(&self, key: &str) -> Result<Option<u32>> {
        let style = self.named.get(key).ok_or(Error::Broken)?;
        let mut parent = style.parent.as_deref();
        while let Some(id) = parent {
            let base = self.named.get(id).ok_or(Error::Broken)?;
            if base.num_props {
                return Err(Error::Unsupported);
            }
            parent = base.parent.as_deref();
        }
        if style.num_id.is_some() && style.level.unwrap_or(0) != 0 {
            return Err(Error::Unsupported);
        }
        Ok(style.num_id)
    }

    // §17.7.3: the nearest explicit value wins within one level, including
    // false. Keep walking to validate the rest of the chain for cycles.
    fn resolve(&self, explicit: Option<&str>, paragraph: bool) -> Result<Formatting> {
        self.chain(explicit, paragraph, true)
    }

    fn chain<'a>(
        &'a self,
        explicit: Option<&'a str>,
        paragraph: bool,
        applied: bool,
    ) -> Result<Formatting> {
        let mut next = explicit.or(self.defaults[usize::from(paragraph)].as_deref());
        let mut seen = BTreeSet::new();
        let mut resolved = Formatting::default();
        let mut caps = None;
        while let Some(key) = next {
            if !seen.insert(key) {
                return Err(Error::Cycle);
            }
            if seen.len() > 64 {
                return Err(Error::Limit);
            }
            let style = self.named.get(key).ok_or(Error::Broken)?;
            if style.paragraph != paragraph {
                return Err(Error::Broken);
            }
            caps = caps.or(style.caps);
            resolved.paint = resolved.paint.over(style.formatting.paint);
            resolved.vanish = resolved.vanish.or(style.formatting.vanish);
            resolved.bold = resolved.bold.or(style.formatting.bold);
            resolved.italic = resolved.italic.or(style.formatting.italic);
            resolved.outline = resolved.outline.or(style.formatting.outline);
            next = style.parent.as_deref();
        }
        if applied && caps == Some(true) {
            return Err(Error::Unsupported);
        }
        Ok(resolved)
    }
}

#[derive(Default)]
struct Props {
    seen: bool,
    started: bool,
    style: Option<Formatting>,
    direct: Formatting,
    mark: bool,
}

impl Props {
    fn begin(&mut self) -> Result<()> {
        if self.seen || self.started {
            return Err(Error::Broken);
        }
        self.seen = true;
        Ok(())
    }
}

#[derive(Clone, Copy)]
pub(super) enum InlineTag {
    Paragraph,
    Inserted,
    Deleted,
    DeletedRun,
    PPr,
    ParagraphMark,
    NumPr,
    Run,
    RPr,
    Text,
    Break,
    Tab,
    Suppressed,
    Leaf,
}

#[derive(Default)]
pub(super) struct Visibility {
    lists: super::numbering::Lists,
    styles: Styles,
    para: Props,
    run: Props,
    inherited: Formatting,
    fields: Vec<bool>,
    bytes: usize,
}

impl Visibility {
    pub(super) fn load(doc: &mut Document) -> Result<Self> {
        let ns = Format::Word.namespace(doc.conformance());
        let lists = super::numbering::Lists::load(doc)?;
        let Some(part) = doc.optional_part(&doc.main().clone(), "styles", STYLES)? else {
            if doc.has_content_type(STYLES) {
                return Err(Error::Broken);
            }
            return Ok(Self {
                lists,
                ..Self::default()
            });
        };
        let bytes = doc.bytes(&part, 2 << 20)?;
        let styles = Styles::parse(std::str::from_utf8(&bytes).map_err(|_| Error::Broken)?, ns)?;
        Ok(Self {
            lists,
            styles,
            ..Self::default()
        })
    }

    // Only table definitions whose entire chain passed the formatting
    // allowlist can be referenced. Neither character nor numbering IDs qualify.
    pub(super) fn table_style(&self, key: Option<&str>) -> Result<TablePaint> {
        self.styles
            .tables
            .get(key.ok_or(Error::Broken)?)
            .copied()
            .ok_or(Error::Broken)
    }

    pub(super) fn paint(&self) -> Result<Paint> {
        if self.hidden()? {
            return Ok(Paint::default());
        }
        Ok(self
            .run
            .direct
            .paint
            .over(self.run.style.ok_or(Error::Broken)?.paint)
            .over(self.inherited.paint)
            .over(self.styles.base.paint))
    }

    // Starting an inline SDT also ends the valid position for paragraph properties.
    pub(super) fn begin_content(&mut self) -> Result<()> {
        if !self.para.started {
            self.inherited = match self.para.style {
                Some(value) => value,
                None => self.styles.resolve(None, true)?,
            };
            self.para.started = true;
        }
        Ok(())
    }

    // §17.7.3. Each style chain has already supplied its nearest explicit
    // value. Table-derived emphasis is outside this partial preview.
    fn property(&self, get: impl Fn(Formatting) -> Option<bool>) -> Result<bool> {
        let character = self.run.style.ok_or(Error::Broken)?;
        Ok(get(self.run.direct).unwrap_or(
            get(self.styles.base).unwrap_or(false)
                || (get(self.inherited).unwrap_or(false) ^ get(character).unwrap_or(false)),
        ))
    }

    fn hidden(&self) -> Result<bool> {
        Ok(self.fields.contains(&true) || self.property(|f| f.vanish)?)
    }

    pub(super) fn emphasis(&self) -> Result<u8> {
        if self.hidden()? {
            return Ok(0);
        }
        Ok(u8::from(self.property(|f| f.bold)?) | (u8::from(self.property(|f| f.italic)?) << 1))
    }

    // §17.3.1.20. An explicit 9 cancels an inherited outline level.
    pub(super) fn outline(&self) -> Result<Option<u8>> {
        let style = if self.para.started {
            self.inherited
        } else if let Some(style) = self.para.style {
            style
        } else {
            self.styles.resolve(None, true)?
        };
        Ok(self
            .para
            .direct
            .outline
            .or(style.outline)
            .or(self.styles.base.outline)
            .filter(|n| *n < 9))
    }

    pub(super) fn start(
        &mut self,
        parent: InlineTag,
        ns: &str,
        local: &str,
        attrs: &[Attr<'_>],
    ) -> Result<InlineTag> {
        use InlineTag::*;
        let val = attr(attrs, ns, "val");
        Ok(match (parent, local) {
            (Paragraph, "pPr") => {
                self.para.begin()?;
                PPr
            }
            // §17.3.1.8 is only a hint. All table styles, including
            // conditional branches, have already been checked for visibility.
            (PPr, "cnfStyle") => Leaf,
            // §17.3.1.29 formats the paragraph mark, never subsequent runs.
            (PPr, "rPr") if !self.para.mark => {
                self.para.mark = true;
                ParagraphMark
            }
            (RPr, "color" | "sz") => {
                self.run.direct.paint.read(ns, local, attrs)?;
                Leaf
            }
            (RPr | ParagraphMark, "rFonts" | "lang" | "noProof" | "b" | "i") => {
                if attrs.iter().any(|a| {
                    a.name.uri != ns
                        || !match local {
                            "rFonts" => matches!(
                                a.name.local,
                                "ascii"
                                    | "hAnsi"
                                    | "eastAsia"
                                    | "cs"
                                    | "asciiTheme"
                                    | "hAnsiTheme"
                                    | "eastAsiaTheme"
                                    | "cstheme"
                                    | "csTheme"
                                    | "hint"
                            ),
                            "lang" => matches!(a.name.local, "val" | "eastAsia" | "bidi"),
                            _ => a.name.local == "val",
                        }
                }) {
                    return Err(Error::Unsupported);
                }
                if matches!(parent, RPr) && local == "rFonts" {
                    self.run.direct.paint.read(ns, local, attrs)?;
                } else if matches!(parent, RPr) && matches!(local, "b" | "i") {
                    self.run.direct.add_toggle(local, val)?;
                } else if matches!(local, "noProof" | "b" | "i") {
                    flag(val)?;
                }
                Leaf
            }
            (PPr, "outlineLvl") => {
                self.para.direct.add_outline(val)?;
                Leaf
            }
            (PPr, "numPr") => {
                self.lists.begin(ns)?;
                NumPr
            }
            (NumPr, local) => {
                self.lists.select(local, val)?;
                Leaf
            }
            (PPr, "pStyle") => {
                let key = id(val)?;
                if self.styles.named.contains_key(&key) {
                    once(&mut self.para.style, self.styles.resolve(Some(&key), true)?)?;
                    if let Some(num_id) = self.styles.list_id(&key)? {
                        self.lists.style(ns, &key, num_id)?;
                    }
                } else {
                    // §17.3.1.27: a missing ID contributes no paragraph style.
                    // Do not guess when the default would change visibility.
                    if self.styles.tables.contains_key(&key) || self.styles.numbering.contains(&key)
                    {
                        return Err(Error::Broken);
                    }
                    if self.styles.resolve(None, true)?.vanish == Some(true) {
                        return Err(Error::Unsupported);
                    }
                    once(&mut self.para.style, Formatting::default())?;
                }
                Leaf
            }
            (Paragraph, "del" | "ins") => {
                revision(ns, attrs)?;
                self.begin_content()?;
                if local == "del" {
                    Deleted
                } else {
                    Inserted
                }
            }
            (Deleted, "r") => DeletedRun,
            (DeletedRun, "delText") => Suppressed,
            (Paragraph | Inserted, "r") => {
                self.begin_content()?;
                self.run = Props::default();
                Run
            }
            (Run, "rPr") => {
                self.run.begin()?;
                RPr
            }
            (RPr, "rStyle") => {
                once(
                    &mut self.run.style,
                    self.styles.resolve(Some(&id(val)?), false)?,
                )?;
                Leaf
            }
            (RPr, "vanish") => {
                self.run.direct.add_toggle(local, val)?;
                Leaf
            }
            (Run, "fldChar") => {
                self.run.started = true;
                match attr(attrs, ns, "fldCharType") {
                    Some("begin") if self.fields.len() >= 16 => return Err(Error::Limit),
                    Some("begin") => self.fields.push(true),
                    Some("separate") if self.fields.last() == Some(&true) => {
                        *self.fields.last_mut().ok_or(Error::Broken)? = false
                    }
                    Some("end") if self.fields.pop().is_some() => {}
                    _ => return Err(Error::Broken),
                }
                Leaf
            }
            (Run, "instrText") if self.fields.last() == Some(&true) => {
                self.run.started = true;
                Suppressed
            }
            (Run, "t" | "drawing" | "br" | "tab") => {
                if local == "tab" && !attrs.is_empty() {
                    return Err(Error::Unsupported);
                }
                if local == "br"
                    && attrs.iter().any(|a| {
                        a.name.uri != ns
                            || !matches!(
                                (a.name.local, a.value),
                                ("type", "textWrapping") | ("clear", "none")
                            )
                    })
                {
                    return Err(Error::Unsupported);
                }
                self.run.started = true;
                if self.run.style.is_none() {
                    self.run.style = Some(self.styles.resolve(None, false)?);
                }
                if self.hidden()? {
                    Suppressed
                } else if local == "br" {
                    Break
                } else if local == "tab" {
                    Tab
                } else {
                    Text
                }
            }
            (_, "p" | "tc" | "tr" | "body" | "sdtContent" | "r") => return Err(Error::Broken),
            _ => return Err(Error::Unsupported),
        })
    }

    pub(super) fn append(&mut self, output: &mut String, value: &str) -> Result<()> {
        self.bytes += value.len();
        if self.bytes > 1 << 20 {
            return Err(Error::Limit);
        }
        output.push_str(value);
        Ok(())
    }

    pub(super) fn end_paragraph(&mut self, text: &mut String, deleted: bool) -> Result<()> {
        if let Some(mut label) = self.lists.finish(deleted)? {
            self.bytes += label.len();
            if self.bytes > 1 << 20 {
                return Err(Error::Limit);
            }
            label.push_str(text);
            *text = label;
        }
        if !self.fields.is_empty() {
            return Err(Error::Broken);
        }
        self.para = Props::default();
        Ok(())
    }
}

/// Flatten the same validated Flow in document order.
pub fn visible_text(doc: &mut Document) -> Result<String> {
    use super::word::{flow, Block};
    let mut output = String::new();
    for block in flow(doc)? {
        match block {
            Block::Paragraph(s) => output.push_str(&s),
            Block::Table(rows) => {
                for cell in rows.into_iter().flatten() {
                    output.extend(cell.paragraphs);
                }
            }
        }
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::Conformance::{self, Strict, Transitional};
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    fn fixture(c: Conformance, styles: &str, body: &str) -> Result<Document> {
        let link = format!(
            "<Relationship Id='custom' Type='{}/styles' Target='defs.xml'/>",
            c.relationships()
        );
        package(c, Some(styles), &link, body)
    }

    fn package(c: Conformance, styles: Option<&str>, links: &str, body: &str) -> Result<Document> {
        package_ext(c, styles, links, body, None, styles.is_some())
    }

    fn package_ext(
        c: Conformance,
        styles: Option<&str>,
        links: &str,
        body: &str,
        extensions: Option<(&str, &str)>,
        declare: bool,
    ) -> Result<Document> {
        let ns = Format::Word.namespace(c);
        let rel = c.relationships();
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let mut add = |name: &str, xml: String| {
            zip.start_file(name, FileOptions::default()).unwrap();
            zip.write_all(xml.as_bytes()).unwrap();
        };
        let (extra, suffix) = if let Some((declared, actual)) = extensions {
            (
                format!("<Default Extension='{declared}' ContentType='{STYLES}'/>"),
                actual,
            )
        } else if declare {
            (
                format!("<Override PartName='/story/defs.xml' ContentType='{STYLES}'/>"),
                "xml",
            )
        } else {
            (String::new(), "xml")
        };
        if let Some(styles) = styles {
            add(
                &format!("story/defs.{suffix}"),
                format!("<styles xmlns='{ns}' xmlns:w='{ns}'>{styles}</styles>"),
            );
        }
        if !links.is_empty() {
            add(
                "story/_rels/main.xml.rels",
                format!(
                    "<Relationships xmlns='{}'>{links}</Relationships>",
                    crate::opc::REL
                ),
            );
        }
        add("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/story/main.xml' ContentType='{}'/>{extra}</Types>",Format::Word.mime()));
        add("_rels/.rels",format!("<Relationships xmlns='{}'><Relationship Id='office' Type='{rel}/officeDocument' Target='story/main.xml'/></Relationships>",crate::opc::REL));
        add(
            "story/main.xml",
            format!("<document xmlns='{ns}' xmlns:w='{ns}'><body>{body}</body></document>"),
        );
        Document::open(zip.finish().unwrap().into_inner())
    }

    fn read(c: Conformance, styles: &str, runs: &str) -> Result<String> {
        visible_text(&mut fixture(c, styles, &format!("<p>{runs}</p>"))?)
    }

    const ST: &str = r#"
        <style w:type="paragraph" w:default="1" w:styleId="Normal"><rPr><vanish/></rPr></style>
        <style w:type="character" w:styleId="Base"><rPr><vanish/></rPr></style>
        <style w:type="character" w:styleId="Hidden" w:default="true"><basedOn w:val="Base"/><rPr><vanish w:val="off"/></rPr></style>
        <style w:type="character" w:styleId="Show"><basedOn w:val="Base"/><rPr><vanish/></rPr></style>"#;

    #[test]
    fn w02_ok_toggle_levels() {
        let defaults = "<docDefaults><rPrDefault><rPr><vanish/></rPr></rPrDefault></docDefaults>";
        let paragraph =
            "<style w:type='paragraph' w:default='1' w:styleId='P'><rPr><vanish/></rPr></style>";
        let parent = "<style w:type='character' w:styleId='A'><rPr><vanish/></rPr></style>";
        let child = |props: &str| {
            format!("<style w:type='character' w:default='1' w:styleId='B'><basedOn w:val='A'/><rPr>{props}</rPr></style>")
        };
        let show = "<r><t>公開</t></r>";
        let hide = "<r><t>HIDDEN_SENTINEL</t></r>";
        for c in [Strict, Transitional] {
            let forced = format!("{defaults}{paragraph}");
            assert_eq!(read(c, &forced, hide).unwrap(), "");
            assert_eq!(
                read(c, &format!("{parent}{}", child("<vanish/>")), hide).unwrap(),
                ""
            );
            assert_eq!(
                read(
                    c,
                    &format!("{parent}{}", child("<vanish w:val='false'/>")),
                    show
                )
                .unwrap(),
                "公開"
            );
            let both=format!("{paragraph}<style w:type='character' w:default='1' w:styleId='C'><rPr><vanish/></rPr></style>");
            assert_eq!(read(c, &both, show).unwrap(), "公開");
            assert_eq!(
                read(c, &format!("{parent}{}", child("")), hide).unwrap(),
                ""
            );
            assert_eq!(
                read(
                    c,
                    &forced,
                    "<r><rPr><vanish w:val='0'/></rPr><t>公開</t></r>"
                )
                .unwrap(),
                "公開"
            );
        }
    }

    #[test]
    fn w02_ok_cached_and_visible_only() {
        let runs = r#"
            <r><t>HIDDEN_SENTINEL</t></r>
            <r><rPr><rStyle w:val="Show"/></rPr><t>公開</t></r>
            <r><rPr><rStyle w:val="Show"/><vanish/></rPr><t>HIDDEN_SENTINEL</t></r>
            <r><rPr><vanish w:val="0"/></rPr><t>・</t></r>
            <r><fldChar w:fldCharType="begin"/><instrText>INSTR_SENTINEL</instrText></r>
            <r><rPr><vanish w:val="false"/></rPr><t>INSTR_SENTINEL</t>
            <fldChar w:fldCharType="begin"/><fldChar w:fldCharType="separate"/>
            <t>INSTR_SENTINEL</t><fldChar w:fldCharType="end"/>
            <fldChar w:fldCharType="separate"/><t>保存結果</t><fldChar w:fldCharType="end"/></r>"#;
        for c in [Strict, Transitional] {
            let text = read(c, ST, runs).unwrap();
            let result = serde_json::json!({"text":text,"diagnostics":[]});
            let json = result.to_string();
            assert!(!json.contains("HIDDEN_SENTINEL") && !json.contains("INSTR_SENTINEL"));
            assert_eq!(result["text"], "公開・保存結果");
            if let Some(dir) = std::env::var_os("MIRUPLEX_PROBE_DIR") {
                let filename = match c {
                    Strict => "word-strict.json",
                    Transitional => "word.json",
                };
                std::fs::write(std::path::PathBuf::from(dir).join(filename), json).unwrap();
            }
        }
    }

    #[test]
    fn w02_reject_cycles_and_invalid_fields() {
        for c in [Strict, Transitional] {
            let cycle = ST.replace("w:val=\"Base\"", "w:val=\"Hidden\"");
            assert_eq!(
                read(c, &cycle, "<r><t>HIDDEN_SENTINEL</t></r>"),
                Err(Error::Cycle)
            );
            for invalid in [
                "<fldChar w:fldCharType='begin'/><t>INSTR_SENTINEL</t>",
                "<fldChar w:fldCharType='end'/>",
                "<fldChar w:fldCharType='separate'/>",
                "<fldChar w:fldCharType='begin'/><fldChar w:fldCharType='separate'/><fldChar w:fldCharType='separate'/><fldChar w:fldCharType='end'/>",
                "<t>HIDDEN_SENTINEL</t><rPr><vanish/></rPr>",
                "<rPr><rStyle w:val='Missing'/></rPr><t>HIDDEN_SENTINEL</t>",
                "<rPr><vanish w:val='maybe'/></rPr><t>HIDDEN_SENTINEL</t>",
            ]{
                let runs=format!("<r><rPr><vanish w:val='0'/></rPr><t>先頭</t></r><r>{invalid}</r>");
                assert!(read(c,ST,&runs).is_err());
            }
        }
    }
    const JOINT_STYLES: &str = r#"
        <style w:type="character" w:styleId="Parent"><rPr><vanish/></rPr></style>
        <style w:type="character" w:styleId="Child"><basedOn w:val="Parent"/></style>"#;

    fn nested(xml: &str) -> String {
        (0..2).fold(xml.to_owned(), |s, _| {
            format!(
            "<sdt><sdtPr><alias w:val='HIDDEN_SENTINEL'/></sdtPr><sdtContent>{s}</sdtContent></sdt>"
        )
        })
    }

    fn story() -> String {
        let paragraph = |label: &str| {
            let first = nested(&format!(
                "<r><rPr><rStyle w:val='Child'/></rPr><t>HIDDEN_SENTINEL</t></r>
                <r><rPr><rStyle w:val='Child'/><vanish w:val='0'/></rPr><t>{label}</t></r>
                <r><rPr><vanish/></rPr><t>HIDDEN_SENTINEL</t></r>
                <r><t>・</t><fldChar w:fldCharType='begin'/></r>"
            ));
            let result = nested(
                "<r><t>INSTR_SENTINEL</t><fldChar w:fldCharType='separate'/><t>保存結果</t></r>",
            );
            nested(&format!("<p>{first}<r><instrText>INSTR_SENTINEL</instrText></r>{result}<r><fldChar w:fldCharType='end'/></r></p>"))
        };
        let row = |v: &str, body: &str, label: &str| {
            let left = nested(&format!(
                "<tc><tcPr><gridSpan w:val='2'/><vMerge w:val='{v}'/></tcPr>{body}</tc>"
            ));
            nested(&format!(
                "<tr>{left}<tc><p><r><t>{label}</t></r></p></tc></tr>"
            ))
        };
        format!("{}<tbl><tblGrid><gridCol/><gridCol/><gridCol/></tblGrid>{}{}</tbl><p><r><t>末尾</t></r></p>",
            paragraph("公開"),row("restart",&paragraph("結合"),"東"),row("continue","<p/>","西"))
    }

    #[test]
    fn nextword_ok_no_styles() {
        let body = story()
            .replace(
                "<r><rPr><rStyle w:val='Child'/></rPr><t>HIDDEN_SENTINEL</t></r>",
                "",
            )
            .replace("<rStyle w:val='Child'/>", "");
        assert!(
            body.contains("<vanish/></rPr><t>HIDDEN_SENTINEL") && body.contains("INSTR_SENTINEL")
        );
        for (c, file) in [
            (Strict, "next-word-strict.json"),
            (Transitional, "next-word.json"),
        ] {
            let text = visible_text(&mut package(c, None, "", &body).unwrap()).unwrap();
            assert_eq!(text, "公開・保存結果結合・保存結果東西末尾");
            if let Some(dir) = std::env::var_os("MIRUPLEX_PROBE_DIR") {
                std::fs::create_dir_all(&dir).unwrap();
                let result = serde_json::json!({"text":text, "diagnostics":[]});
                std::fs::write(std::path::PathBuf::from(dir).join(file), result.to_string())
                    .unwrap();
            }
        }
    }

    #[test]
    fn nextword_ok_merged_paragraph_reset() {
        use crate::ooxml::word::{flow, Block};
        let styles = "<style w:type='paragraph' w:styleId='H'><rPr><vanish/></rPr></style>";
        let body = "<tbl><tblGrid><gridCol/><gridCol/></tblGrid><tr><tc>
            <tcPr><gridSpan w:val='2'/><vMerge w:val='restart'/></tcPr>
            <p><pPr><pStyle w:val='H'/></pPr><r><t>HIDDEN_SENTINEL</t></r></p>
            <p><r><t>次段落</t></r></p></tc></tr>
            <tr><tc><tcPr><gridSpan w:val='2'/><vMerge/></tcPr><p/></tc></tr></tbl>";
        for c in [Strict, Transitional] {
            let blocks = flow(&mut fixture(c, styles, body).unwrap()).unwrap();
            let [Block::Table(rows)] = blocks.as_slice() else {
                panic!("expected table")
            };
            assert_eq!(rows[0][0].paragraphs, ["", "次段落"]);
            assert_eq!(rows[1][0].merge_start, Some(0));
        }
    }

    #[test]
    fn nextword_reject_declaration_without_part_or_relationship() {
        for c in [Strict, Transitional] {
            let body = "<p><r><t>HIDDEN_SENTINEL</t></r></p>";
            let mut doc = package_ext(c, None, "", body, None, true).unwrap();
            assert_eq!(super::super::word::flow(&mut doc), Err(Error::Broken));
            assert_eq!(visible_text(&mut doc), Err(Error::Broken));
        }
    }

    #[test]
    fn nextword_reject_orphan_case_variant() {
        use crate::ooxml::word::flow;
        let styles = "<docDefaults><rPrDefault><rPr><vanish/></rPr></rPrDefault></docDefaults>";
        let body = "<p><r><t>HIDDEN_SENTINEL</t></r></p>";
        let mut failures = Vec::new();
        for c in [Strict, Transitional] {
            for pair in [("sty", "STY"), ("STY", "sty")] {
                let mut doc = package_ext(c, Some(styles), "", body, Some(pair), true).unwrap();
                let blocks = flow(&mut doc);
                let text = visible_text(&mut doc);
                if blocks.is_ok() || text.is_ok() {
                    failures.push((c, pair, blocks.is_ok(), text.is_ok()));
                }
            }
        }
        assert!(failures.is_empty(), "{failures:?}");
    }

    #[test]
    fn ready_emphasis_toggle_hierarchy_and_hidden_text() {
        use crate::ooxml::word::{flow_report, Block};
        let styles = "<style w:type='paragraph' w:styleId='P' w:default='1'><rPr><b/></rPr></style>
            <style w:type='character' w:styleId='A'><rPr><b/><i/></rPr></style>
            <style w:type='character' w:styleId='B'><basedOn w:val='A'/><rPr><b w:val='0'/></rPr></style>";
        let body = "<p><r><t>A</t></r>
            <r><rPr><rStyle w:val='A'/></rPr><t>B</t></r>
            <r><rPr><rStyle w:val='B'/></rPr><t>C</t></r>
            <r><rPr><b/><i/><vanish/></rPr><t>SECRET</t></r>
            <r><rPr><b w:val='0'/></rPr><t>D</t></r></p>";
        for c in [Strict, Transitional] {
            let (blocks, _, records) = flow_report(&mut fixture(c, styles, body).unwrap()).unwrap();
            assert_eq!(blocks, [Block::Paragraph("ABCD".into())]);
            assert_eq!(records[0].marks, [(0, 1, 1), (1, 2, 2), (2, 3, 3)]);
            let defaults = format!(
                "<docDefaults><rPrDefault><rPr><b/></rPr></rPrDefault></docDefaults>{styles}"
            );
            let (_, _, records) = flow_report(&mut fixture(c, &defaults, body).unwrap()).unwrap();
            assert_eq!(records[0].marks, [(0, 1, 1), (1, 3, 3)]);
        }
    }

    #[test]
    fn ready_outline_explicit_inherited_reset_and_invalid() {
        use crate::ooxml::word::flow_report;
        let styles =
            "<docDefaults><pPrDefault><pPr><outlineLvl w:val='8'/></pPr></pPrDefault></docDefaults>
            <style w:type='paragraph' w:styleId='P'><pPr><outlineLvl w:val='0'/></pPr></style>
            <style w:type='paragraph' w:styleId='C'><basedOn w:val='P'/></style>";
        let body = "<p><r><t>A</t></r></p>
            <p><pPr><pStyle w:val='C'/></pPr><r><t>B</t></r></p>
            <p><pPr><pStyle w:val='C'/><outlineLvl w:val='2'/></pPr><r><t>C</t></r></p>
            <p><pPr><pStyle w:val='C'/><outlineLvl w:val='9'/></pPr><r><t>D</t></r></p>";
        for c in [Strict, Transitional] {
            let (_, _, records) = flow_report(&mut fixture(c, styles, body).unwrap()).unwrap();
            assert_eq!(
                records.iter().map(|r| r.outline).collect::<Vec<_>>(),
                [Some(8), Some(0), Some(2), None]
            );
            let (_, _, records) = flow_report(
                &mut fixture(
                    c,
                    "",
                    "<p><pPr><pStyle w:val='Heading1'/></pPr><r><t>A</t></r></p>",
                )
                .unwrap(),
            )
            .unwrap();
            assert_eq!(records[0].outline, None);
            for bad in [
                "<outlineLvl w:val='10'/>",
                "<outlineLvl/>",
                "<outlineLvl w:val='1'/><outlineLvl w:val='2'/>",
            ] {
                assert!(read(c, styles, &format!("<pPr>{bad}</pPr>")).is_err());
                assert!(read(c, &styles.replace("<outlineLvl w:val='0'/>", bad), "").is_err());
            }
            assert!(read(c, styles, "<r><rPr><b/><b/></rPr></r>").is_err());
        }
    }

    #[test]
    fn ready_style_missing_paragraph_and_defaults() {
        let missing = "<pPr><pStyle w:val='Missing'/></pPr>";
        let defaults = "<docDefaults><rPrDefault><rPr><vanish/></rPr></rPrDefault></docDefaults>";
        let hidden =
            "<style w:type='paragraph' w:default='1' w:styleId='P'><rPr><vanish/></rPr></style>";
        for c in [Strict, Transitional] {
            let run = format!("{missing}<r><rPr><b/><i/></rPr><t>Title</t></r>");
            let body = format!("<p>{missing}</p><p>{run}</p>");
            assert_eq!(
                visible_text(&mut package(c, None, "", &body).unwrap()).unwrap(),
                "Title"
            );
            assert_eq!(read(c, defaults, &run).unwrap(), "");
            assert!(read(c, hidden, &run).is_err());
            for ty in ["character", "table", "numbering"] {
                assert!(read(
                    c,
                    &format!("<style w:type='{ty}' w:styleId='Missing'/>"),
                    &run
                )
                .is_err());
            }
        }
    }

    #[test]
    fn ready_style_unused_caps_and_active_rejection() {
        let styles = "<style w:type='paragraph' w:styleId='P'><rPr><caps/></rPr></style>
                    <style w:type='paragraph' w:styleId='C'><basedOn w:val='P'/></style>";
        for c in [Strict, Transitional] {
            let run = "<r><t>abc</t></r>";
            assert_eq!(read(c, styles, run).unwrap(), "abc");
            for key in ["P", "C"] {
                assert!(read(
                    c,
                    styles,
                    &format!("<pPr><pStyle w:val='{key}'/></pPr>{run}")
                )
                .is_err());
            }
            assert!(read(
                c,
                &styles.replacen("w:styleId", "w:default='1' w:styleId", 1),
                run
            )
            .is_err());
            assert!(read(c, &styles.replace("<caps/>", "<caps><vanish/></caps>"), run).is_err());
        }
    }

    #[test]
    fn ready_style_caps_off_preserves_independent_vanish() {
        for c in [Strict, Transitional] {
            for (kind, run) in [
                (
                    "paragraph",
                    "<pPr><pStyle w:val='C'/></pPr><r><t>abc</t></r>",
                ),
                (
                    "character",
                    "<r><rPr><rStyle w:val='C'/></rPr><t>abc</t></r>",
                ),
            ] {
                let styles = format!("<style w:type='{kind}' w:styleId='P'><rPr><caps/></rPr></style>
                    <style w:type='{kind}' w:styleId='C'><basedOn w:val='P'/><rPr><caps w:val='0'/></rPr></style>");
                assert_eq!(read(c, &styles, run).unwrap(), "abc");
                let hidden = styles.replace("<caps/>", "<caps/><vanish/>");
                assert_eq!(read(c, &hidden, run).unwrap(), "");
                let inherited = styles.replace("<caps w:val='0'/>", "");
                assert_eq!(read(c, &inherited, run), Err(Error::Unsupported));
                let cycle = styles.replace("<rPr><caps/>", "<basedOn w:val='C'/><rPr><caps/>");
                assert_eq!(read(c, &cycle, run), Err(Error::Cycle));
            }
        }
    }

    #[test]
    fn ready_style_table_reference_and_visibility() {
        let styles = "<style w:type='table' w:styleId='Base'><tblStylePr><rPr><b/></rPr></tblStylePr></style>
            <style w:type='table' w:styleId='Table'><basedOn w:val='Base'/></style>
            <style w:type='paragraph' w:styleId='P'><rPr><vanish/></rPr></style>";
        let body = "<tbl><tblPr><tblStyle w:val='Table'/></tblPr><tblGrid><gridCol/></tblGrid>
            <tr><tc><p><pPr><pStyle w:val='P'/><cnfStyle/></pPr>
            <r><rPr><b/><lang/><noProof/></rPr><t>SECRET</t></r>
            <r><rPr><i/><vanish w:val='false'/></rPr><t>Visible</t></r></p></tc></tr></tbl>";
        for c in [Strict, Transitional] {
            let check = |s: &str, b: &str| visible_text(&mut fixture(c, s, b).unwrap());
            assert_eq!(check(styles, body).unwrap(), "Visible");
            for bad in [
                styles.replace("<b/>", "<vanish/>"),
                styles.replace("val='Base'", "val='Missing'"),
                styles.replace("val='Base'", "val='P'"),
            ] {
                assert!(check(&bad, body).is_err());
            }
            assert!(check(styles, &body.replace("val='Table'", "val='P'")).is_err());
        }
    }

    #[test]
    fn ready_style_table_and_visible_breaks() {
        let styles="<style w:type='table' w:styleId='T'><pPr><ind/></pPr>
            <tblStylePr><trPr><tblHeader/></trPr><tcPr><tcBorders><tl2br/><tr2bl/></tcBorders></tcPr>
            <pPr><wordWrap/><ind/><jc w:val='left'/></pPr></tblStylePr></style>";
        let runs = "<pPr><cnfStyle/><rPr><rFonts/></rPr></pPr>
            <r><rPr><noProof/><lang/><rFonts/></rPr><t>A</t><br/><tab/></r>
            <r><rPr><rFonts/><vanish/></rPr><br/><tab/><t>SECRET</t></r>
            <r><fldChar w:fldCharType='begin'/><br/><tab/><fldChar w:fldCharType='end'/><t>B</t></r>";
        for c in [Strict, Transitional] {
            assert_eq!(read(c, styles, runs).unwrap(), "A\n\tB");
            for bad in [
                "<vanish/>",
                "<webHidden/>",
                "<unknown/>",
                "<rStyle w:val='Missing'/>",
            ] {
                assert!(read(c, &styles.replace("<tblHeader/>", bad), runs).is_err());
                assert!(read(
                    c,
                    styles,
                    &runs.replace("<rFonts/>", &format!("<rFonts>{bad}</rFonts>"))
                )
                .is_err());
            }
            assert_eq!(
                read(c, styles, &runs.replace("<br/>", "<br w:type='page'/>")).unwrap(),
                "A\tB"
            );
            assert!(read(c, styles, &runs.replace("<br/>", "<br w:type='column'/>")).is_err());
            assert!(read(
                c,
                styles,
                &runs.replace("<rFonts/>", "<rFonts w:unknown='1'/>")
            )
            .is_err());
        }
    }

    #[test]
    fn nextword_reject_missing_style_and_invalid_dependencies() {
        for c in [Strict, Transitional] {
            let prefix = "<p><r><t>先頭</t></r></p>";
            for bad in [
                "<p><r><rPr><rStyle w:val='Missing'/></rPr></r></p>",
                "<p><r><rPr><rStyle w:val='Missing'/><vanish w:val='0'/></rPr><t>HIDDEN_SENTINEL</t></r></p>",
                "<p><r><fldChar w:fldCharType='begin'/><instrText>INSTR_SENTINEL</instrText></r></p>",
            ] {
                let mut doc = package(c, None, "", &format!("{prefix}{bad}")).unwrap();
                assert_eq!(visible_text(&mut doc), Err(Error::Broken));
            }
            let rel = c.relationships();
            let link = format!("<Relationship Id='a' Type='{rel}/styles' Target='defs.xml'/>");
            let duplicate = format!("{link}{}", link.replace("Id='a'", "Id='b'"));
            let external = format!("<Relationship Id='b' Type='{rel}/styles' TargetMode='External' Target='https://example.invalid/defs.xml'/>");
            for (styles, links) in [
                (Some(""), ""),
                (None, link.as_str()),
                (Some(""), duplicate.as_str()),
                (None, external.as_str()),
                (Some("<style>"), link.as_str()),
                (Some("<style w:type='character' w:styleId='A'><basedOn w:val='Missing'/></style>"), link.as_str()),
            ] {
                assert!(package(c, styles, links, prefix).and_then(|mut doc| visible_text(&mut doc)).is_err());
            }
        }
    }

    #[test]
    fn jointword_ok_visible_controls_and_merged_cells() {
        use crate::ooxml::word::{flow, Block};
        use serde_json::{json, Value};
        for (c, file) in [
            (Strict, "joint-word-strict.json"),
            (Transitional, "joint-word.json"),
        ] {
            let blocks = flow(&mut fixture(c, JOINT_STYLES, &story()).unwrap()).unwrap();
            let data:Vec<Value>=blocks.iter().map(|b|match b{
                Block::Paragraph(text)=>json!({"paragraph":text}),
                Block::Table(rows)=>{
                    let grid:Vec<Vec<Value>>=rows.iter().map(|row|row.iter().map(|cell|json!({
                        "column":cell.column,"span":cell.span,"merge_start":cell.merge_start,"paragraphs":cell.paragraphs
                    })).collect()).collect();
                    json!({"rows":grid})
                }
            }).collect();
            let result = json!({"blocks":data,"diagnostics":[]});
            let encoded = result.to_string();
            assert!(!encoded.contains("HIDDEN_SENTINEL") && !encoded.contains("INSTR_SENTINEL"));
            assert_eq!(
                result["blocks"],
                json!([
                    {"paragraph":"公開・保存結果"},
                    {"rows":[
                        [{"column":0,"span":2,"merge_start":0,"paragraphs":["結合・保存結果"]},
                         {"column":2,"span":1,"merge_start":null,"paragraphs":["東"]}],
                        [{"column":0,"span":2,"merge_start":0,"paragraphs":[""]},
                         {"column":2,"span":1,"merge_start":null,"paragraphs":["西"]}]
                    ]},
                    {"paragraph":"末尾"}
                ])
            );
            if let Some(dir) = std::env::var_os("MIRUPLEX_PROBE_DIR") {
                std::fs::create_dir_all(&dir).unwrap();
                std::fs::write(std::path::PathBuf::from(dir).join(file), encoded).unwrap();
            }
        }
    }

    #[test]
    fn jointword_reject_visible_bytes_over_story_limit() {
        const LIMIT: usize = 1 << 20;
        // Neither the paragraph nor the merged cell alone reaches the byte limit.
        let first = "あ".repeat(LIMIT / 6);
        let rest = "x".repeat(LIMIT - first.len());
        let paragraph = nested(&format!("<p><r><t>{first}</t></r></p>"));
        for c in [Strict, Transitional] {
            for extra in ["", "y"] {
                let cell = nested(&format!(
                    "<tc><tcPr><gridSpan w:val='2'/></tcPr><p>
                     <r><rPr><rStyle w:val='Child'/></rPr><t>HIDDEN_SENTINEL</t></r>
                     <r><t>{rest}{extra}</t></r></p></tc>"
                ));
                let body = format!(
                    "{paragraph}<tbl><tblGrid><gridCol/><gridCol/></tblGrid><tr>{cell}</tr></tbl>"
                );
                let mut doc = fixture(c, JOINT_STYLES, &body).unwrap();
                let result = visible_text(&mut doc);
                if extra.is_empty() {
                    let text = result.unwrap();
                    assert_eq!(text.len(), LIMIT);
                    assert!(text.starts_with(&first) && text.ends_with(&rest));
                } else {
                    assert!(matches!(result, Err(Error::Limit)));
                }
            }
        }
    }

    #[test]
    fn jointword_reject_invalid_cell_after_valid_prefix() {
        use crate::ooxml::word::flow;
        for c in [Strict, Transitional] {
            let body = story();
            let (prefix, table) = body.split_once("<tbl>").unwrap();
            for broken in [
                table.replacen("<fldChar w:fldCharType='end'/>", "", 1),
                table.replacen("w:val='Child'", "w:val='Missing'", 1),
                table.replacen("<sdtContent>", "<sdtContent/><sdtContent>", 1),
                table.replace("<vMerge w:val='restart'/>", ""),
                table.replacen("<t>結合</t>", "<t>結合</t><rPr><vanish/></rPr>", 1),
            ] {
                let mut doc = fixture(c, JOINT_STYLES, &format!("{prefix}<tbl>{broken}")).unwrap();
                assert!(flow(&mut doc).is_err());
            }
            let cycle = JOINT_STYLES.replace("w:val=\"Parent\"", "w:val=\"Child\"");
            assert_eq!(
                flow(&mut fixture(c, &cycle, &body).unwrap()),
                Err(Error::Cycle)
            );
        }
    }

    const HIDE_STYLE: &str = "<style w:type='character' w:styleId='Hide'>
        <name w:val='Metadata'/><rPr><vanish/></rPr></style>";
    const DELETED_ROW: &str = "<tr><trPr><del w:id='1' w:author='A'/></trPr>
        <tc><p><r><t>DELETED</t></r></p></tc></tr>";

    #[test]
    fn wordflow_ok_named_style_and_revisions() {
        use crate::ooxml::word::{flow, Block};
        let styled =
            "<p><r><t>公開</t></r><r><rPr><rStyle w:val='Hide'/></rPr><t>非表示</t></r></p>";
        let revised =
            "<p><r><t>期限</t></r><del w:id='1' w:author='A'><r><delText>昨日</delText></r></del>
            <ins w:id='2' w:author='B'><r><t>明日</t></r></ins></p>";
        let inserted = "<p><ins w:id='3' w:author='A'>
            <r><rPr><rStyle w:val='Hide'/></rPr><t>非表示</t></r>
            <r><rPr><vanish/></rPr><t>非表示</t></r><r><t>公開</t></r></ins></p>";
        for c in [Strict, Transitional] {
            for (body, expected) in [(styled, "公開"), (revised, "期限明日"), (inserted, "公開")]
            {
                let mut doc = if body == revised {
                    package(c, None, "", body)
                } else {
                    fixture(c, HIDE_STYLE, body)
                }
                .unwrap();
                assert_eq!(flow(&mut doc).unwrap(), [Block::Paragraph(expected.into())]);
                assert_eq!(visible_text(&mut doc).unwrap(), expected);
            }
        }
    }

    #[test]
    fn wordflow_ok_final_rows_without_grid() {
        use crate::ooxml::word::{flow, Block, Cell};
        for c in [Strict, Transitional] {
            for grid in ["", "<tblGrid><gridCol/></tblGrid>"] {
                let body = format!(
                    "<tbl>{grid}{DELETED_ROW}<tr><tc><p><r><t>公開</t></r></p></tc></tr></tbl>"
                );
                let mut doc = package(c, None, "", &body).unwrap();
                assert_eq!(
                    flow(&mut doc).unwrap(),
                    [Block::Table(vec![vec![Cell {
                        column: 0,
                        span: 1,
                        merge_start: None,
                        paragraphs: vec!["公開".into()]
                    }]])]
                );
                assert_eq!(visible_text(&mut doc).unwrap(), "公開");
            }
            let body = format!("<tbl>{DELETED_ROW}</tbl>");
            let mut doc = package(c, None, "", &body).unwrap();
            assert!(flow(&mut doc).unwrap().is_empty());
            assert_eq!(visible_text(&mut doc).unwrap(), "");
        }
    }

    #[test]
    fn interop_docx_layout_and_unsupported_style_boundaries() {
        let styles = "<docDefaults><rPrDefault><rPr><lang w:val='ja-JP'/></rPr></rPrDefault>
              <pPrDefault><pPr><spacing/></pPr></pPrDefault></docDefaults>
              <latentStyles><lsdException/></latentStyles>
              <style w:type='paragraph' w:styleId='Normal' w:default='1'><qFormat/></style>
              <style w:type='character' w:styleId='H'><rPr><b/><vanish/></rPr></style>
              <style w:type='table' w:styleId='T'><tblStylePr><rPr><b/></rPr></tblStylePr></style>";
        let body = "<p><r><t>本文</t></r><r><rPr><rStyle w:val='H'/></rPr><t>SECRET</t></r></p>
              <tbl><tblPr><tblW/><tblLook/></tblPr><tblGrid><gridCol/></tblGrid>
              <tr><tc><tcPr><tcW/></tcPr><p><r><t>72</t></r></p></tc></tr></tbl>
              <sectPr><pgSz/><pgMar/><cols/><docGrid/></sectPr>";
        for c in [Strict, Transitional] {
            let check =
                |styles: &str, body: &str| visible_text(&mut fixture(c, styles, body).unwrap());
            assert_eq!(check(styles, body).unwrap(), "本文72");
            for bad in [
                styles.replace("<b/>", "<vanish/>"),
                styles.replace("<tblStylePr>", "<basedOn w:val='T'/><tblStylePr>"),
                styles.replace("<qFormat/>", "<qFormat><vanish/></qFormat>"),
                styles.replace("<spacing/>", "<unknown/>"),
            ] {
                assert!(check(&bad, body).is_err());
            }
            for bad in [
                body.replace("<pgSz/>", "<footerReference/>"),
                body.replace("<tblW/>", "<tblStyle w:val='Missing'/>"),
                body.replace("<tcW/>", "<tcW><vanish/></tcW>"),
                body.replace("<cols/>", "<drawing/>"),
            ] {
                assert!(check(styles, &bad).is_err());
            }
        }
    }

    #[test]
    fn wordflow_reject_invalid_metadata_and_ambiguous_revisions() {
        use crate::ooxml::word::flow;
        for c in [Strict, Transitional] {
            for body in [
                "<p><ins w:id='1'><r><t>secret</t></r></ins></p>",
                "<p><del w:id='1' w:author='A'><r><t>secret</t></r></del></p>",
                "<p><ins w:id='1' w:author='A'><r><fldChar w:fldCharType='begin'/></r></ins></p>",
                "<p><delText>secret</delText></p>",
                "<tbl><tr><tc><p/></tc><trPr><del w:id='1' w:author='A'/></trPr></tr></tbl>",
                "<tbl><tr><tc><p/></tc></tr><tr><tc><p/></tc><tc><p/></tc></tr></tbl>",
                "<tbl><tr><tc><tbl><tr><tc><p/></tc></tr></tbl></tc></tr></tbl>",
                &format!("<tbl><tblGrid><gridCol/></tblGrid>{DELETED_ROW}<tr><tc><tcPr><vMerge w:val='restart'/></tcPr><p/></tc></tr></tbl>"),
            ]{
                let mut doc=package(c,None,"",&format!("<p><r><t>prefix</t></r></p>{body}")).unwrap();
                assert!(flow(&mut doc).is_err());
                assert!(visible_text(&mut doc).is_err());
            }
            for bad in [
                "<name/>",
                "<name w:val='X'/><name w:val='Y'/>",
                "<name w:val='X'><vanish/></name>",
            ] {
                let styles = HIDE_STYLE.replace("<name w:val='Metadata'/>", bad);
                let mut doc = fixture(c, &styles, "<p/>").unwrap();
                assert!(flow(&mut doc).is_err());
                assert!(visible_text(&mut doc).is_err());
            }
        }
    }
}
