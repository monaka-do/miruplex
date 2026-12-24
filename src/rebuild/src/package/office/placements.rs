//! ISO/IEC 29500-1 §§19–21. Only top-level, untransformed, foreground
//! rectangles. Keep the original XML parts and bind by owner, never filename.
use super::*;

fn rect(pos: &Node, ext: &Node) -> Checked<[f64; 4]> {
    pos.leaf(&pos.name, &["x", "y"])?;
    ext.leaf(&ext.name, &["cx", "cy"])?;
    let emu = |s: &str| {
        s.parse::<u32>()
            .map(|n| f64::from(n) / 9525.)
            .map_err(|_| INVALID)
    };
    Ok([
        emu(pos.get("x")?)?,
        emu(pos.get("y")?)?,
        emu(ext.get("cx")?)?,
        emu(ext.get("cy")?)?,
    ])
}

fn picture(
    doc: &Input,
    owner: &str,
    pic: &Node,
    anchor: Option<[f64; 4]>,
    page: u64,
) -> Checked<Item> {
    let p = if anchor.is_some() { "xdr" } else { "p" };
    pic.check(&format!("{p}:pic"), &[])?;
    order(pic, &format!("!{p}:nvPicPr !{p}:blipFill !{p}:spPr"))?;
    let [nv, fill, shape] = pic.children.as_slice() else {
        return Err(INVALID);
    };
    nv.check(&nv.name, &[])?;
    order(
        nv,
        if p == "p" {
            "!p:cNvPr !p:cNvPicPr !p:nvPr"
        } else {
            "!xdr:cNvPr !xdr:cNvPicPr"
        },
    )?;
    let props = &nv.children[0];
    props.leaf(&props.name, &["id", "name"])?;
    props.get("name")?;
    for n in &nv.children[1..] {
        n.leaf(&n.name, &[])?;
    }
    fill.check(&fill.name, &[])?;
    order(fill, "a:blip a:stretch")?;
    let blip = fill.one("a:blip")?;
    blip.leaf("a:blip", &["r:embed"])?;
    let id = doc.image(owner, blip.get("r:embed")?)?;
    let stretch = fill.one("a:stretch")?;
    stretch.check("a:stretch", &[])?;
    order(stretch, "a:fillRect")?;
    stretch.one("a:fillRect")?.leaf("a:fillRect", &[])?;
    shape.check(&shape.name, &[])?;
    order(
        shape,
        if anchor.is_some() {
            "a:prstGeom"
        } else {
            "a:xfrm a:prstGeom"
        },
    )?;
    let geom = shape.one("a:prstGeom")?;
    geom.check("a:prstGeom", &["prst"])?;
    require(geom.get("prst")? == "rect")?;
    order(geom, "a:avLst")?;
    geom.one("a:avLst")?.leaf("a:avLst", &[])?;
    let bounds = if let Some(r) = anchor {
        r
    } else {
        let xf = shape.one("a:xfrm")?;
        xf.check("a:xfrm", &[])?;
        order(xf, "a:off a:ext")?;
        rect(xf.one("a:off")?, xf.one("a:ext")?)?
    };
    Ok(Item {
        rect: bounds,
        image: Some(id),
        sources: vec![page, pic.part, id],
        px: 1.,
        ink: "000000".into(),
        ..Default::default()
    })
}

fn unique_ids(root: &Node) -> Checked<()> {
    let mut ids = BTreeSet::new();
    let mut pending = vec![root];
    while let Some(n) = pending.pop() {
        if matches!(n.name.as_str(), "p:cNvPr" | "xdr:cNvPr") {
            require(ids.insert(sheets::uint(n.get("id")?)?))?;
        }
        pending.extend(&n.children);
    }
    Ok(())
}

