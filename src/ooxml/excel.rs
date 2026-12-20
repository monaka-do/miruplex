//! X01 prototype. Explicit and inferred A1 addresses, raw numeric values and plain inline strings.
//! Two DOM passes over one UTF-8 worksheet (8 MiB, 512 merges, 65536 explicit cells). No X02 formatting or formula evaluation.
use super::{schema::Reader, walk, Attr, Document, Error, Event, Format, Result, Target};

const SHEET: &str = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml";

/// Zero-based column and row. Rectangles are half-open (exclusive right and bottom).
pub type Point = (u32, u32);
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rect(pub Point, pub Point);

pub(super) fn point(s: &str) -> Result<Point> {
    let n = s.bytes().take_while(u8::is_ascii_uppercase).count();
    let (letters, digits) = s.split_at(n);
    if !(1..=3).contains(&n)
        || digits.starts_with('0')
        || !digits.bytes().all(|b| b.is_ascii_digit())
    {
        return Err(Error::Broken);
    }
    let col = letters
        .bytes()
        .fold(0, |c, b| c * 26 + u32::from(b - b'A' + 1));
    let row = digits.parse::<u32>().map_err(|_| Error::Broken)?;
    if col > 16384 || !(1..=1048576).contains(&row) {
        return Err(Error::Broken);
    }
    Ok((col - 1, row - 1))
}

/// ISO/IEC 29500-1 §§18.3.1.73 and 18.3.1.4. Advance on every row
/// and cell, including empty, merged-away and off-screen entries. An explicit
/// address resets the cursor even if it precedes a previously visited address.
#[derive(Default)]
pub(super) struct Coordinates {
    seen_rows: Vec<u64>,
    row: u32,         // one-based, zero before the first row
    next_column: u32, // zero-based
}

impl Coordinates {
    pub(super) fn start_row(&mut self, reference: Option<&str>) -> Result<u32> {
        let row = match reference {
            Some(raw) => raw.parse::<u32>().map_err(|_| Error::Broken)?,
            None => self.row + 1,
        };
        if !(1..=1_048_576).contains(&row) {
            return Err(Error::Broken);
        }
        // Rows may be empty. Detect duplicates independently of cell positions,
        // using at most 16,384 words for the entire worksheet.
        let word = (row as usize - 1) / 64;
        let mask = 1u64 << ((row - 1) % 64);
        if word >= self.seen_rows.len() {
            self.seen_rows.resize((word + 1).next_power_of_two(), 0);
        }
        if self.seen_rows[word] & mask != 0 {
            return Err(Error::Broken);
        }
        self.seen_rows[word] |= mask;
        self.row = row;
        self.next_column = 0;
        Ok(row)
    }

    pub(super) fn cell(&mut self, reference: Option<&str>) -> Result<Point> {
        let row = self.row.checked_sub(1).ok_or(Error::Broken)?;
        let (x, y) = match reference {
            Some(raw) => point(raw)?,
            None => (self.next_column, row),
        };
        if y != row || x >= 16_384 {
            return Err(Error::Broken);
        }
        self.next_column = x + 1;
        Ok((x, y))
    }
}

impl Rect {
    pub(super) fn parse(s: &str) -> Result<Self> {
        let (a, b) = s.split_once(':').unwrap_or((s, s));
        let (x, y) = point(b)?;
        let rect = Self(point(a)?, (x + 1, y + 1));
        rect.intersect(rect).ok_or(Error::Broken)
    }

    pub(super) fn intersect(self, other: Self) -> Option<Self> {
        let Self((x, y), (u, v)) = self;
        let Self((a, b), (c, d)) = other;
        let start = (x.max(a), y.max(b));
        let end = (u.min(c), v.min(d));
        (start.0 < end.0 && start.1 < end.1).then_some(Self(start, end))
    }
}

// Bound pairwise overlap checks independently of sheet dimensions.
pub(super) fn add_merge(merges: &mut Vec<Rect>, reference: &str) -> Result<()> {
    if merges.len() >= 512 {
        return Err(Error::Limit);
    }
    let rect = Rect::parse(reference)?;
    if merges.iter().any(|m| m.intersect(rect).is_some()) {
        return Err(Error::Broken);
    }
    merges.push(rect);
    Ok(())
}

