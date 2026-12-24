//! P1。表題・副題の合成対照。静的な対応付けと色表選択は H2・H3 の限定仮説。
//! 参照と構造を全件検査した後、スライド順に値を解決し、配置後の可視性を判定する。
use super::*;
use std::collections::{BTreeMap, BTreeSet};

const WIDTH: i64 = 9144000;
const HEIGHT: i64 = 6858000;
const EMU: f64 = 9525.;

fn sequence(node: &Node, order: &[&str]) -> Checked<()> {
    let mut next = 0;
    for c in &node.children {
        let index = order
            .iter()
            .position(|&k| k == c.name)
            .ok_or_else(|| c.err(Fault::Unsupported))?;
        if index < next {
            return Err(c.err(Fault::Invalid));
        }
        next = index + 1;
    }
    Ok(())
}

fn token(value: &str) -> &str {
    value.trim_matches([' ', '\t', '\r', '\n'])
}

fn flag(node: &Node, attr: &str) -> Checked<Option<bool>> {
    match node.attr(attr).map(token) {
        None => Ok(None),
        Some("1" | "true") => Ok(Some(true)),
        Some("0" | "false") => Ok(Some(false)),
        _ => Err(node.err(Fault::Invalid)),
    }
}

fn number(node: &Node, attr: &str) -> Checked<u32> {
    let value = token(node.get(attr)?)
        .parse::<i64>()
        .map_err(|_| node.err(Fault::Invalid))?;
    value.try_into().map_err(|_| node.err(Fault::Invalid))
}

// §§13.3.6, 13.3.8–10, 19.2.1.33–34。関係 ID の有効範囲は所有部品単位。
pub(super) fn listing<'a>(
    doc: &'a Input,
    path: &str,
    list: &str,
    entry: &str,
    kind: &str,
    ids: &mut BTreeSet<u32>,
) -> Checked<Vec<&'a str>> {
    let root = doc.root(path)?;
    let entries = root.child(list);
    let related = doc.related(path, kind);
    let Some(entries) = entries else {
        if !related.is_empty() {
            return Err(root.err(Fault::Invalid));
        }
        return Ok(vec![]);
    };
    entries.check(list, &[])?;
    if entries.children.len() != related.len() {
        return Err(entries.err(Fault::Invalid));
    }
    let mut targets = BTreeSet::new();
    let mut order = Vec::new();
    for c in &entries.children {
        c.leaf(entry, &["id", "r:id"])?;
        if kind == "slide" || c.attr("id").is_some() {
            let id = number(c, "id")?;
            let lower = 1 << 31;
            let in_range = if kind == "slide" {
                (256..lower).contains(&id)
            } else {
                id >= lower
            };
            if !in_range || !ids.insert(id) {
                return Err(c.err(Fault::Invalid));
            }
        }
        let target = doc
            .resolve(path, c.get("r:id")?, kind)
            .map_err(|e| c.err(e.kind))?;
        if !targets.insert(target) {
            return Err(c.err(Fault::Invalid));
        }
        order.push(target);
    }
    Ok(order)
}

fn presentation(doc: &Input) -> Checked<()> {
    presentation_root(doc.root(&doc.main)?)
}

pub(super) fn presentation_root(root: &Node) -> Checked<()> {
    root.check("p:presentation", &[])?;
    sequence(
        root,
        &[
            "p:sldMasterIdLst",
            "p:notesMasterIdLst",
            "p:sldIdLst",
            "p:sldSz",
            "p:notesSz",
        ],
    )?;
    let size = root.child("p:sldSz").ok_or(UNSUPPORTED)?;
    size.leaf("p:sldSz", &["cx", "cy"])?;
    let [w, h] = dimensions(size)?;
    require([w, h].iter().all(|d| (914400..=51206400).contains(d)))?;
    if [w, h] != [WIDTH, HEIGHT] {
        return Err(UNSUPPORTED);
    }
    let notes = root.one("p:notesSz")?;
    notes.leaf("p:notesSz", &["cx", "cy"])?;
    dimensions(notes)?;
    Ok(())
}

struct Master<'a> {
    tree: Vec<Shape<'a>>,
    colors: &'a Node,
    theme: Option<&'a Node>,
    title: Font<'a>,
}
struct Child<'a> {
    root: &'a Node,
    tree: Vec<Shape<'a>>,
    colors: Option<&'a Node>,
    show: bool,
}

