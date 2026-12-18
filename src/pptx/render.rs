use super::*;
use roxmltree::Node;
use std::fmt::Write;
mod charts;
mod effects;
mod geometry;
mod gradient;
mod lines;
mod math;
mod metafile;
mod preset_data;
mod presets;
mod svg;
mod table;
mod text;
mod typography;
mod vector;

type N<'a> = Node<'a, 'a>;
use crate::error::PreviewError::UnsupportedDrawing as BAD;
const PX: f64 = 9525.;
fn child<'a>(n: N<'a>, tag: &str) -> Option<N<'a>> {
    n.children().find(|v| v.has_tag_name(tag))
}
fn find<'a>(n: N<'a>, tag: &str) -> Option<N<'a>> {
    n.descendants().find(|v| v.has_tag_name(tag))
}
fn number(n: N, key: &str) -> Result<f64> {
    let v = n
        .attribute(key)
        .ok_or(BROKEN)?
        .parse::<i64>()
        .map_err(|_| BROKEN)?;
    if v.unsigned_abs() > 100_000_000_000 {
        return Err(LIMIT);
    }
    Ok(v as f64 / PX)
}
fn attr<'a>(n: N<'a>, k: &str) -> &'a str {
    n.attribute(k).unwrap_or("")
}
// Pictures and picture bullets share one entry per embedded media part.
fn media_id(media: &mut Vec<String>, path: &str) -> Result<usize> {
    if let Some(id) = media.iter().position(|p| p == path) {
        return Ok(id);
    }
    if media.len() >= 512 {
        return Err(LIMIT);
    }
    let id = media.len();
    media.push(path.into());
    Ok(id)
}

fn rel<'a>(refs: &'a Links, n: N, key: &str, kind: &str) -> Result<&'a str> {
    let id = OFFICE
        .iter()
        .find_map(|uri| n.attribute((*uri, key)))
        .ok_or(BROKEN)?;
    refs.get(id)
        .filter(|r| r.kind == kind)
        .and_then(|r| r.target.as_deref())
        .ok_or(BROKEN)
}
// Only explicitly requested slide jumps can leave the static drawing.
fn slide_jump(click: N, refs: &Links) -> Option<usize> {
    if attr(click, "action") != "ppaction://hlinksldjump" {
        return None;
    }
    let id = OFFICE
        .iter()
        .find_map(|uri| click.attribute((*uri, "id")))?;
    refs.get(id)?.page
}
#[derive(Clone, Copy)]
struct Box2(f64, f64, f64, f64);
fn bounds(x: N) -> Result<Box2> {
    let o = child(x, "off").ok_or(BROKEN)?;
    let e = child(x, "ext").ok_or(BROKEN)?;
    let b = Box2(
        number(o, "x")?,
        number(o, "y")?,
        number(e, "cx")?,
        number(e, "cy")?,
    );
    if b.2 < 0. || b.3 < 0. {
        return Err(BROKEN);
    }
    Ok(b)
}
enum Item {
    Rect(Box2, String, String, f64),
    Oval(Box2, String, String),
    Line(f64, f64, f64, f64, String),
    Label(f64, f64, f64, String, String, bool),
    Image(Box2, usize, f64, bool),
    Path(String, String),
    Drawing(String, String, String, f64),
    Pixels(String, String, f64),
    Group(String),
    End,
}
#[derive(Default)]
struct Scene {
    items: Vec<Item>,
    inherited_refs: [Option<std::rc::Rc<Links>>; 2],
    paints: gradient::Paints,
    colors: BTreeMap<String, String>,
    approximate: bool,
    extras: BTreeMap<usize, String>,
    runs: BTreeMap<usize, String>,
    run_bytes: usize,
    meta_bytes: usize,
    meta_points: usize,
    map_points: usize,
}
fn hex(v: &str) -> Option<String> {
    (v.len() == 6 && v.bytes().all(|b| b.is_ascii_hexdigit())).then(|| format!("#{v}"))
}
impl Scene {
    fn picture(&mut self, prop: N, img: N, b: Box2, id: usize, fallback: bool) -> Result<()> {
        let fill = img.parent().ok_or(BROKEN)?;
        let geom = child(prop, "prstGeom")
            .map(|v| attr(v, "prst"))
            .unwrap_or("");
        let shape = match geom {
            "heart" => 1,
            "ellipse" => 2,
            _ => 0,
        };
        let percent = |n: Option<N>, k, default| {
            n.and_then(|v| attr(v, k).parse::<i32>().ok())
                .unwrap_or(default)
                .clamp(-100000, 100000)
        };
        let crop = child(fill, "srcRect");
        let tile = child(fill, "tile");
        let lum = child(img, "lum");
        let mut tint = Vec::new();
        if let Some(d) = child(img, "duotone") {
            for c in d.children().filter(Node::is_element).take(2) {
                let (rgb, _) = self.single_color(c)?;
                tint.extend(rgb.map(|v| (v * 255.).round() as i32));
            }
        }
        let clear = child(img, "clrChange")
            .and_then(|v| Some((child(v, "clrFrom")?, child(v, "clrTo")?)))
            .is_some_and(|(a, b)| {
                self.paint(a).is_ok_and(|v| v.0 == "#FFFFFF")
                    && self.paint(b).is_ok_and(|v| v.1 == 0.)
            });
        let mut flags = vec![
            shape,
            percent(crop, "l", 0),
            percent(crop, "t", 0),
            percent(crop, "r", 0),
            percent(crop, "b", 0),
            percent(tile, "sx", if tile.is_some() { 100000 } else { 0 }),
            percent(tile, "sy", if tile.is_some() { 100000 } else { 0 }),
            percent(lum, "bright", 0),
            percent(lum, "contrast", 0),
            i32::from(child(img, "grayscl").is_some()),
            percent(child(img, "biLevel"), "thresh", -1),
            i32::from(clear),
        ];
        if tint.len() == 6 {
            flags.extend(tint)
        }
        if flags
            .iter()
            .enumerate()
            .any(|(i, v)| *v != if i == 10 { -1 } else { 0 })
        {
            self.extra(
                self.items.len(),
                format!(
                    " data-picture='{}'",
                    flags
                        .iter()
                        .map(i32::to_string)
                        .collect::<Vec<_>>()
                        .join(",")
                ),
            );
        }
        let alpha = percent(child(img, "alphaModFix"), "amt", 100000).max(0) as f64 / 100000.;
        self.push(Item::Image(b, id, alpha, fallback))
    }
}