/// Only the top-left cell of a merged area contributes a value.
pub(super) fn clip(origin: Point, merges: &[Rect], view: Rect) -> Option<Rect> {
    let unit = Rect(origin, (origin.0 + 1, origin.1 + 1));
    let area = merges
        .iter()
        .copied()
        .find(|m| m.intersect(unit).is_some())
        .unwrap_or(unit);
    area.intersect(view).filter(|_| area.0 == origin)
}

#[derive(Debug, PartialEq, Eq)]
pub struct Cell {
    pub origin: Point,
    pub visible: Rect,
    /// False only for a merged region whose origin has no explicit c element.
    pub origin_present: bool,
    pub value: String,
}
#[derive(Debug, PartialEq, Eq)]
pub struct Grid {
    pub cells: Vec<Cell>,
}

fn attr<'a>(attrs: &[Attr<'a>], key: &str) -> Option<&'a str> {
    attrs
        .iter()
        .find(|a| a.name.uri.is_empty() && a.name.local == key)
        .map(|a| a.value)
}

// Reject the entire selected worksheet, including hidden merge origins outside
// the requested rectangle. A malformed flag must not default to visible.
pub(super) fn visible_attr(key: &str, qualified: bool, value: &str) -> Result<()> {
    let visible = match key {
        "state" => value == "visible",
        "hidden" | "zeroHeight" | "collapsed" => matches!(value, "0" | "false"),
        "ht" | "width" | "defaultRowHeight" | "defaultColWidth" | "baseColWidth" => {
            value.parse::<f64>().is_ok_and(|v| v.is_finite() && v > 0.)
        }
        _ => return Ok(()),
    };
    if qualified || !visible {
        return Err(Error::Unsupported);
    }
    Ok(())
}

// §18.3.1.87–88. The preview cannot select between several workbook windows.
pub(super) fn show_zeros(view_id: Option<&str>, flag: Option<&str>) -> Result<bool> {
    if view_id != Some("0") {
        return Err(Error::Unsupported);
    }
    match flag {
        None | Some("true" | "1") => Ok(true),
        Some("false" | "0") => Ok(false),
        _ => Err(Error::Unsupported),
    }
}

