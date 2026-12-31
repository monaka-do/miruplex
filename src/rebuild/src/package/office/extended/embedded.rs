//! A28-2: read-only, one-level chart workbooks. Nothing from the workbook
//! is added to the projection. The owning chart supplies every visible value.
use super::*;

const BOOK: &str = "xl/workbook.xml";
const SHEET: &str = "xl/worksheets/sheet1.xml";
const SST: &str = "xl/sharedStrings.xml";
const TABLE: &str = "xl/tables/table1.xml";
const TYPES_LIST: [(&str, &str); 8] = [
    (BOOK, "spreadsheetml.sheet.main+xml"),
    (SHEET, "spreadsheetml.worksheet+xml"),
    (SST, "spreadsheetml.sharedStrings+xml"),
    (TABLE, "spreadsheetml.table+xml"),
    ("xl/theme/theme1.xml", "theme+xml"),
    ("xl/styles.xml", "spreadsheetml.styles+xml"),
    ("docProps/app.xml", "extended-properties+xml"),
    ("docProps/core.xml", "core-properties+xml"),
];

pub(super) struct Shared {
    zip: Budget,
    cost: Ledger,
    sources: Ledger,
    edges: Ledger,
    seen: BTreeSet<u64>,
}

impl Shared {
    pub(super) fn new(doc: &Input, files: &Files) -> Checked<Self> {
        // No directory entries are accepted by the outer reader. Replay its
        // exact charges once; no refunds, including for the stored XLSX bytes.
        let mut shared = Self {
            zip: Budget {
                input: MAX_INPUT,
                entries: 512usize.checked_sub(files.len()).ok_or(LIMIT)?,
                part: MAX_XML,
                total: 24 << 20,
                allow_binary: false,
                extended: true,
            },
            cost: Ledger::new(25 << 20),
            sources: Ledger::new(24 * (64 << 10)),
            edges: Ledger::new(24 * 127),
            seen: BTreeSet::new(),
        };
        for (path, entry) in files {
            let size = entry.bytes.len();
            shared.zip.total = shared.zip.total.checked_sub(size).ok_or(LIMIT)?;
            if !shared.cost.charge(2048, path.len() as u64, 8, size as u64)
                || path.ends_with(".rels") && !shared.sources.charge(0, 0, 0, size as u64)
            {
                return Err(LIMIT);
            }
        }
        for links in doc.links.values() {
            if !shared.edges.charge(links.len() as u64, 0, 0, 0) {
                return Err(LIMIT);
            }
        }
        Ok(shared)
    }