impl Scene {
    fn extra(&mut self, index: usize, attrs: String) {
        self.extras.entry(index).or_default().push_str(&attrs);
    }
    fn push(&mut self, i: Item) -> Result<()> {
        if self.items.len() + self.paints.nodes >= 50000 {
            return Err(LIMIT);
        }
        self.items.push(i);
        Ok(())
    }
    fn color(&self, n: N, default: &str) -> String {
        let Some(f) = child(n, "solidFill")
            .or_else(|| child(n, "fillRef"))
            .or_else(|| child(n, "fontRef"))
        else {
            return default.into();
        };
        self.paint(f)
            .map(|v| v.0)
            .unwrap_or_else(|_| default.into())
    }
}

fn placeholder_shape<'a>(n: N<'a>, root: N<'a>) -> Option<N<'a>> {
    let ph = find(n, "ph")?;
    let idx = ph.attribute("idx").unwrap_or("0");
    let kind = attr(ph, "type");
    if root.has_tag_name("sldMaster") && matches!(kind, "dt" | "ftr" | "sldNum" | "hdr") {
        return root
            .descendants()
            .filter(|v| v.has_tag_name("sp"))
            .find(|sp| find(*sp, "ph").is_some_and(|p| attr(p, "type") == kind));
    }
    root.descendants()
        .filter(|v| v.has_tag_name("sp"))
        .find(|sp| find(*sp, "ph").is_some_and(|ph| ph.attribute("idx").unwrap_or("0") == idx))
}
fn placeholder<'a>(n: N<'a>, sources: &[N<'a>]) -> Option<N<'a>> {
    sources
        .iter()
        .find_map(|root| find(placeholder_shape(n, *root)?, "xfrm"))
}

// Compare non-empty diagram paragraphs as a multiset. Split runs are
// permitted. A missing duplicate must not be hidden by another node.
fn diagram_text(root: N) -> BTreeMap<String, usize> {
    let mut counts = BTreeMap::new();
    for p in root.descendants().filter(|n| n.has_tag_name("p")) {
        let text = p
            .descendants()
            .filter(|n| n.has_tag_name("t"))
            .filter_map(|n| n.text())
            .collect::<String>();
        if !text.trim().is_empty() {
            *counts.entry(text.trim().to_owned()).or_default() += 1;
        }
    }
    counts
}

fn validate_diagram(model: N, tree: N) -> Result<()> {
    if !tree
        .descendants()
        .any(|n| n.has_tag_name("sp") || n.has_tag_name("pic"))
    {
        return Err(BROKEN);
    }
    let actual = diagram_text(tree);
    if diagram_text(model)
        .iter()
        .any(|(label, count)| actual.get(label).copied().unwrap_or(0) < *count)
    {
        return Err(BROKEN);
    }
    Ok(())
}

// Only a single static picture for a known single ink or zoom object.
// Never substitute a generic compatibility shape for chart content.
fn preview_picture(n: N<'_>) -> Option<N<'_>> {
    let ch = child(n, "Choice")?;
    let source = ch.first_element_child()?;
    if source.next_sibling_element().is_some() {
        return None;
    }
    let uri = ch.lookup_namespace_uri(Some(attr(ch, "Requires")))?;
    match uri {
        "http://schemas.microsoft.com/office/powerpoint/2010/main"
            if source.has_tag_name("contentPart") => {}
        "http://schemas.microsoft.com/office/powerpoint/2016/slidezoom"
            if source.has_tag_name("graphicFrame") && find(source, "sldZm").is_some() => {}
        _ => return None,
    }
    let fallback = child(n, "Fallback")?;
    let pic = fallback.first_element_child()?;
    if !pic.has_tag_name("pic") || pic.next_sibling_element().is_some() {
        return None;
    }
    let blip = child(child(pic, "blipFill")?, "blip")?;
    OFFICE
        .iter()
        .any(|uri| blip.has_attribute((*uri, "embed")))
        .then_some(fallback)
}

struct Renderer<'a> {
    presets: presets::Definitions,
    pkg: &'a mut Package,
    media: &'a mut Vec<String>,
    scene: Scene,
    styles: Vec<N<'a>>,
    line_styles: Vec<N<'a>>,
    effect_styles: Vec<N<'a>>,
}
impl Renderer<'_> {
    fn tree(
        &mut self,
        root: N,
        refs: &Links,
        parents: &[N],
        background: bool,
        depth: u8,
    ) -> Result<()> {
        profile_scope!(shape_tree);
        if depth > 16 {
            return Err(LIMIT);
        }
        for n in root.children().filter(|n| n.is_element()) {
            let tag = n.tag_name().name();
            if root.has_tag_name("oleObj") && tag == "embed" {
                continue;
            }
            if matches!(tag, "nvGrpSpPr" | "grpSpPr" | "extLst") {
                continue;
            }
            if background && find(n, "ph").is_some() {
                continue;
            }
            if tag == "grpSp" || tag == "spTree" {
                let props = child(n, "grpSpPr").and_then(|p| child(p, "xfrm"));
                if let Some(t) = props {
                    let Box2(x, y, w, h) = bounds(t)?;
                    let o = child(t, "chOff").ok_or(BROKEN)?;
                    let e = child(t, "chExt").ok_or(BROKEN)?;
                    let (cw, ch) = (number(e, "cx")?, number(e, "cy")?);
                    if cw <= 0. || ch <= 0. {
                        return Err(BROKEN);
                    }
                    let rot = attr(t, "rot").parse::<i32>().unwrap_or(0) as f64 / 60000.;
                    let flip = |k| {
                        if matches!(attr(t, k), "1" | "true") {
                            -1.
                        } else {
                            1.
                        }
                    };
                    let (cx, cy) = (x + w / 2., y + h / 2.);
                    self.scene.push(Item::Group(format!(
                        "rotate({rot} {cx} {cy}) translate({cx} {cy}) scale({} {}) translate({} {}) translate({x} {y}) scale({} {}) translate({} {})",flip("flipH"),flip("flipV"),-cx,-cy,
                        w / cw,
                        h / ch,
                        -number(o, "x")?,
                        -number(o, "y")?
                    )))?;
                }
                self.tree(n, refs, parents, background, depth + 1)?;
                if props.is_some() {
                    self.scene.push(Item::End)?
                }
                continue;
            }
            if tag == "AlternateContent" {
                if let Some(picture) = preview_picture(n) {
                    self.scene.approximate = true;
                    self.tree(picture, refs, parents, background, depth + 1)?;
                    continue;
                }
                let choice = n
                    .children()
                    .find(|v| {
                        v.has_tag_name("Choice")
                            && ((attr(*v, "Requires") == "a14" && find(*v, "oMath").is_some())
                                || find(*v, "chart").is_some_and(charts::extended::is_chart))
                    })
                    .ok_or(BAD)?;
                self.tree(choice, refs, parents, background, depth + 1)?;
                continue;
            }
            if !matches!(tag, "sp" | "pic" | "graphicFrame" | "cxnSp") {
                return Err(BAD);
            }
            if n.children()
                .find_map(|v| child(v, "cNvPr"))
                .is_some_and(|v| matches!(attr(v, "hidden"), "1" | "true"))
            {
                continue;
            }
            let jump = n
                .children()
                .find_map(|v| child(v, "cNvPr"))
                .and_then(|v| child(v, "hlinkClick"))
                .and_then(|v| slide_jump(v, refs));
            if let Some(page) = jump {
                self.scene
                    .extra(self.scene.items.len(), format!(" data-slide='{page}'"));
                self.scene.push(Item::Group("scale(1 1)".into()))?;
            }
            let prop = child(n, "spPr").unwrap_or(n);
            let transform = child(prop, "xfrm")
                .or_else(|| placeholder(n, parents))
                .ok_or(BAD)?;
            let b @ Box2(x, y, w, h) = bounds(transform)?;
            let rot = attr(transform, "rot").parse::<i32>().unwrap_or(0) as f64 / 60000.;
            if rot != 0. {
                self.scene.push(Item::Group(format!(
                    "rotate({rot} {} {})",
                    x + w / 2.,
                    y + h / 2.
                )))?
            }
            let flip = |key| {
                if matches!(attr(transform, key), "1" | "true") {
                    -1
                } else {
                    1
                }
            };
            let (fx, fy) = (flip("flipH"), flip("flipV"));
            if fx < 0 || fy < 0 {
                let (cx, cy) = (x + w / 2., y + h / 2.);
                self.scene.push(Item::Group(format!(
                    "translate({cx} {cy}) scale({fx} {fy}) translate({} {})",
                    -cx, -cy
                )))?;
            }
            let mut shape_text = b;
            let depth_group = self.scene.depth(prop, b)?;
            if tag == "pic" || child(prop, "blipFill").is_some() {
                let img = find(n, "blip").ok_or(BROKEN)?;
                let vector = find(img, "svgBlip");
                if let Some(v) =
                    vector.filter(|_| !OFFICE.iter().any(|uri| img.has_attribute((*uri, "embed"))))
                {
                    let path = rel(refs, v, "embed", "image")?;
                    let xml = self.pkg.small_xml(path, 64 * 1024)?;
                    self.scene.vector(&xml, b)?;
                } else {
                    if vector.is_some() {
                        // Prefer the packaged raster representation over active document SVG.
                        self.scene.approximate = true;
                    }
                    let path = rel(refs, img, "embed", "image")?;
                    if path.rsplit_once('.').is_some_and(|(_, ext)| {
                        ext.eq_ignore_ascii_case("emf") || ext.eq_ignore_ascii_case("wmf")
                    }) {
                        let bytes = self
                            .pkg
                            .bounded_bytes(path, metafile::MAX_BYTES - self.scene.meta_bytes)?;
                        self.scene.meta_bytes += bytes.len();
                        self.scene.metafile(&bytes, b)?;
                    } else {
                        let id = media_id(self.media, path)?;
                        self.scene.picture(prop, img, b, id, vector.is_some())?;
                    }
                }
            } else if tag == "graphicFrame" {
                if let Some(data) = child(n, "graphic")
                    .and_then(|g| child(g, "graphicData"))
                    .filter(|d| {
                        attr(*d, "uri")
                            == "http://schemas.openxmlformats.org/presentationml/2006/ole"
                    })
                {
                    let container = child(data, "AlternateContent")
                        .and_then(|a| child(a, "Fallback"))
                        .unwrap_or(data);
                    let ole = child(container, "oleObj").ok_or(BAD)?;
                    if child(ole, "embed").is_none() || child(ole, "pic").is_none() {
                        return Err(BAD);
                    }
                    self.scene.approximate = true;
                    self.tree(ole, refs, parents, background, depth + 1)?;
                } else if let Some(t) = find(n, "tbl") {
                    self.scene.table(t, b, refs, self.media)?
                } else if let Some(c) = find(n, "chart") {
                    let extended = charts::extended::is_chart(c);
                    let xml = self.pkg.xml(rel(
                        refs,
                        c,
                        "id",
                        if extended { "chartEx" } else { "chart" },
                    )?)?;
                    let doc = parse(&xml)?;
                    if extended {
                        charts::extended::draw(&mut self.scene, doc.root_element(), b)?;
                    } else {
                        charts::draw(&mut self.scene, doc.root_element(), b)?;
                    }
                } else if let Some(ids) = find(n, "relIds") {
                    let data = rel(refs, ids, "dm", "diagramData")?;
                    let rels = links(self.pkg, data, true)?;
                    let data_xml = self.pkg.xml(data)?;
                    let data_doc = parse(&data_xml)?;
                    let id = find(data_doc.root_element(), "dataModelExt")
                        .and_then(|v| v.attribute("relId"))
                        .ok_or(BAD)?;
                    let drawing = rels
                        .get(id)
                        .or_else(|| refs.get(id))
                        .filter(|r| r.kind == "diagramDrawing")
                        .and_then(|r| r.target.as_deref())
                        .ok_or(BROKEN)?;
                    let xml = self.pkg.xml(drawing)?;
                    let doc = parse(&xml)?;
                    let tree = find(doc.root_element(), "spTree").ok_or(BAD)?;
                    validate_diagram(data_doc.root_element(), tree)?;
                    let r = links(self.pkg, drawing, true)?;
                    self.scene
                        .push(Item::Group(format!("translate({x} {y})")))?;
                    let start = self.scene.items.len();
                    self.tree(tree, &r, &[], false, depth + 1)?;
                    if !self.scene.items[start..].iter().any(|i| match i {
                        Item::Group(_) | Item::End => false,
                        Item::Rect(_, fill, stroke, _) | Item::Oval(_, fill, stroke) => {
                            fill != "none" || stroke != "none"
                        }
                        Item::Label(_, _, _, _, t, _) => !t.trim().is_empty(),
                        _ => true,
                    }) {
                        return Err(BROKEN);
                    }
                    self.scene.push(Item::End)?;
                } else {
                    return Err(BAD);
                }
            } else {
                let style = child(n, "style").unwrap_or(prop);
                let start_shape = self.scene.items.len();
                let mut opacity = 1.;
                let fill = if child(prop, "noFill").is_some() {
                    "none".into()
                } else {
                    let reference = child(style, "fillRef");
                    let inherited = reference
                        .and_then(|v| attr(v, "idx").parse::<usize>().ok())
                        .and_then(|i| i.checked_sub(1))
                        .and_then(|i| self.styles.get(i))
                        .copied()
                        .filter(|v| {
                            v.has_tag_name("gradFill") && child(prop, "solidFill").is_none()
                        });
                    if let Some(pat) = child(prop, "pattFill") {
                        self.scene.hatch(pat)?
                    } else if let Some(g) = child(prop, "gradFill").or(inherited) {
                        self.scene.gradient(g, reference, b, rot)?
                    } else {
                        if let Some(fill) = child(prop, "solidFill").or(reference) {
                            opacity = self.scene.paint(fill).map(|v| v.1).unwrap_or(1.);
                        }
                        self.scene.color(prop, &self.scene.color(style, "none"))
                    }
                };
                let style_index = |key: &str| {
                    attr(child(style, key)?, "idx")
                        .parse::<usize>()
                        .ok()?
                        .checked_sub(1)
                };
                let ln = child(prop, "ln");
                let theme_line = style_index("lnRef")
                    .and_then(|i| self.line_styles.get(i).copied())
                    .filter(|n| child(*n, "noFill").is_none());
                let line = if ln.is_some_and(|l| child(l, "noFill").is_some()) {
                    "none".into()
                } else {
                    let inherited = theme_line
                        .filter(|_| !depth_group)
                        .and_then(|_| child(style, "lnRef"))
                        .and_then(|r| self.scene.paint(r).ok())
                        .map(|c| c.0)
                        .unwrap_or_else(|| "none".into());
                    ln.map(|l| self.scene.color(l, &inherited))
                        .unwrap_or(inherited)
                };
                let pen = ln
                    .and_then(|l| number(l, "w").ok())
                    .or_else(|| theme_line.and_then(|l| number(l, "w").ok()))
                    .unwrap_or(1.)
                    .clamp(0., 168.);
                let geom = child(prop, "prstGeom")
                    .map(|g| attr(g, "prst"))
                    .unwrap_or("rect");
                let geom = if child(prop, "custGeom").is_some() {
                    "custom"
                } else {
                    geom
                };
                let preset = preset_data::definition(geom);
                match geom {
                    "ellipse" => self.scene.push(Item::Oval(b, fill, line))?,
                    "line" | "straightConnector1" | "bentConnector3" | "curvedConnector3" => {
                        let ink = if line == "none" {
                            child(style, "lnRef")
                                .and_then(|r| self.scene.paint(r).ok())
                                .map(|c| c.0)
                                .unwrap_or_else(|| "#223344".into())
                        } else {
                            line
                        };
                        self.scene.connector(geom, prop, b, ink)?
                    }
                    "rect" | "roundRect" => self.scene.push(Item::Rect(
                        b,
                        fill,
                        line,
                        if geom == "rect" {
                            0.
                        } else {
                            w.min(h) * geometry::adjustment(prop, "adj", 1. / 6.).min(0.5)
                        },
                    ))?,
                    _ => {
                        if let Some(xml) = preset {
                            shape_text = presets::draw(
                                &mut self.scene,
                                self.presets.root(xml)?,
                                prop,
                                b,
                                fill,
                                line,
                                pen,
                            )?;
                        } else {
                            self.scene.shape_path(prop, geom, b, fill, line)?
                        }
                    }
                }
                if !depth_group && matches!(geom, "ellipse" | "roundRect") && find(n, "t").is_some()
                {
                    let def = self.presets.root(preset.ok_or(BAD)?)?;
                    shape_text = presets::text_rect(def, &presets::guides(def, prop, w, h)?, b)?;
                }
                if matches!(geom, "ellipse" | "roundRect" | "rect")
                    && pen != 1.
                    && ln.is_none_or(|l| attr(l, "cmpd") != "dbl")
                {
                    self.scene
                        .extra(start_shape, format!(" stroke-width='{pen}'"));
                }
                if let Some(ln) = child(prop, "ln") {
                    if geom == "triangle" {
                        let join = if child(ln, "round").is_some() {
                            "round"
                        } else if child(ln, "bevel").is_some() {
                            "bevel"
                        } else {
                            "miter"
                        };
                        self.scene
                            .extra(start_shape, format!(" stroke-linejoin='{join}'"));
                    }
                    if geom == "rect" && attr(ln, "cmpd") == "dbl" {
                        let inset = number(ln, "w").unwrap_or(3.).min(w.min(h) / 2.) / 3.;
                        let color = self.scene.color(ln, "#000000");
                        self.scene
                            .extra(start_shape, format!(" stroke-width='{inset}'"));
                        self.scene.push(Item::Rect(
                            Box2(
                                x + 2. * inset,
                                y + 2. * inset,
                                (w - 4. * inset).max(0.),
                                (h - 4. * inset).max(0.),
                            ),
                            "none".into(),
                            color,
                            0.,
                        ))?;
                        self.scene
                            .extra(start_shape + 1, format!(" stroke-width='{inset}'"));
                    }
                }
                for index in start_shape..self.scene.items.len() {
                    if !matches!(self.scene.items[index], Item::Group(_) | Item::End) {
                        // A zero-area SVG bounding box clips the entire filter output.
                        if w == 0. || h == 0. {
                            break;
                        }
                        let effects = if depth_group
                            || child(prop, "effectLst").is_some()
                            || child(prop, "effectDag").is_some()
                        {
                            prop
                        } else {
                            style_index("effectRef")
                                .and_then(|i| self.effect_styles.get(i).copied())
                                .unwrap_or(prop)
                        };
                        self.scene.effect(index, effects)?;
                        break;
                    }
                }
                if opacity < 1. {
                    for i in start_shape..self.scene.items.len() {
                        if !matches!(self.scene.items[i], Item::Group(_) | Item::End) {
                            self.scene.extra(i, format!(" fill-opacity='{opacity}'"));
                        }
                    }
                }
            }
            if fx < 0 || fy < 0 {
                self.scene.push(Item::End)?;
            }
            if let Some(body) = child(n, "txBody") {
                let text_box = child(n, "txXfrm")
                    .map(bounds)
                    .transpose()?
                    .unwrap_or(shape_text);
                let text_rotation = child(n, "txXfrm")
                    .and_then(|t| attr(t, "rot").parse::<i32>().ok())
                    .unwrap_or(0) as f64
                    / 60000.;
                if text_rotation != 0. {
                    self.scene.push(Item::Group(format!(
                        "rotate({text_rotation} {} {})",
                        x + w / 2.,
                        y + h / 2.
                    )))?;
                }
                self.scene.text_with_links(
                    body,
                    text_box,
                    24.,
                    parents,
                    Some((refs, self.media)),
                )?;
                if text_rotation != 0. {
                    self.scene.push(Item::End)?;
                }
            }
            if depth_group {
                self.scene.push(Item::End)?;
            }
            if rot != 0. {
                self.scene.push(Item::End)?
            }
            if jump.is_some() {
                self.scene.push(Item::End)?;
            }
        }
        Ok(())
    }
}

