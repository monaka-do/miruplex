use super::*;
use roxmltree::Node;
use std::fmt::Write;
mod charts;
mod geometry;
mod gradient;
mod math;
mod metafile;
mod typography;
mod vector;

type N<'a> = Node<'a, 'a>;
const BAD: &str = "UnsupportedDrawing";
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
    paints: gradient::Paints,
    colors: BTreeMap<String, String>,
    approximate: bool,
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
        if let Some(rgb) = child(f, "srgbClr") {
            return hex(attr(rgb, "val")).unwrap_or_else(|| default.into());
        }
        let v = child(f, "schemeClr").map(|c| attr(c, "val")).unwrap_or("");
        self.colors
            .get(match v {
                "tx1" => "dk1",
                "bg1" => "lt1",
                "tx2" => "dk2",
                "bg2" => "lt2",
                _ => v,
            })
            .cloned()
            .unwrap_or_else(|| default.into())
    }
    fn svg(self, w: f64, h: f64) -> Result<String> {
        let mut s = format!("<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 {w} {h}\">");
        if !self.paints.defs.is_empty() {
            write!(s, "<defs>{}</defs>", self.paints.defs).map_err(|_| LIMIT)?;
        }
        for (index, i) in self.items.into_iter().enumerate() {
            match i {
            Item::Rect(Box2(x,y,w,h),c,l,r)=>write!(s,"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{r}' fill='{c}' stroke='{l}'/>"),
            Item::Oval(Box2(x,y,w,h),c,l)=>write!(s,"<ellipse cx='{}' cy='{}' rx='{}' ry='{}' fill='{c}' stroke='{l}'/>",x+w/2.,y+h/2.,w/2.,h/2.),
            Item::Line(x,y,u,v,c)=>write!(s,"<line x1='{x}' y1='{y}' x2='{u}' y2='{v}' stroke='{c}' stroke-width='2'/>"),
            Item::Label(x,y,z,c,t,b)=>write!(s,"<text x='{x}' y='{y}' font-size='{z}' font-weight='{}' fill='{c}'{}>{}</text>",if b{700}else{400},self.runs.get(&index).map(String::as_str).unwrap_or(""),t.replace('&',"&amp;").replace('<',"&lt;").replace('>',"&gt;")),
            Item::Image(Box2(x,y,w,h),id,opacity,fallback)=>write!(s,"<image data-raster='{fallback}' opacity='{opacity}' x='{x}' y='{y}' width='{w}' height='{h}' preserveAspectRatio='none' data-image='{id}'/>"),
            Item::Pixels(d,c,a)=>write!(s,"<path d='{d}' fill='{c}' opacity='{a}'/>"),
            Item::Drawing(d,fill,stroke,pen)=>write!(s,"<path d='{d}' fill='{fill}' stroke='{stroke}' stroke-width='{pen}'/>"),
            Item::Path(d,c)=>write!(s,"<path d='{d}' fill='{c}'/>"),
            Item::Group(t)=>write!(s,"<g transform='{t}'>"),
            Item::End=>write!(s,"</g>")
        }.map_err(|_|LIMIT)?;
            if s.len() > 8 << 20 {
                return Err(LIMIT);
            }
        }
        s.push_str("</svg>");
        Ok(s)
    }
    fn text(&mut self, body: N, Box2(x, y, w, h): Box2, default: f64, parents: &[N]) -> Result<()> {
        let props = child(body, "bodyPr").unwrap_or(body);
        let left = number(props, "lIns").unwrap_or(9.6);
        let mut top = y + number(props, "tIns").unwrap_or(4.8);
        let shape = body.parent().unwrap_or(body);
        let layout = parents
            .first()
            .and_then(|root| placeholder_shape(shape, *root));
        let kind = find(shape, "ph")
            .and_then(|ph| ph.attribute("type"))
            .or_else(|| layout.and_then(|sp| find(sp, "ph")?.attribute("type")));
        let master = parents
            .iter()
            .find(|n| n.has_tag_name("sldMaster"))
            .and_then(|m| child(*m, "txStyles"))
            .and_then(|styles| {
                child(
                    styles,
                    match kind {
                        Some("title" | "ctrTitle") => "titleStyle",
                        Some("body" | "obj" | "subTitle") => "bodyStyle",
                        _ => "otherStyle",
                    },
                )
            });
        let begin = self.items.len();
        for p in body.children().filter(|n| n.has_tag_name("p")) {
            let para = child(p, "pPr");
            let level = para
                .and_then(|n| attr(n, "lvl").parse::<u8>().ok())
                .unwrap_or(0)
                .min(8);
            let key = format!("lvl{}pPr", level + 1);
            let levels = [
                para,
                child(body, "lstStyle").and_then(|n| child(n, &key)),
                layout
                    .and_then(|n| child(child(n, "txBody")?, "lstStyle"))
                    .and_then(|n| child(n, &key)),
                parents
                    .iter()
                    .find(|n| n.has_tag_name("sldMaster"))
                    .filter(|_| matches!(kind, Some("dt" | "ftr" | "sldNum" | "hdr")))
                    .and_then(|root| placeholder_shape(shape, *root))
                    .and_then(|sp| child(child(child(sp, "txBody")?, "lstStyle")?, &key)),
                master.and_then(|n| child(n, &key)),
            ];
            let defaults = levels
                .iter()
                .flatten()
                .filter_map(|n| child(*n, "defRPr"))
                .collect::<Vec<_>>();
            let align = levels
                .iter()
                .flatten()
                .find_map(|p| p.attribute("algn"))
                .unwrap_or("");
            let right = number(props, "rIns").unwrap_or(9.6);
            let scale = child(props, "normAutofit")
                .and_then(|v| attr(v, "fontScale").parse::<u32>().ok())
                .unwrap_or(100000)
                .clamp(1000, 100000) as f64
                / 100000.;
            let mut line = self.items.len();
            let mut height: f64 = 0.;
            let spacing = |tag: &str| {
                levels
                    .iter()
                    .flatten()
                    .find_map(|n| {
                        child(child(*n, tag)?, "spcPts")?
                            .attribute("val")?
                            .parse::<u32>()
                            .ok()
                    })
                    .unwrap_or(0)
                    .min(158400) as f64
                    / 75.
            };
            top += spacing("spcBef");
            for r in p.children().filter(|n| n.is_element()) {
                if r.has_tag_name("br") {
                    for item in &mut self.items[line..] {
                        if let Item::Label(_, baseline, ..) = item {
                            *baseline += height * 1.03;
                        }
                    }
                    top += (if height > 0. { height } else { default }) * 1.2;
                    height = 0.;
                    line = self.items.len();
                    continue;
                }
                let equation = r.has_tag_name("m") || r.has_tag_name("oMath");
                let t = if equation {
                    ""
                } else if let Some(t) = child(r, "t").and_then(|n| n.text()) {
                    t
                } else {
                    continue;
                };
                let direct = if equation {
                    r.descendants()
                        .find(|v| v.has_tag_name("rPr") && v.has_attribute("sz"))
                } else {
                    child(r, "rPr")
                };
                let styles = direct
                    .into_iter()
                    .chain(defaults.iter().copied())
                    .collect::<Vec<_>>();
                let prop = |key: &str| styles.iter().find_map(|v| v.attribute(key)).unwrap_or("");
                let size = prop("sz")
                    .parse::<u32>()
                    .map(|n| n as f64 / 75.)
                    .unwrap_or(default)
                    * scale;
                if !(0.1..=6000.).contains(&size) || t.len() > 262144 {
                    return Err(LIMIT);
                }
                let color = styles
                    .iter()
                    .find(|v| child(**v, "solidFill").is_some() || child(**v, "noFill").is_some())
                    .map(|n| {
                        if child(*n, "noFill").is_some() {
                            "none".into()
                        } else {
                            self.color(*n, "#000000")
                        }
                    })
                    .unwrap_or_else(|| {
                        let default = self
                            .colors
                            .get("dk1")
                            .map(String::as_str)
                            .unwrap_or("#000000");
                        child(shape, "style")
                            .and_then(|s| child(s, "fontRef"))
                            .and_then(|f| child(f, "schemeClr"))
                            .and_then(|c| self.colors.get(attr(c, "val")))
                            .cloned()
                            .unwrap_or_else(|| default.into())
                    });
                height = height.max(size);
                let mut data = self.run_style(&styles);
                data["line"] = json!(line);
                data["box"] = json!(begin);
                data["width"] = json!((w - left - right).max(0.));
                data["align"] = json!(match align {
                    "ctr" => 0.5,
                    "r" => 1.,
                    _ => 0.,
                });
                data["diagram"] = json!(child(shape, "txXfrm").is_some());
                data["wrap"] = json!(attr(props, "wrap") != "none");
                data["vertical"] = json!(match attr(props, "vert") {
                    "eaVert" => 1,
                    "vert" => 2,
                    "vert270" => 3,
                    "wordArtVert" => 4,
                    _ => 0,
                });
                data["height"] = json!((h
                    - number(props, "tIns").unwrap_or(4.8)
                    - number(props, "bIns").unwrap_or(4.8))
                .max(0.));
                data["columns"] = json!(attr(props, "numCol")
                    .parse::<usize>()
                    .unwrap_or(1)
                    .clamp(1, 16));
                data["gap"] = json!(number(props, "spcCol").unwrap_or(0.).max(0.));
                data["reduction"] = json!(
                    child(props, "normAutofit")
                        .and_then(|v| attr(v, "lnSpcReduction").parse::<u32>().ok())
                        .unwrap_or(0)
                        .min(20000) as f64
                        / 100000.
                );
                if equation {
                    if r.descendants().take(513).count() > 512
                        || r.range().len() > 32768
                        || r.descendants().any(|v| {
                            v.attributes()
                                .any(|a| a.name() == "val" && a.value().len() > 80)
                        })
                    {
                        return Err(LIMIT);
                    }
                    data["math"] = math::convert(r, 0)?;
                    data["block"] = json!(child(r, "oMathPara").is_some());
                    self.approximate = true;
                }
                let encoded = data
                    .to_string()
                    .replace('&', "&amp;")
                    .replace('<', "&lt;")
                    .replace('\'', "&apos;");
                self.run_bytes += encoded.len();
                if self.run_bytes > 8 << 20 {
                    return Err(LIMIT);
                }
                self.runs
                    .insert(self.items.len(), format!(" data-run='{encoded}'"));
                self.push(Item::Label(
                    x + left,
                    top,
                    size,
                    color,
                    t.into(),
                    matches!(prop("b"), "1" | "true"),
                ))?;
            }
            if height == 0. {
                height = default * scale;
            }
            let reduction = child(props, "normAutofit")
                .and_then(|v| attr(v, "lnSpcReduction").parse::<u32>().ok())
                .unwrap_or(0)
                .min(20000) as f64
                / 100000.;
            let advance = height * 1.2 * (1. - reduction);
            for item in &mut self.items[line..] {
                if let Item::Label(_, baseline, ..) = item {
                    *baseline += height * 1.03;
                }
            }
            top += advance + spacing("spcAft");
        }
        let dy = (h - number(props, "bIns").unwrap_or(4.8) - (top - y)).max(0.)
            * match attr(props, "anchor") {
                "ctr" => 0.5,
                "b" => 1.,
                _ => 0.,
            };
        for item in &mut self.items[begin..] {
            if let Item::Label(_, a, ..) = item {
                *a += dy
            }
        }
        Ok(())
    }
    fn table(&mut self, t: N, Box2(x, y, w, h): Box2) -> Result<()> {
        let widths = child(t, "tblGrid")
            .ok_or(BROKEN)?
            .children()
            .filter(|n| n.has_tag_name("gridCol"))
            .map(|n| number(n, "w"))
            .collect::<Result<Vec<_>>>()?;
        let rows: Vec<_> = t.children().filter(|n| n.has_tag_name("tr")).collect();
        let total = widths.iter().sum::<f64>();
        let heights = rows
            .iter()
            .map(|n| number(*n, "h"))
            .collect::<Result<Vec<_>>>()?;
        let full = heights.iter().sum::<f64>();
        if total <= 0. || full <= 0. {
            return Err(BROKEN);
        }
        if widths.len().saturating_mul(rows.len()) > 50000 {
            return Err(LIMIT);
        }
        let mut covered = vec![vec![false; widths.len()]; rows.len()];
        let mut top = y;
        for (i, row) in rows.iter().enumerate() {
            let mut left = x;
            let rh = h * heights[i] / full;
            let cells: Vec<_> = row.children().filter(|n| n.has_tag_name("tc")).collect();
            if cells.len() != widths.len() {
                return Err(BROKEN);
            }
            for (j, cell) in cells.into_iter().enumerate() {
                let cw = w * widths[j] / total;
                let merged = ["vMerge", "hMerge"]
                    .iter()
                    .any(|key| matches!(attr(cell, key), "1" | "true"));
                if merged != covered[i][j] {
                    return Err(BROKEN);
                }
                if merged {
                    left += cw;
                    continue;
                }
                let span = |key: &str, max: usize| {
                    cell.attribute(key)
                        .unwrap_or("1")
                        .parse::<usize>()
                        .ok()
                        .filter(|v| *v > 0 && *v <= max)
                        .ok_or(BROKEN)
                };
                let cols = span("gridSpan", widths.len() - j)?;
                let rows = span("rowSpan", heights.len() - i)?;
                for row in &mut covered[i..i + rows] {
                    for slot in &mut row[j..j + cols] {
                        if *slot {
                            return Err(BROKEN);
                        }
                        *slot = true;
                    }
                }
                let b = Box2(
                    left,
                    top,
                    w * widths[j..j + cols].iter().sum::<f64>() / total,
                    h * heights[i..i + rows].iter().sum::<f64>() / full,
                );
                let fill = self.color(
                    child(cell, "tcPr").unwrap_or(cell),
                    if i == 0 { "#dbe7fa" } else { "#ffffff" },
                );
                self.push(Item::Rect(b, fill, "#c7d5ea".into(), 0.))?;
                if let Some(body) = child(cell, "txBody") {
                    self.text(body, b, 16., &[])?
                }
                left += cw;
            }
            top += rh;
        }
        Ok(())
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
fn preview_picture<'a>(n: N<'a>) -> Option<N<'a>> {
    let ch = child(n, "Choice")?;
    let source = ch.first_element_child()?;
    if source.next_sibling_element().is_some() {
        return None;
    }
    let uri = ch.lookup_namespace_uri(Some(attr(ch, "Requires")))?;
    match uri {
        "http://schemas.microsoft.com/office/powerpoint/2010/main"
            if source.has_tag_name("contentPart") =>
        {
            ()
        }
        "http://schemas.microsoft.com/office/powerpoint/2016/slidezoom"
            if source.has_tag_name("graphicFrame") && find(source, "sldZm").is_some() =>
        {
            ()
        }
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
    pkg: &'a mut Package,
    media: &'a mut Vec<String>,
    scene: Scene,
    styles: Vec<N<'a>>,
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
                    self.scene.push(Item::Group(format!(
                        "translate({x} {y}) scale({} {}) translate({} {})",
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
                        let id = if let Some(i) = self.media.iter().position(|s| s == path) {
                            i
                        } else {
                            if self.media.len() >= 512 {
                                return Err(LIMIT);
                            }
                            self.media.push(path.into());
                            self.media.len() - 1
                        };
                        self.scene.push(Item::Image(b, id, 1., vector.is_some()))?;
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
                    self.scene.table(t, b)?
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
                    if let Some(g) = child(prop, "gradFill").or(inherited) {
                        self.scene.gradient(g, reference, b, rot)?
                    } else {
                        self.scene.color(prop, &self.scene.color(style, "none"))
                    }
                };
                let line = child(prop, "ln")
                    .map(|l| self.scene.color(l, "none"))
                    .unwrap_or("none".into());
                let geom = child(prop, "prstGeom")
                    .map(|g| attr(g, "prst"))
                    .unwrap_or("rect");
                let geom = if child(prop, "custGeom").is_some() {
                    "custom"
                } else {
                    geom
                };
                match geom {
                    "ellipse" => self.scene.push(Item::Oval(b, fill, line))?,
                    "line" | "straightConnector1" => self.scene.push(Item::Line(
                        x,
                        y,
                        x + w,
                        y + h,
                        if line == "none" {
                            "#223344".into()
                        } else {
                            line
                        },
                    ))?,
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
                    "rightArrow" | "chevron" => {
                        let d = (w / 3.).min(h / 2.);
                        let inset = (1. - geometry::adjustment(prop, "adj1", 0.5)) * 0.5 * h;
                        let path = if geom == "chevron" {
                            format!(
                                "M {x} {y} L {} {y} L {} {} L {} {} L {x} {} L {} {} Z",
                                x + w - d,
                                x + w,
                                y + h / 2.,
                                x + w - d,
                                y + h,
                                y + h,
                                x + d,
                                y + h / 2.
                            )
                        } else {
                            format!(
                                "M {x} {} L {} {} L {} {y} L {} {} L {} {} L {} {} L {x} {} Z",
                                y + inset,
                                x + w - d,
                                y + inset,
                                x + w - d,
                                x + w,
                                y + h / 2.,
                                x + w - d,
                                y + h,
                                x + w - d,
                                y + h - inset,
                                y + h - inset
                            )
                        };
                        self.scene.push(Item::Path(path, fill))?
                    }
                    "triangle" => self.scene.push(Item::Path(
                        format!(
                            "M {} {y} L {} {} L {x} {} Z",
                            x + w / 2.,
                            x + w,
                            y + h,
                            y + h
                        ),
                        fill,
                    ))?,
                    _ => self.scene.shape_path(prop, geom, b, fill, line)?,
                }
            }
            if fx < 0 || fy < 0 {
                self.scene.push(Item::End)?;
            }
            if let Some(body) = child(n, "txBody") {
                let text_box = child(n, "txXfrm").map(bounds).transpose()?.unwrap_or(b);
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
                self.scene.text(body, text_box, 24., parents)?;
                if text_rotation != 0. {
                    self.scene.push(Item::End)?;
                }
            }
            if rot != 0. {
                self.scene.push(Item::End)?
            }
        }
        Ok(())
    }
}