    pub(super) fn verify(
        &mut self,
        entry: &Entry,
        chart: &Node,
        plot: &Node,
        left: &mut usize,
    ) -> Checked<()> {
        require(self.seen.insert(entry.id))?;
        let files = unpack_charged(
            &entry.bytes,
            &mut self.zip,
            &mut Stop::default(),
            &mut self.cost,
            ZipScope::Embedded,
        )?;
        // Only the table-bearing workbook profile is supported in this stage.
        if !files.contains_key(TABLE) && !files.contains_key("xl/worksheets/_rels/sheet1.xml.rels")
        {
            return Err(UNSUPPORTED);
        }
        require(files.len() == 12)?;
        let types = relationships::content_types_record(&files, true, &mut Stop::default(), None)?;
        for (path, kind) in TYPES_LIST {
            let mime = types.get(path).ok_or(INVALID)?;
            require(if path == "docProps/core.xml" {
                mime == "application/vnd.openxmlformats-package.core-properties+xml"
            } else {
                mime == &format!("{MIME}{kind}")
            })?;
        }
        let mut book_id = None;
        for (path, owner, roles) in [
            (
                "_rels/.rels",
                "",
                &[
                    ("officeDocument", BOOK),
                    ("extended-properties", "docProps/app.xml"),
                    ("metadata/core-properties", "docProps/core.xml"),
                ][..],
            ),
            (
                "xl/_rels/workbook.xml.rels",
                BOOK,
                &[
                    ("styles", "xl/styles.xml"),
                    ("theme", "xl/theme/theme1.xml"),
                    ("worksheet", SHEET),
                    ("sharedStrings", SST),
                ][..],
            ),
            (
                "xl/worksheets/_rels/sheet1.xml.rels",
                SHEET,
                &[("table", TABLE)][..],
            ),
        ] {
            let rel = files.get(path).ok_or(INVALID)?;
            if !self.sources.charge(0, 0, 0, rel.bytes.len() as u64) {
                return Err(LIMIT);
            }
            let links = read_links(owner, rel, &mut Stop::default(), &mut self.edges)?;
            require(links.len() == roles.len())?;
            for (role, dest) in roles {
                let ns = if *role == "metadata/core-properties" {
                    RELS
                } else {
                    TRANS
                };
                let ty = format!("{ns}/{role}");
                let (id, _) = links
                    .iter()
                    .find(|(_, l)| l.kind == ty && l.path == *dest)
                    .ok_or(INVALID)?;
                if *role == "worksheet" {
                    book_id = Some(id.clone())
                }
            }
        }
        let mut roots = BTreeMap::new();
        for (path, file) in &files {
            let mut part = document::parse(file)?;
            for event in part.events() {
                if let Event::Start(start) = event {
                    *left = left.checked_sub(1 + start.attributes.len()).ok_or(LIMIT)?;
                }
            }
            if !matches!(path.as_str(), BOOK | SHEET | SST | TABLE | "xl/styles.xml") {
                continue;
            }
            let allowed = match path.as_str() {
                BOOK => "http://schemas.microsoft.com/office/spreadsheetml/2010/11/main",
                SHEET => "http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac",
                _ => "",
            };
            if !allowed.is_empty() {
                crate::mce::unused_ignorable(&mut part, &[allowed])?;
            }
            // The data source must be unambiguous. Do not choose a
            // fallback branch of a workbook the chart author never saw.
            const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
            for event in part.events() {
                if let Event::Start(start) = event {
                    if start.name.uri.as_deref() == Some(MC)
                        || start
                            .attributes
                            .iter()
                            .any(|a| a.name.uri.as_deref() == Some(MC))
                        || start.name.local == "f"
                    {
                        return Err(UNSUPPORTED);
                    }
                }
            }
            let selected = crate::mce::select(&part, &[])?;
            // All elements and attributes were charged above, before selection.
            let node = selected_node(Profile::Transitional, file.id, selected, &mut 4096, false)?;
            roots.insert(path.as_str(), node);
        }
        let sheet = sheet_name(&roots[BOOK], book_id.ok_or(INVALID)?)?;
        let styles = &roots["xl/styles.xml"];
        styles.check("x:styleSheet", &[])?;
        order(
            styles,
            "x:numFmts x:fonts x:fills x:borders x:dxfs x:tableStyles x:colors",
        )?;
        let table = &roots[TABLE];
        table.check(
            "x:table",
            &["id", "name", "displayName", "ref", "totalsRowShown"],
        )?;
        order(table, "x:tableColumns x:tableStyleInfo")?;
        let cols = table.one("x:tableColumns")?;
        cols.check("x:tableColumns", &["count"])?;
        for col in &cols.children {
            col.leaf("x:tableColumn", &["id", "name"])?;
        }
        table.one("x:tableStyleInfo")?.leaf(
            "x:tableStyleInfo",
            &[
                "showFirstColumn",
                "showLastColumn",
                "showRowStripes",
                "showColumnStripes",
            ],
        )?;
        let cells = grid(&roots[SHEET], &roots[SST])?;
        match_cache(chart, plot, sheet, &cells)
    }
}

fn sheet_name(book: &Node, id: String) -> Checked<&str> {
    book.check("x:workbook", &[])?;
    order(
        book,
        "x:fileVersion x:workbookPr x:bookViews x:sheets x:calcPr",
    )?;
    book.one("x:fileVersion")?.leaf(
        "x:fileVersion",
        &["appName", "lastEdited", "lowestEdited", "rupBuild"],
    )?;
    book.one("x:workbookPr")?.leaf("x:workbookPr", &[])?;
    let views = book.one("x:bookViews")?;
    views.check("x:bookViews", &[])?;
    order(views, "x:workbookView")?;
    views.one("x:workbookView")?.leaf(
        "x:workbookView",
        &["xWindow", "yWindow", "windowWidth", "windowHeight"],
    )?;
    book.one("x:calcPr")?
        .leaf("x:calcPr", &["calcId", "concurrentCalc"])?;
    let sheets = book.one("x:sheets")?;
    sheets.check("x:sheets", &[])?;
    order(sheets, "x:sheet")?;
    let sheet = sheets.one("x:sheet")?;
    sheet.leaf("x:sheet", &["name", "sheetId", "r:id"])?;
    let name = sheet.get("name")?;
    require(
        sheet.get("r:id")? == id
            && sheets::uint(sheet.get("sheetId")?)? > 0
            && !name.is_empty()
            && name.len() <= 31
            && name.bytes().all(|v| v.is_ascii_alphanumeric() || v == b'_'),
    )?;
    Ok(name)
}

fn plain(n: &Node) -> Checked<&str> {
    require(n.children.is_empty() && n.attrs.is_empty())?;
    Ok(&n.text)
}