pub(super) fn slide(
    pkg: &mut Package,
    tree: N,
    refs: &Links,
    parts: &inherited::Parts,
    width: u32,
    height: u32,
    media: &mut Vec<String>,
) -> Result<(String, bool)> {
    let w = width as f64 / PX;
    let h = height as f64 / PX;
    let docs = parts
        .docs
        .each_ref()
        .map(|d| d.as_ref().map(|doc| doc.borrow_dependent()));
    let mut r = Renderer {
        presets: Default::default(),
        pkg,
        media,
        styles: vec![],
        line_styles: vec![],
        effect_styles: vec![],
        scene: Scene {
            inherited_refs: parts.refs.clone(),
            ..Scene::default()
        },
    };
    if let Some(theme) = &docs[2] {
        for (key, target) in [
            ("lnStyleLst", &mut r.line_styles),
            ("effectStyleLst", &mut r.effect_styles),
        ] {
            if let Some(list) = find(theme.root_element(), key) {
                target.extend(list.children().filter(Node::is_element));
            }
        }
        if let Some(list) = find(theme.root_element(), "fillStyleLst") {
            r.styles = list.children().filter(Node::is_element).collect();
        }
        if let Some(colors) = find(theme.root_element(), "clrScheme") {
            for c in colors.children().filter(|c| c.is_element()) {
                if let Some(node) = c.first_element_child() {
                    if let Some(col) = hex(attr(node, "lastClr")).or_else(|| hex(attr(node, "val")))
                    {
                        r.scene.colors.insert(c.tag_name().name().into(), col);
                    }
                }
            }
        }
    }
    let parents: Vec<_> = docs[..2]
        .iter()
        .flatten()
        .map(|d| d.root_element())
        .collect();
    let mut bg = "#ffffff".to_string();
    let mut background = None;
    for (level, root) in std::iter::once(tree.document().root_element())
        .chain(parents.iter().copied())
        .enumerate()
    {
        if let Some(reference) = find(root, "bgRef") {
            if let Some(g) = docs[2]
                .as_ref()
                .and_then(|t| find(t.root_element(), "bgFillStyleLst"))
                .and_then(|lst| {
                    lst.children().filter(Node::is_element).nth(
                        attr(reference, "idx")
                            .parse::<usize>()
                            .ok()?
                            .checked_sub(1001)?,
                    )
                })
                .filter(|n| n.has_tag_name("gradFill"))
            {
                bg = r
                    .scene
                    .gradient(g, Some(reference), Box2(0., 0., w, h), 0.)?;
                break;
            }
        }
        if let Some(p) = find(root, "bgPr") {
            if let Some(img) = find(p, "blip") {
                let source = if level == 0 {
                    refs
                } else {
                    parts.refs[level - 1].as_deref().ok_or(BROKEN)?
                };
                let path = rel(source, img, "embed", "image")?;
                let opacity = find(img, "alphaModFix")
                    .and_then(|a| attr(a, "amt").parse::<u32>().ok())
                    .unwrap_or(100000)
                    .min(100000) as f64
                    / 100000.;
                background = Some(Item::Image(
                    Box2(0., 0., w, h),
                    r.media.len(),
                    opacity,
                    false,
                ));
                r.media.push(path.into());
            }
            bg = if let Some(g) = child(p, "gradFill") {
                r.scene.gradient(g, None, Box2(0., 0., w, h), 0.)?
            } else {
                r.scene.color(p, &bg)
            };
            break;
        }
    }
    r.scene
        .push(Item::Rect(Box2(0., 0., w, h), bg, "none".into(), 0.))?;
    if let Some(image) = background {
        r.scene.push(image)?;
    }
    for i in [1, 0] {
        if let Some(d) = docs[i] {
            if let Some(t) = find(d.root_element(), "spTree") {
                let links = parts.refs[i].as_deref().ok_or(BROKEN)?;
                r.tree(t, links, &[], true, 0)?;
            }
        }
    }
    r.tree(tree, refs, &parents, false, 0)?;
    let warn = r.scene.approximate;
    Ok((r.scene.svg(w, h)?, warn))
}