pub(super) fn slide(
    pkg: &mut Package,
    tree: N,
    refs: &Links,
    parts: [Option<&str>; 3],
    width: u32,
    height: u32,
    media: &mut Vec<String>,
) -> Result<(String, bool)> {
    let w = width as f64 / PX;
    let h = height as f64 / PX;
    let xml = parts
        .iter()
        .map(|p| p.map(|s| pkg.xml(s)).transpose())
        .collect::<Result<Vec<_>>>()?;
    let docs = xml
        .iter()
        .map(|s| s.as_deref().map(parse).transpose())
        .collect::<Result<Vec<_>>>()?;
    let mut r = Renderer {
        pkg,
        media,
        styles: vec![],
        scene: Scene::default(),
    };
    if let Some(theme) = &docs[2] {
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
                let related;
                let source = if level == 0 {
                    refs
                } else {
                    related = links(r.pkg, parts[level - 1].ok_or(BROKEN)?, true)?;
                    &related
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
        if let (Some(d), Some(path)) = (&docs[i], parts[i]) {
            if let Some(t) = find(d.root_element(), "spTree") {
                let links = links(r.pkg, path, true)?;
                r.tree(t, &links, &[], true, 0)?;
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
            format!(
                "<ptCount val='{n}'/>{}",
                (0..n)
                    .map(|i| format!("<pt idx='{i}'><v>{i}</v></pt>"))
                    .collect::<String>()
            )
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