fn check_visible(attrs: &[Attr<'_>]) -> Result<()> {
    for attr in attrs {
        visible_attr(attr.name.local, !attr.name.uri.is_empty(), attr.value)?;
    }
    Ok(())
}

/// Sheet index follows the selected workbook order, independent of sheetId and filenames.
pub fn grid(doc: &mut Document, index: usize, range: &str) -> Result<Grid> {
    if doc.format() != Format::Excel {
        return Err(Error::Unsupported);
    }
    let view = Rect::parse(range)?;
    let class = doc.conformance();
    let ns = Format::Excel.namespace(class);
    let rel = class.relationships();
    doc.inspect_main(Reader::Tree)?;
    let mut selected = None;
    let mut i = 0;
    walk(doc.main_xml(), &[ns, rel], |event| {
        if let Event::Start { name, attrs, .. } = event {
            if name.uri == ns && name.local == "sheet" {
                if i == index {
                    check_visible(&attrs)?;
                    selected = attrs
                        .iter()
                        .find(|a| a.name.uri == rel && a.name.local == "id")
                        .map(|a| a.value.to_owned());
                }
                i += 1;
            }
        }
        Ok(())
    })?;
    let id = selected.ok_or(Error::Broken)?;
    let Target::Internal(part) = doc.resolve(&doc.main().clone(), &id, "worksheet", SHEET)? else {
        return Err(Error::Unsupported);
    };
    let data = doc.bytes(&part, 8 << 20)?;
    let xml = std::str::from_utf8(&data).map_err(|_| Error::Unsupported)?;
    read_sheet_with_formats(xml, ns, view, &super::values::Formats::load(doc, ns)?)
}

#[cfg(test)]
fn read_sheet(xml: &str, ns: &str, view: Rect) -> Result<Grid> {
    read_sheet_with_formats(xml, ns, view, &Default::default())
}

fn read_sheet_with_formats(
    xml: &str,
    ns: &str,
    view: Rect,
    formats: &super::values::Formats,
) -> Result<Grid> {
    let mut points = Vec::new();
    let mut merges: Vec<Rect> = Vec::new();
    let mut stack = Vec::new();
    let mut data = false;
    let mut root = false;
    let mut merged = false;
    let mut views = false;
    let mut zeros = None;
    let mut formula = false;
    let mut column_end = 0;
    let mut columns = false;
    let mut coordinates = Coordinates::default();
    let mut inline = false;
    let mut has_value = false;
    walk(xml, &[ns], |event| {
        match event {
            Event::Start { name, attrs, .. } => {
                if name.uri != ns {
                    return Err(Error::Broken);
                }
                if attrs.iter().any(|a| {
                    (a.name.local == "r"
                        && matches!(name.local, "row" | "c")
                        && !a.name.uri.is_empty())
                        || a.name.local == "showZeros"
                            && (name.local != "sheetView" || !a.name.uri.is_empty())
                }) {
                    return Err(Error::Unsupported);
                }
                let tag = match (stack.last().copied(), name.local) {
                    (None, "worksheet") if !root => {
                        root = true;
                        "worksheet"
                    }
                    (Some("worksheet"), "dimension") if !data => "dimension",
                    (Some("worksheet"), "sheetViews") if !data && !views => {
                        views = true;
                        "sheetViews"
                    }
                    (Some("sheetViews"), "sheetView") if zeros.is_none() => {
                        zeros = Some(show_zeros(
                            attr(&attrs, "workbookViewId"),
                            attr(&attrs, "showZeros"),
                        )?);
                        "sheetView"
                    }
                    (Some("sheetView"), "selection") => "selection",
                    (Some("worksheet"), "cols") if !data && !columns => {
                        check_visible(&attrs)?;
                        columns = true;
                        "cols"
                    }
                    (Some("cols"), "col") => {
                        check_visible(&attrs)?;
                        formats.get(attr(&attrs, "style"))?;
                        let bound = |key| {
                            attr(&attrs, key)
                                .ok_or(Error::Broken)?
                                .parse::<u32>()
                                .map_err(|_| Error::Broken)
                        };
                        let (min, max) = (bound("min")?, bound("max")?);
                        if min <= column_end || max < min || max > 16384 {
                            return Err(Error::Unsupported);
                        }
                        column_end = max;
                        "col"
                    }
                    (Some("worksheet"), "sheetData") if !data => {
                        data = true;
                        "sheetData"
                    }
                    (Some("sheetData"), "row") => {
                        check_visible(&attrs)?;
                        formats.row(attr(&attrs, "s"), attr(&attrs, "customFormat"))?;
                        coordinates.start_row(attr(&attrs, "r"))?;
                        "row"
                    }
                    (Some("row"), "c") => {
                        formats.get(attr(&attrs, "s"))?;
                        let origin = coordinates.cell(attr(&attrs, "r"))?;
                        inline = match attr(&attrs, "t").unwrap_or("n") {
                            "inlineStr" => true,
                            "n" => false,
                            _ => return Err(Error::Unsupported),
                        };
                        has_value = false;
                        formula = false;
                        if points.len() >= 65536 {
                            return Err(Error::Limit);
                        }
                        points.push(origin);
                        "c"
                    }
                    (Some("c"), "f") if !inline && !has_value && !formula => {
                        formula = true;
                        "f"
                    }
                    (Some("c"), "v") if !inline && !has_value => {
                        has_value = true;
                        "v"
                    }
                    (Some("c"), "is") if inline => "is",
                    (Some("is"), "t") if !has_value => {
                        has_value = true;
                        "t"
                    }
                    (Some("worksheet"), "mergeCells") if data && !merged => {
                        merged = true;
                        "mergeCells"
                    }
                    (Some("mergeCells"), "mergeCell") => {
                        add_merge(&mut merges, attr(&attrs, "ref").ok_or(Error::Broken)?)?;
                        "mergeCell"
                    }
                    _ => return Err(Error::Unsupported),
                };
                stack.push(tag);
            }
            Event::End { .. } => {
                stack.pop();
            }
            Event::Text { value, .. } => {
                if !matches!(stack.last(), Some(&"v" | &"t" | &"f")) && !value.trim().is_empty() {
                    return Err(Error::Broken);
                }
            }
        }
        Ok(())
    })?;
    if !data || (views && zeros.is_none()) || (columns && column_end == 0) {
        return Err(Error::Broken);
    }
    drop(coordinates);
    points.sort_unstable();
    if points.windows(2).any(|pair| pair[0] == pair[1]) {
        return Err(Error::Broken);
    }
    let mut cells = Vec::new();
    for area in &merges {
        if let Some(visible) = area
            .intersect(view)
            .filter(|_| points.binary_search(&area.0).is_err())
        {
            cells.push(Cell {
                origin: area.0,
                visible,
                origin_present: false,
                value: String::new(),
            });
        }
    }
    drop(points);
    // The same selected XML is replayed after checking the structure and all coordinates.
    let mut coordinates = Coordinates::default();
    let mut keep = false;
    let mut in_value = false;
    walk(xml, &[ns], |event| {
        match event {
            Event::Start { name, attrs, .. } if name.local == "row" => {
                coordinates.start_row(attr(&attrs, "r"))?;
            }
            Event::Start { name, attrs, .. } if name.local == "c" => {
                let origin = coordinates.cell(attr(&attrs, "r"))?;
                if let Some(visible) = clip(origin, &merges, view) {
                    cells.push(Cell {
                        origin,
                        visible,
                        origin_present: true,
                        value: String::new(),
                    });
                    keep = true;
                }
            }
            Event::Start { name, .. } if keep && matches!(name.local, "t" | "v") => in_value = true,
            Event::End { name, .. } if name.local == "c" => keep = false,
            Event::End { name, .. } if matches!(name.local, "t" | "v") => {
                if keep && name.local == "v" && zeros == Some(false) {
                    let value = &mut cells.last_mut().ok_or(Error::Broken)?.value;
                    if !value.is_empty() && super::values::numeric(value)? == 0. {
                        value.clear();
                    }
                }
                in_value = false;
            }
            Event::Text { value, .. } if keep && in_value => {
                cells.last_mut().ok_or(Error::Broken)?.value.push_str(value)
            }
            _ => (),
        }
        Ok(())
    })?;
    cells.sort_unstable_by_key(|c| c.origin);
    Ok(Grid { cells })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::Conformance;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    const BOTH: [Conformance; 2] = [Conformance::Strict, Conformance::Transitional];

    fn sample(c: Conformance, far: u32, extra: &str, kind: &str) -> Document {
        let ns = Format::Excel.namespace(c);
        let r = c.relationships();
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let mut write = |name: &str, text: String| {
            zip.start_file(name, FileOptions::default()).unwrap();
            zip.write_all(text.as_bytes()).unwrap();
        };
        let rel = |kind: &str, target: &str| {
            format!("<Relationships xmlns='{}'><Relationship Id='r7' Type='{r}/{kind}' Target='{target}'/></Relationships>",crate::opc::REL)
        };
        write("_rels/.rels", rel("officeDocument", "xl/workbook.xml"));
        write(
            "xl/_rels/workbook.xml.rels",
            rel(kind, "worksheets/sheet2.xml"),
        );
        write("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/xl/workbook.xml' ContentType='{}'/><Override PartName='/xl/worksheets/sheet2.xml' ContentType='{SHEET}'/></Types>",Format::Excel.mime()));
        write("xl/workbook.xml",format!("<workbook xmlns='{ns}' xmlns:r='{r}'><sheets><sheet name='Grid' sheetId='9' r:id='r7'/></sheets></workbook>"));
        write("xl/worksheets/sheet2.xml",format!("<worksheet xmlns='{ns}'><dimension ref='A2:XFD{far}'/><sheetData>
        <row r='2'><c r='A2' t='inlineStr'><is><t>売上</t></is></c><c r='D2'><v>0</v></c>{extra}</row>
        <row r='3'><c r='A3' t='inlineStr'><is><t>結合</t></is></c><c r='D3'><v>7</v></c></row>
        <row r='{far}'><c r='XFD{far}'><v>9</v></c></row>
        </sheetData><mergeCells count='1'><mergeCell ref='A3:C4'/></mergeCells></worksheet>"));
        Document::open(zip.finish().unwrap().into_inner()).unwrap()
    }

    #[test]
    fn x01_ok_sparse_clipping_and_retained_capacity() {
        for c in BOTH {
            let mut sizes = Vec::new();
            for far in [10, 1048576] {
                let mut doc = sample(c, far, "", "worksheet");
                let top = grid(&mut doc, 0, "A2:D2").unwrap();
                assert_eq!(
                    top.cells
                        .iter()
                        .map(|v| (v.origin, v.value.as_str()))
                        .collect::<Vec<_>>(),
                    [((0, 1), "売上"), ((3, 1), "0")]
                );
                assert_eq!(
                    grid(&mut doc, 0, "B4:D4").unwrap().cells,
                    [Cell {
                        origin: (0, 2),
                        visible: Rect((1, 3), (3, 4)),
                        origin_present: true,
                        value: "結合".into()
                    }]
                );
                assert!(grid(&mut doc, 0, "D4").unwrap().cells.is_empty());
                let all = grid(&mut doc, 0, &format!("A1:XFD{far}")).unwrap();
                assert_eq!(all.cells.len(), 5);
                assert_eq!(all.cells.last().unwrap().origin, (16383, far - 1));
                assert_eq!(all.cells.last().unwrap().value, "9");
                // Retained Vec and String capacities only. Temporary DOM and parse buffers are excluded.
                let bytes = all.cells.capacity() * std::mem::size_of::<Cell>()
                    + all.cells.iter().map(|c| c.value.capacity()).sum::<usize>();
                sizes.push(bytes);
            }
            assert_eq!(sizes[0], sizes[1]);
        }
    }

    #[test]
    fn ct_166_visible_column_merge_outside_view() {
        for c in BOTH {
            let ns = Format::Excel.namespace(c);
            let xml=format!("<worksheet xmlns='{ns}'><cols><col min='1' max='1' hidden='0'/></cols>
                <sheetData><row r='1'><c r='A1' t='inlineStr'><is><t>VALUE</t></is></c></row></sheetData>
                <mergeCells><mergeCell ref='A1:C2'/></mergeCells></worksheet>");
            let area = Rect::parse("B2:C2").unwrap();
            for visible in ["0", "false"] {
                let sheet = xml.replace("hidden='0'", &format!("hidden='{visible}'"));
                let grid = read_sheet(&sheet, ns, area).unwrap();
                assert_eq!(grid.cells.len(), 1);
                assert_eq!(grid.cells[0].value, "VALUE");
                assert_eq!(grid.cells[0].visible, area);
            }
            for bad in [
                "hidden='1'",
                "hidden='true'",
                "hidden='invalid'",
                "width='0'",
            ] {
                assert!(read_sheet(&xml.replace("hidden='0'", bad), ns, area).is_err());
            }
            for bad in [
                "max='0'",
                "max='16385'",
                "",
                "max='1'/><col min='1' max='2'",
            ] {
                assert!(read_sheet(&xml.replace("max='1'", bad), ns, area).is_err());
            }
        }
    }

    #[test]
    fn x01_ok_empty_merge_with_and_without_explicit_origin() {
        for c in BOTH {
            let ns = Format::Excel.namespace(c);
            for (data, present) in [
                ("<sheetData/>", false),
                ("<sheetData><row r='3'><c r='A3'/></row></sheetData>", true),
            ] {
                let xml=format!("<worksheet xmlns='{ns}'>{data}<mergeCells><mergeCell ref='A3:C4'/></mergeCells></worksheet>");
                let clipped = read_sheet(&xml, ns, Rect::parse("B4:D4").unwrap()).unwrap();
                assert_eq!(
                    clipped.cells,
                    [Cell {
                        origin: (0, 2),
                        visible: Rect((1, 3), (3, 4)),
                        origin_present: present,
                        value: String::new()
                    }]
                );
                assert!(read_sheet(&xml, ns, Rect::parse("D4").unwrap())
                    .unwrap()
                    .cells
                    .is_empty());
            }
        }
    }

    #[test]
    fn x01_reject_duplicate_outside_view_bad_address_or_wrong_link() {
        for c in BOTH {
            for (extra, kind) in [
                ("<c r='A2'/>", "worksheet"),
                ("<c r='XFE2'/>", "worksheet"),
                ("<c r='B3'/>", "worksheet"),
                ("", "image"),
            ] {
                assert_eq!(
                    grid(&mut sample(c, 10, extra, kind), 0, "B4:D4"),
                    Err(Error::Broken)
                );
            }
        }
    }
}