#[cfg(test)]
mod regression {
    use super::*;

    fn draw(xml: &str) -> Result<Scene> {
        let doc = parse(xml)?;
        let mut scene = Scene::default();
        charts::draw(&mut scene, doc.root_element(), Box2(0., 0., 800., 400.))?;
        Ok(scene)
    }

    const REFS: &str = "<axId val='1'/><axId val='2'/>";
    const Y: &str = "<valAx><axId val='2'/><scaling/><axPos val='l'/><crossAx val='1'/></valAx>";
    const CAT: &str = "<catAx><axId val='1'/><crossAx val='2'/></catAx>";
    const X: &str = "<valAx><axId val='1'/><scaling/><axPos val='b'/><crossAx val='2'/></valAx>";

    #[test]
    fn ct39_missing_axes_are_not_invented() {
        let series = "<ser><val><ptCount val='1'/><pt idx='0'><v>1</v></pt></val></ser>";
        for (refs, defs) in [("", ""), (REFS, CAT), ("", Y)] {
            assert!(matches!(
                draw(&format!(
                    "<plotArea><lineChart>{series}{refs}</lineChart>{defs}</plotArea>"
                )),
                Err(BROKEN)
            ));
        }
        assert!(draw(&format!(
            "<plotArea><pieChart>{series}</pieChart></plotArea>"
        ))
        .is_ok());
        for kind in ["bar3DChart", "pie3DChart"] {
            assert!(matches!(
                draw(&format!("<plotArea><{kind}>{series}</{kind}></plotArea>")),
                Err(BAD)
            ));
        }
    }