pub(super) type Layers = BTreeMap<u64, Vec<Item>>;
pub(super) fn extract(doc: &mut Input) -> Checked<Layers> {
    let mut layers = Layers::new();
    let mut drawings = BTreeSet::new();
    for (owner, root) in &doc.roots {
        if !doc.related(owner, "drawing").is_empty() {
            require(root.name == "x:worksheet")?;
            let tag = root.one("x:drawing")?;
            tag.leaf("x:drawing", &["r:id"])?;
            require(root.children.last().is_some_and(|n| n.name == "x:drawing"))?;
            let path = doc.resolve(owner, tag.get("r:id")?, "drawing")?;
            require(drawings.insert(path))?;
            let drawing = doc.root(path)?;
            drawing.check("xdr:wsDr", &[])?;
            order(drawing, "xdr:absoluteAnchor+")?;
            unique_ids(drawing)?;
            let items = layers.entry(root.part).or_default();
            for n in &drawing.children {
                n.check("xdr:absoluteAnchor", &[])?;
                order(n, "!xdr:pos !xdr:ext xdr:pic !xdr:clientData")?;
                n.one("xdr:clientData")?.leaf("xdr:clientData", &[])?;
                let bounds = rect(n.one("xdr:pos")?, n.one("xdr:ext")?)?;
                items.push(picture(
                    doc,
                    path,
                    n.one("xdr:pic")?,
                    Some(bounds),
                    root.part,
                )?);
            }
        }
        if doc.related(owner, "image").is_empty() || root.name == "xdr:wsDr" {
            continue;
        }
        require(root.name == "p:sld")?;
        let tree = root.one("p:cSld")?.one("p:spTree")?;
        unique_ids(tree)?;
        tree.one("p:grpSpPr")?.leaf("p:grpSpPr", &[])?;
        let first = tree
            .children
            .iter()
            .position(|n| n.name == "p:pic")
            .ok_or(UNSUPPORTED)?;
        let items = layers.entry(root.part).or_default();
        for pic in &tree.children[first..] {
            items.push(picture(doc, owner, pic, None, root.part)?);
        }
    }
    for (path, root) in &doc.roots {
        if root.name == "xdr:wsDr" {
            require(drawings.contains(path.as_str()))?;
        }
    }
    // Project the non-picture prefix through the ordinary strict readers.
    for root in doc
        .roots
        .values_mut()
        .filter(|n| layers.contains_key(&n.part))
    {
        if root.name == "x:worksheet" {
            root.children.pop();
        } else {
            let common = root
                .children
                .iter_mut()
                .find(|n| n.name == "p:cSld")
                .ok_or(INVALID)?;
            let tree = common
                .children
                .iter_mut()
                .find(|n| n.name == "p:spTree")
                .ok_or(INVALID)?;
            tree.children
                .truncate(tree.children.len() - layers[&root.part].len());
        }
    }
    Ok(layers)
}

pub(super) fn attach(mut layers: Layers, pages: &mut Projection) -> Checked<()> {
    if layers.is_empty() {
        return Ok(());
    }
    for page in pages.as_mut().map_err(|e| *e)? {
        if let Some(items) = layers.remove(&page.part) {
            require(!page.hidden)?;
            if let Some(size) = &mut page.size {
                // Detailed chart rectangles have been resolved using the validated cell grid.
                require(items.iter().all(|i| i.chart.is_some() && i.excel.is_some()))?;
                require(size[0] <= 960. && size[1] <= 720.)?;
                *size = [960., 720.];
            }
            if items.len() > 32 {
                return Err(LIMIT);
            }
            for item in items {
                require(item.chart_anchor.is_none())?;
                let [x, y, w, h] = item.rect;
                for prior in &page.items {
                    // Drawing order is significant for overlapping cached charts.
                    // A chart can never cover a projected cell or a picture.
                    if item.chart.is_some()
                        && prior.chart.is_some()
                        && item.origin.contains_key("cache")
                        && prior.origin.contains_key("cache")
                    {
                        continue;
                    }
                    let [px, py, pw, ph] = prior.rect;
                    let (a, b) = if prior.turn % 2 == 1 {
                        (ph, pw)
                    } else {
                        (pw, ph)
                    };
                    let left = px + (pw - a) / 2.;
                    let top = py + (ph - b) / 2.;
                    if left < x + w && x < left + a && top < y + h && y < top + b {
                        return Err(UNSUPPORTED);
                    }
                }
                page.items.push(item);
            }
        }
    }
    require(layers.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct_258_rotated_overlap_and_touch() {
        for (y, ok) in [(69., false), (70., true)] {
            let mut pages = Ok(vec![Page {
                background: None,
                part: 1,
                size: None,
                hidden: false,
                items: vec![Item {
                    rect: [10., 40., 40., 20.],
                    turn: 1,
                    ..Default::default()
                }],
            }]);
            let layers = Layers::from([(
                1,
                vec![Item {
                    rect: [20., y, 10., 10.],
                    ..Default::default()
                }],
            )]);
            assert_eq!(attach(layers, &mut pages).is_ok(), ok);
        }
    }
}
