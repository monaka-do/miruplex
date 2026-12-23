//! §§18.3.1.13, 54, 73, 87. Screen view of the used cells, not a printed page.
use super::*;
use style::Style;

#[derive(Default)]
pub(super) struct Totals {
    cells: usize,
    pub strings: usize,
    pub bytes: usize,
}

struct Cell {
    value: value::Value,
    style: usize,
    origins: BTreeMap<String, Origin>,
}

struct Merge {
    start: Address,
    end: Address,
    origin: Origin,
}

pub(super) struct Sheet {
    part: u64,
    hidden: bool,
    zeros: (bool, Origin),
    rows: BTreeMap<u32, f64>,
    default_height: f64,
    default_width: f64,
    cols: BTreeMap<u32, (u32, f64)>,
    cells: BTreeMap<Address, Cell>,
    merges: Vec<Merge>,
}

fn pane(v: &str) -> Checked<()> {
    require(matches!(
        v,
        "topLeft" | "topRight" | "bottomLeft" | "bottomRight"
    ))
}
fn view(root: &Node, b: &Workbook) -> Checked<(bool, Origin)> {
    let Some(list) = root.child("x:sheetViews") else {
        return Ok((true, root.origin("showZeros")));
    };
    list.check("x:sheetViews", &[])?;
    if list.children.len() != 1 {
        return Err(UNSUPPORTED);
    }
    let v = list.one("x:sheetView")?;
    v.check(
        "x:sheetView",
        &[
            "showGridLines",
            "showZeros",
            "tabSelected",
            "workbookViewId",
        ],
    )?;
    require(b.has_view && index(v, "workbookViewId")? == 0)?;
    flag(v, "showGridLines", true)?;
    flag(v, "tabSelected", false)?;
    let mut selections = BTreeSet::new();
    for (i, n) in v.children.iter().enumerate() {
        if n.name == "x:pane" {
            require(i == 0)?;
            n.leaf(
                "x:pane",
                &["xSplit", "ySplit", "topLeftCell", "activePane", "state"],
            )?;
            if n.attr("state") != Some("frozen") {
                return Err(UNSUPPORTED);
            }
            for (k, max) in [("xSplit", MAX_COL), ("ySplit", MAX_ROW)] {
                if let Some(a) = n.attr(k) {
                    require(uint(a)? < max)?;
                }
            }
            pane(n.attr("activePane").unwrap_or("topLeft"))?;
            if let Some(a) = n.attr("topLeftCell") {
                address(a)?;
            }
        } else {
            n.leaf("x:selection", &["pane", "activeCell", "sqref"])?;
            let p = n.attr("pane").unwrap_or("topLeft");
            pane(p)?;
            require(selections.insert(p))?;
            if let Some(a) = n.attr("activeCell") {
                address(a)?;
            }
            if let Some(a) = n.attr("sqref") {
                area(a)?;
            }
        }
    }
    Ok((flag(v, "showZeros", true)?, v.origin("showZeros")))
}