    #[test]
    fn ct36_line_does_not_take_a_bar_slot() {
        let series = "<ser><val><ptCount val='1'/><pt idx='0'><v>10</v></pt></val></ser>";
        for order in [("lineChart", "barChart"), ("barChart", "lineChart")] {
            let (first, last) = order;
            let scene = draw(&format!(
                "<plotArea><{first}>{series}{REFS}</{first}><{last}>{series}{REFS}</{last}>{CAT}{Y}</plotArea>"
            ))
            .unwrap();
            let center = scene
                .items
                .iter()
                .find_map(|item| match item {
                    Item::Rect(Box2(x, _, w, _), ..) => Some(x + w / 2.),
                    _ => None,
                })
                .unwrap();
            assert!(scene.items.iter().any(
                |item| matches!(item,Item::Oval(Box2(x,_,w,_),..) if (x+w/2.-center).abs()<1e-8)
            ));
        }
    }

    #[test]
    fn ct37_only_pair_lengths_must_match() {
        let points = |n: usize| {
            let mut text = format!("<ptCount val='{n}'/>");
            for i in 0..n {
                write!(text, "<pt idx='{i}'><v>{i}</v></pt>").unwrap();
            }
            text
        };
        let series = |x, y| {
            format!(
                "<ser><xVal>{}</xVal><yVal>{}</yVal></ser>",
                points(x),
                points(y)
            )
        };
        let chart = |x, y| {
            format!(
                "<plotArea><scatterChart>{}{}{REFS}</scatterChart>{X}{Y}</plotArea>",
                series(2, 2),
                series(x, y)
            )
        };
        assert_eq!(
            draw(&chart(1, 1))
                .unwrap()
                .items
                .iter()
                .filter(|i| matches!(i, Item::Oval(..)))
                .count(),
            3
        );
        assert!(matches!(draw(&chart(1, 2)), Err(BROKEN)));
        assert!(matches!(draw(&chart(4095, 4095)), Err(LIMIT)));
    }