fn master<'a>(doc: &'a Input, path: &str) -> Checked<Master<'a>> {
    let root = doc.root(path)?;
    root.check("p:sldMaster", &[])?;
    sequence(
        root,
        &["p:cSld", "p:clrMap", "p:sldLayoutIdLst", "p:txStyles"],
    )?;
    let colors = root.one("p:clrMap")?;
    mapping(colors)?;
    let theme = match doc.related(path, "theme").as_slice() {
        [] => None,
        [(_, theme)] => Some(doc.root(theme)?),
        _ => return Err(INVALID),
    };
    let mut title = Font::default();
    if let Some(styles) = root.child("p:txStyles") {
        styles.check("p:txStyles", &[])?;
        sequence(styles, &["p:titleStyle"])?;
        if let Some(style) = styles.child("p:titleStyle") {
            style.check("p:titleStyle", &[])?;
            sequence(style, &["a:lvl1pPr"])?;
            if let Some(level) = style.child("a:lvl1pPr") {
                level.check("a:lvl1pPr", &[])?;
                sequence(level, &["a:defRPr"])?;
                if let Some(r) = level.child("a:defRPr") {
                    title = font(r)?;
                }
            }
        }
    }
    Ok(Master {
        tree: tree(root)?,
        colors,
        theme,
        title,
    })
}

fn child<'a>(root: &'a Node, name: &str) -> Checked<Child<'a>> {
    root.check(name, if name == "p:sld" { &["show"] } else { &[] })?;
    sequence(root, &["p:cSld", "p:clrMapOvr"])?;
    let mut colors = None;
    if let Some(ovr) = root.child("p:clrMapOvr") {
        ovr.check("p:clrMapOvr", &[])?;
        let [c] = ovr.children.as_slice() else {
            return Err(INVALID);
        };
        match c.name.as_str() {
            "a:masterClrMapping" => c.leaf(&c.name, &[])?,
            "a:overrideClrMapping" => mapping(c)?,
            _ => return Err(INVALID),
        }
        colors = Some(c);
    }
    Ok(Child {
        root,
        tree: tree(root)?,
        colors,
        show: flag(root, "show")?.unwrap_or(true),
    })
}

pub(super) fn read(doc: &Input) -> Checked<Projection> {
    presentation(doc)?;
    let mut layouts = BTreeMap::new();
    let mut masters = BTreeMap::new();
    // §19.3.1.40。数値 ID はマスターをまたいで照合する（r:id は所有部品単位）。
    let mut layout_ids = BTreeSet::new();
    for path in listing(
        doc,
        &doc.main,
        "p:sldMasterIdLst",
        "p:sldMasterId",
        "slideMaster",
        &mut BTreeSet::new(),
    )? {
        masters.insert(path, master(doc, path)?);
        for l in listing(
            doc,
            path,
            "p:sldLayoutIdLst",
            "p:sldLayoutId",
            "slideLayout",
            &mut layout_ids,
        )? {
            require(doc.single(l, "slideMaster")? == path)?;
            let layout = child(doc.root(l)?, "p:sldLayout")?;
            require(layouts.insert(l, (layout, path)).is_none())?;
        }
    }
    let mut slides = Vec::new();
    for path in listing(
        doc,
        &doc.main,
        "p:sldIdLst",
        "p:sldId",
        "slide",
        &mut BTreeSet::new(),
    )? {
        let (layout, key) = layouts
            .get(doc.single(path, "slideLayout")?)
            .ok_or(INVALID)?;
        let parent = masters.get(key).ok_or(INVALID)?;
        slides.push((child(doc.root(path)?, "p:sld")?, layout, parent));
    }
    if slides.is_empty() {
        return Err(UNSUPPORTED);
    }
    // 先頭スライドの配置停止で、後続スライドの意味規則違反を隠さない。
    let plans = slides
        .iter()
        .map(|(s, l, m)| plan(s, l, m))
        .collect::<Checked<Vec<_>>>()?;
    Ok(plans.into_iter().map(page).collect())
}

const KEYS: [&str; 12] = [
    "bg1", "tx1", "bg2", "tx2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
    "hlink", "folHlink",
];
fn slot(s: &str) -> bool {
    matches!(s, "lt1" | "lt2" | "dk1" | "dk2") || KEYS[4..].contains(&s)
}
fn mapping(n: &Node) -> Checked<()> {
    n.leaf(&n.name, &KEYS)?;
    for k in KEYS {
        require(slot(token(n.get(k)?)))?;
    }
    Ok(())
}

#[derive(Clone, Copy)]
enum Color<'a> {
    Rgb(&'a str, &'a Node),
    Scheme(&'a str, &'a Node),
}

fn rgb(n: &Node) -> Checked<&str> {
    n.leaf("a:srgbClr", &["val"])?;
    let value = token(n.get("val")?);
    require(value.len() == 6 && value.bytes().all(|b| b.is_ascii_hexdigit()))?;
    Ok(value)
}