fn metadata(root: &Node) -> Checked<()> {
    if let Some(n) = root.child("x:sheetPr") {
        n.check("x:sheetPr", &[])?;
        sequence(n, &["x:pageSetUpPr"])?;
        if let Some(p) = n.child("x:pageSetUpPr") {
            p.leaf("x:pageSetUpPr", &["fitToPage"])?;
            flag(p, "fitToPage", false)?;
        }
    }
    if let Some(n) = root.child("x:dimension") {
        n.leaf("x:dimension", &["ref"])?;
        area(n.get("ref")?)?;
    }
    if let Some(n) = root.child("x:printOptions") {
        n.leaf("x:printOptions", &["horizontalCentered"])?;
        flag(n, "horizontalCentered", false)?;
    }
    if let Some(n) = root.child("x:pageMargins") {
        let keys = ["left", "right", "top", "bottom", "header", "footer"];
        n.leaf("x:pageMargins", &keys)?;
        for k in keys {
            require(number(n.get(k)?)? >= 0.)?;
        }
    }
    if let Some(n) = root.child("x:pageSetup") {
        n.leaf("x:pageSetup", &["orientation", "paperSize", "fitToHeight"])?;
        // §18.3.1.63: printed pages only. Zero is not a screen geometry.
        if let Some(height) = n.attr("fitToHeight") {
            uint(height)?;
        }
        require(matches!(
            n.attr("orientation"),
            None | Some("portrait" | "landscape" | "default")
        ))?;
        if let Some(s) = n.attr("paperSize") {
            uint(s)?;
        }
    }
    Ok(())
}
fn merges(root: &Node) -> Checked<Vec<Merge>> {
    let mut ranges: Vec<Merge> = Vec::new();
    if let Some(list) = root.child("x:mergeCells") {
        list.check("x:mergeCells", &["count"])?;
        count(list)?;
        require(!list.children.is_empty())?;
        if list.children.len() > 256 {
            return Err(LIMIT);
        }
        for n in &list.children {
            n.leaf("x:mergeCell", &["ref"])?;
            let (start, end) = area(n.get("ref")?)?;
            require(start != end)?;
            for other in &ranges {
                require(
                    end.0 < other.start.0
                        || start.0 > other.end.0
                        || end.1 < other.start.1
                        || start.1 > other.end.1,
                )?;
            }
            ranges.push(Merge {
                start,
                end,
                origin: n.origin("ref"),
            });
        }
    }
    Ok(ranges)
}

fn style_id(n: &Node, k: &str, styles: &[Style]) -> Checked<Option<usize>> {
    if n.attr(k).is_none() {
        return Ok(None);
    }
    let i = index(n, k)?;
    require(styles.get(i).is_some_and(|s| s.origins.contains_key("xf")))?;
    Ok(Some(i))
}
fn columns(
    root: &Node,
    styles: &[Style],
    default_width: f64,
) -> Checked<BTreeMap<u32, (u32, f64)>> {
    let mut cols = BTreeMap::new();
    for list in root.children.iter().filter(|c| c.name == "x:cols") {
        list.check("x:cols", &[])?;
        require(!list.children.is_empty())?;
        for c in &list.children {
            c.leaf(
                "x:col",
                &["min", "max", "width", "hidden", "customWidth", "style"],
            )?;
            let (first, last) = (uint(c.get("min")?)?, uint(c.get("max")?)?);
            require(first > 0 && first <= last && last <= MAX_COL)?;
            // Column style initializes new cells only. Check the index without applying it to c.
            style_id(c, "style", styles)?;
            if flag(c, "customWidth", false)? && c.attr("width").is_none() {
                return Err(UNSUPPORTED);
            }
            // Fixed 7 CSS px maximum digit width.
            let width = if let Some(s) = c.attr("width") {
                let w = number(s)?;
                require((0.0..=255.).contains(&w))?;
                ((w * 256. + 18.) * 7. / 256.).floor()
            } else {
                default_width
            };
            let width = if flag(c, "hidden", false)? { 0. } else { width };
            require(cols.insert(first, (last, width)).is_none())?;
        }
    }
    let mut prev = 0;
    for (&first, &(last, _)) in &cols {
        require(first > prev)?;
        prev = last;
    }
    Ok(cols)
}