    #[test]
    fn ct38_inherit_each_text_property() {
        let slide=parse("<sp><ph idx='2'/><txBody><p><pPr><defRPr b='1'/></pPr><r><rPr b='0'/><t>Test</t></r></p></txBody></sp>").unwrap();
        let layout=parse("<sldLayout><sp><ph idx='2' type='body'/><txBody><lstStyle><lvl1pPr><defRPr sz='3000'/></lvl1pPr></lstStyle></txBody></sp></sldLayout>").unwrap();
        let master=parse("<sldMaster><txStyles><bodyStyle><lvl1pPr><defRPr sz='1500'><solidFill><srgbClr val='11264C'/></solidFill></defRPr></lvl1pPr></bodyStyle></txStyles></sldMaster>").unwrap();
        let mut scene = Scene::default();
        scene
            .text(
                find(slide.root_element(), "txBody").unwrap(),
                Box2(0., 0., 800., 400.),
                24.,
                &[layout.root_element(), master.root_element()],
            )
            .unwrap();
        assert!(matches!(&scene.items[0],Item::Label(_,_,40.,c,_,false) if c=="#11264C"));
    }
}

#[cfg(test)]
mod phase4_tests {
    use super::*;

    #[test]
    fn ct40_titles_values_and_legend() {
        let doc=parse("<chart><title><tx><rich><p><r><t>Energy</t></r><r><t> mix</t></r></p></rich></tx></title><plotArea><barChart><ser><tx><v>Wind</v></tx><val><ptCount val='1'/><pt idx='0'><v>37</v></pt></val></ser><dLbls><showVal val='1'/></dLbls><axId val='1'/><axId val='2'/></barChart><catAx><axId val='1'/></catAx><valAx><scaling><max val='100'/></scaling><axId val='2'/><axPos val='l'/><title><tx><v>MW</v></tx></title></valAx></plotArea><legend><legendPos val='b'/></legend></chart>").unwrap();
        let mut scene = Scene::default();
        charts::draw(&mut scene, doc.root_element(), Box2(0., 0., 800., 450.)).unwrap();
        for text in ["Energy mix", "Wind", "37", "MW"] {
            assert!(scene
                .items
                .iter()
                .any(|i| matches!(i,Item::Label(_,_,_,_,s,_) if s==text)));
        }
    }