fn color(n: &Node) -> Checked<Color<'_>> {
    n.check("a:solidFill", &[])?;
    let c = match n.children.as_slice() {
        [] => return Err(UNSUPPORTED),
        [c] => c,
        _ => return Err(INVALID),
    };
    match c.name.as_str() {
        "a:srgbClr" => Ok(Color::Rgb(rgb(c)?, c)),
        "a:schemeClr" => {
            c.leaf(&c.name, &["val"])?;
            let key = token(c.get("val")?);
            if key == "phClr" {
                return Err(UNSUPPORTED);
            }
            require(KEYS.contains(&key) || slot(key))?;
            Ok(Color::Scheme(key, c))
        }
        _ => Err(c.err(Fault::Unsupported)),
    }
}

type Origins = BTreeMap<String, (u64, usize, bool)>;

fn explicit(element: &Node) -> (u64, usize, bool) {
    (element.part, element.byte, true)
}

// H3。参照先の色名をもう一度表に通さない。関連のないテーマでは代用しない。
fn resolve_color(
    c: Color<'_>,
    map: &Node,
    m: &Master<'_>,
    sources: &mut Vec<u64>,
    origin: &mut Origins,
    field: &str,
) -> Checked<String> {
    let node = match c {
        Color::Rgb(_, n) | Color::Scheme(_, n) => n,
    };
    origin.insert(field.into(), node.origin("val"));
    match c {
        Color::Rgb(value, _) => Ok(value.to_ascii_uppercase()),
        Color::Scheme(key, _) => {
            let slot = if KEYS.contains(&key) {
                origin.insert(
                    if field == "fill" { "map" } else { "inkMap" }.into(),
                    map.origin(key),
                );
                sources.push(map.part);
                token(map.get(key)?)
            } else {
                key
            };
            let theme = m.theme.ok_or(UNSUPPORTED)?;
            let scheme = theme.one("a:themeElements")?.one("a:clrScheme")?;
            let value = scheme.one(&format!("a:{slot}"))?.one("a:srgbClr")?;
            origin.insert(
                if field == "fill" { "theme" } else { "inkTheme" }.into(),
                value.origin("val"),
            );
            sources.push(theme.part);
            Ok(rgb(value)?.to_ascii_uppercase())
        }
    }
}

type Pair = [i64; 2];
fn offset(node: &Node) -> Checked<Pair> {
    node.leaf(&node.name, &["x", "y"])?;
    let coordinate = |key: &str| {
        let raw = token(node.get(key)?);
        if ["mm", "cm", "in", "pt", "pc", "pi"]
            .iter()
            .any(|unit| raw.ends_with(unit))
        {
            return Err(UNSUPPORTED);
        }
        let v = raw.parse().map_err(|_| node.err(Fault::Invalid))?;
        require((-27273042329600..=27273042316900).contains(&v))?;
        Ok(v)
    };
    Ok([coordinate("x")?, coordinate("y")?])
}
fn dimensions(node: &Node) -> Checked<Pair> {
    let dimension = |key: &str| {
        let v = token(node.get(key)?)
            .parse()
            .map_err(|_| node.err(Fault::Invalid))?;
        require((0..=27273042316900).contains(&v))?;
        Ok(v)
    };
    Ok([dimension("cx")?, dimension("cy")?])
}
fn extent(node: &Node) -> Checked<Pair> {
    node.leaf(&node.name, &["cx", "cy"])?;
    dimensions(node)
}

fn rotation(node: &Node) -> Checked<u8> {
    let angle = token(node.attr("rot").unwrap_or("0"))
        .parse::<i32>()
        .map_err(|_| node.err(Fault::Invalid))?;
    const QUARTER: i32 = 90 * 60000;
    if angle % QUARTER != 0 {
        return Err(UNSUPPORTED);
    }
    Ok((angle / QUARTER).rem_euclid(4) as u8)
}

#[derive(Clone, Copy, Default)]
struct Frame {
    off: Option<Pair>,
    ext: Option<Pair>,
    turn: Option<u8>,
    rect: bool,
}
fn frame(pr: &Node) -> Checked<Frame> {
    let mut result = Frame::default();
    if let Some(x) = pr.child("a:xfrm") {
        x.check(&x.name, &["rot"])?;
        sequence(x, &["a:off", "a:ext"])?;
        result.off = x.child("a:off").map(offset).transpose()?;
        result.ext = x.child("a:ext").map(extent).transpose()?;
        if x.attr("rot").is_some() {
            result.turn = Some(rotation(x)?);
        }
    }
    if let Some(g) = pr.child("a:prstGeom") {
        g.check(&g.name, &["prst"])?;
        if token(g.get("prst")?) != "rect" {
            return Err(UNSUPPORTED);
        }
        sequence(g, &["a:avLst"])?;
        if let Some(list) = g.child("a:avLst") {
            list.leaf("a:avLst", &[])?;
        }
        result.rect = true;
    }
    Ok(result)
}

