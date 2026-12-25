//! DrawingML §§21.1.3.13–18. Only direct, unmerged, uniformly ruled cells.
use super::*;

fn container(n: &Node, pattern: &str) -> Checked<()> {
    n.check(&n.name, &[])?;
    order(n, pattern)
}

fn solid(n: &Node) -> Checked<String> {
    container(n, "!a:srgbClr")?;
    let c = n.one("a:srgbClr")?;
    c.leaf(&c.name, &["val"])?;
    rgb(c, "val")
}

fn border(n: &Node) -> Checked<String> {
    n.check(&n.name, &["w", "cap", "cmpd", "algn"])?;
    order(n, "!a:solidFill a:prstDash? a:round? a:headEnd? a:tailEnd?")?;
    if num(n, "w")? != 9525
        || n.attr("cap").unwrap_or("flat") != "flat"
        || n.attr("cmpd").unwrap_or("sng") != "sng"
        || n.attr("algn").unwrap_or("ctr") != "ctr"
    {
        return Err(n.err(Fault::Unsupported));
    }
    for child in n.children.iter().skip(1) {
        match child.name.as_str() {
            "a:round" => child.leaf(&child.name, &[])?,
            "a:prstDash" => {
                child.leaf(&child.name, &["val"])?;
                require(child.get("val")? == "solid")?;
            }
            _ => {
                child.leaf(&child.name, &["type", "w", "len"])?;
                require(
                    child.get("type")? == "none"
                        && ["w", "len"]
                            .iter()
                            .all(|k| child.attr(k).unwrap_or("med") == "med"),
                )?;
            }
        }
    }
    solid(n.one("a:solidFill")?)
}

fn cell(tc: &Node, rect: [f64; 4], rule: &mut Option<String>) -> Checked<Item> {
    container(tc, "!a:txBody !a:tcPr")?;
    let pr = tc.one("a:tcPr")?;
    pr.check(&pr.name, &["marL", "marT", "marR", "marB", "anchor"])?;
    order(pr, "!a:lnL !a:lnR !a:lnT !a:lnB a:solidFill?")?;
    for side in &pr.children[..4] {
        let ink = border(side)?;
        if rule.get_or_insert_with(|| ink.clone()) != &ink {
            return Err(side.err(Fault::Unsupported));
        }
    }
    let mut insets = [9.6, 4.8, 9.6, 4.8];
    for (k, v) in ["marL", "marT", "marR", "marB"]
        .into_iter()
        .zip(&mut insets)
    {
        if pr.attr(k).is_some() {
            *v = num(pr, k)? as f64 / EMU;
        }
        if !(1.0..=4096.0).contains(v) {
            return Err(pr.err(Fault::Unsupported));
        }
    }
    // MS-OI29500 §§2.1.1416, 1427 apply even to empty cells.
    let extra = 25400.0 / EMU;
    if rect[2] + 1e-9 < insets[0] + insets[2] + extra
        || rect[3] <= insets[1] + insets[3] + extra + 1e-9
    {
        return Err(pr.err(Fault::Unsupported));
    }
    let anchor = match pr.attr("anchor").unwrap_or("t") {
        "t" => 0,
        "ctr" => 1,
        "b" => 2,
        _ => return Err(UNSUPPORTED),
    };
    let body = tc.one("a:txBody")?;
    container(body, "!a:bodyPr a:lstStyle? !a:p")?;
    body.one("a:bodyPr")?.leaf("a:bodyPr", &[])?;
    if let Some(l) = body.child("a:lstStyle") {
        l.leaf(&l.name, &[])?;
    }
    let para = body.one("a:p")?;
    grammar::cell_paragraph(para)?;
    order(para, "!a:pPr a:r? a:endParaRPr?")?;
    let p = para.one("a:pPr")?;
    p.check("a:pPr", &["algn", "indent", "marL"])?;
    order(p, "a:buNone?")?;
    if ["indent", "marL"]
        .iter()
        .any(|k| p.attr(k).unwrap_or("0") != "0")
    {
        return Err(UNSUPPORTED);
    }
    let align = match p.attr("algn").unwrap_or("l") {
        "l" => 0,
        "ctr" => 1,
        "r" => 2,
        _ => return Err(UNSUPPORTED),
    };
    let mut item = Item {
        rect,
        align,
        anchor,
        insets: Some(insets),
        px: 12.,
        ink: "000000".into(),
        fill: pr.child("a:solidFill").map(solid).transpose()?,
        cell_border: rule.clone(),
        ..Item::default()
    };
    source(&mut item, "element", element(tc));
    source(&mut item, "border", element(pr.one("a:lnL")?));
    if let Some(run) = para.child("a:r") {
        let fmt = run.one("a:rPr")?;
        fmt.check("a:rPr", &["lang", "sz", "b", "dirty", "i"])?;
        order(fmt, "!a:solidFill")?;
        item.px = num(fmt, "sz")? as f64 / 75.;
        item.bold = flag(fmt, "b", false)?;
        item.italic = flag(fmt, "i", false)?;
        item.ink = solid(fmt.one("a:solidFill")?)?;
        item.text = run.one("a:t")?.text.clone();
        source(&mut item, "size", fmt.origin("sz"));
        source(&mut item, "ink", element(fmt.one("a:solidFill")?));
    }
    Ok(item)
}