// Accept only an unformatted dense sheet, no formulas, hidden rows, custom
// columns, filters, conditional formatting or cell styles.
fn grid<'a>(sheet: &'a Node, sst: &'a Node) -> Checked<Vec<Vec<&'a str>>> {
    sheet.check("x:worksheet", &[])?;
    order(
        sheet,
        "x:dimension x:sheetViews x:sheetFormatPr x:sheetData x:pageMargins",
    )?;
    sheet.one("x:dimension")?.leaf("x:dimension", &["ref"])?;
    let views = sheet.one("x:sheetViews")?;
    views.check("x:sheetViews", &[])?;
    order(views, "x:sheetView")?;
    let view = views.one("x:sheetView")?;
    view.check("x:sheetView", &["tabSelected", "workbookViewId"])?;
    order(view, "x:selection")?;
    view.one("x:selection")?
        .leaf("x:selection", &["activeCell", "sqref"])?;
    let format = sheet.one("x:sheetFormatPr")?;
    format.leaf("x:sheetFormatPr", &["baseColWidth", "defaultRowHeight"])?;
    for key in ["baseColWidth", "defaultRowHeight"] {
        require(sheets::number(format.get(key)?)? > 0.)?;
    }
    sheet.one("x:pageMargins")?.leaf(
        "x:pageMargins",
        &["left", "right", "top", "bottom", "header", "footer"],
    )?;
    sst.check("x:sst", &["count", "uniqueCount"])?;
    require(sheets::uint(sst.get("uniqueCount")?)? as usize == sst.children.len())?;
    let mut strings = Vec::new();
    for si in &sst.children {
        si.check("x:si", &[])?;
        order(si, "x:t")?;
        let t = si.one("x:t")?;
        require(
            t.children.is_empty()
                && (t.attrs.is_empty()
                    || t.attrs.len() == 1 && t.attr("xml:space") == Some("preserve")),
        )?;
        strings.push(t.text.as_str());
    }
    let data = sheet.one("x:sheetData")?;
    data.check("x:sheetData", &[])?;
    require((2..=1025).contains(&data.children.len()))?;
    let width = data.children[0].children.len();
    require((2..=26).contains(&width))?;
    let range = format!(
        "A1:{}{}",
        char::from(b'A' + width as u8 - 1),
        data.children.len()
    );
    require(
        sheet.one("x:dimension")?.get("ref")? == range
            && sheets::uint(sst.get("count")?)? as usize == width + data.children.len() - 1,
    )?;
    let mut grid = Vec::new();
    for (i, row) in data.children.iter().enumerate() {
        row.check("x:row", &["r", "spans"])?;
        require(row.get("r")? == (i + 1).to_string() && row.children.len() == width)?;
        let mut cells = Vec::new();
        for (j, c) in row.children.iter().enumerate() {
            c.check("x:c", &["r", "t"])?;
            require(c.get("r")? == format!("{}{}", char::from(b'A' + j as u8), i + 1))?;
            order(c, "x:v")?;
            let v = plain(c.one("x:v")?)?;
            cells.push(if i == 0 || j == 0 {
                require(c.get("t")? == "s")?;
                *strings.get(sheets::uint(v)? as usize).ok_or(INVALID)?
            } else {
                require(c.attr("t").unwrap_or("n") == "n" && sheets::number(v)?.is_finite())?;
                v
            });
        }
        grid.push(cells);
    }
    Ok(grid)
}

