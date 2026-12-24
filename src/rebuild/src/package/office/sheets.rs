//! X1: 数値と単一ビュー。書式・式・文字列は X2 まで推測しない。
use super::*;
use std::collections::{BTreeMap, BTreeSet};

const MAX_ROW: u32 = 1_048_576;
const MAX_COL: u32 = 16_384;

fn trim_xml(s: &str) -> &str {
    s.trim_matches([' ', '\t', '\r', '\n'])
}

pub(super) fn uint(s: &str) -> Checked<u32> {
    let s = trim_xml(s);
    // xs:unsignedInt の値域には -0 も含まれる。
    if let Some(digits) = s.strip_prefix('-') {
        require(!digits.is_empty() && digits.bytes().all(|d| d == b'0'))?;
        return Ok(0);
    }
    s.parse().map_err(|_| INVALID)
}

pub(super) fn flag(n: &Node, key: &str, default: bool) -> Checked<bool> {
    match n.attr(key).map(trim_xml) {
        None => Ok(default),
        Some("true" | "1") => Ok(true),
        Some("false" | "0") => Ok(false),
        _ => Err(n.err(Fault::Invalid)),
    }
}

pub(super) fn number(text: &str) -> Checked<f64> {
    let s = trim_xml(text);
    require(s.bytes().all(|b| b"0123456789+-.Ee".contains(&b)))?;
    let value: f64 = s.parse().map_err(|_| INVALID)?;
    // 0 への丸めで showZeros による誤抑止を起こさない。
    let exact_zero = value == 0.
        && !s
            .bytes()
            .take_while(|b| !matches!(b, b'e' | b'E'))
            .any(|b| matches!(b, b'1'..=b'9'));
    if exact_zero {
        Ok(0.)
    } else if value.is_normal() {
        Ok(value)
    } else {
        Err(UNSUPPORTED)
    }
}

// X1 の CT_Workbook / CT_Worksheet の順序と多重度。必須要素は one で検査。
pub(super) fn sequence(n: &Node, names: &[&str]) -> Checked<()> {
    let mut next = 0;
    for child in &n.children {
        let index = names
            .iter()
            .position(|&s| s == child.name)
            .ok_or_else(|| child.err(Fault::Unsupported))?;
        require(index >= next)?;
        next = index
            + usize::from(!matches!(
                child.name.as_str(),
                "x:cols" | "x:conditionalFormatting"
            ));
    }
    Ok(())
}

// X2 vocabulary can appear without a style part or a shared string table.
// Select before validation, never retry an invalid workbook on another path.
pub(super) fn needs_grid(doc: &Input) -> bool {
    doc.roots
        .get(&doc.main)
        .is_some_and(|w| w.child("x:definedNames").is_some())
        || doc
            .roots
            .values()
            .filter(|n| n.name == "x:worksheet")
            .any(|sheet| {
                sheet.children.iter().any(|n| match n.name.as_str() {
                    "x:pageMargins"
                    | "x:sheetFormatPr"
                    | "x:dataValidations"
                    | "x:conditionalFormatting"
                    | "x:extLst" => true,
                    "x:sheetViews" => n.children.iter().any(|v| v.child("x:pane").is_some()),
                    "x:cols" => n.children.iter().any(|c| c.attr("width").is_some()),
                    "x:sheetData" => n
                        .children
                        .iter()
                        .flat_map(|row| &row.children)
                        .any(|c| c.attr("t") == Some("b") || c.child("x:f").is_some()),
                    _ => false,
                })
            })
}