pub(super) fn project(frame: &Node, remaining: usize) -> Checked<Vec<Item>> {
    container(frame, "!p:nvGraphicFramePr !p:xfrm !a:graphic")?;
    let nv = frame.one("p:nvGraphicFramePr")?;
    container(nv, "!p:cNvPr !p:cNvGraphicFramePr !p:nvPr")?;
    let props = nv.one("p:cNvPr")?;
    props.leaf(&props.name, &["id", "name", "descr", "hidden"])?;
    sheets::uint(props.get("id")?)?;
    props.get("name")?;
    let locks = nv.one("p:cNvGraphicFramePr")?;
    container(locks, "a:graphicFrameLocks?")?;
    if let Some(l) = locks.child("a:graphicFrameLocks") {
        l.leaf(&l.name, &["noGrp"])?;
        flag(l, "noGrp", false)?;
    }
    let nvpr = nv.one("p:nvPr")?;
    container(nvpr, "p:extLst?")?;
    if let Some(list) = nvpr.child("p:extLst") {
        container(list, "!p:ext")?;
        let ext = list.one("p:ext")?;
        ext.check(&ext.name, &["uri"])?;
        require(ext.get("uri")? == "{D42A27DB-BD31-4B8C-83A1-F6EECF244321}")?;
        order(ext, "!p14:modId")?;
        let id = ext.one("p14:modId")?;
        id.leaf("p14:modId", &["val"])?;
        sheets::uint(id.get("val")?)?;
    }
    let g = frame.one("a:graphic")?;
    container(g, "!a:graphicData")?;
    let data = g.one("a:graphicData")?;
    data.check(&data.name, &["uri"])?;
    require(data.get("uri")? == "http://schemas.openxmlformats.org/drawingml/2006/table")?;
    order(data, "!a:tbl")?;
    let t = data.one("a:tbl")?;
    container(t, "a:tblPr? !a:tblGrid !a:tr+")?;
    if let Some(pr) = t.child("a:tblPr") {
        pr.leaf(&pr.name, &[])?;
    }
    let grid = t.one("a:tblGrid")?;
    container(grid, "!a:gridCol+")?;
    let cols = grid.children.len();
    let rows = t.children.iter().filter(|n| n.name == "a:tr").count();
    if !(2..=1000).contains(&cols) {
        return Err(grid.err(Fault::Unsupported));
    }
    if rows > remaining / cols {
        return Err(t.err(Fault::Limit));
    }
    let tr = frame.one("p:xfrm")?;
    container(tr, "!a:off !a:ext")?;
    let off = tr.one("a:off")?;
    let ext = tr.one("a:ext")?;
    off.leaf("a:off", &["x", "y"])?;
    ext.leaf("a:ext", &["cx", "cy"])?;
    let x = coordinate(off, "x")? / EMU;
    let mut y = coordinate(off, "y")? / EMU;
    let dim = |n: &Node, k: &str| -> Checked<f64> {
        let v = num(n, k)?;
        if !(1..=39014400).contains(&v) {
            return Err(n.err(Fault::Unsupported));
        }
        Ok(v as f64 / EMU)
    };
    let w = dim(ext, "cx")?;
    dim(ext, "cy")?;
    let mut widths = Vec::new();
    for col in &grid.children {
        col.leaf("a:gridCol", &["w"])?;
        widths.push(dim(col, "w")?);
    }
    if (widths.iter().sum::<f64>() - w).abs() > 1e-7 {
        return Err(grid.err(Fault::Unsupported));
    }
    // Use the explicit row heights, never squeeze text into a stale frame height.
    let mut cells = Vec::with_capacity(cols * rows);
    let mut rule = None;
    for row in t.children.iter().filter(|n| n.name == "a:tr") {
        row.check("a:tr", &["h"])?;
        order(row, "!a:tc+")?;
        require(row.children.len() == cols)?;
        let h = dim(row, "h")?;
        let mut left = x;
        for ((tc, col), &width) in row.children.iter().zip(&grid.children).zip(&widths) {
            let mut item = cell(tc, [left, y, width, h], &mut rule)?;
            source(&mut item, "off", element(off));
            source(&mut item, "width", col.origin("w"));
            source(&mut item, "height", row.origin("h"));
            cells.push(item);
            left += width;
        }
        y += h;
    }
    Ok(cells)
}
