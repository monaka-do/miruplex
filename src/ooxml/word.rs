//! W01 + W02: build a single Flow, filtering before any run enters a block.
//! Final view supports simple run insertions/deletions and deleted table rows.
#[cfg(any(feature = "ooxml-prototype", test))]
pub(super) mod media;
pub(super) mod paint;
mod stories;
use super::visibility::{InlineTag, Visibility};
use super::{
    mce::CheckedXml, Attr, Conformance, Document, Error, Event, Format, Name, Result, Target,
};
use std::collections::BTreeSet;

#[derive(Debug, PartialEq, Eq)]
pub enum Block {
    Paragraph(String),
    Table(Vec<Vec<Cell>>),
}

#[derive(Debug, PartialEq, Eq)]
pub struct Cell {
    pub column: usize,
    pub span: usize,
    /// Zero-based starting row of a vertical merge, including its restart.
    pub merge_start: Option<usize>,
    pub paragraphs: Vec<String>,
}

#[derive(Clone, Copy)]
enum Context {
    Block,
    Row,
    Cell,
    Inline,
}

enum Frame {
    Document,
    Content(Context),
    Control(Context, u8),
    Metadata,
    Grid,
    Section,
    TableProperties,
    Properties,
    RowProperties,
    Drawing,
    Part(InlineTag),
    Leaf,
}

const MAX_COLUMNS: usize = 100;
const MAX_GRID_AREA: usize = 10_000;

#[derive(Default)]
struct Table {
    active: bool,
    table_properties: bool,
    paint: paint::TablePaint,
    first_style: usize,
    look: Option<u16>,
    style: bool,
    caption: bool,
    row_condition: bool,
    cell_condition: bool,
    omitted: bool,
    row_properties: bool,
    header: Option<bool>,
    header_rows: usize,
    deleted: bool,
    saw_deleted: bool,
    vertical: bool,
    has_grid: bool,
    width: usize,
    expanded: usize,
    plain_width: usize,
    rows: Vec<Vec<Cell>>,
    row: Vec<Cell>,
    paragraphs: Vec<String>,
    properties: bool,
    span: Option<usize>,
    restart: Option<bool>,
}

impl Table {
    fn close_cell(&mut self) -> Result<()> {
        let column = self.row.last().map_or(0, |c| c.column + c.span);
        let span = self.span.take().unwrap_or(1);
        // Bound the entire range before adding an untrusted span to its offset.
        if span > MAX_COLUMNS.saturating_sub(column) {
            return Err(Error::Limit);
        }
        if span == 0 || self.paragraphs.is_empty() {
            return Err(Error::Broken);
        }
        let merge_start = match self.restart.take() {
            None => None,
            Some(true) => Some(self.rows.len()),
            Some(false) => {
                // A continuation must cover precisely the same grid columns.
                if self.paragraphs.iter().any(|p| !p.is_empty()) {
                    return Err(Error::Unsupported);
                }
                let prev = self.rows.last().ok_or(Error::Broken)?;
                let i = prev
                    .binary_search_by_key(&column, |c| c.column)
                    .map_err(|_| Error::Broken)?;
                if prev[i].span != span || prev[i].merge_start.is_none() {
                    return Err(Error::Broken);
                }
                prev[i].merge_start
            }
        };
        self.row.push(Cell {
            column,
            span,
            merge_start,
            paragraphs: std::mem::take(&mut self.paragraphs),
        });
        self.properties = false;
        self.cell_condition = false;
        Ok(())
    }

    fn close_row(&mut self) -> Result<()> {
        let last = self.row.last().ok_or(Error::Broken)?;
        let end = last.column + last.span;
        if !self.has_grid && self.width == 0 {
            // The existing no-grid subset supports only rectangular unmerged rows.
            self.width = end;
        }
        if end < self.width {
            // No gridBefore/gridAfter support. Do not repair short source rows.
            return Err(Error::Broken);
        }
        // §17.4.17. A merged cell can also move subsequent cells past the
        // declared grid. Only visible rows can add columns to the final view.
        // Wait until table end to check ordinary rows against the shared width.
        if self.width == 0 || self.row.iter().any(|c| c.span > 1) {
            if !self.deleted {
                self.expanded = self.expanded.max(end);
            }
        } else {
            // Deleted ordinary rows must fit too, even when the visible span
            // that establishes their width appears later in the source.
            self.plain_width = self.plain_width.max(end);
        }
        let header = self.header.take().unwrap_or(false);
        if self.deleted {
            self.row.clear();
        } else {
            // §17.4.49 applies to the contiguous prefix of visible rows only.
            if header && self.rows.len() == self.header_rows {
                self.header_rows += 1;
            }
            self.rows.push(std::mem::take(&mut self.row));
        }
        self.deleted = false;
        self.row_properties = false;
        self.row_condition = false;
        Ok(())
    }

    fn finish_grid(&mut self, remaining: &mut usize) -> Result<()> {
        let width = self.width.max(self.expanded);
        if self.plain_width > width {
            return Err(Error::Broken);
        }
        let area = width.checked_mul(self.rows.len()).ok_or(Error::Limit)?;
        *remaining = remaining.checked_sub(area).ok_or(Error::Limit)?;
        for row in &mut self.rows {
            let last = row.last().ok_or(Error::Broken)?;
            let end = last.column + last.span;
            // The rectangular preview needs empty slots in the *added* columns.
            // These carry no paragraphs or style records and cannot contribute
            // to a vertical merge, already validated on the real cells above.
            row.extend((end..width).map(|column| Cell {
                column,
                span: 1,
                merge_start: None,
                paragraphs: Vec::new(),
            }));
        }
        Ok(())
    }
}

/// One record per emitted paragraph, including empty vertical continuations.
#[derive(Debug, Default, PartialEq, Eq)]
pub(super) struct ParagraphStyle {
    pub(super) outline: Option<u8>,
    pub(super) paragraph: Option<paint::Paragraph>,
    // Only the first paragraph of the table carries table-level hints.
    pub(super) table: Option<paint::TablePaint>,
    pub(super) colors: Vec<(usize, usize, paint::Paint)>,
    // (byte offset, media pool index, width and height in EMUs)
    pub(super) pictures: Vec<(usize, usize, u32, u32)>,
    /// Half-open UTF-8 byte ranges in the final text, with bold/italic flags.
    pub(super) marks: Vec<(usize, usize, u8)>,
}

impl ParagraphStyle {
    fn paint(&mut self, start: usize, end: usize, paint: paint::Paint) {
        if start == end || paint.values() == (None, None, false) {
            return;
        }
        if let Some((_, previous, same)) = self.colors.last_mut() {
            if *previous == start && *same == paint {
                *previous = end;
                return;
            }
        }
        self.colors.push((start, end, paint));
    }

    fn mark(&mut self, start: usize, end: usize, flags: u8) {
        if start == end || flags == 0 {
            return;
        }
        if let Some((_, previous, same)) = self.marks.last_mut() {
            if *previous == start && *same == flags {
                *previous = end;
                return;
            }
        }
        self.marks.push((start, end, flags));
    }
}

pub(super) type Report = (Vec<Block>, Vec<(usize, &'static str)>, Vec<ParagraphStyle>);
const HEADER: &str = "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml";
const FOOTER: &str = "application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml";
const DPI: &str = "http://schemas.microsoft.com/office/drawing/2010/main";

fn picture_uris(class: Conformance) -> [&'static str; 3] {
    match class {
        Conformance::Strict => [
            "http://purl.oclc.org/ooxml/drawingml/wordprocessingDrawing",
            "http://purl.oclc.org/ooxml/drawingml/main",
            "http://purl.oclc.org/ooxml/drawingml/picture",
        ],
        Conformance::Transitional => [
            "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
            "http://schemas.openxmlformats.org/drawingml/2006/main",
            "http://schemas.openxmlformats.org/drawingml/2006/picture",
        ],
    }
}

fn attribute<'a>(attrs: &[Attr<'a>], uri: &str, key: &str) -> Result<&'a str> {
    attrs
        .iter()
        .find(|a| a.name.uri == uri && a.name.local == key)
        .map(|a| a.value)
        .filter(|s| !s.is_empty())
        .ok_or(Error::Broken)
}

