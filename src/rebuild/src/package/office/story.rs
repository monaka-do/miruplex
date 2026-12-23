//! Single-section Transitional stories, segmented by explicit breaks. Resolve each owner,
//! style chain and table grid before emitting any visible object.
use super::*;
use std::collections::{BTreeMap, BTreeSet};
mod palette;
mod picture;
mod styles;
mod table;
#[cfg(test)]
mod tests;
use styles::{Format, Styles};

fn supported(ok: bool) -> Checked<()> {
    if ok {
        Ok(())
    } else {
        Err(UNSUPPORTED)
    }
}

// Optional singletons in declaration order. Required fields also use one/get.
fn ordered(n: &Node, names: &[&str]) -> Checked<()> {
    let mut next = 0;
    for child in &n.children {
        let pos = names
            .iter()
            .position(|&s| s == child.name)
            .ok_or(child.err(Fault::Unsupported))?;
        if pos < next {
            return Err(child.err(Fault::Invalid));
        }
        next = pos + 1;
    }
    Ok(())
}
fn exact(n: &Node, name: &str, names: &[&str]) -> Checked<()> {
    n.check(name, &[])?;
    ordered(n, names)?;
    require(n.children.len() == names.len())
}
fn value(n: &Node) -> Checked<&str> {
    n.leaf(&n.name, &["w:val"])?;
    n.get("w:val")
}
fn flag(s: &str) -> Checked<bool> {
    match s {
        "1" | "true" | "on" => Ok(true),
        "0" | "false" | "off" => Ok(false),
        _ => Err(INVALID),
    }
}
fn on(n: &Node) -> Checked<bool> {
    n.leaf(&n.name, &["w:val"])?;
    flag(n.attr("w:val").unwrap_or("true"))
}
fn number(s: &str) -> Checked<u32> {
    require(!s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()))?;
    s.parse().map_err(|_| LIMIT)
}
fn hex(s: &str, len: usize) -> Checked<&str> {
    require(s.len() == len && s.bytes().all(|b| b.is_ascii_hexdigit()))?;
    Ok(s)
}
fn twips(n: &Node, k: &str) -> Checked<f64> {
    Ok(f64::from(number(n.get(k)?)?) / 15.)
}
fn at_node(n: &Node) -> (u64, usize, bool) {
    (n.part, n.byte, true)
}

// ISO/IEC 29500-1 §§17.3.1.12, 17.3.1.33, 17.6.11. The host reserves
// the first line (its rect already includes firstLine). Measured continuations
// recover the full width, using that rect's height as the line advance.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Region {
    Header,
    Paragraph { first_line: f64 },
    FixedBody,
    Footer,
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct Flow {
    region: Region,
    limit: f64,
    paging: Paging,
}

// The native projection preserves source order and space between blocks.
// Only the Reader can measure the number of wrapped lines. Never treat the
// virtual body coordinates as a rectangle ready to paint on a physical sheet.
#[derive(Clone, Copy, Debug, PartialEq, Default)]
struct Paging {
    top: f64,
    block: usize,
    y: f64,
    height: f64,
    flags: u8,
    before: f64,
}

const MAX_BLOCKS: usize = 4096;
const MAX_FRAGMENTS: f64 = 64.;
const TOLERANCE: f64 = 1e-7;