    #[test]
    fn ct41_duplicate_diagram_text_and_empty_tree() {
        let model = parse("<model><p><t>AB</t></p><p><t>AB</t></p></model>").unwrap();
        for (xml, valid) in [
            ("<spTree/>", false),
            ("<spTree><sp><p><t>AB</t></p></sp></spTree>", false),
            (
                "<spTree><sp><p><t>A</t><t>B</t></p></sp><sp><p><t>AB</t></p></sp></spTree>",
                true,
            ),
        ] {
            let tree = parse(xml).unwrap();
            assert_eq!(
                validate_diagram(model.root_element(), tree.root_element()).is_ok(),
                valid
            );
        }
    }
}

#[cfg(test)]
mod compatibility_tests {
    use super::*;
    #[test]
    fn ct60_require_embedded_picture() {
        for (source, fallback, ok) in [
            ("contentPart", "pic", true),
            ("graphicFrame", "pic", false),
            ("contentPart", "sp", false),
        ] {
            let xml=format!("<AlternateContent xmlns:r='{}' xmlns:p14='http://schemas.microsoft.com/office/powerpoint/2010/main'><Choice Requires='p14'><{source}/></Choice><Fallback><{fallback}><blipFill><blip r:embed='r1'/></blipFill></{fallback}></Fallback></AlternateContent>",OFFICE[0]);
            let d = parse(&xml).unwrap();
            assert_eq!(preview_picture(d.root_element()).is_some(), ok);
        }
    }
    #[test]
    fn ct61_master_uses_footer_type() {
        let d=parse("<sldMaster><sp><ph type='dt' idx='11'/><xfrm/></sp><sp><ph type='ftr' idx='3'/><xfrm id='correct'/></sp></sldMaster>").unwrap();
        let s = parse("<sp><ph type='ftr' idx='11'/></sp>").unwrap();
        assert_eq!(
            attr(
                placeholder(s.root_element(), &[d.root_element()]).unwrap(),
                "id"
            ),
            "correct"
        );
    }
}