// §§18.2.19–20、12.3.24。ブックの所有関係と sheets の論理順だけを使用。
pub(super) fn read(doc: &Input) -> Checked<Projection> {
    let book = doc.root(&doc.main)?;
    book.check("x:workbook", &["conformance"])?;
    if let Some(class) = book.attr("conformance") {
        require(matches!(
            (doc.profile, class),
            (Profile::Strict, "strict") | (Profile::Transitional, "transitional")
        ))?;
    }
    sequence(book, &["x:bookViews", "x:sheets"])?;
    let mut view_count = 0;
    if let Some(views) = book.child("x:bookViews") {
        views.check("x:bookViews", &[])?;
        view_count = views.children.len();
        require(view_count > 0)?;
        for view in &views.children {
            view.leaf("x:workbookView", &[])?;
        }
    }
    let list = book.one("x:sheets")?;
    list.check("x:sheets", &[])?;
    require(!list.children.is_empty())?;
    let mut names = BTreeSet::new();
    let mut ids = BTreeSet::new();
    let mut links: BTreeMap<_, _> = doc.related(&doc.main, "worksheet").into_iter().collect();
    let mut paths = BTreeSet::new();
    let mut sheets = Vec::new();
    for entry in &list.children {
        entry.leaf("x:sheet", &["name", "sheetId", "r:id", "state"])?;
        let name = entry.get("name")?;
        // §22.9.2.19。未展開のエスケープを別名として扱わない。
        if name.as_bytes().windows(7).any(|w| {
            w.starts_with(b"_x") && w[2..6].iter().all(u8::is_ascii_hexdigit) && w[6] == b'_'
        }) {
            return Err(UNSUPPORTED);
        }
        require(!name.is_empty() && names.insert(name.to_lowercase()))?;
        require(ids.insert(uint(entry.get("sheetId")?)?))?;
        let path = links.remove(entry.get("r:id")?).ok_or(INVALID)?;
        require(paths.insert(path))?;
        let hidden = match entry.attr("state").unwrap_or("visible") {
            "visible" => false,
            "hidden" | "veryHidden" => true,
            _ => return Err(entry.err(Fault::Invalid)),
        };
        sheets.push(worksheet(doc.root(path)?, hidden, view_count)?);
    }
    require(links.is_empty())?;
    // 未選択シートの検査も完了してから表示可否を決める。
    // 同じ ID の再定義も X1 の単一ビューには含めない。
    if view_count > 1
        || sheets.iter().any(|s| s.multiple_views)
        || !sheets.iter().any(|sheet| !sheet.hidden)
    {
        return Err(UNSUPPORTED);
    }
    Ok(sheets
        .into_iter()
        .map(|sheet| layout(sheet, book.part))
        .collect())
}

// 部品ID、属性または要素の先頭バイト、明示の有無。省略時も原文位置を保持。
type Origin = (u64, usize, bool);

struct Sheet {
    part: u64,
    hidden: bool,
    view_zeros: (bool, Origin),
    multiple_views: bool,
    columns: Columns,
    rows: BTreeMap<u32, Row>,
}

struct Row {
    address: Origin,
    hidden: bool,
    points: Option<f64>,
    cells: BTreeMap<u32, Cell>,
}

struct Cell {
    address: Origin,
    value: Option<(f64, Origin)>,
}

// §18.3.1.87。workbookViewId は bookViews の 0 始まりの添字。
fn worksheet(n: &Node, hidden: bool, view_count: usize) -> Checked<Sheet> {
    n.check("x:worksheet", &[])?;
    sequence(n, &["x:sheetViews", "x:cols", "x:sheetData"])?;
    // ビュー自体がなければワークシート開始を暗黙値の出所とする。
    let mut view_zeros = (true, n.origin("showZeros"));
    let mut multiple_views = false;
    if let Some(views) = n.child("x:sheetViews") {
        views.check("x:sheetViews", &[])?;
        require(!views.children.is_empty())?;
        multiple_views = views.children.len() > 1;
        for view in &views.children {
            view.leaf("x:sheetView", &["workbookViewId", "showZeros"])?;
            let id = uint(view.get("workbookViewId")?)?;
            require((id as usize) < view_count)?;
            view_zeros = (flag(view, "showZeros", true)?, view.origin("showZeros"));
        }
    }
    let columns = Columns::read(n)?;
    let data = n.one("x:sheetData")?;
    data.check("x:sheetData", &[])?;
    let mut rows = BTreeMap::new();
    let mut row = 0;
    for r in &data.children {
        r.check("x:row", &["r", "hidden", "ht", "customHeight"])?;
        row = r.attr("r").map(uint).transpose()?.unwrap_or(row + 1);
        require((1..=MAX_ROW).contains(&row))?;
        let points = r.attr("ht").map(number).transpose()?;
        if flag(r, "customHeight", false)? && points.is_none() {
            return Err(r.err(Fault::Unsupported));
        }
        if let Some(height) = points {
            require(height >= 0.)?;
        }
        let value = Row {
            address: r.origin("r"),
            hidden: flag(r, "hidden", false)?,
            points,
            cells: cells(r, row)?,
        };
        require(rows.insert(row, value).is_none())?;
    }
    Ok(Sheet {
        part: n.part,
        hidden,
        view_zeros,
        multiple_views,
        columns,
        rows,
    })
}