#[derive(Clone, Copy, Default)]
struct Group {
    off: Pair,
    ext: Pair,
    child: Pair,
    turn: u8,
}
fn group(pr: &Node) -> Checked<Group> {
    pr.check("p:grpSpPr", &[])?;
    sequence(pr, &["a:xfrm"])?;
    let Some(x) = pr.child("a:xfrm") else {
        return Ok(Group::default());
    };
    x.check(&x.name, &["rot"])?;
    sequence(x, &["a:off", "a:ext", "a:chOff", "a:chExt"])?;
    let off = offset(x.child("a:off").ok_or(UNSUPPORTED)?)?;
    let ext = extent(x.child("a:ext").ok_or(UNSUPPORTED)?)?;
    let child = offset(x.child("a:chOff").ok_or(UNSUPPORTED)?)?;
    let size = extent(x.child("a:chExt").ok_or(UNSUPPORTED)?)?;
    if ext != size || size.contains(&0) {
        return Err(UNSUPPORTED);
    }
    Ok(Group {
        off,
        ext,
        child,
        turn: rotation(x)?,
    })
}

#[derive(Clone, Copy, Default)]
struct Font<'a> {
    node: Option<&'a Node>,
    size: Option<u32>,
    bold: Option<bool>,
    ink: Option<Color<'a>>,
    latin: bool,
}
fn font(r: &Node) -> Checked<Font<'_>> {
    r.check(&r.name, &["sz", "b"])?;
    sequence(r, &["a:solidFill", "a:latin"])?;
    let size = r.attr("sz").map(|_| number(r, "sz")).transpose()?;
    if let Some(value) = size {
        require((100..=400000).contains(&value))?;
    }
    let latin = r.child("a:latin");
    if let Some(face) = latin {
        face.leaf(&face.name, &["typeface"])?;
        if face.get("typeface")? != "Liberation Sans" {
            return Err(UNSUPPORTED);
        }
    }
    Ok(Font {
        node: Some(r),
        size,
        bold: flag(r, "b")?,
        ink: r.child("a:solidFill").map(color).transpose()?,
        latin: latin.is_some(),
    })
}
fn text_body(body: &Node) -> Checked<(&str, Font<'_>)> {
    body.check("p:txBody", &[])?;
    if body.children.iter().filter(|n| n.name == "a:p").count() > 1 {
        return Err(UNSUPPORTED);
    }
    sequence(body, &["a:bodyPr", "a:lstStyle", "a:p"])?;
    body.one("a:bodyPr")?.leaf("a:bodyPr", &[])?;
    if let Some(list) = body.child("a:lstStyle") {
        list.leaf("a:lstStyle", &[])?;
    }
    let p = body.one("a:p")?;
    p.check(&p.name, &[])?;
    if p.children.is_empty() {
        return Ok(("", Font::default()));
    }
    let [r] = p.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    if r.name != "a:r" {
        return Err(UNSUPPORTED);
    }
    r.check("a:r", &[])?;
    sequence(r, &["a:rPr", "a:t"])?;
    let t = r.one("a:t")?;
    require(t.children.is_empty() && t.attrs.is_empty())?;
    let direct = r.child("a:rPr").map(font).transpose()?.unwrap_or_default();
    Ok((&t.text, direct))
}

