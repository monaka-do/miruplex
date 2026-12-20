//! X02 values and X01 clipped projection. Plain XML only, explicit and inferred cell addresses, no recalculation.
//! Shared strings and styles use unique workbook relationships. Each referenced UTF-8 XML part is limited to 8 MiB.
mod paint;
use super::{
    excel::{add_merge, clip, show_zeros, visible_attr, Coordinates, Point, Rect},
    Conformance, Document, Error, Format, Result, Target,
};
use roxmltree::Node;
use std::{
    collections::{BTreeMap, BTreeSet},
    rc::Rc,
};

#[derive(Debug, PartialEq)]
pub enum Saved {
    Blank,
    Uncalculated,
    Number(f64),
    Boolean(bool),
    Inline(Rc<str>),
    FormulaString(Rc<str>),
    Shared(usize),
    Error(Rc<str>),
}
#[derive(Debug, PartialEq)]
pub struct Value {
    pub saved: Saved,
    pub formula: Option<String>,
    pub display: Rc<str>,
}
pub type Values = BTreeMap<String, Value>;

fn part(doc: &mut Document, id: Option<&str>, kind: &str) -> Result<String> {
    let mime = format!("application/vnd.openxmlformats-officedocument.spreadsheetml.{kind}+xml");
    let main = doc.main().clone();
    let p = if let Some(id) = id {
        let Target::Internal(p) = doc.resolve(&main, id, kind, &mime)? else {
            return Err(Error::Unsupported);
        };
        p
    } else {
        doc.unique_part(&main, kind, &mime)?
    };
    String::from_utf8(doc.bytes(&p, 8 << 20)?).map_err(|_| Error::Unsupported)
}

fn tree<'a>(xml: &'a str, ns: &str, root: &str) -> Result<roxmltree::Document<'a>> {
    let doc = crate::package::parse(xml)?;
    if !doc.root_element().has_tag_name((ns, root)) {
        return Err(Error::Broken);
    }
    for n in doc.descendants().filter(Node::is_element) {
        if root == "worksheet" {
            let name = n.tag_name().name();
            let parent = n.parent_element().map(|p| p.tag_name().name());
            if (name == "sheetView" && parent != Some("sheetViews"))
                || (name == "sheetViews" && n.parent() != Some(doc.root_element()))
                || n.attributes().any(|a| {
                    // A qualified lookalike must not become an inferred address.
                    (a.name() == "r" && matches!(name, "row" | "c") && a.namespace().is_some())
                        || a.name() == "showZeros"
                            && (name != "sheetView" || a.namespace().is_some())
                })
            {
                return Err(Error::Unsupported);
            }
        }
        // No rule evaluator. Even a cell with no s attribute may be masked by a dxf.
        if root == "worksheet" && n.has_tag_name("conditionalFormatting") {
            return Err(Error::Unsupported);
        }
        if root == "worksheet"
            && matches!(
                n.tag_name().name(),
                "row" | "col" | "sheetFormatPr" | "cols" | "sheetData" | "worksheet"
            )
        {
            check_visible(n)?;
        }
        if n.tag_name().namespace() != Some(ns)
            || n.attributes().any(|a| {
                a.namespace() == Some("http://schemas.openxmlformats.org/markup-compatibility/2006")
            })
        {
            return Err(Error::Unsupported);
        }
    }
    Ok(doc)
}

fn check_visible(node: Node<'_, '_>) -> Result<()> {
    for attr in node.attributes() {
        visible_attr(attr.name(), attr.namespace().is_some(), attr.value())?;
    }
    Ok(())
}