pub(super) fn parse(
    table: &Table,
    b: &Workbook,
    styles: &[Style],
    strings: &[(&str, Origin)],
    totals: &mut Totals,
) -> Checked<Sheet> {
    let root = table.root;
    root.check("x:worksheet", &[])?;
    sequence(
        root,
        &[
            "x:sheetPr",
            "x:dimension",
            "x:sheetViews",
            "x:sheetFormatPr",
            "x:cols",
            "x:sheetData",
            "x:mergeCells",
            "x:dataValidations",
            "x:printOptions",
            "x:pageMargins",
            "x:pageSetup",
        ],
    )?;
    metadata(root)?;
    let zeros = view(root, b)?;
    // Preserve the X2 grid for nonempty shared string tables and styled books.
    let simple_grid = strings.is_empty() && !styles[0].origins.contains_key("xf");
    let mut default_width = if simple_grid { sheets::WIDTH } else { 64. };
    let default_height = if let Some(n) = root.child("x:sheetFormatPr") {
        n.leaf("x:sheetFormatPr", &["defaultRowHeight", "baseColWidth"])?;
        // §18.3.1.81: digit width plus four pixels of padding and one gridline.
        let base = uint(n.attr("baseColWidth").unwrap_or("8"))?;
        default_width = f64::from(base) * 7. + 5.;
        let h = number(n.get("defaultRowHeight")?)?;
        require((0.0..=409.).contains(&h))?;
        h
    } else if simple_grid {
        sheets::HEIGHT * 3. / 4.
    } else {
        15.
    };
    let cols = columns(root, styles, default_width)?;
    let merges = merges(root)?;
    let data = root.one("x:sheetData")?;
    data.check("x:sheetData", &[])?;
    let mut cells = BTreeMap::new();
    let mut rows = BTreeMap::new();
    let mut row = 0;
    for n in &data.children {
        n.check(
            "x:row",
            &[
                "r",
                "spans",
                "ht",
                "hidden",
                "customHeight",
                "s",
                "customFormat",
            ],
        )?;
        row = n.attr("r").map(uint).transpose()?.unwrap_or(row + 1);
        require((1..=MAX_ROW).contains(&row))?;
        if let Some(s) = n.attr("spans") {
            let (a, b) = s.split_once(':').ok_or(UNSUPPORTED)?;
            let (a, b) = (uint(a)?, uint(b)?);
            require(a > 0 && a <= b && b <= MAX_COL)?;
        }
        let row_style = style_id(n, "s", styles)?;
        let custom = flag(n, "customFormat", false)?;
        if flag(n, "customHeight", false)? && n.attr("ht").is_none() {
            return Err(UNSUPPORTED);
        }
        let h = n
            .attr("ht")
            .map(number)
            .transpose()?
            .unwrap_or(default_height);
        require((0.0..=409.).contains(&h))?;
        let h = if flag(n, "hidden", false)? {
            0.
        } else {
            h * 4. / 3.
        };
        require(rows.insert(row, h).is_none())?;
        let mut col = 0;
        for c in &n.children {
            totals.cells += 1;
            if totals.cells > 4096 {
                return Err(LIMIT);
            }
            c.check("x:c", &["r", "t", "s"])?;
            col = match c.attr("r") {
                Some(s) => column(s, row)?,
                None => col + 1,
            };
            require(col <= MAX_COL)?;
            let (style, source) = match style_id(c, "s", styles)? {
                Some(i) => (i, c.origin("s")),
                None if custom => (row_style.unwrap_or(0), n.origin("s")),
                None => (0, c.origin("s")),
            };
            let value = value::read(c, b, table.position, &styles[style], strings, totals)?;
            let origins = BTreeMap::from([
                ("element".into(), explicit(c)),
                ("address".into(), c.origin("r")),
                ("row".into(), n.origin("r")),
                ("style".into(), source),
                ("sheet".into(), table.entry.origin("r:id")),
                ("type".into(), c.origin("t")),
            ]);
            require(
                cells
                    .insert(
                        (row, col),
                        Cell {
                            value,
                            style,
                            origins,
                        },
                    )
                    .is_none(),
            )?;
        }
    }
    Ok(Sheet {
        part: root.part,
        hidden: table.hidden,
        zeros,
        rows,
        cols,
        default_width,
        default_height: default_height * 4. / 3.,
        cells,
        merges,
    })
}

