//! Direct Transitional table properties for a single, explicit grid.
//! Keep the style-based path separate. Do not infer omitted borders.
use super::*;

#[derive(Clone, Copy, Default)]
pub(super) struct RowHeight {
    pub min: f64,
    pub fixed: bool,
}

#[derive(Clone, Copy)]
pub(super) struct CellFormat {
    // Clockwise from top. Eighths of a point, negative for dotted.
    edges: [i32; 4],
    padding: [f64; 4],
    vertical: bool,
    center: bool,
}

impl CellFormat {
    pub(super) fn wire(self) -> Value {
        let [t, r, b, l] = self.edges;
        let [pt, pr, pb, pl] = self.padding;
        json!([t, r, b, l, pt, pr, pb, pl, self.vertical, self.center])
    }

    pub(super) fn block_padding(self) -> f64 {
        self.padding[0] + self.padding[2]
    }

    pub(super) fn fits(self, width: f64, height: f64) -> bool {
        width > self.padding[1] + self.padding[3] && height > self.block_padding()
    }

    // §17.4.84. The last continuation owns the lower edge. A single
    // projected rectangle cannot express split sides or varying shading.
    pub(super) fn extend(&mut self, next: Self) -> Checked<()> {
        supported(
            self.edges[1] == next.edges[1]
                && self.edges[3] == next.edges[3]
                && self.padding == next.padding
                && self.vertical == next.vertical
                && self.center == next.center,
        )?;
        self.edges[2] = next.edges[2];
        Ok(())
    }
}

// §17.4.63, MS-OI29500 §2.1.166. Zero/auto and nil cannot be interpreted
// as fixed lengths. Only support a positive width consistent with the grid.
pub(super) fn direct_table(pr: &Node, width: f64) -> Checked<bool> {
    pr.check("w:tblPr", &[])?;
    ordered(pr, &["w:tblW", "w:jc", "w:tblBorders"])?;
    let w = styles::dxa(pr.one("w:tblW")?)?;
    supported(w > 0 && (f64::from(w) - width).abs() <= 1.)?;
    let b = pr.one("w:tblBorders")?;
    exact(
        b,
        "w:tblBorders",
        &[
            "w:top",
            "w:left",
            "w:bottom",
            "w:right",
            "w:insideH",
            "w:insideV",
        ],
    )?;
    // All four cell edges must be explicit. The table-level fallback does
    // not paint through any cell or merged region.
    for side in &b.children {
        border(side)?;
    }
    match pr.child("w:jc").map(value).transpose()? {
        None | Some("left") => Ok(false),
        Some("right") => Ok(true),
        _ => Err(UNSUPPORTED),
    }
}

// §17.4.80, MS-OI29500 §2.1.180. Respect ISO exact height as specified,
// without Office's extra bottom margin. No guessed omitted hRule.
pub(super) fn row_height(pr: &Node) -> Checked<RowHeight> {
    exact(pr, "w:trPr", &["w:trHeight"])?;
    let h = pr.one("w:trHeight")?;
    h.leaf("w:trHeight", &["w:val", "w:hRule"])?;
    let value = number(h.get("w:val")?)?;
    let fixed = match h.attr("w:hRule") {
        Some("atLeast") => false,
        Some("exact") => true,
        _ => return Err(UNSUPPORTED),
    };
    supported(value <= 31680 && (!fixed || value > 0))?;
    Ok(RowHeight {
        min: f64::from(value) / 15.,
        fixed,
    })
}

fn border(n: &Node) -> Checked<i32> {
    n.leaf(&n.name, &["w:val", "w:sz", "w:color"])?;
    supported(matches!(n.get("w:color")?, "auto" | "000000"))?;
    let size = number(n.get("w:sz")?)?;
    require((2..=96).contains(&size))?;
    match n.get("w:val")? {
        "single" => Ok(size as i32),
        "dotted" => Ok(-(size as i32)),
        _ => Err(UNSUPPORTED),
    }
}

// §§17.4.38, 17.4.66, MS-OI29500 §2.1.169. No cell spacing,
// no diagonals, only black single/dotted. Resolve after building the grid.
fn cell_edges(b: &Node) -> Checked<[i32; 4]> {
    exact(
        b,
        "w:tcBorders",
        &["w:top", "w:left", "w:bottom", "w:right"],
    )?;
    Ok([
        border(b.one("w:top")?)?,
        border(b.one("w:right")?)?,
        border(b.one("w:bottom")?)?,
        border(b.one("w:left")?)?,
    ])
}