// §§18.3.1.4・73、18.17.2.3.1。行番号と列の両方を確認。絶対・混合参照も同じ番地。
pub(super) fn column(address: &str, row: u32) -> Checked<u32> {
    let address = address.strip_prefix('$').unwrap_or(address);
    let count = address.bytes().take_while(u8::is_ascii_alphabetic).count();
    require((1..=3).contains(&count))?;
    let (letters, tail) = address.split_at(count);
    let digits = tail.strip_prefix('$').unwrap_or(tail);
    require(digits.bytes().all(|b| b.is_ascii_digit()) && digits.parse::<u32>() == Ok(row))?;
    let col = letters.bytes().fold(0, |v, b| {
        v * 26 + u32::from(b.to_ascii_uppercase() - b'A' + 1)
    });
    require(col <= MAX_COL)?;
    Ok(col)
}

fn cells(r: &Node, row: u32) -> Checked<BTreeMap<u32, Cell>> {
    let mut result = BTreeMap::new();
    let mut col = 0;
    for c in &r.children {
        c.check("x:c", &["r", "t"])?;
        // 空セルでも次の暗黙列を更新。並べ替えてから補完してはいけない。
        col = match c.attr("r") {
            Some(address) => column(address, row)?,
            None => col + 1,
        };
        require(col <= MAX_COL)?;
        match c.attr("t").unwrap_or("n") {
            "n" => (),
            "b" | "d" | "e" | "s" | "str" | "inlineStr" => return Err(c.err(Fault::Unsupported)),
            _ => return Err(c.err(Fault::Invalid)),
        }
        sequence(c, &["x:v"])?;
        let value = if let Some(v) = c.child("x:v") {
            require(v.attrs.is_empty() && v.children.is_empty())?;
            Some((number(&v.text)?, (v.part, v.byte, true)))
        } else {
            None
        };
        let cell = Cell {
            address: c.origin("r"),
            value,
        };
        require(result.insert(col, cell).is_none())?;
    }
    Ok(result)
}

// §18.3.1.13。非表示区間の末尾とそこまでの累積列数。セルごとの全区間探索を避ける。
struct Columns(BTreeMap<u32, (u32, u32)>);

impl Columns {
    fn read(sheet: &Node) -> Checked<Self> {
        let mut spans = BTreeMap::new();
        for cols in sheet.children.iter().filter(|n| n.name == "x:cols") {
            cols.check("x:cols", &[])?;
            require(!cols.children.is_empty())?;
            for c in &cols.children {
                c.leaf("x:col", &["min", "max", "hidden"])?;
                let first = uint(c.get("min")?)?;
                let last = uint(c.get("max")?)?;
                require(1 <= first && first <= last && last <= MAX_COL)?;
                require(
                    spans
                        .insert(first, (last, flag(c, "hidden", false)?))
                        .is_none(),
                )?;
            }
        }
        let mut hidden = BTreeMap::new();
        let mut end = 0;
        let mut total = 0;
        for (first, (last, hide)) in spans {
            require(first > end)?;
            end = last;
            if hide {
                total += last - first + 1;
                hidden.insert(first, (last, total));
            }
        }
        Ok(Self(hidden))
    }

    fn visible_index(&self, col: u32) -> Option<u32> {
        match self.0.range(..=col).next_back() {
            Some((_, &(last, _))) if col <= last => None,
            Some((_, &(_, count))) => Some(col - count),
            None => Some(col),
        }
    }
}

const FONT_PX: f64 = 16.;

// X1 固定環境での実測値（Chromium 156 / Liberation Sans Regular 16px）。
// web/rebuild/view.ts の左余白・基線を含め、SVG のクリップで桁を落とさない。
fn fits_cell(text: &str, width: f64, height: f64) -> bool {
    let baseline = height / 2. + FONT_PX * 0.32;
    if baseline < 14. || baseline + 3. > height {
        return false;
    }
    let mut advance = 4.;
    for c in text.bytes() {
        advance += match c {
            b'0'..=b'9' => 8.90625,
            b'-' => 5.328125,
            b'.' => 4.453125,
            _ => return false,
        };
    }
    advance <= width
}