// Prefixes bound work by grid dimensions, never by the area of a merge or dimension hint.
fn offsets(end: u32, extent: impl Fn(u32) -> f64) -> Checked<Vec<f64>> {
    if end > MAX_COL {
        return Err(UNSUPPORTED);
    }
    let mut p = vec![0.];
    let mut pos = 0.;
    for i in 1..=end {
        pos += extent(i);
        if pos > 4096. {
            return Err(UNSUPPORTED);
        }
        p.push(pos);
    }
    Ok(p)
}
pub(super) fn place(s: Sheet, book: u64, styles: &[Style]) -> Checked<Page> {
    let mut page = Page {
        background: None,
        part: s.part,
        hidden: s.hidden,
        size: Some([24., 24.]),
        items: Vec::new(),
    };
    if s.hidden {
        return Ok(page);
    }
    let (height, width) = s
        .cells
        .keys()
        .copied()
        .chain(s.merges.iter().map(|m| m.end))
        .fold((0, 0), |(r, c), (i, j)| (r.max(i), c.max(j)));
    let xs = offsets(width, |i| match s.cols.range(..=i).next_back() {
        Some((_, &(last, w))) if i <= last => w,
        _ => s.default_width,
    })?;
    let ys = offsets(height, |i| {
        s.rows.get(&i).copied().unwrap_or(s.default_height)
    })?;
    page.size = Some([xs[width as usize].max(24.), ys[height as usize].max(24.)]);
    for ((row, col), cell) in s.cells {
        let (i, j) = (row as usize, col as usize);
        if xs[j] == xs[j - 1] || ys[i] == ys[i - 1] {
            continue;
        }
        let mut value = cell.value;
        let style = &styles[cell.style];
        let mut origin = cell.origins;
        let mut end = (row, col);
        if let Some(m) = s
            .merges
            .iter()
            .find(|m| m.start.0 <= row && row <= m.end.0 && m.start.1 <= col && col <= m.end.1)
        {
            if m.start != (row, col) {
                continue;
            }
            origin.insert("merge".into(), m.origin);
            end = m.end;
        }
        // §18.3.1.87 hides the numeric glyph, not the cell's fill or borders.
        let suppressed = value.zero && !s.zeros.0;
        if (suppressed || (value.value.is_none() && value.formula.is_none()))
            && style.fill.is_none()
            && !style.border.frame
            && style.border.diagonal == 0
        {
            continue;
        }
        if suppressed {
            value.text.clear();
        }
        let x = xs[j - 1];
        let y = ys[i - 1];
        let rect = [x, y, xs[end.1 as usize] - x, ys[end.0 as usize] - y];
        // The renderer measures soft wraps and the cache notice in the active
        // font. No inserted breaks, placeholder or formula in the value itself.
        let missing = value.formula.is_some() && value.value.is_none();
        if style.rotation != 0 && (style.wrap || missing || value.text.contains('\n')) {
            return Err(UNSUPPORTED);
        }
        let extra_lines = value.text.matches('\n').count() as f64;
        if rect[2] < 1.
            || ((!value.text.is_empty() || missing) && rect[2] <= 8.)
            || rect[3] + 1e-7 < style.px * (1. + extra_lines * 1.25)
        {
            return Err(UNSUPPORTED);
        }
        origin.extend(style.origins.clone());
        origin.insert("showZeros".into(), s.zeros.1);
        if let (Some((part, at, _)), None) = (value.formula, value.value) {
            origin.insert("missingCache".into(), (part, at, false));
        }
        for (key, o) in [
            ("value", value.value),
            ("shared", value.shared),
            ("formula", value.formula),
            ("definedName", value.definition),
        ] {
            if let Some(o) = o {
                origin.insert(key.into(), o);
            }
        }
        let mut sources = vec![s.part, book];
        for &(part, _, _) in origin.values() {
            if !sources.contains(&part) {
                sources.push(part)
            }
        }
        page.items.push(Item {
            text: value.text,
            rotation: style.rotation,
            indent: style.indent,
            excel: Some((style.wrap, missing)),
            row,
            col,
            span: end.1 - col + 1,
            row_span: if end.0 > row { end.0 - row + 1 } else { 0 },
            align: style.align.unwrap_or(value.align),
            border: style.border.frame,
            auto_border: style.border.auto,
            diagonal: style.border.diagonal,
            ink: style.ink.clone(),
            fill: style.fill.clone(),
            stripe: style.stripe.clone(),
            px: style.px,
            bold: style.bold,
            italic: style.italic,
            rect,
            sources,
            origin,
            ..Default::default()
        });
    }
    Ok(page)
}
