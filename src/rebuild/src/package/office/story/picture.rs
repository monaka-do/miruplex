//! wp:inline only; intrinsic and displayed aspect are independent.
use super::*;
pub(super) struct Image {
    at: (u64, usize, bool),
    rel: (u64, usize, bool),
    extent: (u64, usize, bool),
    id: u64,
    pub(super) w: f64,
    pub(super) h: f64,
    pub(super) hidden: bool,
}
impl Image {
    pub(super) fn item(&self, x: f64, y: f64) -> Item {
        Item {
            image: Some(self.id),
            rect: [x, y, self.w, self.h],
            px: 1.,
            ink: "000000".into(),
            sources: vec![self.at.0, self.id],
            origin: BTreeMap::from([
                ("element".into(), self.at),
                ("embed".into(), self.rel),
                ("extent".into(), self.extent),
            ]),
            ..Item::default()
        }
    }
}
fn dimensions(n: &Node) -> Checked<[u32; 2]> {
    n.leaf(&n.name, &["cx", "cy"])?;
    let x = number(n.get("cx")?)?;
    let y = number(n.get("cy")?)?;
    require(x > 0 && y > 0)?;
    Ok([x, y])
}
fn meta(n: &Node, drawing: &Node, ids: &mut DrawingIds) -> Checked<bool> {
    n.leaf(&n.name, &["id", "name", "hidden"])?;
    n.get("name")?;
    let hidden = match n.attr("hidden") {
        None | Some("false" | "0") => false,
        Some("1" | "true") => true,
        _ => return Err(INVALID),
    };
    ids.define(n, drawing, number(n.get("id")?)?)?;
    Ok(hidden)
}
pub(super) fn read(owner: &mut Owner<'_>, n: &Node) -> Checked<Image> {
    exact(n, "w:drawing", &["wp:inline"])?;
    let inline = n.one("wp:inline")?;
    exact(
        inline,
        "wp:inline",
        &["wp:extent", "wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"],
    )?;
    let extent = inline.one("wp:extent")?;
    let size = dimensions(extent)?;
    let hidden = meta(inline.one("wp:docPr")?, n, owner.ids)?;
    let frame = inline.one("wp:cNvGraphicFramePr")?;
    exact(frame, "wp:cNvGraphicFramePr", &["a:graphicFrameLocks"])?;
    let locks = frame.one("a:graphicFrameLocks")?;
    locks.leaf("a:graphicFrameLocks", &["noChangeAspect"])?;
    require(matches!(
        locks.attr("noChangeAspect"),
        None | Some("0" | "1" | "true" | "false")
    ))?;
    let g = inline.one("a:graphic")?;
    exact(g, "a:graphic", &["a:graphicData"])?;
    let d = g.one("a:graphicData")?;
    d.check("a:graphicData", &["uri"])?;
    supported(d.get("uri")? == "http://schemas.openxmlformats.org/drawingml/2006/picture")?;
    require(d.children.len() == 1)?;
    let p = d.one("pic:pic")?;
    exact(p, "pic:pic", &["pic:nvPicPr", "pic:blipFill", "pic:spPr"])?;
    let nv = p.one("pic:nvPicPr")?;
    exact(nv, "pic:nvPicPr", &["pic:cNvPr", "pic:cNvPicPr"])?;
    let pic_hidden = meta(nv.one("pic:cNvPr")?, n, owner.ids)?;
    nv.one("pic:cNvPicPr")?.leaf("pic:cNvPicPr", &[])?;
    let f = p.one("pic:blipFill")?;
    exact(f, "pic:blipFill", &["a:blip", "a:stretch"])?;
    let b = f.one("a:blip")?;
    b.leaf("a:blip", &["r:embed"])?;
    let rel = b.get("r:embed")?;
    let id = owner.doc.image(owner.path, rel)?;
    owner.images.insert(rel.to_string());
    let stretch = f.one("a:stretch")?;
    exact(stretch, "a:stretch", &["a:fillRect"])?;
    stretch.one("a:fillRect")?.leaf("a:fillRect", &[])?;
    let sp = p.one("pic:spPr")?;
    exact(sp, "pic:spPr", &["a:xfrm", "a:prstGeom"])?;
    let xf = sp.one("a:xfrm")?;
    exact(xf, "a:xfrm", &["a:off", "a:ext"])?;
    let off = xf.one("a:off")?;
    off.leaf("a:off", &["x", "y"])?;
    supported(
        off.get("x")? == "0" && off.get("y")? == "0" && dimensions(xf.one("a:ext")?)? == size,
    )?;
    let geom = sp.one("a:prstGeom")?;
    geom.leaf("a:prstGeom", &["prst"])?;
    supported(geom.get("prst")? == "rect")?;
    Ok(Image {
        w: f64::from(size[0]) / 9525.,
        h: f64::from(size[1]) / 9525.,
        hidden: hidden || pic_hidden,
        id,
        at: at_node(n),
        rel: b.origin("r:embed"),
        extent: at_node(extent),
    })
}