struct Shape<'a> {
    ph: &'a Node,
    pr: &'a Node,
    node: &'a Node,
    role: &'a str,
    idx: u32,
    hidden: bool,
    frame: Frame,
    groups: Vec<Group>,
    // None は省略、Some(None) は a:noFill。
    paint: Option<Option<Color<'a>>>,
    text: &'a str,
    font: Font<'a>,
}
fn identity(n: &Node, ids: &mut BTreeSet<u32>) -> Checked<bool> {
    let c = n.one("p:cNvPr")?;
    c.leaf(&c.name, &["id", "name", "hidden"])?;
    c.get("name")?;
    require(ids.insert(number(c, "id")?))?;
    Ok(flag(c, "hidden")?.unwrap_or(false))
}
fn shape<'a>(
    s: &'a Node,
    ids: &mut BTreeSet<u32>,
    groups: &[Group],
    is_master: bool,
) -> Checked<Shape<'a>> {
    s.check("p:sp", &[])?;
    sequence(s, &["p:nvSpPr", "p:spPr", "p:txBody"])?;
    let nv = s.one("p:nvSpPr")?;
    nv.check("p:nvSpPr", &[])?;
    sequence(nv, &["p:cNvPr", "p:cNvSpPr", "p:nvPr"])?;
    let hidden = identity(nv, ids)?;
    nv.one("p:cNvSpPr")?.leaf("p:cNvSpPr", &[])?;
    let app = nv.one("p:nvPr")?;
    app.check("p:nvPr", &[])?;
    sequence(app, &["p:ph"])?;
    let ph = app.child("p:ph").ok_or(UNSUPPORTED)?;
    ph.leaf(&ph.name, &["type", "idx"])?;
    let role = token(ph.attr("type").unwrap_or("obj"));
    match role {
        "obj" | "ctrTitle" | "subTitle" if is_master => return Err(ph.err(Fault::Invalid)),
        "title" | "ctrTitle" | "subTitle" => {}
        "body" | "obj" | "dt" | "ftr" | "sldNum" | "hdr" | "chart" | "tbl" | "clipArt" | "dgm"
        | "media" | "sldImg" | "pic" => return Err(UNSUPPORTED),
        _ => return Err(ph.err(Fault::Invalid)),
    }
    let idx = if ph.attr("idx").is_some() {
        number(ph, "idx")?
    } else {
        0
    };
    let pr = s.one("p:spPr")?;
    shape_properties(pr)?;
    let paint = if let Some(empty) = pr.child("a:noFill") {
        empty.leaf("a:noFill", &[])?;
        require(pr.child("a:solidFill").is_none())?;
        Some(None)
    } else {
        pr.child("a:solidFill").map(color).transpose()?.map(Some)
    };
    let (text, font) = s
        .child("p:txBody")
        .map(text_body)
        .transpose()?
        .unwrap_or_default();
    Ok(Shape {
        ph,
        pr,
        node: s,
        role,
        idx,
        hidden,
        frame: frame(pr)?,
        groups: groups.to_vec(),
        paint,
        text,
        font,
    })
}

#[derive(Default)]
struct Tree<'a> {
    ids: BTreeSet<u32>,
    groups: Vec<Group>,
    shapes: Vec<Shape<'a>>,
}
impl<'a> Tree<'a> {
    fn walk(&mut self, node: &'a Node, root: &str, hidden: bool) -> Checked<()> {
        node.check(&node.name, &[])?;
        let [nv, pr, rest @ ..] = node.children.as_slice() else {
            return Err(INVALID);
        };
        nv.check("p:nvGrpSpPr", &[])?;
        sequence(nv, &["p:cNvPr", "p:cNvGrpSpPr", "p:nvPr"])?;
        let hidden = identity(nv, &mut self.ids)? || hidden;
        nv.one("p:cNvGrpSpPr")?.leaf("p:cNvGrpSpPr", &[])?;
        nv.one("p:nvPr")?.leaf("p:nvPr", &[])?;
        let transform = group(pr)?;
        // 親の座標系との合成は未採用。スライドにあるグループだけを扱う。
        if root != "p:sld" && (node.name == "p:grpSp" || !pr.children.is_empty()) {
            return Err(UNSUPPORTED);
        }
        self.groups.push(transform);
        for c in rest {
            match c.name.as_str() {
                "p:sp" => {
                    let mut item = shape(c, &mut self.ids, &self.groups, root == "p:sldMaster")?;
                    item.hidden |= hidden;
                    self.shapes.push(item);
                }
                "p:grpSp" => self.walk(c, root, hidden)?,
                "p:nvGrpSpPr" | "p:grpSpPr" => return Err(INVALID),
                _ => return Err(c.err(Fault::Unsupported)),
            }
        }
        self.groups.pop();
        Ok(())
    }
}
fn tree(root: &Node) -> Checked<Vec<Shape<'_>>> {
    let content = root.one("p:cSld")?;
    content.check("p:cSld", &[])?;
    sequence(content, &["p:spTree"])?;
    let mut t = Tree::default();
    t.walk(content.one("p:spTree")?, &root.name, false)?;
    // 一意性は役割ごとに検査。マスターは実効 idx の違う候補も競合する。
    let mut roles = BTreeSet::new();
    for s in &t.shapes {
        if !roles.insert(s.role == "subTitle") {
            return Err(s.node.err(Fault::Unsupported));
        }
    }
    Ok(t.shapes)
}

// 順序は S, L, M。P1 の親の案内文とその直接書式は読み出さない。
struct Resolved<'a> {
    source: &'a Shape<'a>,
    off: Pair,
    ext: Pair,
    turn: u8,
    size: u32,
    bold: bool,
    ink: String,
    fill: Option<String>,
    sources: Vec<u64>,
    origin: Origins,
}