impl Flow {
    pub(super) fn wire(self) -> Value {
        let (role, indent) = match self.region {
            Region::Header => (0, 0.),
            Region::Paragraph { first_line } => (1, first_line),
            Region::FixedBody => (2, 0.),
            Region::Footer => (3, 0.),
        };
        json!([role, indent, self.limit])
    }
    pub(super) fn paging_wire(self) -> Value {
        let p = self.paging;
        json!([p.top, p.block, p.y, p.height, p.flags, p.before])
    }
    pub(super) fn vertical_bound(self, height: f64) -> f64 {
        match self.region {
            Region::Paragraph { .. } | Region::FixedBody => height * MAX_FRAGMENTS,
            _ => height,
        }
    }
    pub(super) fn check(self, item: &Item, height: f64) -> Checked<()> {
        let [x, y, w, h] = item.rect;
        let p = self.paging;
        // §17.3.1.12. Hanging is a separate non-negative continuation
        // inset. Keep the original first-line wire contract non-negative.
        if item.hanging != 0. {
            require(
                matches!(self.region, Region::Paragraph { first_line } if first_line == 0.)
                    && item.hanging > 0.
                    && item.hanging < w,
            )?;
        }
        require(p.top >= 0. && p.top < self.limit && self.limit <= height)?;
        if matches!(self.region, Region::Header | Region::Footer) {
            require(
                p == Paging {
                    top: p.top,
                    ..Paging::default()
                } && item.row == 0,
            )?;
            return require(if self.region == Region::Header {
                y + h <= p.top + TOLERANCE
            } else {
                y + TOLERANCE >= self.limit
            });
        }
        require(
            (1..=MAX_BLOCKS).contains(&p.block)
                && p.flags <= 7
                && p.before >= 0.
                && p.y + TOLERANCE >= p.top + p.before
                && p.height > 0.
                && p.height <= self.limit - p.top + TOLERANCE
                && p.y + p.height <= self.vertical_bound(height) + TOLERANCE
                && y + TOLERANCE >= p.y
                && y + h <= p.y + p.height + TOLERANCE,
        )?;
        if item.row > 0 {
            require(p.flags == 0 && p.before == 0.)?;
        }
        if let Region::Paragraph { first_line } = self.region {
            require(
                (0.0..=x).contains(&first_line)
                    && item.row == 0
                    && item.image.is_none()
                    && !item.text.is_empty()
                    && item.line == 0.
                    && y == p.y
                    && h == p.height,
            )?;
        }
        Ok(())
    }
}

// Verify grouped rectangles, including image + text, before serialization.
pub(super) fn check_page(items: &[Item], height: f64) -> Checked<()> {
    let mut previous: Option<Flow> = None;
    let mut table = false;
    for item in items {
        let current = item.flow.ok_or(INVALID)?;
        current.check(item, height)?;
        let p = current.paging;
        if let Some(prev) = previous {
            let q = prev.paging;
            require(current.limit == prev.limit && p.top == q.top)?;
            if prev.region == Region::Footer || current.region == Region::Header {
                require(current.region == prev.region)?;
            } else if p.block > 0 && q.block > 0 {
                if p.block == q.block {
                    require(
                        current == prev
                            && current.region == Region::FixedBody
                            && table == (item.row > 0),
                    )?;
                } else {
                    require(p.block > q.block && p.y + TOLERANCE >= q.y + q.height + p.before)?;
                }
            }
        }
        previous = Some(current);
        table = item.row > 0;
    }
    Ok(())
}

struct Section {
    size: [f64; 2],
    left: f64,
    top: f64,
    right: f64,
    bottom: f64,
    head: f64,
    foot: f64,
}
impl Section {
    fn read(n: &Node) -> Checked<Self> {
        n.check("w:sectPr", &["w:rsidR", "w:rsidRPr", "w:rsidSect"])?;
        for (s, _) in n.attrs.values() {
            hex(s, 8)?;
        }
        ordered(
            n,
            &[
                "w:headerReference",
                "w:footerReference",
                "w:pgSz",
                "w:pgMar",
                "w:pgNumType",
                "w:cols",
                "w:docGrid",
            ],
        )?;
        let sz = n.one("w:pgSz")?;
        // ISO/IEC 29500-1 §§17.6.12–13. Explicit portrait has the
        // same dimensions as omission. Do not ignore numbering overrides.
        sz.leaf("w:pgSz", &["w:w", "w:h", "w:orient"])?;
        match sz.attr("w:orient") {
            None | Some("portrait") => (),
            Some("landscape") => return Err(sz.err(Fault::Unsupported)),
            _ => return Err(sz.err(Fault::Invalid)),
        }
        if let Some(page) = n.child("w:pgNumType") {
            page.leaf("w:pgNumType", &[])?;
        }
        let m = n.one("w:pgMar")?;
        m.leaf(
            "w:pgMar",
            &[
                "w:top", "w:left", "w:bottom", "w:right", "w:header", "w:footer", "w:gutter",
            ],
        )?;
        supported(number(m.get("w:gutter")?)? == 0)?;
        // Continuous single column, no document grid snapping.
        if let Some(c) = n.child("w:cols") {
            c.leaf("w:cols", &["w:space"])?;
            twips(c, "w:space")?;
        }
        if let Some(g) = n.child("w:docGrid") {
            g.leaf("w:docGrid", &["w:linePitch"])?;
            twips(g, "w:linePitch")?;
        }
        Ok(Self {
            size: [twips(sz, "w:w")?, twips(sz, "w:h")?],
            left: twips(m, "w:left")?,
            right: twips(m, "w:right")?,
            top: twips(m, "w:top")?,
            bottom: twips(m, "w:bottom")?,
            head: twips(m, "w:header")?,
            foot: twips(m, "w:footer")?,
        })
    }
}

