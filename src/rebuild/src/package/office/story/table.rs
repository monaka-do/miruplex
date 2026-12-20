//! Validated grid; keep only the anchor of each vertical/horizontal region.
use super::*;
struct Cell {
    n: Paragraph,
    at: (u64, usize, bool),
    x: usize,
    y: usize,
    w: usize,
    h: usize,
}
pub(super) struct Grid {
    cols: Vec<f64>,
    rows: usize,
    cells: Vec<Cell>,
}

fn table_properties(n: &Node) -> Checked<&Node> {
    exact(n, "w:tblPr", &["w:tblStyle", "w:tblW", "w:tblLook"])?;
    let width = n.one("w:tblW")?;
    width.leaf("w:tblW", &["w:w", "w:type"])?;
    supported(width.get("w:type")? == "auto" && number(width.get("w:w")?)? == 0)?;
    let look = n.one("w:tblLook")?;
    // Finite CT_TblLook: first row and column plus horizontal bands.
    let attrs = [
        "w:firstRow",
        "w:lastRow",
        "w:firstColumn",
        "w:lastColumn",
        "w:noHBand",
        "w:noVBand",
        "w:val",
    ];
    look.leaf("w:tblLook", &attrs)?;
    for (k, v) in attrs.iter().zip([true, false, true, false, false, true]) {
        supported(flag(look.get(k)?)? == v)?;
    }
    supported(hex(look.get("w:val")?, 4)?.eq_ignore_ascii_case("04A0"))?;
    n.one("w:tblStyle")
}

pub(super) fn read(owner: &mut Owner<'_>, n: &Node) -> Checked<Grid> {
    n.check("w:tbl", &[])?;
    let [pr, grid, rows @ ..] = n.children.as_slice() else {
        return Err(INVALID);
    };
    let key = table_properties(pr)?;
    grid.check("w:tblGrid", &[])?;
    let mut cols = Vec::new();
    for c in &grid.children {
        c.leaf("w:gridCol", &["w:w"])?;
        let w = number(c.get("w:w")?)?;
        require(w > 0)?;
        cols.push(f64::from(w));
    }
    require(!cols.is_empty() && !rows.is_empty())?;
    if cols.len() > 64 || rows.len() > 256 {
        return Err(LIMIT);
    }
    let mut active = BTreeMap::new();
    let mut cells: Vec<Cell> = Vec::new();
    for (y, row) in rows.iter().enumerate() {
        row.check("w:tr", &[])?;
        let mut next = BTreeMap::new();
        let mut x = 0;
        for (i, c) in row.children.iter().enumerate() {
            if c.name == "w:trPr" {
                require(i == 0)?;
                exact(c, "w:trPr", &["w:tblHeader"])?;
                supported(y == 0 && on(c.one("w:tblHeader")?)?)?;
                continue;
            }
            exact(c, "w:tc", &["w:tcPr", "w:p"])?;
            let pr = c.one("w:tcPr")?;
            pr.check("w:tcPr", &[])?;
            ordered(pr, &["w:tcW", "w:gridSpan", "w:vMerge"])?;
            let span = pr
                .child("w:gridSpan")
                .map(|s| number(value(s)?))
                .transpose()?
                .unwrap_or(1) as usize;
            require(span > 0 && span <= cols.len() - x)?;
            let preferred = f64::from(styles::dxa(pr.one("w:tcW")?)?);
            supported((preferred - cols[x..x + span].iter().sum::<f64>()).abs() <= 1.)?;
            let mut conditions = Vec::new();
            if y > 0 {
                conditions.push(if y % 2 == 1 { "band1Horz" } else { "band2Horz" });
            }
            if y == 0 {
                conditions.push("firstRow");
            }
            if x == 0 {
                conditions.push("firstCol");
            }
            if x == 0 && y == 0 {
                conditions.push("nwCell");
            }
            let f = owner.styles.table(key, &conditions)?;
            let p = owner.paragraph(c.one("w:p")?, f)?;
            supported(!p.format.page && !p.break_only && p.picture.is_none())?;
            let merge = pr.child("w:vMerge");
            if let Some(m) = merge {
                m.leaf("w:vMerge", &["w:val"])?;
            }
            match merge.map(|m| m.attr("w:val").unwrap_or("continue")) {
                Some("continue") => {
                    let index: usize = *active.get(&(x, span)).ok_or(INVALID)?;
                    supported(p.text.is_empty())?;
                    cells[index].h += 1;
                    next.insert((x, span), index);
                }
                Some("restart") | None => {
                    if merge.is_some() {
                        next.insert((x, span), cells.len());
                    }
                    cells.push(Cell {
                        n: p,
                        at: at_node(c),
                        x,
                        y,
                        w: span,
                        h: 1,
                    });
                }
                _ => return Err(INVALID),
            }
            x += span;
        }
        require(x == cols.len())?;
        active = next;
    }
    Ok(Grid {
        cols,
        rows: rows.len(),
        cells,
    })
}

impl Grid {
    pub(super) fn draw(
        self,
        page: &mut Page,
        x: f64,
        y: f64,
        width: f64,
        mut flow: Flow,
    ) -> Checked<f64> {
        let mut rows = vec![0_f64; self.rows];
        for c in &self.cells {
            let h = c.n.height() + c.n.format.before + c.n.format.after + 8.;
            for row in &mut rows[c.y..c.y + c.h] {
                *row = row.max(h / c.h as f64);
            }
        }
        flow.paging.height = rows.iter().sum();
        let w = self.cols.iter().sum::<f64>() / 15.;
        supported(w <= width + 1.)?;
        let scale = w.min(width) / w / 15.;
        for c in self.cells {
            let mut item = c.n.item();
            item.flow = Some(flow);
            item.origin.insert("element".into(), c.at);
            item.rect = [
                x + self.cols[..c.x].iter().sum::<f64>() * scale,
                y + rows[..c.y].iter().sum::<f64>(),
                self.cols[c.x..c.x + c.w].iter().sum::<f64>() * scale,
                rows[c.y..c.y + c.h].iter().sum(),
            ];
            supported(item.text.is_empty() || item.rect[2] > 8.)?;
            item.row = (c.y + 1) as u32;
            item.col = (c.x + 1) as u32;
            item.span = c.w as u32;
            item.row_span = c.h as u32;
            item.border = true;
            page.items.push(item);
        }
        Ok(y + flow.paging.height)
    }
}