// tests/fixtures/entry/geometry.md の暫定表示条件。省略された行は一括で進める。
pub(super) const HEIGHT: f64 = 24.;
pub(super) const WIDTH: f64 = 80.;
fn layout(sheet: Sheet, book: u64) -> Checked<Page> {
    let (show_zeros, view_origin) = sheet.view_zeros;
    let mut page = Page {
        background: None,
        size: None,
        part: sheet.part,
        hidden: sheet.hidden,
        items: Vec::new(),
    };
    if sheet.hidden {
        return Ok(page);
    }
    let mut previous = 0;
    let mut y = 0.;
    for (row, r) in sheet.rows {
        y += f64::from(row - previous - 1) * HEIGHT;
        previous = row;
        if r.hidden || r.points == Some(0.) {
            continue;
        }
        let height = r.points.map_or(HEIGHT, |pt| pt * (96. / 72.));
        for (col, cell) in r.cells {
            let Some((number, value_origin)) = cell.value else {
                continue;
            };
            let Some(index) = sheet.columns.visible_index(col) else {
                continue;
            };
            if number == 0. && !show_zeros {
                continue;
            }
            let x = f64::from(index - 1) * WIDTH;
            let text = number.to_string();
            if x + WIDTH > 960. || y + height > 720. || !fits_cell(&text, WIDTH, height) {
                return Err(UNSUPPORTED);
            }
            page.items.push(Item {
                row,
                col,
                text,
                rect: [x, y, WIDTH, height],
                px: FONT_PX,
                ink: "000000".into(),
                sources: vec![sheet.part, book],
                origin: BTreeMap::from([
                    ("row".into(), r.address),
                    ("cell".into(), cell.address),
                    ("value".into(), value_origin),
                    ("showZeros".into(), view_origin),
                ]),
                ..Default::default()
            });
        }
        y += height;
    }
    Ok(page)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a1_mixed_and_grid_edges() {
        assert_eq!(column("$aa$90", 90), Ok(27));
        assert_eq!(column("XFD1048576", MAX_ROW), Ok(MAX_COL));
        for reference in ["A0", "A2", "A+1", "XFE1", "A1:B2", "1", "$A$$1"] {
            assert_eq!(column(reference, 1), Err(INVALID));
        }
    }

    #[test]
    fn zero_filter_never_accepts_underflow() {
        assert_eq!(number(" -0.00E+90 "), Ok(0.));
        assert_eq!(number("1e-999"), Err(UNSUPPORTED));
        assert_eq!(number("1e999"), Err(UNSUPPORTED));
        assert_eq!(number("NaN"), Err(INVALID));
    }

    fn parse(id: u64, text: &str) -> Node {
        let part = xml::parse(id, text.as_bytes(), xml::Limits::default()).unwrap();
        let selected = crate::mce::select(&part, &[]).unwrap();
        node(Profile::Strict, id, selected, &mut 256).unwrap()
    }

    #[test]
    fn repeated_views_stop_loading_before_numeric_overflow_stops_layout() {
        let profile = Profile::Strict;
        let x = uri(profile, "x");
        let r = uri(profile, "r");
        let book = parse(
            1,
            &format!(
                "<workbook xmlns='{x}' xmlns:r='{r}'>
            <bookViews><workbookView/></bookViews>
            <sheets><sheet name='A' sheetId='1' r:id='k'/></sheets></workbook>"
            ),
        );
        let make_sheet = |count| {
            let views = "<sheetView workbookViewId='0'/>".repeat(count);
            parse(
                7,
                &format!(
                    "<worksheet xmlns='{x}'><sheetViews>{views}</sheetViews>
                <sheetData><row><c><v>1234567890</v></c></row></sheetData></worksheet>"
                ),
            )
        };
        let link = Link {
            kind: format!("{r}/worksheet"),
            path: "sheet".into(),
        };
        let mut doc = Input {
            trial_safe: false,
            profile,
            main: "book".into(),
            roots: BTreeMap::from([("book".into(), book), ("sheet".into(), make_sheet(2))]),
            links: BTreeMap::from([("book".into(), BTreeMap::from([("k".into(), link)]))]),
            types: BTreeMap::new(),
        };
        assert_eq!(read(&doc).unwrap_err(), UNSUPPORTED);
        doc.roots.insert("sheet".into(), make_sheet(1));
        assert_eq!(read(&doc).unwrap().unwrap_err(), UNSUPPORTED);
    }

    #[test]
    fn origins_distinguish_explicit_and_implicit_addresses_and_views() {
        for (view, source, explicit) in [
            ("", "<worksheet ", false),
            (
                "<sheetViews><sheetView workbookViewId='0'/></sheetViews>",
                "<sheetView ",
                false,
            ),
            (
                "<sheetViews><sheetView workbookViewId='0' showZeros='1'/></sheetViews>",
                "showZeros=",
                true,
            ),
        ] {
            let source_xml = format!(
                "<!--表--><worksheet xmlns='{}'>{view}<sheetData>
                <row r='4'><c r='B4'><v>0</v></c></row>
                <row><c><v>7</v></c></row></sheetData></worksheet>",
                uri(Profile::Strict, "x")
            );
            let root = parse(7, &source_xml);
            let page = layout(worksheet(&root, false, 1).unwrap(), 2).unwrap();
            let origin = |token: &str, specified| (7, source_xml.find(token).unwrap(), specified);
            assert_eq!(page.items.len(), 2);
            let first = &page.items[0].origin;
            assert_eq!(first["row"], origin("r='4'", true));
            assert_eq!(first["cell"], origin("r='B4'", true));
            assert_eq!(first["value"], origin("<v>0", true));
            let second = &page.items[1].origin;
            assert_eq!(second["row"], origin("<row>", false));
            assert_eq!(second["cell"], origin("<c>", false));
            assert_eq!(second["value"], origin("<v>7", true));
            for item in &page.items {
                assert_eq!(item.origin["showZeros"], origin(source, explicit));
            }
        }
    }

    fn sample(value: f64) -> Cell {
        Cell {
            address: (7, 2, false),
            value: Some((value, (7, 3, true))),
        }
    }

    #[test]
    fn visible_numbers_must_fit_the_fixed_svg_box() {
        let cell = |value, points| {
            layout(
                Sheet {
                    part: 7,
                    hidden: false,
                    view_zeros: (true, (7, 0, false)),
                    multiple_views: false,
                    columns: Columns(BTreeMap::new()),
                    rows: BTreeMap::from([(
                        1,
                        Row {
                            address: (7, 1, false),
                            hidden: false,
                            points: Some(points),
                            cells: BTreeMap::from([(1, sample(value))]),
                        },
                    )]),
                },
                1,
            )
        };
        assert!(cell(12345678., 13.5).is_ok());
        assert!(cell(1234567.8, 13.5).is_ok());
        for value in [123456789., 1234567890., -12345678.] {
            assert_eq!(cell(value, 18.).unwrap_err(), UNSUPPORTED);
        }
        for points in [10., 13.25] {
            assert_eq!(cell(1., points).unwrap_err(), UNSUPPORTED);
        }
    }

    #[test]
    fn sparse_offsets_keep_addresses_but_drop_suppressed_values() {
        let sheet = Sheet {
            part: 7,
            hidden: false,
            view_zeros: (false, (7, 0, true)),
            multiple_views: false,
            columns: Columns(BTreeMap::from([(2, (3, 2)), (5, (5, 3))])),
            rows: BTreeMap::from([
                (
                    2,
                    Row {
                        address: (7, 1, false),
                        hidden: true,
                        points: Some(12.),
                        cells: BTreeMap::from([(1, sample(1234567890.))]),
                    },
                ),
                (
                    4,
                    Row {
                        address: (7, 1, false),
                        hidden: false,
                        points: Some(30.),
                        cells: BTreeMap::from([
                            (1, sample(0.)),
                            (3, sample(-12345678.)),
                            (5, sample(55.)),
                            (6, sample(66.)),
                        ]),
                    },
                ),
                (
                    5,
                    Row {
                        address: (7, 1, false),
                        hidden: false,
                        points: None,
                        cells: BTreeMap::from([(1, sample(11.))]),
                    },
                ),
            ]),
        };
        let page = layout(sheet, 8).unwrap();
        assert_eq!(page.items.len(), 2);
        let f4 = &page.items[0];
        assert_eq!((f4.row, f4.col, f4.text.as_str()), (4, 6, "66"));
        assert_eq!(f4.rect, [160., 48., 80., 40.]);
        assert_eq!(page.items[1].rect, [0., 88., 80., 24.]);
    }
}