use super::compat::DrawingIds;
struct Owner<'a> {
    doc: &'a Input,
    path: &'a str,
    styles: &'a Styles<'a>,
    ids: &'a mut DrawingIds,
    images: BTreeSet<String>,
}
impl Owner<'_> {
    fn complete(&self) -> Checked<()> {
        require(self.doc.related(self.path, "image").len() == self.images.len())
    }

    fn paragraph(&mut self, n: &Node, mut base: Format) -> Checked<Paragraph> {
        n.check("w:p", &[])?;
        if n.children.len() > 512 {
            return Err(LIMIT);
        }
        let pp = n.child("w:pPr");
        self.styles.paragraph(&mut base, pp)?;
        let mut para = Paragraph {
            at: at_node(n),
            format: base.clone(),
            text: String::new(),
            picture: None,
            break_only: false,
        };
        for (i, run) in n.children.iter().enumerate() {
            if run.name == "w:pPr" {
                require(i == 0)?;
                continue;
            }
            // Tracked deletions, field instructions, fields and unknown wrappers
            // cannot be treated as ordinary text. Stop this path on any of them.
            if run.name != "w:r" {
                return Err(run.err(Fault::Unsupported));
            }
            run.check("w:r", &[])?;
            let mut fmt = base.clone();
            self.styles.run(&mut fmt, run.child("w:rPr"))?;
            for (j, child) in run.children.iter().enumerate() {
                match child.name.as_str() {
                    "w:rPr" => require(j == 0)?,
                    "w:t" => {
                        require(child.children.is_empty())?;
                        supported(child.attrs.keys().all(|k| k == "xml:space"))?;
                        let text = match child.attr("xml:space") {
                            Some("preserve") => &child.text,
                            Some("default") | None => {
                                child.text.trim_matches([' ', '\r', '\n', '\t'])
                            }
                            _ => return Err(child.err(Fault::Invalid)),
                        };
                        supported(!text.contains(['\r', '\n', '\t']))?;
                        if fmt.hidden || text.is_empty() {
                            continue;
                        }
                        supported(!para.break_only)?;
                        if para.text.is_empty() {
                            para.format = fmt.clone();
                        }
                        // Projection has one item per paragraph. Keep every visible run's
                        // provenance, using the leading visible style for the line.
                        para.format.trace_run(i, j, child, &fmt);
                        para.text.push_str(text);
                        if para.text.len() > 16384 || para.format.origin.len() > 1024 {
                            return Err(LIMIT);
                        }
                    }
                    "w:drawing" => {
                        let image = picture::read(self, child)?;
                        if !fmt.hidden && !image.hidden {
                            supported(
                                para.picture.is_none() && para.text.is_empty() && !para.break_only,
                            )?;
                            para.picture = Some(image);
                        }
                    }
                    "w:br" => {
                        child.leaf("w:br", &["w:type"])?;
                        supported(child.get("w:type")? == "page")?;
                        if !fmt.hidden {
                            supported(
                                !para.break_only
                                    && para.text.is_empty()
                                    && para.picture.is_none()
                                    && !base.page,
                            )?;
                            para.break_only = true;
                        }
                    }
                    _ => return Err(child.err(Fault::Unsupported)),
                }
            }
        }
        Ok(para)
    }
}

