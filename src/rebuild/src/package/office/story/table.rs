//! Validated grid; keep only the anchor of each vertical/horizontal region.
use super::*;
mod direct;
struct Cell {
    n: Paragraph,
    direct: Option<direct::CellFormat>,
    at: (u64, usize, bool),
    x: usize,
    y: usize,
    w: usize,
    h: usize,
}
pub(super) struct Grid {
    cols: Vec<f64>,
    heights: Vec<direct::RowHeight>,
    right: bool,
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
    let key = pr
        .child("w:tblStyle")
        .map(|_| table_properties(pr))
        .transpose()?;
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
    let right = key.is_none() && direct::direct_table(pr, cols.iter().sum())?;
    let mut heights = vec![direct::RowHeight::default(); rows.len()];
    let mut active = BTreeMap::new();
    let mut cells: Vec<Cell> = Vec::new();
    for (y, row) in rows.iter().enumerate() {
        row.check("w:tr", &[])?;
        let mut next = BTreeMap::new();
        let mut x = 0;
        for (i, c) in row.children.iter().enumerate() {
            if c.name == "w:trPr" {
                require(i == 0)?;
                if key.is_none() {
                    heights[y] = direct::row_height(c)?;
                    continue;
                }
                exact(c, "w:trPr", &["w:tblHeader"])?;
                supported(y == 0 && on(c.one("w:tblHeader")?)?)?;
                continue;
            }
            if key.is_none() {
                c.check("w:tc", &[])?;
                order(c, "!w:tcPr !w:p+")?;
            } else {
                exact(c, "w:tc", &["w:tcPr", "w:p"])?;
            }
            let pr = c.one("w:tcPr")?;
            pr.check("w:tcPr", &[])?;
            if key.is_none() {
                ordered(
                    pr,
                    &[
                        "w:tcW",
                        "w:gridSpan",
                        "w:vMerge",
                        "w:tcBorders",
                        "w:shd",
                        "w:tcMar",
                        "w:textDirection",
                        "w:vAlign",
                    ],
                )?;
            } else {
                ordered(pr, &["w:tcW", "w:gridSpan", "w:vMerge"])?;
            }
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
            // A direct table has no tblLook; do not infer banding from position.
            let mut f = owner
                .styles
                .table(key, if key.is_some() { &conditions } else { &[] })?;
            let direct = key
                .is_none()
                .then(|| direct::cell_format(pr, &mut f))
                .transpose()?;
            let p = direct::paragraphs(owner, &c.children[1..], f)?;
            let merge = pr.child("w:vMerge");
            if let Some(m) = merge {
                m.leaf("w:vMerge", &["w:val"])?;
            }
            match merge.map(|m| m.attr("w:val").unwrap_or("continue")) {
                Some("continue") => {
                    let index: usize = *active.get(&(x, span)).ok_or(INVALID)?;
                    supported(p.text.is_empty())?;
                    if let Some(next) = direct {
                        supported(cells[index].n.format.fill == p.format.fill)?;
                        cells[index].direct.as_mut().ok_or(INVALID)?.extend(next)?;
                    }
                    cells[index].h += 1;
                    next.insert((x, span), index);
                }
                Some("restart") | None => {
                    if merge.is_some() {
                        next.insert((x, span), cells.len());
                    }
                    cells.push(Cell {
                        n: p,
                        direct,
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
    if key.is_none() {
        direct::collapse(&mut cells, rows.len(), cols.len())?;
    }
    Ok(Grid {
        cols,
        heights,
        right,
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
        let mut rows: Vec<_> = self.heights.iter().map(|r| r.min).collect();
        for c in &self.cells {
            let pad = c.direct.map_or(8., direct::CellFormat::block_padding);
            let lines = 1 + c.n.text.matches('\n').count();
            let h = c.n.height() * lines as f64 + c.n.format.before + c.n.format.after + pad;
            for (row, rule) in rows[c.y..c.y + c.h]
                .iter_mut()
                .zip(&self.heights[c.y..c.y + c.h])
            {
                if !rule.fixed {
                    *row = row.max(h / c.h as f64);
                }
            }
        }
        flow.paging.height = rows.iter().sum();
        let w = self.cols.iter().sum::<f64>() / 15.;
        supported(w <= width + 1.)?;
        let x = if self.right {
            x + width - w.min(width)
        } else {
            x
        };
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
            if let Some(format) = c.direct {
                supported(format.fits(item.rect[2], item.rect[3]))?;
                item.word_cell = Some(format.wire());
            }
            page.items.push(item);
        }
        Ok(y + flow.paging.height)
    }
}

#[cfg(test)]
mod tests;