fn match_cache(chart: &Node, plot: &Node, sheet: &str, cells: &[Vec<&str>]) -> Checked<()> {
    let ext = chart.one("c:externalData")?;
    ext.check("c:externalData", &["r:id"])?;
    order(ext, "c:autoUpdate")?;
    let auto = ext.one("c:autoUpdate")?;
    auto.leaf("c:autoUpdate", &["val"])?;
    require(auto.get("val")? == "0")?;
    let visible = chart.one("c:chart")?.one("c:plotVisOnly")?;
    visible.leaf("c:plotVisOnly", &["val"])?;
    require(visible.get("val")? == "1")?;
    let mut groups = plot.children.iter().filter(|n| n.name.ends_with("Chart"));
    let group = groups.next().ok_or(UNSUPPORTED)?;
    // §21.2.2.97 CT_LineChart cannot bind a bar-only direction.
    // Reject mixed chart grammar before trusting any embedded values.
    if (group.name == "c:lineChart" && group.child("c:barDir").is_some())
        || groups.next().is_some()
        || !matches!(
            group.name.as_str(),
            "c:barChart" | "c:doughnutChart" | "c:lineChart"
        )
    {
        return Err(UNSUPPORTED);
    }
    let series = group
        .children
        .iter()
        .filter(|n| n.name == "c:ser")
        .collect::<Vec<_>>();
    fn references(n: &Node) -> usize {
        usize::from(n.name == "c:f") + n.children.iter().map(references).sum::<usize>()
    }
    require(series.len() + 1 == cells[0].len() && references(chart) == 3 * series.len())?;
    for (i, ser) in series.into_iter().enumerate() {
        for key in ["c:idx", "c:order"] {
            let n = ser.one(key)?;
            n.leaf(key, &["val"])?;
            require(n.get("val")? == i.to_string())?;
        }
        for (kind, col) in [("c:tx", i + 1), ("c:cat", 0), ("c:val", i + 1)] {
            let source = ser.one(kind)?;
            source.check(kind, &[])?;
            let [reference] = source.children.as_slice() else {
                return Err(UNSUPPORTED);
            };
            let (tag, cache) = match (kind, reference.name.as_str()) {
                ("c:tx" | "c:cat", "c:strRef") => ("c:strRef", "c:strCache"),
                ("c:cat", "c:multiLvlStrRef") => ("c:multiLvlStrRef", "c:multiLvlStrCache"),
                ("c:val", "c:numRef") => ("c:numRef", "c:numCache"),
                _ => return Err(UNSUPPORTED),
            };
            reference.check(tag, &[])?;
            order(reference, &format!("c:f {cache}"))?;
            let letter = char::from(b'A' + col as u8);
            let (range, start, count) = if kind == "c:tx" {
                (format!("{sheet}!${letter}$1"), 0, 1)
            } else {
                (
                    format!("{sheet}!${letter}$2:${letter}${}", cells.len()),
                    1,
                    cells.len() - 1,
                )
            };
            require(plain(reference.one("c:f")?)? == range)?;
            let data = reference.one(cache)?;
            data.check(cache, &[])?;
            let multi = tag == "c:multiLvlStrRef";
            order(
                data,
                if multi {
                    "c:ptCount c:lvl"
                } else if kind == "c:val" {
                    "c:formatCode? c:ptCount c:pt+"
                } else {
                    "c:ptCount c:pt+"
                },
            )?;
            if let Some(format) = data.child("c:formatCode") {
                plain(format)?;
            }
            let size = data.one("c:ptCount")?;
            size.leaf("c:ptCount", &["val"])?;
            require(size.get("val")? == count.to_string())?;
            let points = if multi {
                let level = data.one("c:lvl")?;
                level.check("c:lvl", &[])?;
                order(level, "c:pt+")?;
                level
            } else {
                data
            };
            let mut used = 0;
            for point in points.children.iter().filter(|n| n.name == "c:pt") {
                point.check("c:pt", &["idx"])?;
                order(point, "c:v")?;
                require(
                    used < count
                        && point.get("idx")? == used.to_string()
                        && plain(point.one("c:v")?)? == cells[start + used][col],
                )?;
                used += 1;
            }
            require(used == count)?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    fn shared() -> Shared {
        let mut doc = Input {
            trial_safe: false,
            profile: Profile::Transitional,
            main: String::new(),
            roots: BTreeMap::new(),
            links: BTreeMap::new(),
            types: BTreeMap::new(),
        };
        doc.links.insert(
            "".into(),
            BTreeMap::from([(
                "r".into(),
                Link {
                    kind: String::new(),
                    path: String::new(),
                },
            )]),
        );
        let files = Files::from([(
            "_rels/.rels".into(),
            Entry {
                id: 1,
                bytes: vec![0; 10],
            },
        )]);
        let b = Shared::new(&doc, &files).unwrap();
        assert_eq!(b.zip.entries, 511);
        assert_eq!(b.zip.total, (24 << 20) - 10);
        assert_eq!(b.cost.used, 2048 + 11 * 8 + 10);
        assert_eq!(b.sources.used, 10);
        assert_eq!(b.edges.used, 1);
        b
    }

    #[test]
    fn a28_sibling_budgets_do_not_reset() {
        let mut writer = ZipWriter::new(Cursor::new(Vec::new()));
        writer.start_file("a.xml", FileOptions::default()).unwrap();
        writer.write_all(b"<a/>").unwrap();
        let bytes = writer.finish().unwrap().into_inner();
        let read = |b: &mut Shared| {
            unpack_charged(
                &bytes,
                &mut b.zip,
                &mut Stop::default(),
                &mut b.cost,
                ZipScope::Embedded,
            )
            .map(|f| f.len())
        };
        let fee = 2048 + 8 * 5 + 4;
        for (entries, total, cost) in [
            (1, 8, fee * 2),
            (2, 7, fee * 2),
            (2, 8, fee * 2 - 1),
            (2, 8, fee * 2),
        ] {
            let mut b = shared();
            b.zip.entries = entries;
            b.zip.total = total;
            b.cost = Ledger::new(cost);
            assert_eq!(read(&mut b), Ok(1));
            assert_eq!(
                read(&mut b),
                if entries == 2 && total == 8 && cost == fee * 2 {
                    Ok(1)
                } else {
                    Err(LIMIT)
                }
            );
        }
    }
}