struct Paragraph {
    at: (u64, usize, bool),
    format: Format,
    text: String,
    picture: Option<picture::Image>,
    break_only: bool,
}
impl Paragraph {
    fn item(&self) -> Item {
        let f = &self.format;
        let mut origin = f.origin.clone();
        origin.insert("element".into(), self.at);
        let mut sources = vec![self.at.0];
        for &(id, _, _) in origin.values() {
            if !sources.contains(&id) {
                sources.push(id);
            }
        }
        Item {
            text: self.text.clone(),
            px: f.px,
            bold: f.bold,
            italic: f.italic,
            ink: f.ink.clone(),
            fill: f.fill.clone(),
            align: f.align,
            sources,
            origin,
            ..Item::default()
        }
    }
    fn height(&self) -> f64 {
        let f = &self.format;
        // Approximate a Japanese single-line box. w:lineRule=auto scales that box.
        (f.px * 1.25 * f.line).max(self.picture.as_ref().map_or(0., |p| p.h))
    }
    fn draw(&self, page: &mut Page, x: f64, y: f64, w: f64, flow: Flow) -> Checked<()> {
        let start = self.format.left + self.format.indent;
        let continuation = w - self.format.left - self.format.right;
        supported(x + start >= 0. && continuation > 0.)?;
        let x = x + start;
        let w = continuation - self.format.indent;
        let h = self.height();
        let left = self.picture.as_ref().map_or(0., |p| p.w);
        supported(w >= left)?;
        if !self.text.is_empty() {
            let mut item = self.item();
            supported(w - left > 8.)?;
            item.flow = Some(flow);
            if self.format.indent < 0. {
                supported(matches!(flow.region, Region::Paragraph { .. }))?;
                item.hanging = -self.format.indent;
            }
            item.rect = [x + left, y, w - left, h];
            page.items.push(item);
        }
        if let Some(image) = &self.picture {
            let shift = if self.text.is_empty() {
                match self.format.align {
                    1 => (w - left) / 2.,
                    2 => w - left,
                    _ => 0.,
                }
            } else {
                supported(self.format.align == 0)?;
                0.
            };
            let mut item = image.item(x + shift, y + (h - image.h) / 2.);
            item.flow = Some(flow);
            page.items.push(item);
        }
        Ok(())
    }
}