fn resolve<'a>(
    s: &'a Shape<'a>,
    l: &Child<'_>,
    m: &Master<'_>,
    map: &Node,
) -> Checked<Resolved<'a>> {
    let parent = l
        .tree
        .iter()
        .find(|p| p.idx == s.idx && p.role == s.role)
        .ok_or_else(|| s.node.err(Fault::Unsupported))?;
    let mut chain = vec![s, parent];
    let mut style = Font::default();
    if s.role != "subTitle" {
        style = m.title;
        if let Some(p) = m.tree.first() {
            if p.idx != s.idx {
                return Err(p.node.err(Fault::Unsupported));
            }
            chain.push(p);
        }
    }
    if chain.iter().skip(1).any(|x| x.hidden) || !chain.iter().any(|x| x.frame.rect) {
        return Err(UNSUPPORTED);
    }
    let mut origin = Origins::new();
    for (source, label) in chain.iter().zip(["slideIdx", "layoutIdx", "masterIdx"]) {
        origin.insert(label.into(), source.ph.origin("idx"));
    }
    let (off, position) = chain
        .iter()
        .find_map(|x| x.frame.off.map(|v| (v, x.node.part)))
        .ok_or(UNSUPPORTED)?;
    let (ext, extent) = chain
        .iter()
        .find_map(|x| x.frame.ext.map(|v| (v, x.node.part)))
        .ok_or(UNSUPPORTED)?;
    let rotation = chain
        .iter()
        .find_map(|x| x.frame.turn.map(|angle| (angle, x.node.part)));
    let turn = rotation.map_or(0, |(angle, _)| angle);
    let (paint, fill_part) = chain
        .iter()
        .find_map(|x| x.paint.map(|v| (v, x.node.part)))
        .ok_or(UNSUPPORTED)?;
    let (size, font_part) = match s.font.size {
        Some(sz) => (sz, s.node.part),
        None => (style.size.ok_or(UNSUPPORTED)?, m.colors.part),
    };
    if !s.font.latin && !style.latin {
        return Err(UNSUPPORTED);
    }
    let property = |part| {
        chain
            .iter()
            .find(|x| x.node.part == part)
            .map(|x| x.pr)
            .ok_or(INVALID)
    };
    let off_node = property(position)?.one("a:xfrm")?.one("a:off")?;
    let ext_node = property(extent)?.one("a:xfrm")?.one("a:ext")?;
    origin.insert("off".into(), explicit(off_node));
    origin.insert("ext".into(), explicit(ext_node));
    for key in ["x", "y"] {
        origin.insert(key.into(), off_node.origin(key));
    }
    for key in ["cx", "cy"] {
        origin.insert(key.into(), ext_node.origin(key));
    }
    if let Some((_, id)) = rotation {
        origin.insert(
            "rotation".into(),
            property(id)?.one("a:xfrm")?.origin("rot"),
        );
    }
    if let Some(g) = chain.iter().find(|x| x.frame.rect) {
        origin.insert("geometry".into(), g.pr.one("a:prstGeom")?.origin("prst"));
    }
    if paint.is_none() {
        origin.insert(
            "fill".into(),
            explicit(property(fill_part)?.one("a:noFill")?),
        );
    }
    let direct = s.font.node.unwrap_or(s.node);
    let inherited = style.node.unwrap_or(direct);
    let size_owner = if s.font.size.is_some() {
        direct
    } else {
        inherited
    };
    origin.insert("size".into(), size_owner.origin("sz"));
    let bold_owner = if s.font.bold.is_none() && style.bold.is_some() {
        inherited
    } else {
        direct
    };
    origin.insert("bold".into(), bold_owner.origin("b"));
    let latin_owner = if s.font.latin { direct } else { inherited };
    origin.insert(
        "latin".into(),
        latin_owner.one("a:latin")?.origin("typeface"),
    );
    let mut sources = vec![s.node.part, position, fill_part, font_part];
    if extent != position {
        sources.push(extent);
    }
    let fill = paint
        .map(|c| resolve_color(c, map, m, &mut sources, &mut origin, "fill"))
        .transpose()?;
    let ink = resolve_color(
        s.font.ink.or(style.ink).ok_or(UNSUPPORTED)?,
        map,
        m,
        &mut sources,
        &mut origin,
        "ink",
    )?;
    // 固定4欄（本文、位置、塗り、サイズ）と配色の依存先のほか、形状・角度・
    // 太字・書体・文字色にしか寄与しなかった部品も記録する。
    let inherited_font =
        (!s.font.latin || s.font.ink.is_none() || (s.font.bold.is_none() && style.bold.is_some()))
            .then_some(m.colors.part);
    let geometry = chain.iter().find(|x| x.frame.rect).map(|x| x.node.part);
    for part in [geometry, rotation.map(|(_, id)| id), inherited_font]
        .into_iter()
        .flatten()
    {
        if !sources.contains(&part) {
            sources.push(part);
        }
    }
    let bold = s.font.bold.or(style.bold).unwrap_or(false);
    Ok(Resolved {
        source: s,
        off,
        ext,
        turn,
        size,
        bold,
        ink,
        fill,
        sources,
        origin,
    })
}