#[derive(Default)]
struct Omissions {
    notes: BTreeSet<(usize, &'static str)>,
    links: BTreeSet<(&'static str, String)>,
}
impl Omissions {
    fn note(&mut self, index: usize, kind: &'static str) -> Result<()> {
        self.notes.insert((index, kind));
        if self.notes.len() > 512 {
            return Err(Error::Limit);
        }
        Ok(())
    }

    fn link(&mut self, kind: &'static str, id: &str) -> Result<()> {
        if id.len() > 256 {
            return Err(Error::Limit);
        }
        self.links.insert((kind, id.into()));
        if self.links.len() > 512 {
            return Err(Error::Limit);
        }
        Ok(())
    }

    // Even hidden pictures and unselected references must be internal.
    fn check(&self, doc: &mut Document, main: &super::Part) -> Result<()> {
        for (kind, id) in &self.links {
            let target = if *kind == "header" {
                doc.resolve(main, id, kind, HEADER)?
            } else if *kind == "footer" {
                doc.resolve(main, id, kind, FOOTER)?
            } else {
                match doc.resolve(main, id, kind, "image/png") {
                    Err(Error::Broken) => doc.resolve(main, id, kind, "image/jpeg")?,
                    result => result?,
                }
            };
            if target == Target::External {
                return Err(Error::Unsupported);
            }
        }
        Ok(())
    }
}

// §20.4.2.3, §20.4.2.8 and §20.2.2.5. Recognize a single picture by its
// namespace-qualified ancestry. No descendant is interpreted as story text.
#[derive(Default)]
struct Picture {
    path: Vec<String>,
    seen: BTreeSet<String>,
    visible: bool,
    embed: String,
    extent: Option<(u32, u32)>,
    omit: bool,
    anchor: bool,
}

impl Picture {
    fn start(
        &mut self,
        name: Name,
        attrs: &[Attr],
        class: Conformance,
        omissions: &mut Omissions,
    ) -> Result<()> {
        let [wp, a, pic] = picture_uris(class);
        let rel = class.relationships();
        let parent = self.path.last().map(String::as_str).unwrap_or("drawing");
        if parent == "drawing" && !self.seen.is_empty() {
            return Err(Error::Broken);
        }
        let expected = match (parent, name.local) {
            ("drawing", "anchor") => {
                self.anchor = true;
                wp
            }
            (
                "anchor",
                "simplePos" | "positionH" | "positionV" | "wrapNone" | "wrapSquare"
                | "wrapTopAndBottom",
            )
            | ("positionH" | "positionV", "posOffset" | "align")
            | ("drawing", "inline")
            | ("inline" | "anchor", "extent" | "effectExtent" | "docPr" | "cNvGraphicFramePr") => {
                wp
            }
            ("cNvGraphicFramePr", "graphicFrameLocks") | ("inline" | "anchor", "graphic") => a,
            ("graphic", "graphicData") if attribute(attrs, "", "uri")? == pic => a,
            ("graphicData", "pic")
            | ("pic", "nvPicPr" | "blipFill" | "spPr")
            | ("nvPicPr", "cNvPr" | "cNvPicPr") => pic,
            ("blipFill", "blip") => {
                let id = attribute(attrs, rel, "embed")?;
                omissions.link("image", id)?;
                self.embed = id.to_owned();
                a
            }
            ("cNvPicPr", "picLocks")
            | ("blipFill", "srcRect" | "stretch")
            | ("stretch", "fillRect")
            | ("blip", "extLst")
            | ("extLst", "ext")
            | ("spPr", "xfrm" | "prstGeom")
            | ("xfrm", "off" | "ext")
            | ("prstGeom", "avLst") => a,
            ("ext", "useLocalDpi") if self.path.iter().any(|s| s == "extLst") => DPI,
            _ => return Err(Error::Unsupported),
        };
        if name.uri != expected
            || attrs
                .iter()
                .any(|v| v.name.uri == rel && !(name.local == "blip" && v.name.local == "embed"))
        {
            return Err(Error::Unsupported);
        }
        if !self.seen.insert(format!("{parent}/{}", name.local)) {
            return Err(Error::Broken);
        }
        if matches!(name.local, "docPr" | "cNvPr" | "anchor")
            && attrs
                .iter()
                .any(|a| a.name.local == "hidden" && !matches!(a.value, "0" | "false"))
        {
            self.visible = false;
        }
        if name.local == "extent" {
            let measure = |key| -> Result<u32> {
                attribute(attrs, "", key)?
                    .parse()
                    .map_err(|_| Error::Broken)
            };
            self.extent = Some((measure("cx")?, measure("cy")?));
        }
        // Do not reveal cropped-away pixels or render a transformed image as-is.
        if matches!(name.local, "srcRect" | "fillRect") && attrs.iter().any(|a| a.value != "0")
            || name.local == "xfrm" && attrs.iter().any(|a| !matches!(a.value, "0" | "false"))
            || name.local == "prstGeom" && attribute(attrs, "", "prst")? != "rect"
        {
            self.omit = true;
        }
        self.path.push(name.local.to_owned());
        Ok(())
    }
}

/// Apply visibility checks even when the document has no styles part.
pub fn flow(doc: &mut Document) -> Result<Vec<Block>> {
    Ok(flow_report(doc)?.0)
}

pub(super) fn flow_report(doc: &mut Document) -> Result<Report> {
    let mut remaining = MAX_GRID_AREA;
    let parsed = main_story(doc, &mut remaining)?;
    Ok((
        parsed.blocks,
        parsed.omissions.notes.into_iter().collect(),
        parsed.styles,
    ))
}

// Sparse (block index, count) pairs for the preview. Preserve the existing
// Block and flow_report APIs for readers that only need text and formatting.
pub(super) type Headers = Vec<(usize, usize)>;

struct Parsed {
    blocks: Vec<Block>,
    omissions: Omissions,
    styles: Vec<ParagraphStyle>,
    headers: Headers,
    plan: stories::Plan,
    pictures: Vec<String>,
}

pub(super) use stories::page_flow;

fn main_story(doc: &mut Document, remaining: &mut usize) -> Result<Parsed> {
    if doc.format() != Format::Word {
        return Err(Error::Unsupported);
    }
    let visibility = Visibility::load(doc)?;
    let parsed = parse(
        doc.main_xml(),
        doc.conformance(),
        visibility,
        None,
        remaining,
    )?;
    parsed.omissions.check(doc, &doc.main().clone())?;
    Ok(parsed)
}

fn parse(
    xml: &str,
    class: Conformance,
    mut visibility: Visibility,
    root: Option<&str>,
    remaining: &mut usize,
) -> Result<Parsed> {
    let mut headers = Headers::new();
    let mut plan = stories::Plan::default();
    let mut pictures = Vec::new();
    let mut split = false;
    let mut seen_break_before = false;
    let mut end_section = false;
    let mut omissions = Omissions::default();
    let mut picture = Picture::default();

    let mut run_format = false;
    let mut styles = Vec::new();
    let mut style = ParagraphStyle::default();
    use Context::*;
    use Frame::*;
    let ns = Format::Word.namespace(class);
    let mut stack = Vec::new();
    let mut blocks = Vec::new();
    let mut table = Table::default();
    let mut text = String::new();
    let mut body = false;
    let mut section = false;
    let mut count = 0;
    let [wp, a, pic] = picture_uris(class);
    let checked = CheckedXml::parse(xml)?;
    let extra = [class.relationships(), wp, a, pic, DPI];
    // Recognizing a picture solely for omission does not confer support for
    // arbitrary feature-gated branches in these namespaces.
    const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
    for n in checked
        .root()
        .descendants()
        .filter(roxmltree::Node::is_element)
    {
        let requires = if n.has_tag_name((MC, "Choice")) {
            n.attribute("Requires")
        } else {
            None
        };
        for list in [
            requires,
            n.attribute((MC, "MustUnderstand")),
            n.attribute((MC, "Ignorable")),
            n.attribute((MC, "ProcessContent")),
        ]
        .into_iter()
        .flatten()
        {
            if list.len() > 4096 {
                return Err(Error::Limit);
            }
            if list.split_ascii_whitespace().any(|prefix| {
                n.lookup_namespace_uri(prefix.split(':').next())
                    .is_some_and(|uri| extra.contains(&uri))
            }) {
                return Err(Error::Unsupported);
            }
        }
    }
    checked.walk(&[ns, class.relationships(), wp, a, pic, DPI], |event| {
        match event {
            Event::Start { name, attrs, .. } => {
                count += 1;
                if count > 100_000 {
                    return Err(Error::Limit);
                }
                if matches!(stack.last(), Some(Drawing)) {
                    picture.start(name, &attrs, class, &mut omissions)?;
                    stack.push(Drawing);
                    return Ok(());
                }
                if name.uri != ns
                    || attrs.iter().any(|v| {
                        extra.contains(&v.name.uri)
                            && !(matches!(name.local, "headerReference" | "footerReference")
                                && v.name.uri == class.relationships()
                                && v.name.local == "id")
                    })
                {
                    return Err(Error::Unsupported);
                }
                let val = || {
                    attrs
                        .iter()
                        .find(|a| a.name.uri == ns && a.name.local == "val")
                        .map(|a| a.value)
                };
                // sdtContent restores the item context, never its container's properties.
                if matches!(name.local, "tblGrid" | "tblPr" | "tcPr" | "trPr")
                    && matches!(stack.as_slice(), [.., Control(..), Content(_)])
                {
                    return Err(Error::Broken);
                }
                let in_body = stack.len() == 2;
                let body_ppr = stack.len() == 4;
                let frame = match (stack.last_mut(), name.local) {
                    (None, "document") if root.is_none() => Document,
                    (None, local) if root == Some(local) => {
                        body = true;
                        Content(Block)
                    }
                    (None, _) => return Err(Error::Broken),
                    (Some(Document), "body") if !body => {
                        body = true;
                        Content(Block)
                    }
                    (Some(Content(Block)), _) if section => return Err(Error::Broken),
                    (Some(Content(Block)), "sectPr")
                        if root.is_none() && !table.active && in_body =>
                    {
                        section = true;
                        Section
                    }
                    (Some(Part(InlineTag::PPr)), "sectPr")
                        if root.is_none() && !table.active && body_ppr && !end_section =>
                    {
                        end_section = true;
                        Section
                    }
                    (Some(Section), "footerReference" | "headerReference") => {
                        let kind = if name.local == "footerReference" {
                            "footer"
                        } else {
                            "header"
                        };
                        let id = attribute(&attrs, class.relationships(), "id")?;
                        if attrs.len() != 2 {
                            return Err(Error::Broken);
                        }
                        omissions.link(kind, id)?;
                        omissions.note(0, kind)?;
                        plan.reference(kind, attribute(&attrs, ns, "type")?, id)?;
                        Leaf
                    }
                    (Some(Section), "titlePg") => {
                        if attrs
                            .iter()
                            .any(|a| a.name.uri != ns || a.name.local != "val")
                        {
                            return Err(Error::Broken);
                        }
                        plan.title(stories::flag(class, val())?)?;
                        Leaf
                    }
                    (Some(Section), "type") if val() == Some("nextPage") => Leaf,
                    (Some(Section), "pgNumType") => {
                        if attrs.iter().any(|a| {
                            a.name.uri != ns
                                || !matches!(
                                    a.name.local,
                                    "start" | "fmt" | "chapStyle" | "chapSep"
                                )
                        }) {
                            return Err(Error::Broken);
                        }
                        let start = attrs
                            .iter()
                            .find(|a| a.name.local == "start")
                            .map(|a| a.value.parse().map_err(|_| Error::Broken))
                            .transpose()?;
                        plan.restart(start)?;
                        Leaf
                    }
                    (Some(Section), "pgSz" | "pgMar" | "cols" | "docGrid") => Leaf,
                    (Some(Content(ctx)), "sdt") => {
                        if matches!(ctx, Inline) {
                            visibility.begin_content()?;
                        }
                        Control(*ctx, 0)
                    }
                    (Some(Control(_, state)), "sdtPr") if *state == 0 => {
                        *state = 1;
                        Metadata
                    }
                    (Some(Control(_, state)), "sdtEndPr") if *state < 2 => {
                        *state = 2;
                        Metadata
                    }
                    (Some(Control(ctx, state)), "sdtContent") if *state < 3 => {
                        *state = 3;
                        Content(*ctx)
                    }
                    (Some(Control(..)), _) => return Err(Error::Broken),
                    (
                        Some(Metadata),
                        "vanish" | "rStyle" | "dataBinding" | "fldChar" | "webHidden"
                        | "specVanish",
                    ) => return Err(Error::Unsupported),
                    (Some(Metadata), _) => Metadata,
                    (Some(Content(Block)), "p") => Content(Inline),
                    (Some(Content(Inline)), local) => {
                        Part(visibility.start(InlineTag::Paragraph, ns, local, &attrs)?)
                    }
                    (Some(Part(InlineTag::Run)), "drawing") => {
                        let tag = visibility.start(InlineTag::Run, ns, "drawing", &attrs)?;
                        picture = Picture {
                            visible: !table.deleted && matches!(tag, InlineTag::Text),
                            ..Default::default()
                        };
                        Drawing
                    }
                    (Some(Part(InlineTag::Run)), "br")
                        if root.is_none()
                            && !table.active
                            && attrs.len() == 1
                            && attribute(&attrs, ns, "type") == Ok("page") =>
                    {
                        if matches!(
                            visibility.start(InlineTag::Run, ns, "br", &[])?,
                            InlineTag::Break
                        ) {
                            // Applying the same indent or spacing to both halves would
                            // treat the continuation as a second full paragraph.
                            if style.paragraph.is_some() {
                                return Err(Error::Unsupported);
                            }
                            style.outline = visibility.outline()?;
                            blocks.push(self::Block::Paragraph(std::mem::take(&mut text)));
                            styles.push(std::mem::take(&mut style));
                            plan.page(blocks.len())?;
                            split = true;
                        }
                        Part(InlineTag::Leaf)
                    }
                    (Some(Part(InlineTag::PPr)), "pageBreakBefore")
                        if root.is_none() && !table.active && body_ppr =>
                    {
                        if seen_break_before
                            || attrs
                                .iter()
                                .any(|a| a.name.uri != ns || a.name.local != "val")
                        {
                            return Err(Error::Broken);
                        }
                        seen_break_before = true;
                        if stories::flag(class, val())? {
                            plan.before_paragraph(blocks.len())?;
                        }
                        Leaf
                    }
                    (Some(Part(InlineTag::PPr)), "jc" | "spacing" | "ind")
                        if root.is_none() && !table.active && body_ppr =>
                    {
                        style
                            .paragraph
                            .get_or_insert_with(Default::default)
                            .read(class, name.local, &attrs)?;
                        Leaf
                    }
                    (Some(Part(InlineTag::PPr)), "jc" | "spacing" | "ind") if root.is_some() => {
                        omissions.note(blocks.len() + 1, "format")?;
                        Leaf
                    }
                    (Some(Part(parent)), local) => {
                        let tag = visibility.start(*parent, ns, local, &attrs)?;
                        if !table.deleted {
                            if matches!(parent, InlineTag::RPr) && local == "rFonts" {
                                run_format = true;
                            }
                            if run_format && matches!(tag, InlineTag::Text) {
                                omissions.note(blocks.len() + 1, "format")?;
                            }
                            if local == "fldChar" {
                                omissions.note(blocks.len() + 1, "field")?;
                            }
                            if matches!(tag, InlineTag::Break) {
                                visibility.append(&mut text, "\n")?;
                            }
                            if matches!(tag, InlineTag::Tab) {
                                visibility.append(&mut text, "\t")?;
                            }
                        }
                        Part(tag)
                    }
                    (Some(Content(Block)), "tbl") if !table.active => {
                        table.active = true;
                        table.first_style = styles.len();
                        Content(Row)
                    }
                    (Some(Content(Row)), "tblPr")
                        if !table.has_grid && table.width == 0 && !table.table_properties =>
                    {
                        table.table_properties = true;
                        TableProperties
                    }
                    (Some(TableProperties), "tblStyle") if !table.style => {
                        table.paint = visibility.table_style(val())?;
                        table.style = true;
                        table.omitted = true;
                        Leaf
                    }
                    (Some(TableProperties), "tblCaption") if !table.caption && val().is_some() => {
                        table.caption = true;
                        table.omitted = true;
                        Leaf
                    }
                    (Some(RowProperties | Properties), "cnfStyle") => {
                        let seen = if matches!(stack.last(), Some(RowProperties)) {
                            &mut table.row_condition
                        } else {
                            &mut table.cell_condition
                        };
                        if *seen
                            || attrs.iter().any(|a| {
                                a.name.uri != ns
                                    || !match a.name.local {
                                        "val" => {
                                            a.value.len() == 12
                                                && a.value.bytes().all(|b| matches!(b, b'0' | b'1'))
                                        }
                                        "firstRow"
                                        | "lastRow"
                                        | "firstColumn"
                                        | "lastColumn"
                                        | "oddVBand"
                                        | "evenVBand"
                                        | "oddHBand"
                                        | "evenHBand"
                                        | "firstRowFirstColumn"
                                        | "firstRowLastColumn"
                                        | "lastRowFirstColumn"
                                        | "lastRowLastColumn" => matches!(
                                            a.value,
                                            "1" | "0" | "true" | "false" | "on" | "off"
                                        ),
                                        _ => false,
                                    }
                            })
                        {
                            return Err(Error::Broken);
                        }
                        *seen = true;
                        Leaf
                    }
                    (Some(TableProperties), "tblLook") if table.look.is_none() => {
                        table.look = Some(paint::look(ns, &attrs)?);
                        Leaf
                    }
                    (Some(TableProperties), "tblW") => Leaf,
                    (Some(Properties), "tcW") => Leaf,
                    (Some(Content(Row)), "tblGrid") if !table.has_grid && table.width == 0 => {
                        table.has_grid = true;
                        Grid
                    }
                    (Some(Grid), "gridCol") => {
                        if table.width >= MAX_COLUMNS {
                            return Err(Error::Limit);
                        }
                        table.width += 1;
                        Leaf
                    }
                    (Some(Content(Row)), "tr") => Content(Cell),
                    (Some(Content(Cell)), "trPr")
                        if table.row.is_empty() && !table.row_properties =>
                    {
                        table.row_properties = true;
                        RowProperties
                    }
                    (Some(RowProperties), "tblHeader") => {
                        if table.header.is_some()
                            || attrs
                                .iter()
                                .any(|a| a.name.uri != ns || a.name.local != "val")
                        {
                            return Err(Error::Broken);
                        }
                        // §17.17.4: presence implies true unless explicitly disabled.
                        table.header = Some(match val() {
                            None | Some("true" | "1") => true,
                            Some("false" | "0") => false,
                            Some("on") if class == Conformance::Transitional => true,
                            Some("off") if class == Conformance::Transitional => false,
                            _ => return Err(Error::Broken),
                        });
                        Leaf
                    }
                    (Some(RowProperties), "del") if !table.deleted => {
                        super::visibility::revision(ns, &attrs)?;
                        if table.vertical {
                            return Err(Error::Unsupported);
                        }
                        table.deleted = true;
                        table.saw_deleted = true;
                        Leaf
                    }
                    (Some(Content(Cell)), "tc") => Content(Block),
                    (Some(Content(Block)), "tcPr")
                        if table.active && !table.properties && table.paragraphs.is_empty() =>
                    {
                        table.properties = true;
                        Properties
                    }
                    (Some(Properties), "gridSpan") if table.span.is_none() => {
                        if !table.has_grid {
                            return Err(Error::Unsupported);
                        }
                        if attrs.len() != 1 {
                            return Err(Error::Broken);
                        }
                        table.span = Some(
                            val()
                                .ok_or(Error::Broken)?
                                .parse()
                                .map_err(|_| Error::Broken)?,
                        );
                        Leaf
                    }
                    (Some(Properties), "vMerge") if table.restart.is_none() => {
                        if !table.has_grid || table.saw_deleted {
                            return Err(Error::Unsupported);
                        }
                        if attrs.len() != usize::from(val().is_some()) {
                            return Err(Error::Broken);
                        }
                        table.vertical = true;
                        table.restart = Some(match val() {
                            Some("restart") => true,
                            None | Some("continue") => false,
                            _ => return Err(Error::Broken),
                        });
                        Leaf
                    }
                    (
                        _,
                        "body" | "sdtContent" | "tc" | "tr" | "p" | "r" | "gridSpan" | "vMerge"
                        | "tblGrid" | "tcPr",
                    ) => return Err(Error::Broken),
                    _ => return Err(Error::Unsupported),
                };
                stack.push(frame);
            }
            Event::Text { value, .. } => match stack.last() {
                Some(Part(InlineTag::Text)) if table.deleted => {}
                Some(Part(InlineTag::Text)) => {
                    let start = text.len();
                    visibility.append(&mut text, value)?;
                    style.mark(start, text.len(), visibility.emphasis()?);
                    let paint = visibility.paint()?;
                    if paint.partial() {
                        omissions.note(blocks.len() + 1, "format")?;
                    }
                    style.paint(start, text.len(), paint);
                }
                Some(Metadata | Part(InlineTag::Suppressed)) => {}
                Some(Drawing)
                    if picture.anchor
                        && matches!(
                            picture.path.last().map(String::as_str),
                            Some("posOffset" | "align")
                        ) => {}
                _ if value.trim().is_empty() => {}
                _ => return Err(Error::Broken),
            },
            Event::End { name, .. } => {
                let frame = stack.pop().ok_or(Error::Broken)?;
                if matches!(frame, Drawing) {
                    if picture.path.pop().is_none() {
                        if !picture.seen.contains("blipFill/blip") {
                            return Err(Error::Broken);
                        }
                        // Flow layout places a floating picture at its anchor run.
                        // The original wrapping and paper coordinates are omitted.
                        if picture.anchor {
                            if root.is_none() {
                                return Err(Error::Unsupported);
                            }
                            if !["anchor/simplePos", "anchor/positionH", "anchor/positionV"]
                                .iter()
                                .all(|k| picture.seen.contains(*k))
                                || [
                                    "anchor/wrapNone",
                                    "anchor/wrapSquare",
                                    "anchor/wrapTopAndBottom",
                                ]
                                .iter()
                                .filter(|k| picture.seen.contains(**k))
                                .count()
                                    != 1
                            {
                                return Err(Error::Broken);
                            }
                            if picture.visible {
                                omissions.note(blocks.len() + 1, "format")?;
                            }
                        }
                        // Body drawings without the unambiguous inline rectangle and
                        // stretch mapping keep their former omission notice.
                        let inline = !picture.anchor
                            && picture.extent.is_some()
                            && ["spPr/prstGeom", "blipFill/stretch", "stretch/fillRect"]
                                .iter()
                                .all(|k| picture.seen.contains(*k));
                        if picture.visible && (root.is_some() || inline) && !picture.omit {
                            if table.restart == Some(false) {
                                return Err(Error::Unsupported);
                            }
                            let (w, h) = picture.extent.ok_or(Error::Broken)?;
                            if ![
                                if picture.anchor {
                                    "anchor/docPr"
                                } else {
                                    "inline/docPr"
                                },
                                "pic/nvPicPr",
                                "nvPicPr/cNvPr",
                                "nvPicPr/cNvPicPr",
                                "pic/spPr",
                            ]
                            .iter()
                            .all(|key| picture.seen.contains(*key))
                            {
                                return Err(Error::Broken);
                            }
                            if w != 0 && h != 0 {
                                if pictures.len() >= 512 {
                                    return Err(Error::Limit);
                                }
                                style.pictures.push((text.len(), pictures.len(), w, h));
                                pictures.push(std::mem::take(&mut picture.embed));
                            }
                        } else if picture.visible {
                            omissions.note(blocks.len() + 1, "image")?;
                        }
                    }
                    return Ok(());
                }
                if matches!(frame, Metadata) {
                    return Ok(());
                }
                if name.local == "p" {
                    if table.deleted {
                        visibility.end_paragraph(&mut text, true)?;
                    } else {
                        style.outline = visibility.outline()?;
                        let length = text.len();
                        visibility.end_paragraph(&mut text, false)?;
                        let prefix = text.len().checked_sub(length).ok_or(Error::Broken)?;
                        if split && prefix != 0 {
                            return Err(Error::Unsupported);
                        }
                        for (at, _, _, _) in &mut style.pictures {
                            *at += prefix;
                        }
                        for (start, end, _) in &mut style.colors {
                            *start += prefix;
                            *end += prefix;
                        }
                        for (start, end, _) in &mut style.marks {
                            *start += prefix;
                            *end += prefix;
                        }
                        styles.push(std::mem::take(&mut style));
                    }
                }
                match name.local {
                    "r" => run_format = false,
                    "p" if table.active => table.paragraphs.push(std::mem::take(&mut text)),
                    "p" => {
                        blocks.push(self::Block::Paragraph(std::mem::take(&mut text)));
                        split = false;
                        seen_break_before = false;
                        if end_section {
                            plan.section(blocks.len())?;
                            end_section = false;
                        }
                    }
                    "tc" => table.close_cell()?,
                    "tr" => table.close_row()?,
                    "tbl" => {
                        let mut finished = std::mem::take(&mut table);
                        finished.finish_grid(remaining)?;
                        if !finished.rows.is_empty() {
                            if finished.omitted {
                                omissions.note(blocks.len() + 1, "format")?;
                            }
                            if finished.paint.enabled() {
                                let mut paint = finished.paint;
                                paint.look = finished.look.unwrap_or(0);
                                styles
                                    .get_mut(finished.first_style)
                                    .ok_or(Error::Broken)?
                                    .table = Some(paint);
                            }
                            if finished.header_rows != 0 {
                                headers.push((blocks.len(), finished.header_rows));
                            }
                            blocks.push(self::Block::Table(finished.rows));
                        } else if !finished.saw_deleted {
                            return Err(Error::Broken);
                        }
                    }
                    _ => {}
                }
            }
        }
        Ok(())
    })?;
    if !body || !stack.is_empty() {
        return Err(Error::Broken);
    }
    Ok(Parsed {
        blocks,
        omissions,
        styles,
        headers,
        plan,
        pictures,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::Conformance::{self, Strict, Transitional};
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    fn read(class: Conformance, body: &str) -> Result<Vec<Block>> {
        flow(&mut document(class, body)?)
    }

    fn refresh_body(props: &str) -> String {
        format!("<p><pPr>{props}</pPr><r><rPr><vanish/></rPr><t>SECRET</t></r><r><t>一</t></r></p><p><r><t>二</t></r></p>")
    }

    #[test]
    fn refresh_word_body_paragraph_properties_preserve_visible_content() {
        for c in [Strict, Transitional] {
            let expected = vec![Block::Paragraph("一".into()), Block::Paragraph("二".into())];
            for p in [
                "",
                "<jc w:val='center'/>",
                "<jc w:val='start'/>",
                "<jc w:val='both'/>",
                "<spacing w:before='240' w:after='0'/>",
                "<spacing w:line='276'/>",
                "<ind w:firstLine='360'/>",
                "<spacing w:before='0' w:after='1440' w:line='240'/><ind w:firstLine='0'/>",
                "<spacing w:before='1440' w:line='720' w:lineRule='auto'/><ind w:firstLine='1440'/><jc w:val='end'/>",
            ] {
                assert_eq!(read(c, &refresh_body(p)).unwrap(), expected);
            }
            for value in ["left", "right"] {
                let doc = refresh_body(&format!("<jc w:val='{value}'/>"));
                assert_eq!(read(c, &doc).is_ok(), c == Transitional);
            }
        }
    }

    #[test]
    fn refresh_word_invalid_or_out_of_scope_layout() {
        for c in [Strict, Transitional] {
            for invalid in [
                "<jc/>",
                "<jc val='end'/>",
                "<jc w:val='center' w:unknown='x'/>",
                "<jc w:val='center'/><jc w:val='end'/>",
                "<jc w:val='distribute'/>",
                "<spacing w:before='-1'/>",
                "<spacing w:after='1441'/>",
                "<spacing w:before='12pt'/>",
                "<spacing w:before='1' w:beforeLines='3'/>",
                "<spacing w:afterAutospacing='1'/>",
                "<spacing w:after='1'/><spacing w:before='1'/>",
                "<spacing w:line='276' w:lineRule='exact'/>",
                "<spacing w:line='276' w:lineRule='atLeast'/>",
                "<spacing w:line='239'/>",
                "<spacing w:line='721'/>",
                "<ind w:firstLine='1441'/>",
                "<ind w:firstLine='999999999999999999999'/>",
                "<ind w:firstLine='10' w:hanging='1'/>",
                "<ind w:firstLine='10'/><ind w:firstLine='10'/>",
                "<pageBreakBefore/><pageBreakBefore/>",
                "<pageBreakBefore val='1'/>",
                "<pageBreakBefore w:val='yes'/>",
                "<jc w:val='start'><vanish/></jc>",
            ] {
                assert!(read(c, &refresh_body(invalid)).is_err(), "{invalid}");
            }
            for p in [
                "<pageBreakBefore/>",
                "<jc w:val='center'/>",
                "<spacing w:before='20'/>",
                "<ind w:firstLine='12'/>",
            ] {
                let cell = refresh_body(p);
                assert!(read(
                    c,
                    &format!("<tbl><tblGrid><gridCol/></tblGrid><tr><tc>{cell}</tc></tr></tbl>")
                )
                .is_err());
            }
            let split = refresh_body("<jc w:val='center'/>")
                .replace("一</t>", "一</t><br w:type='page'/><t>B</t>");
            assert!(read(c, &split).is_err());
        }
    }

    #[test]
    fn refresh_word_break_before_boundaries() {
        let a = "<p><r><t>A</t></r></p>";
        let b = "<p><pPr><pageBreakBefore/></pPr><r><t>B</t></r></p>";
        for c in [Strict, Transitional] {
            let starts = |xml: &str| -> Result<Vec<usize>> {
                Ok(page_flow(&mut document(c, xml)?)?
                    .pages
                    .iter()
                    .map(|p| p.0)
                    .collect())
            };
            assert!(starts(b).unwrap().is_empty());
            assert_eq!(starts(&format!("{a}{b}")).unwrap(), [0, 1]);
            let section = "<p><pPr><sectPr/></pPr><r><t>A</t></r></p>";
            assert_eq!(starts(&format!("{section}{b}")).unwrap(), [0, 1]);
            let split = b.replace("B</t>", "B</t><br w:type='page'/><t>C</t>");
            assert_eq!(starts(&format!("{a}{split}")).unwrap(), [0, 1, 2]);
            for (flag, enabled) in [
                ("false", false),
                ("0", false),
                ("true", true),
                ("1", true),
                ("off", false),
                ("on", true),
            ] {
                let xml = b.replace(
                    "pageBreakBefore",
                    &format!("pageBreakBefore w:val='{flag}'"),
                );
                let result = starts(&format!("{a}{xml}"));
                if c == Strict && matches!(flag, "on" | "off") {
                    assert!(result.is_err());
                } else if enabled {
                    assert_eq!(result.unwrap(), [0, 1]);
                } else {
                    assert!(result.unwrap().is_empty());
                }
            }
            assert_eq!(
                starts(&b.repeat(128)).unwrap(),
                (0..128).collect::<Vec<_>>()
            );
            assert_eq!(starts(&b.repeat(129)), Err(Error::Limit));
        }
    }

    #[test]
    fn refresh_word_break_before_selects_first_even_and_default_headers() {
        for c in [Strict, Transitional] {
            let ns = Format::Word.namespace(c);
            let rel = c.relationships();
            let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
            let mut add = |name: &str, xml: String| {
                zip.start_file(name, FileOptions::default()).unwrap();
                zip.write_all(xml.as_bytes()).unwrap();
            };
            let mut types=format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Override PartName='/main.xml' ContentType='{}'/><Override PartName='/settings.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml'/>",Format::Word.mime());
            let mut links=format!("<Relationships xmlns='{}'><Relationship Id='s' Type='{rel}/settings' Target='settings.xml'/>",crate::opc::REL);
            let mut refs = String::new();
            for kind in ["first", "even", "default"] {
                types.push_str(&format!(
                    "<Override PartName='/{kind}.xml' ContentType='{HEADER}'/>"
                ));
                links.push_str(&format!(
                    "<Relationship Id='{kind}' Type='{rel}/header' Target='{kind}.xml'/>"
                ));
                refs.push_str(&format!("<headerReference w:type='{kind}' r:id='{kind}'/>"));
                add(
                    &format!("{kind}.xml"),
                    format!("<hdr xmlns='{ns}'><p><r><t>{kind}</t></r></p></hdr>"),
                );
            }
            add("[Content_Types].xml", format!("{types}</Types>"));
            add("_rels/.rels",format!("<Relationships xmlns='{}'><Relationship Id='r' Type='{rel}/officeDocument' Target='main.xml'/></Relationships>",crate::opc::REL));
            add("_rels/main.xml.rels", format!("{links}</Relationships>"));
            add(
                "settings.xml",
                format!("<settings xmlns='{ns}'><evenAndOddHeaders/></settings>"),
            );
            let paragraphs = "<p><pPr><pageBreakBefore/></pPr><r><t>B</t></r></p>".repeat(3);
            add("main.xml",format!("<document xmlns='{ns}' xmlns:w='{ns}' xmlns:r='{rel}'><body>{paragraphs}<sectPr>{refs}<titlePg/></sectPr></body></document>"));
            let mut doc = Document::open(zip.finish().unwrap().into_inner()).unwrap();
            let layout = page_flow(&mut doc).unwrap();
            assert_eq!(layout.pages.len(), 3);
            for (i, expected) in ["first", "even", "default"].iter().enumerate() {
                let (at, ids) = layout.pages[i];
                assert_eq!(at, i);
                assert_eq!(
                    layout.stories[ids[0].unwrap()].1 .0,
                    [Block::Paragraph((*expected).into())]
                );
            }
        }
    }

    #[test]
    fn hf_section_attributes_and_filtered_page_breaks() {
        for c in [Strict, Transitional] {
            for bad in [
                "<titlePg val='false'/>",
                "<pgNumType w:start=''/>",
                "<pgNumType start='2'/>",
                "<pgNumType/><pgNumType w:start='1'/>",
                "<titlePg/><titlePg/>",
            ] {
                assert!(read(c, &format!("<sectPr>{bad}</sectPr>")).is_err());
            }
            let mut doc=document(c,"<p><r><t>A</t><br w:type='page'/><t>B</t></r><r><rPr><vanish/></rPr><br w:type='page'/><t>SECRET</t></r></p><sectPr><titlePg w:val='false'/></sectPr>").unwrap();
            let layout = page_flow(&mut doc).unwrap();
            assert_eq!(layout.pages, [(0, [None, None]), (1, [None, None])]);
            assert!(layout.stories.is_empty() && layout.media.is_empty());
            assert_eq!(
                layout.body.0 .0,
                [Block::Paragraph("A".into()), Block::Paragraph("B".into())]
            );
        }
    }

    fn document(class: Conformance, body: &str) -> Result<Document> {
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let ns = Format::Word.namespace(class);
        for (name,data) in [
            ("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/main.xml' ContentType='{}'/></Types>",Format::Word.mime())),
            ("_rels/.rels",format!("<Relationships xmlns='{}'><Relationship Id='r' Type='{}/officeDocument' Target='main.xml'/></Relationships>",crate::opc::REL,class.relationships())),
            ("main.xml",format!("<document xmlns='{ns}' xmlns:w='{ns}'><body>{body}</body></document>"))
        ] {
            zip.start_file(name,FileOptions::default()).unwrap();
            zip.write_all(data.as_bytes()).unwrap();
        }
        Document::open(zip.finish().unwrap().into_inner())
    }

    fn wrap(depth: usize, inner: &str) -> String {
        (0..depth).fold(inner.to_owned(), |s, _| {
            format!("<sdt><sdtPr><alias w:val='SECRET'/></sdtPr><sdtContent>{s}</sdtContent></sdt>")
        })
    }

    #[test]
    fn ct_160_horizontal_span_keeps_third_column() {
        for c in [Conformance::Strict, Conformance::Transitional] {
            let blocks=read(c,"<tbl><tblPr/><tblGrid><gridCol/><gridCol/><gridCol/></tblGrid><tr><tc><tcPr><gridSpan w:val='2'/></tcPr><p/></tc><tc><p><r><t>金額</t></r></p></tc></tr></tbl>").unwrap();
            let Block::Table(rows) = &blocks[0] else {
                panic!()
            };
            assert_eq!(rows[0][0].span, 2);
            assert_eq!(rows[0][1].column, 2);
            assert_eq!(rows[0][1].paragraphs, ["金額"]);
        }
    }

    #[test]
    fn w01_ok_controls_and_merged_grid() {
        let expected = vec![
            Block::Paragraph("前中後".into()),
            Block::Table(vec![
                vec![
                    Cell {
                        column: 0,
                        span: 2,
                        merge_start: Some(0),
                        paragraphs: vec!["東".into()],
                    },
                    Cell {
                        column: 2,
                        span: 1,
                        merge_start: None,
                        paragraphs: vec!["西".into()],
                    },
                ],
                vec![
                    Cell {
                        column: 0,
                        span: 2,
                        merge_start: Some(0),
                        paragraphs: vec![String::new()],
                    },
                    Cell {
                        column: 2,
                        span: 1,
                        merge_start: None,
                        paragraphs: vec!["南".into()],
                    },
                ],
            ]),
            Block::Paragraph("終".into()),
        ];
        for class in [Strict, Transitional] {
            for d in 0..=2 {
                let inline = wrap(d, "<r><t>中</t></r>");
                let p = wrap(
                    d,
                    &format!("<p><r><t>前</t></r>{inline}<r><t>後</t></r></p>"),
                );
                let mut rows = String::new();
                for (merge, left, right) in [(" w:val='restart'", "東", "西"), ("", "", "南")] {
                    let cell=wrap(d,&format!("<tc><tcPr><gridSpan w:val='2'/><vMerge{merge}/></tcPr><p><r><t>{left}</t></r></p></tc>"));
                    rows.push_str(&wrap(
                        d,
                        &format!("<tr>{cell}<tc><p><r><t>{right}</t></r></p></tc></tr>"),
                    ));
                }
                let body=format!("{p}<sdt/><tbl><tblGrid><gridCol/><gridCol/><gridCol/></tblGrid>{rows}</tbl><p><r><t>終</t></r></p>");
                assert_eq!(read(class, &body).unwrap(), expected);
            }
        }
    }

    #[test]
    fn w01_reject_duplicate_wrong_context_or_invalid_merge() {
        for class in [Strict, Transitional] {
            for body in [
                "<sdt><sdtContent/><sdtContent/></sdt>",
                "<sdt><sdtContent><tc><p/></tc></sdtContent></sdt>",
                "<p><sdt><sdtContent><p/></sdtContent></sdt></p>",
                "<tbl><sdt><sdtContent><tblGrid><gridCol/></tblGrid></sdtContent></sdt><tr><tc><p/></tc></tr></tbl>",
                "<tbl><tblGrid><gridCol/></tblGrid><tr><tc><tcPr><vMerge/></tcPr><p/></tc></tr></tbl>",
                "<tbl><tblGrid><gridCol/><gridCol/></tblGrid><tr><tc><p/></tc></tr></tbl>",
                "<tbl><tblGrid><gridCol/><gridCol/></tblGrid><tr><tc><tcPr><gridSpan w:val='2'/><vMerge w:val='restart'/></tcPr><p/></tc></tr><tr><tc><tcPr><vMerge/></tcPr><p/></tc><tc><p/></tc></tr></tbl>",
            ] {
                assert_eq!(read(class,&format!("<p><r><t>prefix</t></r></p>{body}")),Err(Error::Broken));
            }
        }
    }

    #[test]
    fn story_reject_inconsistent_mce_capabilities() {
        const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
        for c in [Strict, Transitional] {
            let [wp, a, pic] = picture_uris(c);
            let defaults = format!("<docDefaults xmlns:mc='{MC}' xmlns:wp='{wp}'><rPrDefault><rPr><mc:AlternateContent><mc:Choice Requires='wp'><vanish/></mc:Choice><mc:Fallback/></mc:AlternateContent></rPr></rPrDefault></docDefaults>");
            let body = format!("<p xmlns:mc='{MC}'><mc:AlternateContent><mc:Choice Requires='wp'><r><t>SECRET</t></r></mc:Choice><mc:Fallback/></mc:AlternateContent></p>");
            assert_eq!(
                media_with_styles(c, &body, false, &defaults),
                Err(Error::Unsupported)
            );
            assert_eq!(
                media_with_styles(
                    c,
                    &body.replace("'wp'", "'w'"),
                    false,
                    &defaults.replace("'wp'", "'w'")
                )
                .unwrap()
                .0,
                vec![Block::Paragraph(String::new())]
            );
            for uri in [wp, a, pic, DPI, c.relationships()] {
                for attr in [
                    "mc:MustUnderstand='x'",
                    "mc:Ignorable='x'",
                    "mc:ProcessContent='x:wrapper'",
                ] {
                    assert_eq!(
                        read(c, &format!("<p xmlns:mc='{MC}' xmlns:x='{uri}' {attr}/>")),
                        Err(Error::Unsupported)
                    );
                }
                let other = body
                    .replace("'wp'", "'x'")
                    .replace("<p ", &format!("<p xmlns:x='{uri}' "));
                assert_eq!(read(c, &other), Err(Error::Unsupported));
            }
        }
    }

    fn media(class: Conformance, body: &str, external: bool) -> Result<Report> {
        media_with_styles(class, body, external, "")
    }

    fn media_with_styles(
        class: Conformance,
        body: &str,
        external: bool,
        defaults: &str,
    ) -> Result<Report> {
        flow_report(&mut media_doc(class, body, external, defaults, b"SECRET")?)
    }

    fn media_doc(
        class: Conformance,
        body: &str,
        external: bool,
        defaults: &str,
        image: &[u8],
    ) -> Result<Document> {
        let [wp, a, pic] = picture_uris(class);
        let ns = Format::Word.namespace(class);
        let r = class.relationships();
        let rel = crate::opc::REL;
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let mode = if external {
            "TargetMode='External'"
        } else {
            ""
        };
        for (name,data) in [
            ("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>
              <Override PartName='/main.xml' ContentType='{}'/><Override PartName='/footer.xml' ContentType='{FOOTER}'/>
              <Override PartName='/defs.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml'/>
              <Override PartName='/list.xml' ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml'/>
              <Override PartName='/media.png' ContentType='image/png'/></Types>",Format::Word.mime())),
            ("_rels/.rels",format!("<Relationships xmlns='{rel}'><Relationship Id='r' Type='{r}/officeDocument' Target='main.xml'/></Relationships>")),
            ("_rels/main.xml.rels",format!("<Relationships xmlns='{rel}'>
              <Relationship Id='i' Type='{r}/image' Target='media.png' {mode}/>
              <Relationship Id='f' Type='{r}/footer' Target='footer.xml' {mode}/>
              <Relationship Id='l' Type='{r}/numbering' Target='list.xml'/>
              <Relationship Id='s' Type='{r}/styles' Target='defs.xml'/></Relationships>")),
            ("list.xml",format!("<numbering xmlns='{ns}' xmlns:w='{ns}'><abstractNum w:abstractNumId='0'><lvl w:ilvl='0'>
                <start w:val='3'/><numFmt w:val='decimal'/><suff w:val='space'/><lvlText w:val='%1.'/></lvl></abstractNum>
                <num w:numId='1'><abstractNumId w:val='0'/></num></numbering>")),
            ("defs.xml",format!("<styles xmlns='{ns}' xmlns:w='{ns}'>{defaults}<style w:type='table' w:styleId='T'/></styles>")),
            ("main.xml",format!("<document xmlns='{ns}' xmlns:w='{ns}' xmlns:r='{r}' xmlns:wp='{wp}' xmlns:a='{a}' xmlns:pic='{pic}'><body>{}</body></document>",body.replace("$pic",pic))),
            ("footer.xml",format!("<ftr xmlns='{ns}'><p><r><t>SECRET</t></r></p></ftr>")),
        ]{
            zip.start_file(name,FileOptions::default()).unwrap();
            zip.write_all(data.as_bytes()).unwrap();
        }
        zip.start_file("media.png", FileOptions::default()).unwrap();
        zip.write_all(image).unwrap();
        Document::open(zip.finish().unwrap().into_inner())
    }

    #[test]
    fn office_word_visible_color_cascade_and_table() {
        let styles="<style w:type='paragraph' w:styleId='N' w:default='1'><rPr>
          <rFonts w:ascii='Noto Sans CJK JP' w:hAnsi='Noto Sans CJK JP' w:eastAsia='Noto Sans CJK JP'/><sz w:val='20'/></rPr></style>
          <style w:type='character' w:styleId='Parent'><rPr><color w:val='15344B'/></rPr></style>
          <style w:type='character' w:styleId='Title'><basedOn w:val='Parent'/><rPr><sz w:val='36'/></rPr></style>
          <style w:type='table' w:styleId='X'><rPr><color w:val='365F91'/></rPr>
          <tblPr><tblStyleRowBandSize w:val='2'/><tblBorders><top w:val='single' w:color='4F81BD'/></tblBorders></tblPr>
          <tblStylePr w:type='band1Horz'><tcPr><shd w:val='clear' w:fill='D3DFEE'/></tcPr></tblStylePr></style>";
        let body="<p><r><rPr><rStyle w:val='Title'/></rPr><t>😀</t></r>
          <r><rPr><color w:val='FF0000'/><vanish/></rPr><t>SECRET</t></r>
          <r><rPr><rStyle w:val='Title'/><color w:val='13695C'/><sz w:val='24'/></rPr><t>A</t></r></p>
          <tbl><tblPr><tblStyle w:val='X'/><tblLook w:val='06A0' w:noHBand='0'/></tblPr><tr><tc><p/></tc></tr></tbl>";
        for c in [Strict, Transitional] {
            let (blocks, notes, s) = media_with_styles(c, body, false, styles).unwrap();
            assert_eq!(blocks[0], Block::Paragraph("😀A".into()));
            assert_eq!(notes, [(2, "format")]);
            assert_eq!(s[0].colors.len(), 2);
            assert_eq!(s[0].colors[0].2.values(), (Some(0x15344b), Some(36), true));
            assert_eq!(s[0].colors[1].2.values(), (Some(0x13695c), Some(24), true));
            assert_eq!(
                s[1].table.unwrap().values(),
                (Some(0x365f91), Some(0xd3dfee), Some(0x4f81bd), 2, 0x04a0)
            );
            for bad in ["123", "url(x)", "00000000", "+12345"] {
                assert!(media_with_styles(c, &body.replace("13695C", bad), false, styles).is_err());
            }
            assert!(media_with_styles(
                c,
                &body.replace("<sz w:val='24'/>", "<color w:val='004411'/>"),
                false,
                styles
            )
            .is_err());
        }
    }

    #[test]
    fn office_word_inline_image_uses_visible_body_only() {
        let image="<drawing><wp:inline><wp:extent cx='100' cy='200'/><wp:docPr id='1' name='SECRET'/>
          <a:graphic><a:graphicData uri='$pic'><pic:pic><pic:nvPicPr><pic:cNvPr/><pic:cNvPicPr/></pic:nvPicPr>
          <pic:blipFill><a:blip r:embed='i'/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
          <pic:spPr><a:prstGeom prst='rect'/></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></drawing>";
        let png = &[
            137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 1, 0, 0, 0, 1,
            8, 4, 0, 0, 0, 181, 28, 12, 2, 0, 0, 0, 11, 73, 68, 65, 84, 120, 218, 99, 100, 248, 15,
            0, 1, 5, 1, 1, 39, 24, 227, 102, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130,
        ];
        let body = format!("<p><r><t>A</t>{image}</r></p>");
        for c in [Strict, Transitional] {
            let load = |body: &str, external, data: &[u8]| {
                page_flow(&mut media_doc(c, body, external, "", data)?)
            };
            let parsed = load(&body, false, png).unwrap();
            assert_eq!(parsed.pages, [(0, [None, None])]);
            assert!(parsed.stories.is_empty());
            assert_eq!(parsed.media.len(), 1);
            let ((_, notes, styles), _) = parsed.body;
            assert!(notes.is_empty());
            assert_eq!(styles[0].pictures, [(1, 0, 100, 200)]);
            for hidden in [
                body.replace("<r>", "<r><rPr><vanish/></rPr>"),
                body.replace("<wp:docPr", "<wp:docPr hidden='1'"),
                body.replace("<a:stretch>", "<a:srcRect l='10000'/><a:stretch>"),
            ] {
                assert!(load(&hidden, false, png).unwrap().media.is_empty());
                assert!(load(&hidden, true, png).is_err());
            }
            let merged=format!("<tbl><tblGrid><gridCol/></tblGrid><tr><tc><tcPr><vMerge w:val='restart'/></tcPr><p/></tc></tr><tr><tc><tcPr><vMerge/></tcPr><p><r>{image}</r></p></tc></tr></tbl>");
            assert!(load(&merged, false, png).is_err());
            assert!(load(&body, true, png).is_err());
            assert!(load(&body, false, b"broken").is_err());
        }
    }

    const IMAGE: &str =
        "<drawing><wp:inline><wp:docPr id='1' name='SECRET'/><a:graphic><a:graphicData uri='$pic'>
    <pic:pic><pic:blipFill><a:blip r:embed='i'/></pic:blipFill></pic:pic>
    </a:graphicData></a:graphic></wp:inline></drawing>";
    const SECTION: &str = "<sectPr><footerReference w:type='default' r:id='f'/><titlePg/></sectPr>";

    #[test]
    fn story_ok_inline_image_table_footer_and_visibility() {
        for c in [Strict, Transitional] {
            let body=format!("<p><r><rPr><vanish/></rPr>{IMAGE}<t>SECRET</t><br/><tab/></r></p>
                <p><r><t>A</t>{IMAGE}{IMAGE}<br/><tab/><t>B</t></r></p>
                <tbl><tblPr><tblStyle w:val='T'/><tblCaption w:val='SECRET'/></tblPr><tblGrid><gridCol/></tblGrid>
                <tr><trPr><cnfStyle w:firstRow='1'/></trPr><tc><tcPr><cnfStyle w:firstColumn='true'/></tcPr>
                <p><r><t>C</t>{IMAGE}</r></p></tc></tr></tbl>{SECTION}");
            let (blocks, notes, _) = media(c, &body, false).unwrap();
            assert_eq!(
                blocks,
                [
                    Block::Paragraph(String::new()),
                    Block::Paragraph("A\n\tB".into()),
                    Block::Table(vec![vec![Cell {
                        column: 0,
                        span: 1,
                        merge_start: None,
                        paragraphs: vec!["C".into()]
                    }]])
                ]
            );
            assert_eq!(
                notes,
                [(0, "footer"), (2, "image"), (3, "format"), (3, "image")]
            );
            let fields="<p><r><rPr><b/></rPr><fldChar w:fldCharType='begin'/><instrText>SECRET</instrText>
                <fldChar w:fldCharType='separate'/><t>saved</t><fldChar w:fldCharType='end'/></r></p>";
            assert_eq!(
                media(c, fields, false).unwrap(),
                (
                    vec![Block::Paragraph("saved".into())],
                    vec![(1, "field")],
                    vec![ParagraphStyle {
                        pictures: vec![],
                        paragraph: None,
                        table: None,
                        colors: vec![],
                        outline: None,
                        marks: vec![(0, 5, 1)]
                    }]
                )
            );
        }
    }

    #[test]
    fn story_ok_visible_utf8_marks_after_numbering_and_in_tables() {
        let body = "<p><pPr><numPr><ilvl w:val='0'/><numId w:val='1'/></numPr><outlineLvl w:val='2'/></pPr>
            <r><t>一</t></r><r><rPr><b/></rPr><t>A</t></r>
            <r><rPr><i/><vanish/></rPr><t>SECRET</t></r>
            <r><rPr><b/></rPr><t>😀</t><tab/><t>B</t></r></p>
            <tbl><tblGrid><gridCol/></tblGrid>
            <tr><tc><tcPr><vMerge w:val='restart'/></tcPr><p><pPr><outlineLvl w:val='8'/></pPr>
            <r><rPr><b/><i/></rPr><t>字</t></r></p></tc></tr>
            <tr><tc><tcPr><vMerge/></tcPr><p/></tc></tr></tbl>
            <tbl><tr><trPr><del w:id='1' w:author='test'/></trPr>
            <tc><p><r><rPr><b/></rPr><t>SECRET</t></r></p></tc></tr></tbl>
            <p><pPr><outlineLvl w:val='9'/></pPr><r><rPr><i/></rPr><t>C</t></r></p>";
        for c in [Strict, Transitional] {
            let (blocks, notes, styles) = media(c, body, false).unwrap();
            assert!(notes.is_empty());
            assert_eq!(blocks.len(), 3);
            assert_eq!(blocks[0], Block::Paragraph("3. 一A😀\tB".into()));
            assert_eq!(blocks[2], Block::Paragraph("C".into()));
            assert_eq!(
                styles,
                [
                    ParagraphStyle {
                        pictures: vec![],
                        paragraph: None,
                        table: None,
                        colors: vec![],
                        outline: Some(2),
                        marks: vec![(6, 11, 1), (12, 13, 1)]
                    },
                    ParagraphStyle {
                        pictures: vec![],
                        paragraph: None,
                        table: None,
                        colors: vec![],
                        outline: Some(8),
                        marks: vec![(0, 3, 3)]
                    },
                    ParagraphStyle::default(),
                    ParagraphStyle {
                        pictures: vec![],
                        paragraph: None,
                        table: None,
                        colors: vec![],
                        outline: None,
                        marks: vec![(0, 1, 2)]
                    }
                ]
            );
            for bad in [
                body.replace("w:val='8'", "w:val='10'"),
                body.replace("<i/>", "<i w:val='bad'/>"),
            ] {
                assert!(media(c, &bad, false).is_err());
            }
        }
    }

    #[test]
    fn story_reject_unsafe_picture_references_and_overflow() {
        for c in [Strict, Transitional] {
            for bad in [
                IMAGE.replace("inline", "anchor"),
                IMAGE.replace("embed", "link"),
                IMAGE.replace("embed='i'", "embed='f'"),
                IMAGE.replace("embed='i'", "embed='missing'"),
                IMAGE.replace(
                    "<wp:inline>",
                    "<wp:inline><txbxContent><p><r><t>SECRET</t></r></p></txbxContent>",
                ),
                IMAGE.replace("<drawing>", "<drawing>SECRET"),
                IMAGE.replace("uri='$pic'", "uri='urn:wrong'"),
                IMAGE.replace("a:blip ", "a:blip r:link='f' "),
            ] {
                assert!(media(c, &format!("<p><r>{bad}</r></p>"), false).is_err());
            }
            assert!(media(c, &format!("<p><r>{IMAGE}</r></p>"), true).is_err());
            assert!(media(c, SECTION, true).is_err());
            assert!(media(c, &SECTION.replace("r:id='f'", "r:id='i'"), false).is_err());
            assert_eq!(
                media(
                    c,
                    &"<p><r><rPr><rFonts/></rPr><t>x</t></r></p>".repeat(513),
                    false
                ),
                Err(Error::Limit)
            );
        }
    }

    #[test]
    fn ct_177_grid_expansion() {
        let expected = vec![Block::Table(vec![vec![Cell {
            column: 0,
            span: 2,
            merge_start: None,
            paragraphs: vec!["AB".into()],
        }]])];
        for class in [Strict, Transitional] {
            for cols in [2, 1, 0] {
                let grid = "<gridCol/>".repeat(cols);
                let xml = format!("<tbl><tblGrid>{grid}</tblGrid><tr><tc><tcPr><gridSpan w:val='2'/></tcPr><p><r><t>AB</t></r></p></tc></tr></tbl>");
                assert_eq!(read(class, &xml).unwrap(), expected);
            }
        }
    }

    #[test]
    fn ct_177_both_neighbors_keep_positions_and_formatting() {
        let short = "<tr><tc><p><r><rPr><b/></rPr><t>A</t></r></p></tc></tr>";
        let wide = "<tr><tc><p/></tc><tc><tcPr><gridSpan w:val='2'/></tcPr><p><r><t>B</t></r></p></tc><tc><p><r><t>C</t></r></p></tc></tr>";
        let deleted = "<tr><trPr><del w:id='1' w:author='A'/></trPr><tc><tcPr><gridSpan w:val='9'/></tcPr><p><r><t>SECRET</t></r></p></tc></tr>";
        let xml = format!("<tbl><tblGrid><gridCol/></tblGrid>{short}{deleted}{wide}{short}</tbl>");
        for class in [Strict, Transitional] {
            let (blocks, _, styles) = flow_report(&mut document(class, &xml).unwrap()).unwrap();
            let [Block::Table(rows)] = blocks.as_slice() else {
                panic!()
            };
            assert_eq!(rows.len(), 3);
            for row in [&rows[0], &rows[2]] {
                assert_eq!(row.len(), 4);
                assert_eq!(row[0].paragraphs, ["A"]);
                for (x, cell) in row.iter().enumerate() {
                    assert_eq!((cell.column, cell.span, cell.merge_start), (x, 1, None));
                    if x > 0 {
                        assert!(cell.paragraphs.is_empty());
                    }
                }
            }
            assert_eq!(
                rows[1]
                    .iter()
                    .map(|c| (c.column, c.span))
                    .collect::<Vec<_>>(),
                [(0, 1), (1, 2), (3, 1)]
            );
            assert_eq!(rows[1][1].paragraphs, ["B"]);
            assert_eq!(rows[1][2].paragraphs, ["C"]);
            assert_eq!(styles.len(), 5);
            assert_eq!(styles[0].marks, [(0, 1, 1)]);
            assert_eq!(styles[4].marks, [(0, 1, 1)]);
            assert!(styles[1..4].iter().all(|s| s.marks.is_empty()));
        }
    }

    #[test]
    fn ct_177_grid_order_and_omitted_unit_span() {
        let split = "<tr><tc><p><r><t>A</t></r></p></tc><tc><p><r><t>B</t></r></p></tc></tr>";
        let joined = "<tr><tc><tcPr><gridSpan w:val='2'/></tcPr><p><r><t>AB</t></r></p></tc></tr>";
        for class in [Strict, Transitional] {
            for pair in [format!("{split}{joined}"), format!("{joined}{split}")] {
                let xml = format!("<tbl><tblGrid><gridCol/></tblGrid>{pair}</tbl>");
                let expected =
                    read(class, &xml.replace("<gridCol/>", "<gridCol/><gridCol/>")).unwrap();
                let unit = xml.replace("<tc><p>", "<tc><tcPr><gridSpan w:val='1'/></tcPr><p>");
                assert_eq!(read(class, &xml).unwrap(), expected);
                assert_eq!(read(class, &unit).unwrap(), expected);
                let [Block::Table(rows)] = expected.as_slice() else {
                    panic!()
                };
                let singles = &rows[usize::from(pair.starts_with(joined))];
                assert_eq!(singles.len(), 2);
                for (x, text) in ["A", "B"].into_iter().enumerate() {
                    assert_eq!((singles[x].column, singles[x].span), (x, 1));
                    assert_eq!(singles[x].paragraphs, [text]);
                }
            }
        }
    }

    #[test]
    fn ct_177_deleted_rows_do_not_define_the_grid() {
        let table = |rows: &str| format!("<tbl><tblGrid><gridCol/></tblGrid>{rows}</tbl>");
        let visible = "<tr><tc><tcPr><gridSpan w:val='2'/></tcPr><p><r><t>AB</t></r></p></tc></tr>";
        let hidden = "<p><r><t>SECRET</t></r></p>";
        for class in [Strict, Transitional] {
            let expected = read(class, &table(visible)).unwrap();
            for cells in [
                format!("<tc>{hidden}</tc><tc>{hidden}</tc>"),
                format!("<tc><tcPr><gridSpan w:val='2'/></tcPr>{hidden}</tc>"),
            ] {
                let row = format!("<tr><trPr><del w:id='1' w:author='A'/></trPr>{cells}</tr>");
                for rows in [format!("{row}{visible}"), format!("{visible}{row}")] {
                    let xml = table(&rows);
                    let (blocks, notes, styles) =
                        flow_report(&mut document(class, &xml).unwrap()).unwrap();
                    assert_eq!(blocks, expected);
                    assert!(notes.is_empty());
                    assert_eq!(styles.len(), 1);
                    assert_eq!(
                        crate::ooxml::visibility::visible_text(&mut document(class, &xml).unwrap())
                            .unwrap(),
                        "AB"
                    );
                }
            }
        }
    }

    #[test]
    fn ct_177_vertical_merge_is_not_a_padding_cell() {
        let start = "<tr><tc><tcPr><gridSpan w:val='2'/><vMerge w:val='restart'/></tcPr><p><r><t>A</t></r></p></tc></tr>";
        let next = "<tr><tc><tcPr><gridSpan w:val='2'/><vMerge/></tcPr><p/></tc></tr>";
        let table = |b: &str| format!("<tbl><tblGrid><gridCol/></tblGrid>{start}{b}</tbl>");
        for class in [Strict, Transitional] {
            let rows = read(class, &table(next)).unwrap();
            assert_eq!(
                rows,
                read(
                    class,
                    &table(&next.replace("vMerge/", "vMerge w:val='continue'/"))
                )
                .unwrap()
            );
            let [Block::Table(grid)] = rows.as_slice() else {
                panic!()
            };
            assert_eq!(grid.len(), 2);
            for row in grid {
                assert_eq!(row.len(), 1);
                assert_eq!(
                    (row[0].column, row[0].span, row[0].merge_start),
                    (0, 2, Some(0))
                );
            }
            for bad in [
                next.replace("val='2'", "val='1'"),
                next.replace("<vMerge/>", "<vMerge val='restart'/>"),
                next.replace("<tr>", "<tr><tc><p/></tc>"),
                next.replace("<p/>", "<p><r><t>B</t></r></p>"),
                format!("<tr><tc><p/></tc></tr>{next}"),
            ] {
                assert!(read(class, &table(&bad)).is_err());
            }
        }
    }

    #[test]
    fn ct_177_expansion_limits_and_malformed_grids() {
        let row = "<tr><tc><tcPr><gridSpan w:val='100'/></tcPr><p/></tc></tr>";
        let plain = "<tr><tc><p/></tc></tr>";
        let grid = |rows: &str| format!("<tbl><tblGrid><gridCol/></tblGrid>{rows}</tbl>");
        let exact = grid(&format!("{row}{}", plain.repeat(99)));
        for class in [Strict, Transitional] {
            let blocks = read(class, &exact).unwrap();
            let [Block::Table(rows)] = blocks.as_slice() else {
                panic!()
            };
            assert_eq!(rows.len(), 100);
            assert_eq!(rows[0][0].span, 100);
            assert_eq!(rows[99].len(), 100);
            assert_eq!(
                read(class, &(exact.clone() + &grid(plain))),
                Err(Error::Limit)
            );
            assert_eq!(
                read(class, &grid(&row.replace("100", "101"))),
                Err(Error::Limit)
            );
            assert_eq!(
                read(class, &grid(&row.replace("</tr>", "<tc><p/></tc></tr>"))),
                Err(Error::Limit)
            );
            for bad in [
                row.replace("100", "0"),
                row.replace("100", "-2"),
                row.replace("100", "18446744073709551615"),
                row.replace(" w:val='100'", ""),
                row.replace("w:val", "val"),
                row.replace("</tcPr>", "<gridSpan w:val='2'/></tcPr>"),
                format!("<tr/>{row}"),
                "<tr><tc><p/></tc><tc><p/></tc></tr>".into(),
            ] {
                assert!(read(class, &grid(&bad)).is_err());
            }
            let oversized = "<gridCol/>".repeat(101);
            assert_eq!(
                read(
                    class,
                    &format!("<tbl><tblGrid>{oversized}</tblGrid>{row}</tbl>")
                ),
                Err(Error::Limit)
            );
            assert!(read(class, &format!("<tbl><tblGrid/><tblGrid/>{row}</tbl>")).is_err());
            assert!(read(class, &format!("<tbl>{row}</tbl>")).is_err());
        }
    }
}