fn margin_story(
    doc: &Input,
    styles: &Styles<'_>,
    section: &Node,
    kind: &str,
    ids: &mut DrawingIds,
) -> Checked<Option<Paragraph>> {
    let refs = doc.related(&doc.main, kind);
    let Some(r) = section.child(&format!("w:{kind}Reference")) else {
        require(refs.is_empty())?;
        return Ok(None);
    };
    r.leaf(&r.name, &["w:type", "r:id"])?;
    supported(r.get("w:type")? == "default")?;
    let path = doc.resolve(&doc.main, r.get("r:id")?, kind)?;
    require(refs.len() == 1)?;
    let n = doc.root(path)?;
    exact(
        n,
        if kind == "header" { "w:hdr" } else { "w:ftr" },
        &["w:p"],
    )?;
    let mut owner = Owner {
        doc,
        path,
        styles,
        ids,
        images: BTreeSet::new(),
    };
    let p = owner.paragraph(n.one("w:p")?, styles.base.clone())?;
    supported(!p.break_only && !p.format.page)?;
    owner.complete()?;
    Ok(Some(p))
}
enum Block {
    Para(Box<Paragraph>),
    Grid(table::Grid),
}
struct Story {
    part: u64,
    section: Section,
    header: Option<Paragraph>,
    footer: Option<Paragraph>,
    pages: Vec<Vec<Block>>,
}
pub(super) fn read(doc: &Input) -> Checked<Projection> {
    inspect(doc, &mut DrawingIds::default())
}
pub(super) fn inspect(doc: &Input, ids: &mut DrawingIds) -> Checked<Projection> {
    supported(doc.profile == Profile::Transitional)?;
    supported(doc.related(&doc.main, "comments").is_empty())?;
    let root = doc.root(&doc.main)?;
    exact(root, "w:document", &["w:body"])?;
    let body = root.one("w:body")?;
    body.check("w:body", &[])?;
    let (last, blocks) = body.children.split_last().ok_or(INVALID)?;
    let section = Section::read(last)?;
    let theme = doc.root(doc.single(&doc.main, "theme")?)?;
    let styles = Styles::read(doc.root(doc.single(&doc.main, "styles")?)?, Some(theme))?;
    let mut owner = Owner {
        doc,
        path: &doc.main,
        styles: &styles,
        ids,
        images: BTreeSet::new(),
    };
    let mut pages = Vec::new();
    let mut page = Vec::new();
    for n in blocks {
        match n.name.as_str() {
            "w:p" => {
                let p = owner.paragraph(n, styles.base.clone())?;
                if p.break_only || (p.format.page && !page.is_empty()) {
                    pages.push(std::mem::take(&mut page));
                    if pages.len() >= 16 {
                        return Err(LIMIT);
                    }
                }
                if !p.break_only {
                    page.push(Block::Para(Box::new(p)));
                }
            }
            "w:tbl" => page.push(Block::Grid(table::read(&mut owner, n)?)),
            _ => return Err(n.err(Fault::Unsupported)),
        }
    }
    pages.push(page);
    owner.complete()?;
    let header = margin_story(doc, &styles, last, "header", ids)?;
    let footer = margin_story(doc, &styles, last, "footer", ids)?;
    Ok(place(Story {
        part: root.part,
        section,
        header,
        footer,
        pages,
    }))
}
fn place(story: Story) -> Projection {
    let s = story.section;
    let width = s.size[0] - s.left - s.right;
    supported(width > 0. && s.size[1] > s.top + s.bottom)?;
    let end = s.size[1] - s.bottom;
    let flow = |region| Flow {
        region,
        limit: end,
        paging: Paging {
            top: s.top,
            ..Paging::default()
        },
    };
    let mut pages = Vec::new();
    for blocks in story.pages {
        let mut page = Page {
            background: None,
            part: story.part,
            hidden: false,
            size: Some(s.size),
            items: Vec::new(),
        };
        if let Some(header) = &story.header {
            supported(s.head + header.height() <= s.top)?;
            header.draw(&mut page, s.left, s.head, width, flow(Region::Header))?;
        }
        let mut y = s.top;
        let mut after: f64 = 0.;
        if blocks.len() > MAX_BLOCKS {
            return Err(LIMIT);
        }
        for (index, block) in blocks.into_iter().enumerate() {
            let mut paging = Paging {
                top: s.top,
                block: index + 1,
                ..Paging::default()
            };
            match block {
                Block::Para(p) => {
                    y += after.max(p.format.before);
                    // A text + inline image pair must move as one fixed body block.
                    let region = if p.picture.is_some() {
                        Region::FixedBody
                    } else {
                        Region::Paragraph {
                            first_line: p.format.indent.max(0.),
                        }
                    };
                    paging.y = y;
                    paging.height = p.height();
                    paging.flags = u8::from(p.format.widow_control)
                        | (u8::from(p.format.keep_lines) << 1)
                        | (u8::from(p.format.keep_next) << 2);
                    paging.before = p.format.before;
                    p.draw(
                        &mut page,
                        s.left,
                        y,
                        width,
                        Flow {
                            paging,
                            ..flow(region)
                        },
                    )?;
                    y += paging.height;
                    after = p.format.after;
                }
                Block::Grid(grid) => {
                    paging.y = y + after;
                    y = grid.draw(
                        &mut page,
                        s.left,
                        paging.y,
                        width,
                        Flow {
                            paging,
                            ..flow(Region::FixedBody)
                        },
                    )?;
                    after = 0.;
                }
            }
            // A single grid or fixed block must fit on an empty physical sheet.
            // Aggregate overflow is resolved by the Reader after measuring text.
            supported(y - paging.y <= end - s.top + TOLERANCE)?;
            if y > s.size[1] * MAX_FRAGMENTS + TOLERANCE {
                return Err(LIMIT);
            }
        }
        if let Some(footer) = &story.footer {
            let y = s.size[1] - s.foot - footer.height();
            supported(y >= end)?;
            footer.draw(&mut page, s.left, y, width, flow(Region::Footer))?;
        }
        pages.push(page);
    }
    Ok(pages)
}