fn one<'a, 'b>(n: Node<'a, 'b>, tag: &str) -> Result<Option<Node<'a, 'b>>> {
    let mut items = n.children().filter(|n| n.has_tag_name(tag));
    let first = items.next();
    if items.next().is_some() {
        return Err(Error::Broken);
    }
    Ok(first)
}
fn required<'a, 'b>(n: Node<'a, 'b>, tag: &str) -> Result<Node<'a, 'b>> {
    one(n, tag)?.ok_or(Error::Broken)
}
#[cfg(test)]
thread_local! {
    // Count conversion of shared-string text into owned values, not XML DOM nodes.
    static OWNED_STRINGS: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

fn text(n: Node<'_, '_>) -> Result<String> {
    #[cfg(test)]
    if n.parent_element().is_some_and(|p| p.has_tag_name("si")) {
        OWNED_STRINGS.set(OWNED_STRINGS.get() + 1);
    }
    if n.children().any(|v| v.is_element()) {
        return Err(Error::Unsupported);
    }
    Ok(n.children()
        .filter(Node::is_text)
        .filter_map(|v| v.text())
        .collect())
}
fn plain_node<'a, 'b>(n: Node<'a, 'b>) -> Result<Node<'a, 'b>> {
    if n.children().any(|v| v.is_element() && !v.has_tag_name("t")) {
        return Err(Error::Unsupported);
    }
    let t = required(n, "t")?;
    if t.children().any(|v| v.is_element()) {
        return Err(Error::Unsupported);
    }
    Ok(t)
}

type SharedStrings = BTreeMap<usize, Rc<str>>;

/// Check the entire bounded DOM, even entries after the last required index.
/// Only materialize the selected strings. The maximum index never sizes an array.
fn shared_strings(doc: &mut Document, ns: &str, needed: &BTreeSet<usize>) -> Result<SharedStrings> {
    let mut strings = SharedStrings::new();
    if needed.is_empty() {
        return Ok(strings);
    }
    let xml = part(doc, None, "sharedStrings")?;
    let table = tree(&xml, ns, "sst")?;
    for (i, si) in table
        .root_element()
        .children()
        .filter(Node::is_element)
        .enumerate()
    {
        if !si.has_tag_name("si") {
            return Err(Error::Unsupported);
        }
        let t = plain_node(si)?;
        if needed.contains(&i) {
            strings.insert(i, text(t)?.into());
        }
    }
    if strings.len() != needed.len() {
        return Err(Error::Broken);
    }
    Ok(strings)
}
fn index(s: &str) -> Result<usize> {
    if !s.bytes().all(|b| b.is_ascii_digit()) {
        return Err(Error::Broken);
    }
    s.parse().map_err(|_| Error::Broken)
}

#[derive(Clone, Copy)]
enum Style {
    General,
    Percent,
    Time,
    Date,
}
#[derive(Clone, Copy)]
pub(super) struct Record {
    number: Style,
    paint: paint::Cell,
}
fn styles(xml: &str, ns: &str) -> Result<Vec<Record>> {
    let doc = tree(xml, ns, "styleSheet")?;
    let root = doc.root_element();
    let mut codes = BTreeMap::from([(0, Style::General)]);
    if let Some(formats) = one(root, "numFmts")? {
        for f in formats.children().filter(Node::is_element) {
            if !f.has_tag_name("numFmt") {
                return Err(Error::Unsupported);
            }
            let id = index(f.attribute("numFmtId").ok_or(Error::Broken)?)?;
            let fmt = match f.attribute("formatCode") {
                Some("0.0%") => Style::Percent,
                Some("hh:mm") => Style::Time,
                Some("yyyy-mm-dd") => Style::Date,
                _ => return Err(Error::Unsupported),
            };
            if id < 164 || codes.insert(id, fmt).is_some() {
                return Err(Error::Broken);
            }
        }
    }
    // Differential formats are separate from numFmts. Do not accept a number
    // format from an unhandled source (e.g. a table dxf).
    if root.descendants().any(|n| {
        n.has_tag_name("numFmt")
            && !n
                .parent()
                .is_some_and(|p| p.has_tag_name("numFmts") && p.parent() == Some(root))
    }) {
        return Err(Error::Unsupported);
    }
    // §18.8.45: xfId references cellStyleXfs, not cellXfs. Check both
    // records even for an explicit override. Unsupported masks fail closed
    // for the entire sheet, including unselected and unreferenced styles.
    let local = |xf: Node<'_, '_>| {
        if !xf.has_tag_name("xf") {
            return Err(Error::Unsupported);
        }
        let id = index(xf.attribute("numFmtId").unwrap_or("0"))?;
        codes.get(&id).copied().ok_or(Error::Unsupported)
    };
    let catalog = paint::Catalog::read(root)?;
    let mut parents = Vec::new();
    if let Some(list) = one(root, "cellStyleXfs")? {
        for xf in list.children().filter(Node::is_element) {
            if xf.has_attribute("xfId")
                || !matches!(xf.attribute("applyNumberFormat"), None | Some("1" | "true"))
            {
                return Err(Error::Unsupported);
            }
            if parents.len() >= 65536 {
                return Err(Error::Limit);
            }
            parents.push(Record {
                number: local(xf)?,
                paint: catalog.resolve(xf, None)?,
            });
        }
    }
    let mut formats = Vec::new();
    for xf in required(root, "cellXfs")?
        .children()
        .filter(Node::is_element)
    {
        let own = local(xf)?;
        let parent = xf
            .attribute("xfId")
            .map(|v| parents.get(index(v)?).copied().ok_or(Error::Broken))
            .transpose()?;
        if formats.len() >= 65536 {
            return Err(Error::Limit);
        }
        let paint = catalog.resolve(xf, parent.map(|p| p.paint))?;
        let parent = parent.map(|p| p.number);
        let number = match xf.attribute("applyNumberFormat") {
            Some("1" | "true") => own,
            Some("0" | "false") => parent.ok_or(Error::Unsupported)?,
            None if xf.has_attribute("numFmtId") => own,
            None => parent.unwrap_or(own),
            _ => return Err(Error::Unsupported),
        };
        formats.push(Record { number, paint });
    }
    if formats.is_empty() {
        return Err(Error::Broken);
    }
    Ok(formats)
}

#[derive(Default)]
pub(super) struct Formats(Option<Vec<Record>>);
impl Formats {
    pub(super) fn load(doc: &mut Document, ns: &str) -> Result<Self> {
        const MIME: &str = "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml";
        let Some(part) = doc.optional_part(&doc.main().clone(), "styles", MIME)? else {
            if doc.has_content_type(MIME) {
                return Err(Error::Broken);
            }
            return Ok(Self::default());
        };
        let data = doc.bytes(&part, 8 << 20)?;
        let xml = std::str::from_utf8(&data).map_err(|_| Error::Unsupported)?;
        Ok(Self(Some(styles(xml, ns)?)))
    }

    pub(super) fn get(&self, key: Option<&str>) -> Result<Record> {
        match &self.0 {
            None if key.is_none() => Ok(Record {
                number: Style::General,
                paint: Default::default(),
            }),
            None => Err(Error::Broken),
            Some(list) => list
                .get(index(key.unwrap_or("0"))?)
                .copied()
                .ok_or(Error::Broken),
        }
    }

    pub(super) fn row(&self, key: Option<&str>, custom: Option<&str>) -> Result<Record> {
        let style = self.get(key)?;
        match custom {
            Some("1" | "true") => Ok(style),
            None | Some("0" | "false") => self.get(None),
            _ => Err(Error::Unsupported),
        }
    }
}

#[derive(Clone, Copy)]
struct DateSystem {
    class: Conformance,
    epoch1904: bool,
}

impl DateSystem {
    // ISO 29500-1 §18.17.4.1–2: bounds include fractional days. For dates
    // before the epoch the serial day is the floor, not truncation toward zero.
    fn day(self, value: f64) -> Result<i32> {
        let (first, last) = if self.epoch1904 {
            (-695055., 2_957_003.999_988_4)
        } else {
            (-693593., 2_958_465.999_988_4)
        };
        if !(first..=last).contains(&value)
            || (self.class == Conformance::Transitional && value < 0.)
        {
            return Err(Error::Unsupported);
        }
        Ok(value.floor() as i32)
    }
}

fn date(value: f64, system: DateSystem) -> Result<String> {
    let serial = system.day(value)?;
    let before = |year: i32| {
        let y = year - 1;
        365 * y + y / 4 - y / 100 + y / 400
    };
    let mut days = if system.epoch1904 {
        before(1904) + serial
    } else if system.class == Conformance::Strict {
        before(1900) - 2 + serial // 1899-12-30
    } else {
        // Transitional Excel compatibility only. Day zero has no supported
        // calendar representation; the fictitious leap day is intentional.
        match serial {
            0 => return Err(Error::Unsupported),
            60 => return Ok("1900-02-29".into()),
            _ => before(1900) + serial - if serial < 60 { 1 } else { 2 },
        }
    };
    let (mut year, mut hi) = (1, 10000);
    while hi - year > 1 {
        let mid = (year + hi) / 2;
        if before(mid) <= days {
            year = mid;
        } else {
            hi = mid;
        }
    }
    days -= before(year);
    let feb = before(year + 1) - before(year) - 337;
    for (i, n) in [31, feb, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        .into_iter()
        .enumerate()
    {
        if days < n {
            return Ok(format!("{year:04}-{:02}-{:02}", i + 1, days + 1));
        }
        days -= n;
    }
    Err(Error::Broken)
}

pub(super) fn numeric(raw: &str) -> Result<f64> {
    let n = raw.parse::<f64>().map_err(|_| Error::Broken)?;
    if !n.is_finite() {
        return Err(Error::Broken);
    }
    Ok(n)
}

fn number(n: f64, raw: &str, style: Style, epoch: DateSystem) -> Result<(Saved, Rc<str>)> {
    let s = match style {
        Style::General => raw.to_owned(),
        Style::Percent => {
            // Shift three decimal places before rounding ties away from zero.
            // Multiplication in binary can put a decimal tie just below halfway.
            let scaled = format!("{n}e3")
                .parse::<f64>()
                .map_err(|_| Error::Unsupported)?;
            if !scaled.is_finite() {
                return Err(Error::Unsupported);
            }
            format!("{:.1}%", scaled.round() / 10.)
        }
        Style::Time => {
            let fraction = n - f64::from(epoch.day(n)?);
            let mins = (fraction * 1440.).round() as u32 % 1440;
            format!("{:02}:{:02}", mins / 60, mins % 60)
        }
        Style::Date => date(n, epoch)?,
    };
    Ok((Saved::Number(n), s.into()))
}

fn cell(
    c: Node<'_, '_>,
    strings: &SharedStrings,
    style: Style,
    epoch: DateSystem,
    zeros: bool,
) -> Result<Value> {
    if c.children()
        .any(|n| n.is_element() && !matches!(n.tag_name().name(), "v" | "f" | "is"))
    {
        return Err(Error::Unsupported);
    }
    let formula = one(c, "f")?.map(text).transpose()?;
    let raw = one(c, "v")?.map(text).transpose()?;
    let (saved, display) = match (
        c.attribute("t").unwrap_or("n"),
        raw.as_deref(),
        one(c, "is")?,
    ) {
        ("inlineStr", None, Some(is)) if formula.is_none() => {
            let v = Rc::<str>::from(text(plain_node(is)?)?);
            (Saved::Inline(v.clone()), v)
        }
        ("s", Some(v), None) if formula.is_none() => {
            let i = index(v)?;
            (
                Saved::Shared(i),
                strings.get(&i).ok_or(Error::Broken)?.clone(),
            )
        }
        // §18.18.11, §18.3.1.96: the cached result is literal text, not an SST
        // index or an instruction. An empty v is distinct from a missing v.
        ("str", Some(v), None) if formula.is_some() => {
            let value = Rc::<str>::from(v);
            (Saved::FormulaString(value.clone()), value)
        }
        // §18.18.11 and §18.3.1.96. Only accept the 0/1 cached forms.
        // showZeros controls numeric zero, not the Boolean FALSE.
        ("b", Some(v @ ("0" | "1")), None) => {
            let b = v == "1";
            (
                Saved::Boolean(b),
                Rc::from(if b { "TRUE" } else { "FALSE" }),
            )
        }
        ("e", Some(v), None) if !v.is_empty() => {
            // §18.17.3, Table 38. A malformed error must not turn into arbitrary text.
            if !matches!(
                v,
                "#DIV/0!"
                    | "#GETTING_DATA"
                    | "#N/A"
                    | "#NAME?"
                    | "#NULL!"
                    | "#NUM!"
                    | "#REF!"
                    | "#VALUE!"
            ) {
                return Err(Error::Unsupported);
            }
            let code = Rc::<str>::from(v);
            (Saved::Error(code.clone()), code)
        }
        ("n", None | Some(""), None) if formula.is_some() => {
            (Saved::Uncalculated, Rc::from("未計算"))
        }
        ("n", None | Some(""), None) => (Saved::Blank, Rc::from("")),
        ("n", Some(v), None) => {
            let n = numeric(v)?;
            if !zeros && n == 0. {
                return Ok(Value {
                    saved: Saved::Blank,
                    formula: None,
                    display: Rc::from(""),
                });
            }
            number(n, v, style, epoch)?
        }
        ("inlineStr" | "s" | "e" | "n", _, _) => return Err(Error::Broken),
        _ => return Err(Error::Unsupported),
    };
    Ok(Value {
        saved,
        formula,
        display,
    })
}

/// Missing cell = absent key. An explicit blank has Saved::Blank.
pub fn values(doc: &mut Document, sheet_index: usize) -> Result<Values> {
    project(doc, sheet_index, None, None)?
        .into_iter()
        .map(|c| Ok((c.address, c.value.ok_or(Error::Broken)?)))
        .collect()
}

#[derive(Debug, PartialEq)]
pub struct VisibleCell {
    pub address: String,
    pub origin: Point,
    pub visible: Rect,
    /// None only when a merged region has no explicit origin cell.
    pub value: Option<Value>,
}

/// Validate all explicit and inferred addresses, then decode only visible origins.
/// The query is an inclusive A1 range. Output rectangles are zero-based and half-open.
/// Styles are checked even for implicit formats. Shared strings are loaded on demand.
pub fn grid_values(
    doc: &mut Document,
    sheet_index: usize,
    range: &str,
) -> Result<Vec<VisibleCell>> {
    project(doc, sheet_index, Some(Rect::parse(range)?), None)
}

fn address((mut x, y): Point) -> String {
    let mut letters = Vec::new();
    loop {
        letters.push(char::from(b'A' + (x % 26) as u8));
        if x < 26 {
            break;
        }
        x = x / 26 - 1;
    }
    format!("{}{}", letters.into_iter().rev().collect::<String>(), y + 1)
}

pub(super) fn preview_grid(
    doc: &mut Document,
    sheet_index: usize,
    range: &str,
) -> Result<(Vec<VisibleCell>, Option<serde_json::Value>)> {
    let mut sheet = paint::Sheet::default();
    let cells = project(
        doc,
        sheet_index,
        Some(Rect::parse(range)?),
        Some(&mut sheet),
    )?;
    let layout = sheet.layout(&cells);
    Ok((cells, layout))
}

fn project(
    doc: &mut Document,
    sheet_index: usize,
    view: Option<Rect>,
    mut layout: Option<&mut paint::Sheet>,
) -> Result<Vec<VisibleCell>> {
    if doc.format() != Format::Excel {
        return Err(Error::Unsupported);
    }
    let ns = Format::Excel.namespace(doc.conformance());
    let (epoch, id) = {
        let book = tree(doc.main_xml(), ns, "workbook")?;
        let root = book.root_element();
        let epoch = match one(root, "workbookPr")?.and_then(|p| p.attribute("date1904")) {
            Some("1" | "true") => true,
            None | Some("0" | "false") => false,
            _ => return Err(Error::Broken),
        };
        let sheet = required(root, "sheets")?
            .children()
            .filter(|n| n.has_tag_name("sheet"))
            .nth(sheet_index)
            .ok_or(Error::Broken)?;
        check_visible(sheet)?;
        (
            DateSystem {
                class: doc.conformance(),
                epoch1904: epoch,
            },
            sheet
                .attribute((doc.conformance().relationships(), "id"))
                .ok_or(Error::Broken)?
                .to_owned(),
        )
    };
    let xml = part(doc, Some(&id), "worksheet")?;
    let sheet = tree(&xml, ns, "worksheet")?;
    let zeros = if let Some(views) = one(sheet.root_element(), "sheetViews")? {
        let view = required(views, "sheetView")?;
        show_zeros(
            view.attribute("workbookViewId"),
            view.attribute("showZeros"),
        )?
    } else {
        true
    };
    if let (Some(sheet_layout), Some(bounds)) = (layout.as_deref_mut(), view) {
        sheet_layout.measure(sheet.root_element(), bounds)?;
    }
    let mut merges = Vec::new();
    if view.is_some() {
        if let Some(list) = one(sheet.root_element(), "mergeCells")? {
            for m in list.children().filter(Node::is_element) {
                if !m.has_tag_name("mergeCell") {
                    return Err(Error::Unsupported);
                }
                add_merge(&mut merges, m.attribute("ref").ok_or(Error::Broken)?)?;
            }
        }
    }
    let formats = Formats::load(doc, ns)?;
    // §18.3.1.13: col@style is a default for unallocated cells. Check
    // references but do not force it onto existing explicit cell records.
    for col in sheet.descendants().filter(|n| n.has_tag_name("col")) {
        formats.get(col.attribute("style"))?;
    }
    let mut coordinates = Coordinates::default();
    let mut seen = BTreeSet::new();
    let mut selected = Vec::new();
    let mut needed = BTreeSet::new();
    for row in required(sheet.root_element(), "sheetData")?
        .children()
        .filter(Node::is_element)
    {
        if !row.has_tag_name("row") {
            return Err(Error::Unsupported);
        }
        coordinates.start_row(row.attribute("r"))?;
        let fallback = formats.row(row.attribute("s"), row.attribute("customFormat"))?;
        for c in row.children().filter(Node::is_element) {
            if !c.has_tag_name("c") {
                return Err(Error::Unsupported);
            }
            let style = match c.attribute("s") {
                Some(key) => formats.get(Some(key))?,
                None => fallback,
            };
            let origin = coordinates.cell(c.attribute("r"))?;
            if seen.len() >= 65536 {
                return Err(Error::Limit);
            }
            if !seen.insert(origin) {
                return Err(Error::Broken);
            }
            let bounds = view.unwrap_or(Rect((0, 0), (16384, 1048576)));
            if let Some(visible) = clip(origin, &merges, bounds) {
                if c.attribute("t") == Some("s") {
                    needed.insert(index(&text(required(c, "v")?)?)?);
                }
                selected.push((origin, visible, c, style));
            }
        }
    }
    let strings = shared_strings(doc, ns, &needed)?;
    let mut out = Vec::new();
    for (origin, visible, c, style) in selected {
        if let Some(sheet_layout) = layout.as_deref_mut() {
            if style.paint != paint::Cell::default() {
                sheet_layout.cells.insert(origin, style.paint);
            }
        }
        out.push(VisibleCell {
            address: address(origin),
            origin,
            visible,
            value: Some(cell(c, &strings, style.number, epoch, zeros)?),
        });
    }
    if let Some(bounds) = view {
        for m in merges {
            if let Some(visible) = m.intersect(bounds).filter(|_| !seen.contains(&m.0)) {
                out.push(VisibleCell {
                    address: address(m.0),
                    origin: m.0,
                    visible,
                    value: None,
                });
            }
        }
    }
    out.sort_unstable_by_key(|c| (c.origin.1, c.origin.0));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};
    const BOTH: [Conformance; 2] = [Conformance::Strict, Conformance::Transitional];

    fn sample(class: Conformance, epoch: bool, extra: &str) -> Document {
        fixture(class, epoch, extra, None)
    }

    fn fixture(
        class: Conformance,
        epoch: bool,
        extra: &str,
        joint: Option<(&str, &str)>,
    ) -> Document {
        with_strings(
            class,
            epoch,
            extra,
            joint,
            "<si><t>先頭</t></si><si><t>売上</t></si>",
        )
    }

    fn with_strings(
        class: Conformance,
        epoch: bool,
        extra: &str,
        joint: Option<(&str, &str)>,
        items: &str,
    ) -> Document {
        edited(class, epoch, extra, joint, items, |_, xml| xml)
    }

    fn edited(
        class: Conformance,
        epoch: bool,
        extra: &str,
        joint: Option<(&str, &str)>,
        items: &str,
        edit: impl Fn(&str, String) -> String,
    ) -> Document {
        let ns = Format::Excel.namespace(class);
        let r = class.relationships();
        let mut z = ZipWriter::new(Cursor::new(Vec::new()));
        let mut write = |path: &str, xml: String| {
            z.start_file(path, FileOptions::default()).unwrap();
            z.write_all(edit(path, xml).as_bytes()).unwrap();
        };
        let rel = |id: &str, kind: &str, file: &str| {
            format!("<Relationship Id='{id}' Type='{r}/{kind}' Target='{file}'/>")
        };
        let rels = |xml: String| {
            format!(
                "<Relationships xmlns='{}'>{xml}</Relationships>",
                crate::opc::REL
            )
        };
        write(
            "_rels/.rels",
            rels(rel("k", "officeDocument", "xl/main.xml")),
        );
        write("xl/main.xml",format!("<workbook xmlns='{ns}' xmlns:r='{r}'><workbookPr date1904='{epoch}'/><sheets><sheet name='A' sheetId='5' r:id='k'/></sheets></workbook>"));
        let mut types=format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/xl/main.xml' ContentType='{}'/>",Format::Excel.mime());
        let mut refs = String::new();
        for (id, kind, file) in [
            ("k", "worksheet", "worksheets/sheet2.xml"),
            ("p", "styles", "s.xml"),
            ("q", "sharedStrings", "str.xml"),
        ] {
            refs.push_str(&rel(id, kind, file));
            types.push_str(&format!("<Override PartName='/xl/{file}' ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.{kind}+xml'/>"));
        }
        write("[Content_Types].xml", types + "</Types>");
        write("xl/_rels/main.xml.rels", rels(refs));
        write("xl/str.xml", format!("<sst xmlns='{ns}'>{items}</sst>"));
        write("xl/s.xml",format!("<styleSheet xmlns='{ns}'><numFmts count='3'><numFmt numFmtId='164' formatCode='0.0%'/><numFmt numFmtId='166' formatCode='hh:mm'/><numFmt numFmtId='165' formatCode='yyyy-mm-dd'/></numFmts><cellXfs count='4'><xf/><xf numFmtId='164'/><xf numFmtId='166'/><xf numFmtId='165'/></cellXfs></styleSheet>"));
        let (rows, tail) = joint.unwrap_or(("", "<c r='D6' s='3'><v>60</v></c></row></sheetData>"));
        write("xl/worksheets/sheet2.xml",format!("<worksheet xmlns='{ns}'><sheetData>
        <row r='2'><c r='A2' t='s'><v>1</v></c><c r='D2'><v>0</v></c></row>
        {rows}<row r='5'><c r='A5'/><c r='B5' t='inlineStr'><is><t/></is></c>
        <c r='C5'><f>D2+1</f><v>1</v></c><c r='D5'><f>D2+2</f></c><c r='E5' t='e'><v>#N/A</v></c>{extra}</row>
        <row r='6'><c r='A6' s='1'><v>0.125</v></c><c r='B6' s='2'><v>0.125</v></c>
        <c r='C6' s='3'><v>1462</v></c>{tail}</worksheet>"));
        Document::open(z.finish().unwrap().into_inner()).unwrap()
    }

    #[test]
    fn preview_excel_reject_hidden() {
        for class in BOTH {
            for (sheet, prefix, row, valid) in [
                ("state='visible'", "", "hidden='0'", true),
                (
                    "",
                    "<cols><col min='1' max='1' hidden='0'/></cols>",
                    "",
                    true,
                ),
                ("state='hidden'", "", "", false),
                ("state='veryHidden'", "", "", false),
                ("state='unknown'", "", "", false),
                ("", "", "hidden='1'", false),
                ("", "", "hidden='true'", false),
                ("", "", "hidden='maybe'", false),
                ("", "", "ht='0'", false),
                (
                    "",
                    "<cols><col min='1' max='1' hidden='1'/></cols>",
                    "",
                    false,
                ),
                (
                    "",
                    "<cols><col min='1' max='1' width='0'/></cols>",
                    "",
                    false,
                ),
                (
                    "",
                    "<sheetFormatPr defaultRowHeight='15' zeroHeight='true'/>",
                    "",
                    false,
                ),
                ("", "<sheetFormatPr defaultRowHeight='0'/>", "", false),
                ("", "<sheetFormatPr defaultColWidth='0'/>", "", false),
            ] {
                let mut doc = edited(class, false, "", None, "", |path, xml| {
                    match path {
                    "xl/main.xml" => xml.replace("<workbookPr date1904='false'/>", "").replace("<sheet ", &format!("<sheet {sheet} ")),
                    "xl/worksheets/sheet2.xml" => format!("<worksheet xmlns='{}'>{prefix}<sheetData><row r='1' {row}><c r='A1' t='inlineStr'><is><t>HIDDEN_SENTINEL</t></is></c></row></sheetData></worksheet>",Format::Excel.namespace(class)),
                    _ => xml,
                }
                });
                let result = grid_values(&mut doc, 0, "A1");
                if valid {
                    assert_eq!(
                        &*result.unwrap()[0].value.as_ref().unwrap().display,
                        "HIDDEN_SENTINEL"
                    );
                } else {
                    assert_eq!(result, Err(Error::Unsupported), "{sheet} {prefix} {row}");
                }
                assert_eq!(crate::ooxml::excel::grid(&mut doc, 0, "A1").is_ok(), valid);
            }
        }
    }

    #[test]
    fn excel_formats_guard_implicit_and_clipped_merge_origins() {
        for class in BOTH {
            let ns = Format::Excel.namespace(class);
            for (case, expected) in [
                ("plain", Some("0.125")),
                ("row", Some("12.5%")),
                ("column", Some("0.125")),
                ("override", Some("0.125")),
                ("default", Some("12.5%")),
                ("inherit", Some("12.5%")),
                ("direct-mask", None),
                ("row-mask", None),
                ("column-mask", None),
                ("default-mask", None),
                ("inherit-mask", None),
                ("conditional", None),
                ("orphan", None),
                ("missing-parent", None),
                ("bad-row", None),
                ("bad-column", None),
                ("unknown-rule", None),
            ] {
                let mut doc = edited(class, false, "", None, "", |path, xml| match path {
                    "xl/main.xml" => xml.replace("<workbookPr date1904='false'/>", ""),
                    "xl/_rels/main.xml.rels" if case == "orphan" => {
                        xml.replace("/styles'", "/unrelated'")
                    }
                    "xl/s.xml" => {
                        let code = if case.ends_with("-mask") {
                            ";;;"
                        } else {
                            "0.0%"
                        };
                        let first = match case {
                            "default" | "default-mask" => "<xf numFmtId='164'/>",
                            "inherit" | "inherit-mask" => {
                                "<xf xfId='0' numFmtId='0' applyNumberFormat='0'/>"
                            }
                            "missing-parent" => "<xf xfId='1'/>",
                            _ => "<xf/>",
                        };
                        let dxf = if case == "conditional" {
                            "<dxfs count='1'><dxf><numFmt numFmtId='165' formatCode=';;;'/></dxf></dxfs>"
                        } else {
                            ""
                        };
                        format!("<styleSheet xmlns='{ns}'><numFmts count='1'><numFmt numFmtId='164' formatCode='{code}'/></numFmts>
                        <cellStyleXfs count='1'><xf numFmtId='164'/></cellStyleXfs>
                        <cellXfs count='2'>{first}<xf numFmtId='164'/></cellXfs>{dxf}</styleSheet>")
                    }
                    "xl/worksheets/sheet2.xml" => {
                        let cols = match case {
                            "column" | "column-mask" => {
                                "<cols><col min='1' max='1' style='1'/></cols>"
                            }
                            "bad-column" => "<cols><col min='1' max='1' style='2'/></cols>",
                            _ => "",
                        };
                        let row = match case {
                            "row" | "row-mask" | "override" => "customFormat='1' s='1'",
                            "bad-row" => "customFormat='1' s='2'",
                            _ => "",
                        };
                        let cell = match case {
                            "direct-mask" => "s='1'",
                            "override" => "s='0'",
                            _ => "",
                        };
                        let rule = if matches!(case, "conditional" | "unknown-rule") {
                            "<conditionalFormatting sqref='A1'><cfRule type='cellIs' dxfId='0' priority='1' operator='greaterThan'><formula>0</formula></cfRule></conditionalFormatting>"
                        } else {
                            ""
                        };
                        format!("<worksheet xmlns='{ns}'>{cols}<sheetData><row r='1' {row}><c r='A1' {cell}><v>0.125</v></c></row></sheetData>
                        <mergeCells><mergeCell ref='A1:C2'/></mergeCells>{rule}</worksheet>")
                    }
                    _ => xml,
                });
                let all = values(&mut doc, 0);
                if let Some(display) = expected {
                    assert_eq!(all.unwrap()["A1"].display.as_ref(), display, "{case}");
                } else {
                    assert!(all.is_err(), "{case}");
                }
                for range in ["A1:C2", "B2"] {
                    let result = grid_values(&mut doc, 0, range);
                    let raw = crate::ooxml::excel::grid(&mut doc, 0, range);
                    if let Some(display) = expected {
                        assert_eq!(
                            result.unwrap()[0].value.as_ref().unwrap().display.as_ref(),
                            display,
                            "{case}"
                        );
                        assert_eq!(raw.unwrap().cells[0].value, "0.125", "{case}");
                    } else {
                        assert!(result.is_err() && raw.is_err(), "{case} {range}");
                    }
                }
            }
        }
    }

    #[test]
    fn excel_sheet_view_zero_and_clipped_formula() {
        for class in BOTH {
            let ns = Format::Excel.namespace(class);
            for (views, visible) in [
                ("<sheetView workbookViewId='0'/>", Some(true)),
                (
                    "<sheetView workbookViewId='0' showZeros='true'/>",
                    Some(true),
                ),
                ("<sheetView workbookViewId='0' showZeros='1'/>", Some(true)),
                ("<sheetView workbookViewId='0' showZeros='0'/>", Some(false)),
                (
                    "<sheetView workbookViewId='0' showZeros='false'/>",
                    Some(false),
                ),
                ("<sheetView workbookViewId='0' showZeros='maybe'/>", None),
                (
                    "<sheetView workbookViewId='0'/><sheetView workbookViewId='1' showZeros='0'/>",
                    None,
                ),
                ("<sheetView workbookViewId='1' showZeros='0'/>", None),
                ("<sheetView showZeros='0'/>", None),
                ("", None),
            ] {
                let mut doc = edited(class, false, "", None, "", |path, xml| match path {
                    "xl/main.xml" => xml.replace("<workbookPr date1904='false'/>", ""),
                    "xl/worksheets/sheet2.xml" => format!(
                        "<worksheet xmlns='{ns}'><sheetViews>{views}</sheetViews>
                        <sheetData><row r='1'><c r='A1'><f>1-1</f><v>-0.0E1</v></c>
                        <c r='D1' s='1'><v>0</v></c><c r='E1' t='inlineStr'><is><t>0</t></is></c>
                        <c r='F1'><v>8</v></c></row></sheetData>
                        <mergeCells><mergeCell ref='A1:C2'/></mergeCells></worksheet>"
                    ),
                    _ => xml,
                });
                let all = values(&mut doc, 0);
                let clipped = grid_values(&mut doc, 0, "B2");
                let raw = crate::ooxml::excel::grid(&mut doc, 0, "A1:F2");
                let Some(visible) = visible else {
                    assert!(all.is_err() && clipped.is_err() && raw.is_err(), "{views}");
                    continue;
                };
                let all = all.unwrap();
                let cell = &all["A1"];
                assert_eq!(cell.formula.as_deref(), visible.then_some("1-1"));
                assert_eq!(
                    cell.saved,
                    if visible {
                        Saved::Number(0.)
                    } else {
                        Saved::Blank
                    }
                );
                assert_eq!(&*cell.display, if visible { "-0.0E1" } else { "" });
                assert_eq!(clipped.unwrap()[0].value.as_ref(), Some(cell));
                assert_eq!(&*all["D1"].display, if visible { "0.0%" } else { "" });
                assert_eq!(&*all["E1"].display, "0");
                assert_eq!(&*all["F1"].display, "8");
                let raw = raw.unwrap();
                assert_eq!(raw.cells[0].value, &*cell.display);
                assert_eq!(raw.cells[1].value, if visible { "0" } else { "" });
                assert_eq!(raw.cells[2].value, "0");
                assert_eq!(raw.cells[3].value, "8");
            }
            let mut doc = edited(
                class,
                false,
                "",
                None,
                "<si><t>0</t></si><si><t>0</t></si>",
                |_, xml| {
                    xml.replace("<sheetData>", "<sheetViews><sheetView workbookViewId='0' showZeros='0'/></sheetViews><sheetData>")
                },
            );
            let all = values(&mut doc, 0).unwrap();
            assert_eq!(&*all["A2"].display, "0");
            assert_eq!(all["D2"].saved, Saved::Blank);
            assert_eq!(all["D5"].saved, Saved::Uncalculated);
        }
    }

    #[test]
    fn excel_serial_epochs_and_limits() {
        for class in BOTH {
            for epoch in [false, true] {
                let check = |serial: &str| {
                    let extra = format!("<c r='F5' s='3'><v>{serial}</v></c>");
                    values(&mut sample(class, epoch, &extra), 0)
                        .map(|v| v["F5"].display.to_string())
                };
                let expected = match (class, epoch) {
                    (_, true) => ["1904-01-01", "1904-01-02", "1904-01-03"],
                    (Conformance::Strict, false) => ["1899-12-30", "1899-12-31", "1900-01-01"],
                    (Conformance::Transitional, false) => ["", "1900-01-01", "1900-01-02"],
                };
                for (serial, display) in ["0", "1", "2"].into_iter().zip(expected) {
                    if display.is_empty() {
                        assert_eq!(check(serial), Err(Error::Unsupported));
                    } else {
                        assert_eq!(check(serial).unwrap(), display);
                    }
                }
                let (first, last) = if epoch {
                    (-695055, 2957003)
                } else {
                    (-693593, 2958465)
                };
                if class == Conformance::Strict {
                    assert_eq!(check(&first.to_string()).unwrap(), "0001-01-01");
                    assert_eq!(
                        check("-4.25").unwrap(),
                        if epoch { "1903-12-27" } else { "1899-12-25" }
                    );
                    let all = values(
                        &mut sample(class, epoch, "<c r='F5' s='2'><v>-4.25</v></c>"),
                        0,
                    )
                    .unwrap();
                    assert_eq!(&*all["F5"].display, "18:00");
                } else {
                    assert_eq!(check("-1"), Err(Error::Unsupported));
                }
                assert_eq!(check(&(first - 1).to_string()), Err(Error::Unsupported));
                assert_eq!(check(&last.to_string()).unwrap(), "9999-12-31");
                assert_eq!(check(&format!("{last}.9999884")).unwrap(), "9999-12-31");
                assert_eq!(check(&format!("{last}.9999885")), Err(Error::Unsupported));
                assert_eq!(check(&(last + 1).to_string()), Err(Error::Unsupported));
            }
        }
    }

    fn refresh_book(class: Conformance, styles: &str, cells: &str) -> Document {
        let ns = Format::Excel.namespace(class);
        edited(class, false, "", None, "", |path, xml| {
            match path {
            "xl/s.xml" => format!("<styleSheet xmlns='{ns}'>{styles}</styleSheet>"),
            "xl/worksheets/sheet2.xml" => format!(
                "<worksheet xmlns='{ns}'><sheetViews><sheetView workbookViewId='0' showZeros='0'/></sheetViews>
                 <sheetData><row r='1'>{cells}</row></sheetData></worksheet>"
            ),
            _ => xml,
        }
        })
    }

    #[test]
    fn refresh_excel_boolean_only_and_cached() {
        for class in BOTH {
            let mut doc = refresh_book(
                class,
                "<cellXfs><xf/></cellXfs>",
                "<c r='A1' t='b'><v>0</v></c><c r='B1' t='b'><f>SECRET()</f><v>1</v></c>",
            );
            let (cells, layout) = preview_grid(&mut doc, 0, "A1:B1").unwrap();
            assert_eq!(cells.len(), 2);
            let layout = layout.unwrap();
            for (i, expected) in ["FALSE", "TRUE"].iter().enumerate() {
                let v = cells[i].value.as_ref().unwrap();
                assert_eq!(v.display.as_ref(), *expected);
                assert_eq!(v.saved, Saved::Boolean(i == 1));
                let id = layout["refs"][i].as_u64().unwrap() as usize;
                assert_eq!(layout["styles"][id]["align"], "center");
            }
            assert!(!layout.to_string().contains("SECRET"));
        }
    }

    #[test]
    fn refresh_excel_boolean_explicit_alignment_and_zero() {
        for class in BOTH {
            let mut doc = refresh_book(
                class,
                "<cellXfs><xf/><xf applyAlignment='1'><alignment horizontal='left'/></xf></cellXfs>",
                "<c r='A1' s='1' t='b'><f>SECRET()</f><v>0</v></c><c r='B1'><v>0</v></c>",
            );
            let (cells, layout) = preview_grid(&mut doc, 0, "A1:B1").unwrap();
            assert_eq!(cells[0].value.as_ref().unwrap().display.as_ref(), "FALSE");
            assert_eq!(cells[1].value.as_ref().unwrap().display.as_ref(), "");
            assert_eq!(layout.unwrap()["styles"][0]["align"], "left");
        }
    }

    #[test]
    fn refresh_excel_reject_malformed_boolean() {
        for class in BOTH {
            for content in [
                "<v>2</v>",
                "<v>01</v>",
                "<v>0.0</v>",
                "<v>SECRET</v>",
                "<v/>",
                "<f>A1</f>",
                "<v>1</v><v>0</v>",
                "<v>1</v><is><t>1</t></is>",
            ] {
                let extra = format!("<c r='F5' t='b'>{content}</c>");
                assert!(
                    preview_grid(&mut sample(class, false, &extra), 0, "F5").is_err(),
                    "{content}"
                );
            }
        }
    }

    #[test]
    fn refresh_excel_italic_wrap_inheritance_and_reset() {
        for class in BOTH {
            let mut doc = refresh_book(
                class,
                "<fonts><font/><font><i/></font><font><i val='false'/></font></fonts>
                 <cellStyleXfs><xf fontId='1'><alignment wrapText='true'/></xf></cellStyleXfs>
                 <cellXfs><xf/>
                    <xf xfId='0' fontId='2' applyFont='0' applyAlignment='0'><alignment wrapText='0'/></xf>
                    <xf xfId='0' fontId='2' applyFont='1' applyAlignment='1'><alignment wrapText='0'/></xf>
                 </cellXfs>",
                "<c r='A1' s='1'><v>1</v></c><c r='B1' s='2'><v>1</v></c><c r='C1'><v>1</v></c>",
            );
            let (_, layout) = preview_grid(&mut doc, 0, "A1:C1").unwrap();
            let layout = layout.unwrap();
            for (i, wrap) in [Some(true), Some(false), None].into_iter().enumerate() {
                let id = layout["refs"][i].as_u64().unwrap() as usize;
                let style = &layout["styles"][id];
                assert_eq!(style["italic"], i == 0);
                assert_eq!(style.get("wrap"), Some(&serde_json::json!(wrap)));
            }
        }
    }

    #[test]
    fn refresh_excel_reject_invalid_style_flags() {
        for class in BOTH {
            for styles in [
                "<fonts><font><i val='yes'/></font></fonts><cellXfs><xf/></cellXfs>",
                "<cellXfs><xf><alignment wrapText='9'/></xf></cellXfs>",
                "<cellXfs><xf applyAlignment='0'><alignment wrapText='9'/></xf></cellXfs>",
            ] {
                let mut doc = refresh_book(class, styles, "<c r='A1'><v>3</v></c>");
                assert!(preview_grid(&mut doc, 0, "A1").is_err(), "{styles}");
            }
        }
    }

    #[test]
    fn office_excel_formula_strings_are_literal_cached_values() {
        for class in BOTH {
            let mut doc = edited(
                class,
                false,
                "<c r='F5' t='str'><f>SECRET()</f><v>未達</v></c>
                <c r='G5' t='str'><f>SECRET()</f><v>0</v></c>
                <c r='H5' t='str'><f>SECRET()</f><v/></c>
                <c r='I5' t='str'><f>SECRET()</f><v>&lt;img&gt;</v></c>",
                None,
                "",
                |_, xml| {
                    xml.replace("<sheetData>", "<sheetViews><sheetView workbookViewId='0' showZeros='0'/></sheetViews><sheetData>")
                },
            );
            let (cells, layout) = preview_grid(&mut doc, 0, "F5:I5").unwrap();
            assert_eq!(cells.len(), 4);
            for (cell, expected) in cells.iter().zip(["未達", "0", "", "<img>"]) {
                let value = cell.value.as_ref().unwrap();
                assert_eq!(value.saved, Saved::FormulaString(expected.into()));
                assert_eq!(&*value.display, expected);
            }
            assert!(layout.is_none());
            for content in [
                "<v>0</v>",
                "<f>A1</f>",
                "<f>A1</f><v>0</v><v>1</v>",
                "<f>A1</f><f>A2</f><v>0</v>",
                "<f>A1</f><v>0</v><is><t>0</t></is>",
            ] {
                let extra = format!("<c r='F5' t='str'>{content}</c>");
                assert!(
                    preview_grid(&mut sample(class, false, &extra), 0, "F5").is_err(),
                    "{content}"
                );
            }
        }
    }

    #[test]
    fn office_excel_styles_project_only_visible_merged_origins() {
        use serde_json::json;
        for class in BOTH {
            let ns = Format::Excel.namespace(class);
            let (left, right) = if class == Conformance::Strict {
                ("start", "end")
            } else {
                ("left", "right")
            };
            let mut doc = edited(class, false, "", None, "", |path, xml| {
                match path {
                "xl/s.xml"=>format!("<styleSheet xmlns='{ns}'>
                    <fonts><font/><font><b/><sz val='14'/><color rgb='FF123456'/></font></fonts>
                    <fills><fill/><fill><patternFill patternType='solid'><fgColor rgb='FFABCDEF'/></patternFill></fill></fills>
                    <borders><border/><border><{left} style='thin'><color rgb='FF654321'/></{left}><{right} style='thin'><color rgb='FF876543'/></{right}></border></borders>
                    <cellStyleXfs><xf fontId='1' fillId='1' borderId='1'/></cellStyleXfs>
                    <cellXfs><xf/><xf xfId='0' fontId='0' applyFont='0' applyAlignment='1'><alignment vertical='center'/></xf></cellXfs>
                    </styleSheet>"),
                "xl/worksheets/sheet2.xml"=>format!("<worksheet xmlns='{ns}'><sheetViews><sheetView workbookViewId='0' showGridLines='0'/></sheetViews>
                    <sheetFormatPr defaultRowHeight='15'/><cols><col min='1' max='2' width='15'/></cols>
                    <sheetData><row r='1'><c r='A1' s='1'><v>17</v></c></row>
                    <row r='2' ht='21'><c r='C2' t='str'><f>SECRET()</f><v>未達</v></c></row></sheetData>
                    <mergeCells><mergeCell ref='A1:B3'/></mergeCells></worksheet>"),
                _=>xml
            }
            });
            let (cells, layout) = preview_grid(&mut doc, 0, "B2:C3").unwrap();
            let layout = layout.unwrap();
            assert_eq!(cells[0].visible, Rect((1, 1), (2, 3)));
            assert_eq!(layout["widths"], json!([105, 64]));
            assert_eq!(layout["heights"], json!([28, 20]));
            assert_eq!(layout["grid"], false);
            assert_eq!(layout["refs"], json!([0, 1]));
            assert_eq!(
                layout["styles"][0],
                json!({"fg":0x123456,"bg":0xabcdef,"size":140,"bold":true,"italic":false,"wrap":null,"edges":[null,0x876543,null,0x654321],"logical":class==Conformance::Strict,"dir":null,"align":"right","valign":"middle"})
            );
            assert_eq!(layout["styles"][1]["align"], "left");
            assert!(!layout.to_string().contains("SECRET"));
        }
    }

    #[test]
    fn office_excel_logical_and_physical_border_directions() {
        use serde_json::json;
        for class in BOTH {
            let ns = Format::Excel.namespace(class);
            let run = |sides: &str, order: &str| {
                let mut doc = edited(class, false, "", None, "", |path, xml| {
                    match path {
                    "xl/s.xml"=>format!("<styleSheet xmlns='{ns}'><borders><border>{sides}</border></borders>
                        <cellXfs><xf borderId='0'><alignment readingOrder='{order}'/></xf></cellXfs></styleSheet>"),
                    "xl/worksheets/sheet2.xml"=>format!("<worksheet xmlns='{ns}'><sheetViews><sheetView workbookViewId='0' rightToLeft='1'/></sheetViews>
                        <sheetData><row r='1'><c r='A1'><v>1</v></c></row></sheetData></worksheet>"),
                    _=>xml
                }
                });
                preview_grid(&mut doc, 0, "A1").map(|(_, layout)| layout.unwrap())
            };
            let logical="<start style='thin'><color rgb='FF010203'/></start><end style='thin'><color rgb='FF040506'/></end>";
            for (order, dir) in [("2", "rtl"), ("1", "ltr"), ("0", "auto")] {
                let layout = run(logical, order).unwrap();
                assert_eq!(layout["rtl"], true);
                let style = &layout["styles"][0];
                assert_eq!(style["logical"], true);
                assert_eq!(style["dir"], dir);
                assert_eq!(style["edges"], json!([null, 0x040506, null, 0x010203]));
            }
            let physical = "<left style='thin'/><right style='thin'/>";
            assert!(run(&format!("{logical}{physical}"), "2").is_err());
            assert!(run("<start/><start/>", "1").is_err());
            if class == Conformance::Transitional {
                assert_eq!(run(physical, "2").unwrap()["styles"][0]["logical"], false);
            } else {
                assert!(run(physical, "2").is_err());
            }
        }
    }

    #[test]
    fn excel_saved_errors_dates_and_unsupported_formats() {
        for class in BOTH {
            for (epoch, days) in [
                (
                    false,
                    match class {
                        Conformance::Strict => ["1900-02-27", "1900-02-28", "1900-03-01"],
                        Conformance::Transitional => ["1900-02-28", "1900-02-29", "1900-03-01"],
                    },
                ),
                (true, ["1904-02-29", "1904-03-01", "1904-03-02"]),
            ] {
                let extra = "<c r='F5' s='3'><v>59</v></c><c r='G5' s='3'><v>61</v></c>
                    <c r='H5' t='e'><f>1/0</f><v>#DIV/0!</v></c><c r='I5'><f>1+1</f><v>17</v></c>";
                let all = values(&mut sample(class, epoch, extra), 0).unwrap();
                assert_eq!(
                    [
                        &*all["F5"].display,
                        &*all["D6"].display,
                        &*all["G5"].display
                    ],
                    days
                );
                assert_eq!(all["H5"].saved, Saved::Error("#DIV/0!".into()));
                assert_eq!(&*all["H5"].display, "#DIV/0!");
                assert_eq!(&*all["I5"].display, "17");
            }
            for (ty, raw) in [("b", "2"), ("d", "2025-01-01"), ("e", "0")] {
                let extra = format!("<c r='F5' t='{ty}'><f>A1</f><v>{raw}</v></c>");
                assert_eq!(
                    values(&mut sample(class, false, &extra), 0),
                    Err(Error::Unsupported)
                );
            }
            for code in ["$#,##0.00", "#,##0", "0.00;[Red](0.00);;@"] {
                let mut doc = edited(class, false, "", None, "", |_, xml| {
                    xml.replace("0.0%", code)
                });
                for range in ["A6", "D2"] {
                    assert_eq!(
                        grid_values(&mut doc, 0, range),
                        Err(Error::Unsupported),
                        "{code} {range}"
                    );
                }
            }
        }
    }

    #[test]
    fn x02_ok_saved_display_and_formula() {
        for class in BOTH {
            for (epoch, day, leap) in [
                (
                    false,
                    "1904-01-01",
                    match class {
                        Conformance::Strict => "1900-02-28",
                        Conformance::Transitional => "1900-02-29",
                    },
                ),
                (true, "1908-01-02", "1904-03-01"),
            ] {
                let cells = values(&mut sample(class, epoch, ""), 0).unwrap();
                assert!(!cells.contains_key("B2"));
                for (key, saved, display) in [
                    ("A2", Saved::Shared(1), "売上"),
                    ("D2", Saved::Number(0.), "0"),
                    ("A5", Saved::Blank, ""),
                    ("B5", Saved::Inline("".into()), ""),
                    ("C5", Saved::Number(1.), "1"),
                    ("D5", Saved::Uncalculated, "未計算"),
                    ("E5", Saved::Error("#N/A".into()), "#N/A"),
                    ("A6", Saved::Number(0.125), "12.5%"),
                    ("B6", Saved::Number(0.125), "03:00"),
                    ("C6", Saved::Number(1462.), day),
                    ("D6", Saved::Number(60.), leap),
                ] {
                    assert_eq!(cells[key].saved, saved);
                    assert_eq!(&*cells[key].display, display);
                }
                assert_eq!(cells["C5"].formula.as_deref(), Some("D2+1"));
                assert_eq!(cells["D5"].formula.as_deref(), Some("D2+2"));
            }
        }
    }
    #[test]
    fn x02_ok_percent_rounds_ties_away_from_zero() {
        for class in BOTH {
            let extra="<c r='F5' s='1'><v>0.1224</v></c><c r='G5' s='1'><v>0.1225</v></c><c r='H5' s='1'><v>0.1226</v></c>
                <c r='I5' s='1'><v>-0.1224</v></c><c r='J5' s='1'><v>-0.1225</v></c><c r='K5' s='1'><v>-0.1226</v></c>";
            let cells = values(&mut sample(class, false, extra), 0).unwrap();
            for (addr, n, expected) in [
                ("F5", 0.1224, "12.2%"),
                ("G5", 0.1225, "12.3%"),
                ("H5", 0.1226, "12.3%"),
                ("I5", -0.1224, "-12.2%"),
                ("J5", -0.1225, "-12.3%"),
                ("K5", -0.1226, "-12.3%"),
            ] {
                assert_eq!(cells[addr].saved, Saved::Number(n));
                assert_eq!(&*cells[addr].display, expected);
            }
        }
    }

    #[test]
    fn x02_reject_bad_indices_duplicates_and_nonfinite() {
        for class in BOTH {
            for bad in [
                "<c r='F5' t='s'><v>2</v></c>",
                "<c r='F5' t='s'><v>-1</v></c>",
                "<c r='F5' s='4'/>",
                "<c r='F5'><v>NaN</v></c>",
                "<c r='A5'/>",
            ] {
                assert_eq!(
                    values(&mut sample(class, false, bad), 0),
                    Err(Error::Broken)
                );
            }
        }
    }

    const JOINT_ROWS: &str =
        "<row r='3'><c r='A3' t='s'><v>1</v></c><c r='D3'><v>4321</v></c></row>
        <row r='4'><c r='C4'><v>999</v></c></row>";
    const JOINT_TAIL: &str = "<c r='D6'/><c r='E6' s='1'><v>0.125</v></c></row>
        <row r='1048576'><c r='XFD1048576'><v>777</v></c></row></sheetData>
        <mergeCells><mergeCell ref='A3:C4'/></mergeCells>";

    fn bounds(Rect((x, y), (r, b)): Rect) -> [u32; 4] {
        [x, y, r, b]
    }

    #[test]
    fn jointexcel_ok_clipped_values() {
        use serde_json::json;
        for class in BOTH {
            let mut doc = fixture(class, false, "", Some((JOINT_ROWS, JOINT_TAIL)));
            let query = "B4:E6";
            let cells = grid_values(&mut doc, 0, query).unwrap();
            let expected = [
                ("A3", [1, 3, 3, 4], "売上", Saved::Shared(1)),
                ("B5", [1, 4, 2, 5], "", Saved::Inline("".into())),
                ("C5", [2, 4, 3, 5], "1", Saved::Number(1.)),
                ("D5", [3, 4, 4, 5], "未計算", Saved::Uncalculated),
                ("E5", [4, 4, 5, 5], "#N/A", Saved::Error("#N/A".into())),
                ("B6", [1, 5, 2, 6], "03:00", Saved::Number(0.125)),
                ("C6", [2, 5, 3, 6], "1904-01-01", Saved::Number(1462.)),
                ("D6", [3, 5, 4, 6], "", Saved::Blank),
                ("E6", [4, 5, 5, 6], "12.5%", Saved::Number(0.125)),
            ];
            assert_eq!(cells.len(), expected.len());
            let mut records = Vec::new();
            for (c, (key, rect, display, saved)) in cells.iter().zip(expected) {
                let value = c.value.as_ref().unwrap();
                assert_eq!(c.address, key);
                assert_eq!(bounds(c.visible), rect);
                assert_eq!(value.saved, saved);
                assert_eq!(&*value.display, display);
                let (state, raw) = match &value.saved {
                    Saved::Shared(i) => ("shared", json!(i)),
                    Saved::Inline(s) => ("inline", json!(&**s)),
                    Saved::FormulaString(s) => ("formula-string", json!(&**s)),
                    Saved::Blank => ("blank", json!(null)),
                    Saved::Error(s) => ("error", json!(&**s)),
                    Saved::Boolean(b) => ("boolean", json!(b)),
                    Saved::Number(n) => ("number", json!(n)),
                    Saved::Uncalculated => ("uncalculated", json!(null)),
                };
                records.push(json!({"address":c.address,"range":bounds(c.visible),"display":&*value.display,"state":state,"saved":raw}));
            }
            assert_eq!(
                cells[3].value.as_ref().unwrap().formula.as_deref(),
                Some("D2+2")
            );
            assert_eq!(
                grid_values(&mut doc, 0, "XFD1048576").unwrap()[0].address,
                "XFD1048576"
            );
            let zero = grid_values(&mut doc, 0, "B2:D2").unwrap();
            assert_eq!(zero.len(), 1);
            assert_eq!(zero[0].address, "D2");
            assert_eq!(zero[0].value.as_ref().unwrap().saved, Saved::Number(0.));
            let mut empty = fixture(class, false, "", Some(("", JOINT_TAIL)));
            let implicit = grid_values(&mut empty, 0, "B4:C4").unwrap();
            assert_eq!(implicit.len(), 1);
            assert_eq!(implicit[0].address, "A3");
            assert!(implicit[0].value.is_none());
            if let Some(dir) = std::env::var_os("MIRUPLEX_PROBE_DIR") {
                let file = match class {
                    Conformance::Strict => "joint-excel-strict.json",
                    Conformance::Transitional => "joint-excel.json",
                };
                std::fs::create_dir_all(&dir).unwrap();
                let result = json!({"range":bounds(Rect::parse(query).unwrap()),"cells":records});
                std::fs::write(
                    std::path::PathBuf::from(dir).join(file),
                    serde_json::to_vec_pretty(&result).unwrap(),
                )
                .unwrap();
            }
        }
    }

    #[test]
    fn jointexcel_reject_bad_origin_overlap_bad_style_and_duplicate() {
        for class in BOTH {
            let overlap =
                JOINT_TAIL.replace("</mergeCells>", "<mergeCell ref='C4:E5'/></mergeCells>");
            let style = JOINT_TAIL.replace("s='1'", "s='4'");
            for (rows, tail, extra) in [
                (
                    "<row r='3'><c r='A3' t='s'><v>2</v></c></row>",
                    JOINT_TAIL,
                    "",
                ),
                (JOINT_ROWS, &overlap, ""),
                (JOINT_ROWS, &style, ""),
                (JOINT_ROWS, JOINT_TAIL, "<c r='A5'/>"),
            ] {
                let mut doc = fixture(class, false, extra, Some((rows, tail)));
                assert_eq!(grid_values(&mut doc, 0, "B4:E6"), Err(Error::Broken));
            }
        }
    }
    #[test]
    fn nextexcel_ok_sparse_shared_index_and_reuse() {
        // Index 4096 is referenced by the clipped origin and by a visible cell.
        let items = format!(
            "<si><t>first</t></si>{}<si><t>last &amp; end</t></si>",
            "<si><t>unused</t></si>".repeat(4095)
        );
        let rows = JOINT_ROWS.replace("<v>1</v>", "<v>4096</v>");
        let tail = JOINT_TAIL.replace("<c r='D6'/>", "<c r='D6' t='s'><v>4096</v></c>");
        for class in BOTH {
            let mut doc = with_strings(
                class,
                false,
                "<c r='F5' t='s'><v>0</v></c>",
                Some((&rows, &tail)),
                &items,
            );
            for (range, expected) in [("D2", 0), ("B4:E6", 1), ("B4:F6", 2)] {
                OWNED_STRINGS.set(0);
                let cells = grid_values(&mut doc, 0, range).unwrap();
                assert_eq!(OWNED_STRINGS.get(), expected);
                if expected == 0 {
                    continue;
                }
                let lookup = |key: &str| {
                    cells
                        .iter()
                        .find(|c| c.address == key)
                        .unwrap()
                        .value
                        .as_ref()
                        .unwrap()
                };
                assert_eq!(lookup("A3").saved, Saved::Shared(4096));
                assert_eq!(&*lookup("A3").display, "last & end");
                assert!(Rc::ptr_eq(&lookup("A3").display, &lookup("D6").display));
                if expected == 2 {
                    assert_eq!(&*lookup("F5").display, "first");
                }
            }
        }
    }

    #[test]
    fn nextexcel_reject_remote_index_only_when_requested() {
        for class in BOTH {
            // Two entries: index 1 succeeds; index 2 is the first invalid index.
            for (idx, valid) in [(1, true), (2, false), (4294967295_u32, false)] {
                let tail = JOINT_TAIL.replace(
                    "r='XFD1048576'><v>777",
                    &format!("r='XFD1048576' t='s'><v>{idx}"),
                );
                let mut doc = fixture(class, false, "", Some((JOINT_ROWS, &tail)));
                let clipped = grid_values(&mut doc, 0, "B4:E6").unwrap();
                assert_eq!(clipped.len(), 9);
                assert_eq!(clipped[0].address, "A3");
                assert_eq!(clipped[0].value.as_ref().unwrap().saved, Saved::Shared(1));
                let remote = grid_values(&mut doc, 0, "XFD1048576");
                let all = values(&mut doc, 0);
                if valid {
                    assert_eq!(
                        remote.unwrap()[0].value.as_ref().unwrap().saved,
                        Saved::Shared(1)
                    );
                    assert_eq!(all.unwrap()["XFD1048576"].saved, Saved::Shared(1));
                } else {
                    assert_eq!(remote, Err(Error::Broken));
                    assert_eq!(all, Err(Error::Broken));
                }
            }
        }
    }

    #[test]
    fn nextexcel_reject_malformed_table_only_when_shared_cell_requested() {
        for class in BOTH {
            let items = "<si><t/></si><si><t>selected</t></si><si><t/><t/></si>";
            let mut doc = with_strings(class, false, "", None, items);
            // Even D2 with no s can inherit a mask. Both projections must read styles;
            // only A2 must also read the shared string table.
            let fixed = part(&mut doc, Some("k"), "worksheet").unwrap().len() as u64
                + part(&mut doc, None, "styles").unwrap().len() as u64;
            let sst = part(&mut doc, None, "sharedStrings").unwrap().len() as u64;
            let before = doc.expanded_bytes();
            let cells = grid_values(&mut doc, 0, "D2").unwrap();
            assert_eq!(doc.expanded_bytes() - before, fixed);
            assert_eq!(cells.len(), 1);
            assert_eq!(cells[0].address, "D2");
            let zero = cells[0].value.as_ref().unwrap();
            assert_eq!(zero.saved, Saved::Number(0.));
            assert_eq!(&*zero.display, "0");

            let before = doc.expanded_bytes();
            assert_eq!(grid_values(&mut doc, 0, "A2"), Err(Error::Broken));
            assert_eq!(doc.expanded_bytes() - before, fixed + sst);
        }
    }

    #[test]
    fn nextexcel_reject_invalid_unselected_structure() {
        for class in BOTH {
            for (suffix, error) in [
                ("<si>", Error::Broken),
                ("<si/>", Error::Broken),
                ("<si><t/><t/></si>", Error::Broken),
                ("<si><t><bad/></t></si>", Error::Unsupported),
                ("<si><r/></si>", Error::Unsupported),
                ("<wrong/>", Error::Unsupported),
                ("<si xmlns='urn:alien'><t/></si>", Error::Unsupported),
            ] {
                let items = format!("<si><t/></si><si><t>selected</t></si>{suffix}");
                let mut doc = with_strings(class, false, "", None, &items);
                assert_eq!(grid_values(&mut doc, 0, "A2"), Err(error));
            }
        }
    }

    fn coordinate_book(class: Conformance, rows: &str, tail: &str) -> Document {
        let ns = Format::Excel.namespace(class);
        edited(class, false, "", None, "", |path, xml| {
            if path == "xl/worksheets/sheet2.xml" {
                format!("<worksheet xmlns='{ns}'><sheetData>{rows}</sheetData>{tail}</worksheet>")
            } else if path == "xl/main.xml" {
                // X01's workbook grammar only accepts sheets. This leaves
                // date1904 at its default and keeps both coordinate paths live.
                xml.replace("<workbookPr date1904='false'/>", "")
            } else {
                xml
            }
        })
    }

    #[test]
    fn ct178_omitted_coordinates_match_explicit_sparse_rows() {
        for class in BOTH {
            let mut explicit = coordinate_book(class,
                "<row r='1'><c r='A1'><v>1</v></c><c r='B1'><v>2</v></c><c r='E1'/><c r='F1'><v>6</v></c></row>
                 <row r='2'/><row r='3'><c r='A3'/><c r='B3'><v>32</v></c></row>
                 <row r='9'><c r='Z9'><v>926</v></c><c r='AA9'><v>927</v></c></row>
                 <row r='10'><c r='A10'><v>101</v></c></row>", "");
            let mut inferred = coordinate_book(
                class,
                "<row><c><v>1</v></c><c><v>2</v></c><c r='E1'/><c><v>6</v></c></row>
                 <row/><row><c/><c><v>32</v></c></row>
                 <row r='9'><c r='Z9'><v>926</v></c><c><v>927</v></c></row>
                 <row><c><v>101</v></c></row>",
                "",
            );
            let range = "A1:AA10";
            let actual = preview_grid(&mut inferred, 0, range).unwrap();
            assert_eq!(actual, preview_grid(&mut explicit, 0, range).unwrap());
            assert_eq!(
                actual
                    .0
                    .iter()
                    .map(|v| (
                        v.address.as_str(),
                        v.value.as_ref().unwrap().display.as_ref()
                    ))
                    .collect::<Vec<_>>(),
                [
                    ("A1", "1"),
                    ("B1", "2"),
                    ("E1", ""),
                    ("F1", "6"),
                    ("A3", ""),
                    ("B3", "32"),
                    ("Z9", "926"),
                    ("AA9", "927"),
                    ("A10", "101")
                ]
            );
            assert_eq!(
                values(&mut inferred, 0).unwrap(),
                values(&mut explicit, 0).unwrap()
            );
            assert_eq!(
                crate::ooxml::excel::grid(&mut inferred, 0, range).unwrap(),
                crate::ooxml::excel::grid(&mut explicit, 0, range).unwrap()
            );
        }
    }

    #[test]
    fn ct178_row_heights_follow_omitted_row_numbers() {
        for class in BOTH {
            for rows in [
                "<row r='1' ht='21'/><row r='2'/><row r='4' ht='24'/><row r='5' ht='30'><c r='A5'><v>5</v></c></row>",
                "<row ht='21'/><row/><row r='4' ht='24'/><row ht='30'><c r='A5'><v>5</v></c></row>"
            ] {
                let mut doc = coordinate_book(class, rows, "");
                for (range,heights) in [("A1:A5",vec![28,20,20,32,40]), ("A4:A5",vec![32,40])] {
                    let (cells, layout) = preview_grid(&mut doc,0,range).unwrap();
                    assert_eq!(layout.unwrap()["heights"],serde_json::json!(heights));
                    assert_eq!(cells[0].address,"A5");
                }
            }
        }
    }

    #[test]
    fn ct178_clipped_inferred_merge_and_limits() {
        for class in BOTH {
            let mut doc = coordinate_book(
                class,
                "<row><c><v>11</v></c><c><v>12</v></c><c><v>13</v></c><c><v>14</v></c></row>
                 <row><c/><c/><c><v>23</v></c></row>
                 <row r='1048575'/><row><c r='XFC1048576'/><c><v>99</v></c></row>",
                "<mergeCells><mergeCell ref='B1:C2'/></mergeCells>",
            );
            for (range, origin, expected) in [
                ("C2", (1, 0), "12"),
                ("D1", (3, 0), "14"),
                ("XFD1048576", (16383, 1048575), "99"),
            ] {
                let (cells, _) = preview_grid(&mut doc, 0, range).unwrap();
                assert_eq!(cells.len(), 1);
                assert_eq!(cells[0].visible, Rect::parse(range).unwrap());
                assert_eq!(cells[0].origin, origin);
                assert_eq!(cells[0].value.as_ref().unwrap().display.as_ref(), expected);
                let grid = crate::ooxml::excel::grid(&mut doc, 0, range).unwrap();
                assert_eq!(grid.cells.len(), 1);
                assert!(grid.cells[0].origin_present);
                assert_eq!(grid.cells[0].origin, origin);
                assert_eq!(grid.cells[0].value, expected);
            }
        }
    }

    #[test]
    fn ct178_styles_cached_values_and_private_text_stay_in_their_cells() {
        for class in BOTH {
            let ns = Format::Excel.namespace(class);
            let mut doc = edited(
                class,
                false,
                "",
                None,
                "<si><t>PRIVATE</t></si><si><t>LABEL</t></si>",
                |path, xml| {
                    if path == "xl/worksheets/sheet2.xml" {
                        format!("<worksheet xmlns='{ns}'><sheetViews><sheetView workbookViewId='0' showZeros='0'/></sheetViews>
                    <sheetData><row s='1' customFormat='1'>
                    <c t='s'><v>0</v></c><c t='s'><v>1</v></c><c><v>0.125</v></c>
                    <c s='0'><f>SECRET()</f><v>17</v></c><c><v>0</v></c></row></sheetData></worksheet>")
                    } else {
                        xml
                    }
                },
            );
            let (cells, _) = preview_grid(&mut doc, 0, "B1:E1").unwrap();
            assert_eq!(
                cells
                    .iter()
                    .map(|v| (
                        v.address.as_str(),
                        v.value.as_ref().unwrap().display.as_ref()
                    ))
                    .collect::<Vec<_>>(),
                [("B1", "LABEL"), ("C1", "12.5%"), ("D1", "17"), ("E1", "")]
            );
        }
    }

    #[test]
    fn ct178_qualified_address_is_not_omitted() {
        for class in BOTH {
            let ns = Format::Excel.namespace(class);
            for rows in [
                format!("<row><c xmlns:x='{ns}' x:r='D1'><v>12345</v></c></row>"),
                format!("<row xmlns:x='{ns}' x:r='2'><c><v>12345</v></c></row>"),
            ] {
                let mut doc = coordinate_book(class, &rows, "");
                assert!(preview_grid(&mut doc, 0, "A1").is_err());
                assert!(crate::ooxml::excel::grid(&mut doc, 0, "A1").is_err());
            }
        }
    }

    #[test]
    fn ct178_unordered_explicit_coordinates_reset_the_cursor() {
        for class in BOTH {
            for rows in [
                "<row r='4' ht='24'><c r='D4'><v>44</v></c></row>
                 <row r='1' ht='30'><c r='C1'><v>13</v></c><c r='B1'><v>12</v></c></row>
                 <row r='2' ht='21'><c r='D2'><v>24</v></c><c r='A2'><v>21</v></c><c r='B2'><v>22</v></c></row>",
                "<row r='4' ht='24'><c r='D4'><v>44</v></c></row>
                 <row r='1' ht='30'><c r='C1'><v>13</v></c><c r='B1'><v>12</v></c></row>
                 <row ht='21'><c r='D2'><v>24</v></c><c r='A2'><v>21</v></c><c><v>22</v></c></row>",
            ] {
                let mut doc = coordinate_book(class, rows, "");
                let (cells, layout) = preview_grid(&mut doc, 0, "A1:D4").unwrap();
                assert_eq!(layout.unwrap()["heights"], serde_json::json!([40,28,20,32]));
                assert_eq!(cells.iter().map(|c| (c.address.as_str(),c.value.as_ref().unwrap().display.as_ref())).collect::<Vec<_>>(),
                    [("B1","12"),("C1","13"),("A2","21"),("B2","22"),("D2","24"),("D4","44")]);
                let clipped = crate::ooxml::excel::grid(&mut doc,0,"B1:B2").unwrap();
                assert_eq!(clipped.cells.iter().map(|c| (c.origin,c.value.as_str())).collect::<Vec<_>>(), [((1,0),"12"), ((1,1),"22")]);
            }
        }
    }

    #[test]
    fn ct178_invalid_coordinates_fail_even_outside_view() {
        for class in BOTH {
            for rows in [
                "<row r='1048576'/><row/>",
                "<row r='0'/>",
                "<row r='2'/><row r='1'/><row/>",
                "<row r='3'/><row r='1'/><row r='3'/>",
                "<row r='2'/><row r='2'/>",
                "<row><c r='A2'/></row>",
                "<row><c r='XFD1'/><c/></row>",
                "<row><c r='C1'/><c r='A1'/><c r='C1'/></row>",
                "<row><c r='B1'/><c r='A1'/><c/></row>",
                "<row><c/><c r='A1'/></row>",
                "<row><c r='D1'/><c/><c r='E1'/></row>",
                "<row><c r=''/></row>",
                "<row><c xmlns:x='urn:alien' x:r='K1'/></row>",
                "<row xmlns:x='urn:alien' x:r='2'><c/></row>",
                "<row hidden='1'><c><v>12345</v></c></row>",
            ] {
                let mut doc = coordinate_book(class, rows, "");
                assert!(preview_grid(&mut doc, 0, "F9").is_err(), "{rows}");
                assert!(values(&mut doc, 0).is_err(), "{rows}");
                assert!(
                    crate::ooxml::excel::grid(&mut doc, 0, "F9").is_err(),
                    "{rows}"
                );
            }
        }
    }

    #[test]
    fn ct178_inferred_cells_still_count_outside_view() {
        let rows = format!("<row>{}</row>", "<c/>".repeat(16_384)).repeat(4);
        for class in BOTH {
            let mut within = coordinate_book(class, &rows, "");
            let (cells, _) = preview_grid(&mut within, 0, "XFD4").unwrap();
            assert_eq!(cells.len(), 1);
            assert_eq!(cells[0].address, "XFD4");
            let mut over = coordinate_book(class, &format!("{rows}<row><c/></row>"), "");
            assert_eq!(preview_grid(&mut over, 0, "A1"), Err(Error::Limit));
            assert_eq!(
                crate::ooxml::excel::grid(&mut over, 0, "A1"),
                Err(Error::Limit)
            );
        }
    }
}