struct Plan<'a> {
    part: u64,
    hidden: bool,
    shapes: Vec<Resolved<'a>>,
}
fn plan<'a>(slide: &'a Child<'a>, layout: &Child<'_>, master: &Master<'_>) -> Checked<Plan<'a>> {
    let map = slide
        .colors
        .or(layout.colors)
        .filter(|c| c.name == "a:overrideClrMapping")
        .unwrap_or(master.colors);
    let choice = |c: &Child<'_>| {
        c.colors
            .map(explicit)
            .unwrap_or((c.root.part, c.root.byte, false))
    };
    let mut shapes = Vec::new();
    for shape in &slide.tree {
        let mut r = resolve(shape, layout, master, map)?;
        // H3。S で明示された表は L を参照しない。M 指定と省略による M 採用は区別する。
        if r.origin.contains_key("map") || r.origin.contains_key("inkMap") {
            r.origin.insert("slideMapChoice".into(), choice(slide));
            if slide.colors.is_none() {
                r.origin.insert("layoutMapChoice".into(), choice(layout));
            }
        }
        if slide.show && !shape.hidden {
            shapes.push(r);
        }
    }
    Ok(Plan {
        part: slide.root.part,
        hidden: !slide.show,
        shapes,
    })
}
fn page(plan: Plan<'_>) -> Checked<Page> {
    let mut items = Vec::new();
    let mut occupied = Vec::new();
    for r in plan.shapes {
        if let Some(bounds) = transform(r.off, r.ext, r.turn, &r.source.groups)? {
            // 隠れる可能性を面積比で許容しない。辺の接触は重なりに含めない。
            if occupied.iter().any(|other| bounds.intersects(other)) {
                return Err(r.source.node.err(Fault::Unsupported));
            }
            let (rect, turn) = bounds.rect();
            occupied.push(bounds);
            let px = f64::from(r.size) / 75.;
            if !visible_text(
                r.source.text,
                px,
                rect[2],
                rect[3],
                r.fill.as_deref(),
                &r.ink,
            ) {
                return Err(r.source.node.err(Fault::Unsupported));
            }
            items.push(Item {
                text: r.source.text.to_owned(),
                rect,
                turn,
                px,
                bold: r.bold,
                fill: r.fill,
                ink: r.ink,
                sources: r.sources,
                origin: r.origin,
                ..Item::default()
            });
        }
    }
    Ok(Page {
        background: None,
        size: None,
        part: plan.part,
        hidden: plan.hidden,
        items,
    })
}

// P1 の固定フォントと描画基線（左4px、中央+0.32em）だけを対象とする。
// Liberation Sans 通常・太字の印字可能ASCIIは2048単位で送り最大2079、
// 左の張り出し50、下端455。1文字1.1emと丸め余裕を確保し、未計測の文字、
// 上下の欠け、同色の文字は描画の成功に数えない。折返しは P2 で扱う。
fn visible_text(
    text: &str,
    px: f64,
    width: f64,
    height: f64,
    fill: Option<&str>,
    ink: &str,
) -> bool {
    text.is_empty()
        || (text.bytes().all(|b| (32..=126).contains(&b))
            && !text.trim().is_empty()
            && fill.unwrap_or("FFFFFF") != ink
            && 4. + (1.1 * px + 1.) * text.len() as f64 <= width
            && 1.3 * px + 2. <= height
            && 0.025 * px + 1. <= 4.)
}

struct Bounds {
    cx: i64,
    cy: i64,
    bw: i64,
    bh: i64,
    turn: u8,
}
impl Bounds {
    fn intersects(&self, other: &Self) -> bool {
        (self.cx - other.cx).abs() < self.bw + other.bw
            && (self.cy - other.cy).abs() < self.bh + other.bh
    }
    fn rect(&self) -> ([f64; 4], u8) {
        let (w, h) = if self.turn & 1 == 1 {
            (self.bh, self.bw)
        } else {
            (self.bw, self.bh)
        };
        (
            [
                (self.cx - w) as f64 / (2. * EMU),
                (self.cy - h) as f64 / (2. * EMU),
                w as f64 / EMU,
                h as f64 / EMU,
            ],
            self.turn,
        )
    }
}