#[cfg(test)]
mod fidelity {
    use super::*;

    #[test]
    fn ct90_paragraphs_share_column_context() {
        let doc=parse("<sp><txBody><bodyPr numCol='2' spcCol='182880' rtlCol='1'/><p><r><t>東</t></r></p><p><r><t>西</t></r></p></txBody></sp>").unwrap();
        let mut scene = Scene::default();
        scene
            .text(
                find(doc.root_element(), "txBody").unwrap(),
                Box2(0., 0., 300., 150.),
                18.,
                &[],
            )
            .unwrap();
        let runs = scene
            .runs
            .values()
            .map(|v| {
                serde_json::from_str::<serde_json::Value>(v.split('\'').nth(1).unwrap()).unwrap()
            })
            .collect::<Vec<_>>();
        assert_eq!(runs.len(), 2);
        assert_eq!(runs[0]["box"], runs[1]["box"]);
        assert_ne!(runs[0]["line"], runs[1]["line"]);
        for run in runs {
            assert_eq!(run["columns"], 2);
            assert_eq!(run["gap"], 19.2);
            assert_eq!(run["rtlColumns"], true);
        }
    }

    #[test]
    fn ct82_font_without_color_inherits() {
        let doc=parse("<sp><nvSpPr/><style><fontRef idx='minor'/></style><txBody><bodyPr/><p><pPr><defRPr><solidFill><srgbClr val='123456'/></solidFill></defRPr></pPr><r><t>Diagram</t></r></p></txBody></sp>").unwrap();
        let mut scene = Scene::default();
        scene
            .text(
                find(doc.root_element(), "txBody").unwrap(),
                Box2(0., 0., 200., 100.),
                18.,
                &[],
            )
            .unwrap();
        assert!(matches!(&scene.items[0],Item::Label(_,_,_,color,..) if color=="#123456"));
    }

    #[test]
    fn ct81_connector_and_tip() {
        let doc = parse("<spPr><ln><tailEnd type='triangle'/></ln></spPr>").unwrap();
        for (kind, fragment) in [
            ("bentConnector3", "L50 0 L50 40"),
            ("curvedConnector3", "C50 0 50 40"),
        ] {
            let mut scene = Scene::default();
            scene
                .connector(
                    kind,
                    doc.root_element(),
                    Box2(0., 0., 100., 40.),
                    "#112233".into(),
                )
                .unwrap();
            let svg = scene.svg(100., 40.).unwrap();
            assert!(
                svg.contains(fragment)
                    && svg.contains("translate(100 40)")
                    && svg.contains("stroke='#112233'")
            );
        }
    }

    #[test]
    fn ct73_to_78_paint_geometry_and_color() {
        let doc=parse("<test><solidFill/><solidFill><srgbClr val='C00000'><alpha val='50000'/></srgbClr></solidFill><solidFill><schemeClr val='accent1'><lumMod val='50000'/></schemeClr></solidFill></test>").unwrap();
        let mut s = Scene::default();
        s.colors.insert("accent1".into(), "#808080".into());
        let fills: Vec<_> = doc
            .root_element()
            .children()
            .map(|p| s.paint(p).unwrap())
            .collect();
        assert_eq!(
            fills,
            vec![
                ("#000000".into(), 1.),
                ("#C00000".into(), 0.5),
                ("#404040".into(), 1.)
            ]
        );
        for name in [
            "pct20",
            "pct50",
            "horz",
            "vert",
            "cross",
            "dnDiag",
            "diagBrick",
            "smCheck",
        ] {
            let markup = format!("<pattFill prst='{name}'/>");
            let d = parse(&markup).unwrap();
            s.hatch(d.root_element()).unwrap();
        }
        let doc=parse("<bgPr><gradFill><gsLst><gs pos='0'><srgbClr val='FFFFFF'/></gs><gs pos='100000'><srgbClr val='78AADC'/></gs></gsLst><lin ang='18900000'/></gradFill></bgPr>").unwrap();
        s.gradient(
            find(doc.root_element(), "gradFill").unwrap(),
            None,
            Box2(0., 0., 1280., 720.),
            0.,
        )
        .unwrap();
        let svg = s.svg(1280., 720.).unwrap();
        assert_eq!(svg.matches("<pattern ").count(), 8);
        assert_eq!(svg.matches("<stop ").count(), 17);
        let doc=parse("<gradFill><gsLst><gs pos='0'><srgbClr val='7030A0'/></gs><gs pos='100000'><srgbClr val='7030A0'><alpha val='0'/></srgbClr></gs></gsLst><path path='circle'/></gradFill>").unwrap();
        let mut s = Scene::default();
        s.gradient(doc.root_element(), None, Box2(20., 10., 80., 60.), 0.)
            .unwrap();
        let svg = s.svg(160., 90.).unwrap();
        assert!(
            svg.contains("cx='60' cy='40' r='50'")
                && svg.contains("stop-color='#7030a0' stop-opacity='0'")
        );
    }
}
