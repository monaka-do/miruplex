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