// 中心と境界は半 EMU 単位の整数で保持。奇数の寸法や回転後も丸めず、
// 根までの変換を合成してから初めて描画の可否を決める。等倍・直角回転限定。
fn transform(
    [x, y]: Pair,
    [w, h]: Pair,
    mut turn: u8,
    groups: &[Group],
) -> Checked<Option<Bounds>> {
    if w == 0 || h == 0 {
        return Err(UNSUPPORTED);
    }
    let (mut cx, mut cy) = (2 * x + w, 2 * y + h);
    for g in groups.iter().rev() {
        let [a, b] = g.ext;
        let dx = cx - 2 * g.child[0] - a;
        let dy = cy - 2 * g.child[1] - b;
        let (u, v) = match g.turn {
            0 => (dx, dy),
            1 => (-dy, dx),
            2 => (-dx, -dy),
            _ => (dy, -dx),
        };
        cx = 2 * g.off[0] + a + u;
        cy = 2 * g.off[1] + b + v;
        turn = (turn + g.turn) % 4;
    }
    let (bw, bh) = if turn & 1 == 1 { (h, w) } else { (w, h) };
    if cx + bw <= 0 || cy + bh <= 0 || cx - bw >= 2 * WIDTH || cy - bh >= 2 * HEIGHT {
        return Ok(None);
    }
    if cx - bw < 0 || cy - bh < 0 || cx + bw > 2 * WIDTH || cy + bh > 2 * HEIGHT {
        return Err(UNSUPPORTED);
    }
    Ok(Some(Bounds {
        cx,
        cy,
        bw,
        bh,
        turn,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn place(off: Pair, ext: Pair, turn: u8, groups: &[Group]) -> Checked<Option<([f64; 4], u8)>> {
        Ok(transform(off, ext, turn, groups)?.map(|b| b.rect()))
    }
    #[test]
    fn overlap_uses_rotated_bounds_before_rounding() {
        let bound = |x, y, r| transform([x, y], [100, 20], r, &[]).unwrap().unwrap();
        let first = bound(0, 40, 1);
        assert!(!first.intersects(&bound(60, 0, 0)));
        assert!(first.intersects(&bound(59, 0, 0)));
        assert!(!first.intersects(&bound(61, 40, 0)));
    }
    #[test]
    fn transformed_bounds_decide_visibility() {
        let offset = [914400, 457200];
        let size = [3657600, 914400];
        let g = Group {
            ext: [WIDTH, WIDTH],
            turn: 2,
            ..Group::default()
        };
        let moved = |y: i64| place(offset, size, 0, &[Group { off: [0, y], ..g }]);
        assert_eq!(moved(0), Ok(None));
        assert_eq!(moved(-1905000), Ok(Some(([480., 616., 384., 96.], 2))));
        assert_eq!(moved(-1524000), Err(UNSUPPORTED));
        let reverse = Group {
            off: [0, -7620000],
            ..Group::default()
        };
        assert_eq!(
            place(offset, size, 0, &[reverse, g]),
            Ok(Some(([480., 16., 384., 96.], 2)))
        );
    }
    #[test]
    fn quarter_turn_uses_rotated_edges_and_child_origin() {
        let g = Group {
            ext: [WIDTH, WIDTH],
            turn: 1,
            child: [15, 3],
            ..Group::default()
        };
        let offset = [15, 3 + 457200];
        let size = [3657600, 914400];
        assert_eq!(
            place(offset, size, 0, &[g]),
            Ok(Some(([672., 144., 384., 96.], 1)))
        );
        // 1 EMU の交差も境界の一致と区別する。
        assert_eq!(place([WIDTH, 0], size, 0, &[]), Ok(None));
        assert_eq!(place([WIDTH - 1, 0], size, 0, &[]), Err(UNSUPPORTED));
        assert_eq!(place([14, 3 + 457200], size, 0, &[g]), Err(UNSUPPORTED));
    }
}

fn shape_properties(pr: &Node) -> Checked<()> {
    pr.check(&pr.name, &[])?;
    sequence(
        pr,
        &[
            "a:xfrm",
            "a:prstGeom",
            "a:noFill",
            "a:solidFill",
            "a:extLst",
        ],
    )?;
    if let Some(list) = pr.child("a:extLst") {
        list.leaf("a:extLst", &[])?;
    }

    Ok(())
}

#[test]
fn ct_249_extension_list_is_optional_and_last() {
    fn node(name: &str) -> Node {
        Node {
            name: name.into(),
            attrs: BTreeMap::new(),
            children: vec![],
            text: String::new(),
            part: 1,
            byte: 0,
        }
    }
    let mut pr = node("p:spPr");
    pr.children.push(node("a:extLst"));
    assert!(shape_properties(&pr).is_ok());
    pr.children.push(node("a:noFill"));
    assert!(shape_properties(&pr).is_err());
    pr.children[1] = node("a:extLst");
    assert!(shape_properties(&pr).is_err());
}