// §§17.4.32, 17.4.72, 17.4.83. Respect direct clear shading;
// unselected directions and unsupported alignments must not be flattened.
pub(super) fn cell_format(pr: &Node, f: &mut Format) -> Checked<CellFormat> {
    let edges = cell_edges(pr.one("w:tcBorders")?)?;
    if let Some(s) = pr.child("w:shd") {
        s.leaf("w:shd", &["w:val", "w:fill", "w:color"])?;
        supported(s.get("w:val")? == "clear" && s.get("w:color")? == "auto")?;
        f.fill = Some(hex(s.get("w:fill")?, 6)?.to_ascii_uppercase());
        f.origin.insert("w:shd".into(), at_node(s));
    }
    let mar = pr.one("w:tcMar")?;
    exact(mar, "w:tcMar", &["w:top", "w:left", "w:bottom", "w:right"])?;
    let get = |side| Ok::<_, Error>(f64::from(styles::dxa(mar.one(side)?)?) / 15.);
    let padding = [
        get("w:top")?,
        get("w:right")?,
        get("w:bottom")?,
        get("w:left")?,
    ];
    let vertical = match pr.child("w:textDirection").map(value).transpose()? {
        None | Some("lrTb") => false,
        Some("tbRl") => true,
        _ => return Err(UNSUPPORTED),
    };
    let center = match value(pr.one("w:vAlign")?)? {
        "top" => false,
        "center" => true,
        _ => return Err(UNSUPPORTED),
    };
    Ok(CellFormat {
        edges,
        padding,
        vertical,
        center,
    })
}

// The dotted weight is always 1 in MS-OI29500 §2.1.169. With black only,
// the earlier cell wins a tie. Mixed winners on one edge need segmentation.
fn winner(own: i32, previous: impl Iterator<Item = i32>) -> Checked<i32> {
    let mut resolved = None;
    for other in previous {
        require(other != 0)?;
        let v = if own.max(1) > other.max(1) {
            own
        } else {
            other
        };
        supported(resolved.is_none_or(|r| v == r))?;
        resolved = Some(v);
    }
    resolved.ok_or(INVALID)
}

// The row frontier is complete in document order. A vertical merge may
// start before its lower-left neighbour, so resolve left edges in a second,
// column-ordered pass over references. Do not reorder the output items.
pub(super) fn collapse(cells: &mut [Cell], rows: usize, cols: usize) -> Checked<()> {
    let mut above = vec![0; cols];
    for c in cells.iter_mut() {
        let edges = &mut c.direct.as_mut().ok_or(INVALID)?.edges;
        let xs = &mut above[c.x..c.x + c.w];
        if c.y != 0 {
            edges[0] = winner(edges[0], xs.iter().copied())?;
        }
        xs.fill(edges[2]);
        if c.y + c.h < rows {
            edges[2] = 0;
        }
    }
    let mut by_column: Vec<_> = cells.iter_mut().collect();
    by_column.sort_unstable_by_key(|c| c.x);
    let mut left = vec![0; rows];
    for c in by_column {
        let edges = &mut c.direct.as_mut().ok_or(INVALID)?.edges;
        let ys = &mut left[c.y..c.y + c.h];
        if c.x != 0 {
            edges[3] = winner(edges[3], ys.iter().copied())?;
        }
        ys.fill(edges[1]);
        if c.x + c.w < cols {
            edges[1] = 0;
        }
    }
    Ok(())
}

// §17.4.65 (CT_Tc). Validate every paragraph before joining. The projection
// has one style per cell, so mixed visible formats cannot be represented here.
pub(super) fn paragraphs(
    owner: &mut Owner<'_>,
    nodes: &[Node],
    base: Format,
) -> Checked<Paragraph> {
    let (first, others) = nodes.split_first().ok_or(INVALID)?;
    let checked = |p: &Paragraph| {
        supported(!p.format.page && !p.break_only && p.picture.is_none())?;
        supported(p.format.left == 0. && p.format.right == 0. && p.format.indent == 0.)?;
        if !others.is_empty() {
            supported(
                !p.format.origin.contains_key("mixedRun")
                    && !p.format.keep_lines
                    && !p.format.keep_next
                    && p.format.before == 0.
                    && p.format.after == 0.,
            )?;
        }
        Ok::<_, Error>(())
    };
    let mut p = owner.paragraph(first, base.clone())?;
    checked(&p)?;
    if others.is_empty() {
        return Ok(p);
    }
    p.format.origin.insert("p0".into(), p.at);
    for (index, n) in others.iter().enumerate() {
        let next = owner.paragraph(n, base.clone())?;
        checked(&next)?;
        let (a, b) = (&p.format, &next.format);
        supported(
            a.px == b.px
                && a.bold == b.bold
                && a.italic == b.italic
                && a.ink == b.ink
                && a.fill == b.fill
                && a.line == b.line
                && a.align == b.align
                && a.hidden == b.hidden
                && a.widow_control == b.widow_control,
        )?;
        if p.text.len() + 1 + next.text.len() > 16384 || a.origin.len() + 1 + b.origin.len() > 1024
        {
            return Err(LIMIT);
        }
        p.text.push('\n');
        p.text.push_str(&next.text);
        let prefix = format!("p{}", index + 1);
        p.format.origin.insert(prefix.clone(), next.at);
        for (key, source) in next.format.origin {
            p.format.origin.insert(format!("{prefix}.{key}"), source);
        }
    }
    Ok(p)
}
