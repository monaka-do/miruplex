//! ISO/IEC 29500-1 §§15.2.14, 19.3, 20.1. Direct, rectangular PNGs and JPEGs only.
//! The package reader validates all image data and charges source dimensions;
//! prepare_pictures charges each visible placement again before decoding.
use super::*;

fn branch<'a>(parent: &'a Node, name: &str, sequence: &str) -> Checked<&'a Node> {
    let child = parent.one(name)?;
    child.check(name, &[])?;
    order(child, sequence)?;
    Ok(child)
}

pub(super) fn picture(doc: &Input, path: &str, pic: &Node) -> Checked<Item> {
    let slide = doc.root(path)?;
    if slide.name != "p:sld"
        || slide.part != pic.part
        || !slide
            .one("p:cSld")?
            .one("p:spTree")?
            .children
            .iter()
            .any(|node| std::ptr::eq(node, pic))
    {
        return Err(pic.err(Fault::Invalid));
    }
    pic.check("p:pic", &[])?;
    order(pic, "!p:nvPicPr !p:blipFill !p:spPr")?;
    let nv = branch(pic, "p:nvPicPr", "!p:cNvPr !p:cNvPicPr !p:nvPr")?;
    let props = nv.one("p:cNvPr")?;
    // No hidden flag, click handler, action, animation or metadata subtree.
    props.leaf("p:cNvPr", &["id", "name", "descr"])?;
    sheets::uint(props.get("id")?).map_err(|_| props.err(Fault::Invalid))?;
    props.get("name")?;
    let locks = branch(nv, "p:cNvPicPr", "a:picLocks")?.one("a:picLocks")?;
    locks.leaf("a:picLocks", &["noChangeAspect"])?;
    if !flag(locks, "noChangeAspect", false)? {
        return Err(locks.err(Fault::Unsupported));
    }
    nv.one("p:nvPr")?.leaf("p:nvPr", &[])?;

    let fill = branch(pic, "p:blipFill", "a:blip a:stretch")?;
    let blip = fill.one("a:blip")?;
    blip.leaf("a:blip", &["r:embed"])?;
    let target = doc
        .resolve(path, blip.get("r:embed")?, "image")
        .map_err(|_| blip.err(Fault::Invalid))?;
    let image = doc.root(target)?;
    if !matches!(image.name.as_str(), "image/png" | "image/jpeg")
        || doc.types.get(target) != Some(&image.name)
    {
        return Err(blip.err(Fault::Unsupported));
    }
    branch(fill, "a:stretch", "a:fillRect")?
        .one("a:fillRect")?
        .leaf("a:fillRect", &[])?;

    let shape = branch(pic, "p:spPr", "a:xfrm a:prstGeom")?;
    let geometry = shape.one("a:prstGeom")?;
    geometry.check("a:prstGeom", &["prst"])?;
    if geometry.get("prst")? != "rect" {
        return Err(geometry.err(Fault::Unsupported));
    }
    order(geometry, "a:avLst")?;
    geometry.one("a:avLst")?.leaf("a:avLst", &[])?;
    let xf = branch(shape, "a:xfrm", "a:off a:ext")?;
    let off = xf.one("a:off")?;
    off.leaf("a:off", &["x", "y"])?;
    let ext = xf.one("a:ext")?;
    ext.leaf("a:ext", &["cx", "cy"])?;
    let emu = |n: &Node, name: &str| -> Checked<f64> {
        let value = sheets::uint(n.get(name)?).map_err(|_| n.err(Fault::Invalid))?;
        Ok(f64::from(value) / EMU)
    };
    let rect = [
        emu(off, "x")?,
        emu(off, "y")?,
        emu(ext, "cx")?,
        emu(ext, "cy")?,
    ];
    if rect[2] == 0. || rect[3] == 0. {
        return Err(ext.err(Fault::Unsupported));
    }
    Ok(Item {
        image: Some(image.part),
        rect,
        px: 1.,
        ink: "000000".into(),
        insets: Some([0.; 4]),
        origin: BTreeMap::from([("element".into(), element(pic))]),
        sources: vec![pic.part, image.part],
        ..Item::default()
    })
}

// ISO/IEC 29500-1 §§19.3.1.1–2, 20.1.8. Only an unmodified,
// full-extent stretch. Do not treat an arbitrary descendant blip as a picture.
pub(super) fn background_blip(props: &Node) -> Checked<&Node> {
    props.check("p:bgPr", &[])?;
    order(props, "!a:blipFill a:effectLst?")?;
    if let Some(e) = props.child("a:effectLst") {
        e.leaf("a:effectLst", &[])?;
    }
    let fill = props.one("a:blipFill")?;
    fill.check("a:blipFill", &["dpi", "rotWithShape"])?;
    if fill.attr("dpi").is_some_and(|v| v != "0") || !flag(fill, "rotWithShape", true)? {
        return Err(fill.err(Fault::Unsupported));
    }
    order(fill, "!a:blip a:srcRect? !a:stretch")?;
    let blip = fill.one("a:blip")?;
    blip.check("a:blip", &["r:embed"])?;
    blip.get("r:embed")?;
    order(blip, "a:lum?")?;
    if let Some(lum) = blip.child("a:lum") {
        lum.leaf("a:lum", &[])?;
    }
    if let Some(src) = fill.child("a:srcRect") {
        src.leaf("a:srcRect", &[])?;
    }
    let stretch = branch(fill, "a:stretch", "a:fillRect?")?;
    if let Some(rect) = stretch.child("a:fillRect") {
        rect.leaf("a:fillRect", &[])?;
    }
    Ok(blip)
}

pub(super) fn background_props(root: &Node) -> Option<&Node> {
    let p = root.child("p:cSld")?.child("p:bg")?.child("p:bgPr")?;
    p.child("a:blipFill").map(|_| p)
}

pub(super) fn background_item(
    doc: &Input,
    path: &str,
    props: &Node,
    size: [f64; 2],
) -> Checked<Item> {
    let blip = background_blip(props)?;
    let target = doc.resolve(path, blip.get("r:embed")?, "image")?;
    let image = doc.root(target)?;
    if image.name != "image/png" || doc.types.get(target) != Some(&image.name) {
        return Err(blip.err(Fault::Unsupported));
    }
    Ok(Item {
        image: Some(image.part),
        rect: [0., 0., size[0], size[1]],
        px: 1.,
        ink: "000000".into(),
        insets: Some([0.; 4]),
        origin: BTreeMap::from([("element".into(), element(props))]),
        sources: vec![props.part, image.part],
        ..Item::default()
    })
}
