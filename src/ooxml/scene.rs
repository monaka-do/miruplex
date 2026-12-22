//! P02: flat-color rectangles, uniform group scales, and layout geometry.
//! Joint P01/P02 accepts AlternateContent at a drawing position.
pub(super) mod paint;
mod placeholder;
use super::{
    mce::CheckedXml,
    slides::{self, Draw},
    Event,
};
use std::collections::BTreeSet;
const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
use super::{Conformance, Document, Error, Format, Part, Result, Target};
use crate::package::{parse, INPUT};
use roxmltree::Node;

const SLIDE: &str = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml";
const LAYOUT: &str = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml";
const MASTER: &str = "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml";
const THEME: &str = "application/vnd.openxmlformats-officedocument.theme+xml";

type N<'a> = Node<'a, 'a>;
fn child<'a>(n: N<'a>, uri: &str, key: &str) -> Result<N<'a>> {
    let mut items = n.children().filter(|x| x.has_tag_name((uri, key)));
    let item = items.next().ok_or(Error::Broken)?;
    if items.next().is_some() {
        return Err(Error::Broken);
    }
    Ok(item)
}
fn attr<'a>(n: N<'a>, key: &str) -> Result<&'a str> {
    n.attribute(key).ok_or(Error::Broken)
}
fn number(n: N, key: &str) -> Result<f64> {
    let value = attr(n, key)?.parse::<i64>().map_err(|_| Error::Broken)?;
    if value.unsigned_abs() > 100_000_000_000 {
        return Err(Error::Limit);
    }
    Ok(value as f64)
}
fn flag(n: N, key: &str) -> Result<bool> {
    match n.attribute(key) {
        Some("true" | "1") => Ok(true),
        None | Some("0" | "false") => Ok(false),
        _ => Err(Error::Broken),
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Matrix(pub [f64; 6]);
impl Matrix {
    const ID: Self = Self([1., 0., 0., 1., 0., 0.]);
    fn point(self, x: f64, y: f64) -> [f64; 2] {
        let [a, b, c, d, e, f] = self.0;
        [a * x + c * y + e, b * x + d * y + f]
    }
    fn compose(self, inner: Self) -> Self {
        let [a, b, c, d, _, _] = self.0;
        let [i, j, k, l, x, y] = inner.0;
        let [e, f] = self.point(x, y);
        Self([
            a * i + c * j,
            b * i + d * j,
            a * k + c * l,
            b * k + d * l,
            e,
            f,
        ])
    }
}

#[derive(Debug)]
pub struct Rectangle {
    pub matrix: Matrix,
    pub points: [[f64; 2]; 4],
    pub color: String,
    pub text: String,
    pub ink: Option<serde_json::Value>,
}

fn transform(t: N, a: &str, group: bool) -> Result<(Matrix, f64, f64)> {
    let off = child(t, a, "off")?;
    let ext = child(t, a, "ext")?;
    let (x, y) = (number(off, "x")?, number(off, "y")?);
    let (w, h) = (number(ext, "cx")?, number(ext, "cy")?);
    if w <= 0. || h <= 0. {
        return Err(Error::Broken);
    }
    let (ox, oy, cw, ch) = if group {
        let o = child(t, a, "chOff")?;
        let e = child(t, a, "chExt")?;
        (
            number(o, "x")?,
            number(o, "y")?,
            number(e, "cx")?,
            number(e, "cy")?,
        )
    } else {
        (0., 0., w, h)
    };
    if cw <= 0. || ch <= 0. {
        return Err(Error::Broken);
    }
    if w / cw != h / ch {
        return Err(Error::Unsupported);
    }
    let rot = t
        .attribute("rot")
        .unwrap_or("0")
        .parse::<i32>()
        .map_err(|_| Error::Broken)?;
    let (sin, cos) = match rot.rem_euclid(21600000) {
        0 => (0., 1.),
        5400000 => (1., 0.),
        10800000 => (0., -1.),
        16200000 => (-1., 0.),
        _ => return Err(Error::Unsupported),
    };
    let sx = if flag(t, "flipH")? { -w / cw } else { w / cw };
    let sy = if flag(t, "flipV")? { -h / ch } else { h / ch };
    let m = Matrix([
        cos * sx,
        sin * sx,
        -sin * sy,
        cos * sy,
        x + w / 2.,
        y + h / 2.,
    ]);
    Ok((
        m.compose(Matrix([1., 0., 0., 1., -ox - cw / 2., -oy - ch / 2.])),
        w,
        h,
    ))
}

#[cfg(test)]
thread_local! {
    static LAYOUT_VISITS: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

fn placeholder_id(shape: N, p: &str) -> Result<Option<u32>> {
    let props = child(child(shape, p, "nvSpPr")?, p, "nvPr")?;
    if !props.children().any(|v| v.has_tag_name((p, "ph"))) {
        return Ok(None);
    }
    child(props, p, "ph")?
        .attribute("idx")
        .unwrap_or("0")
        .parse()
        .map(Some)
        .map_err(|_| Error::Broken)
}

type Placeholders<'a> = std::collections::BTreeMap<u32, N<'a>>;
fn index_layout<'a>(tree: N<'a>, p: &str) -> Result<Placeholders<'a>> {
    let mut items = Placeholders::new();
    for shape in tree.children().filter(|v| v.has_tag_name((p, "sp"))) {
        #[cfg(test)]
        LAYOUT_VISITS.with(|count| count.set(count.get() + 1));
        if let Some(id) = placeholder_id(shape, p)? {
            if items.insert(id, shape).is_some() {
                return Err(Error::Broken);
            }
        }
    }
    Ok(items)
}

#[derive(Debug)]
pub enum SceneItem {
    Rect(Rectangle),
    Media {
        matrix: Matrix,
        points: [[f64; 2]; 4],
        draw: Draw,
        image: bool,
        plot: Option<serde_json::Value>,
    },
}

// §19.2.1.39 and §19.7.17. Do not guess a surface from the artwork:
// off-slide objects are legal, but not part of the projected slide.
#[derive(Clone, Copy)]
struct Surface([f64; 2]);

impl Surface {
    fn read(presentation: N, p: &str) -> Result<Self> {
        let size = child(presentation, p, "sldSz")?;
        let dimensions = [number(size, "cx")?, number(size, "cy")?];
        if !dimensions
            .iter()
            .all(|v| (914_400.0..=51_206_400.0).contains(v))
        {
            return Err(Error::Broken);
        }
        Ok(Self(dimensions))
    }

    // §§20.1.7.5–6. Our transforms only permit quarter turns, so the
    // transformed rectangle remains axis-aligned, including in nested groups.
    // A label or series cannot safely be clipped to a fragment of its frame.
    fn includes(self, points: &[[f64; 2]; 4]) -> Result<bool> {
        let mut partial = false;
        for (axis, limit) in self.0.into_iter().enumerate() {
            let mut lo = points[0][axis];
            let mut hi = lo;
            for pt in &points[1..] {
                lo = lo.min(pt[axis]);
                hi = hi.max(pt[axis]);
            }
            if hi <= 0.0 || lo >= limit {
                return Ok(false);
            }
            partial |= lo < 0.0 || hi > limit || lo == hi;
        }
        if partial {
            return Err(Error::Unsupported);
        }
        Ok(true)
    }
}

fn place(t: N, a: &str, parent: Matrix) -> Result<(Matrix, [[f64; 2]; 4])> {
    let (local, w, h) = transform(t, a, false)?;
    let matrix = parent.compose(local);
    let points = [[0., 0.], [w, 0.], [w, h], [0., h]].map(|[x, y]| matrix.point(x, y));
    if points
        .iter()
        .flatten()
        .any(|v| !v.is_finite() || v.abs() > 100_000_000_000.)
    {
        return Err(Error::Limit);
    }
    Ok((matrix, points))
}

// The preview exposes plain labels, not inherited text styles or fields.
// Check the whole chosen body before returning any of its text.
const LABEL_BYTES: usize = 64 * 1024;
const SLIDE_TEXT_BYTES: usize = 256 * 1024;

fn label(
    shape: N,
    p: &str,
    a: &str,
    budget: &mut usize,
) -> Result<(String, Option<serde_json::Value>)> {
    let mut bodies = shape
        .children()
        .filter(|n| n.is_element() && n.tag_name().name() == "txBody");
    let Some(body) = bodies.next() else {
        return Ok((String::new(), None));
    };
    if bodies.next().is_some() || !body.has_tag_name((p, "txBody")) {
        return Err(Error::Broken);
    }
    let mut text = String::new();
    let mut lines = 1;
    let mut append = |s: &str| -> Result<()> {
        if s.len() > LABEL_BYTES - text.len() {
            return Err(Error::Limit);
        }
        lines += s.bytes().filter(|&b| b == b'\n').count();
        if lines > 256 {
            return Err(Error::Limit);
        }
        *budget = budget.checked_sub(s.len()).ok_or(Error::Limit)?;
        text.push_str(s);
        Ok(())
    };
    let mut paragraphs = 0;
    let mut props = false;
    let mut list = false;
    for n in body.descendants() {
        if n == body {
            if n.attributes().len() != 0 {
                return Err(Error::Unsupported);
            }
            continue;
        }
        let parent = n.parent().ok_or(Error::Broken)?;
        if n.is_text() {
            let s = n.text().ok_or(Error::Broken)?;
            if parent.has_tag_name((a, "t")) {
                if s.chars()
                    .any(|c| matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
                {
                    return Err(Error::Unsupported);
                }
                append(s)?;
            } else if !s.trim().is_empty() {
                return Err(Error::Broken);
            }
            continue;
        }
        if !n.is_element() || n.tag_name().namespace() != Some(a) {
            return Err(Error::Unsupported);
        }
        let tag = n.tag_name().name();
        for x in n.attributes() {
            match (tag, x.namespace(), x.name(), x.value()) {
                ("rPr", None, "b", "0" | "1" | "true" | "false")
                // Numeric values are checked in ink, even for empty labels.
                | ("rPr", None, "sz", _)
                | ("bodyPr", None, "lIns", _)
                | ("pPr", None, "algn", "ctr" | "l" | "r")
                | ("bodyPr", None, "rtlCol", "0" | "false")
                | ("bodyPr", None, "anchor", "ctr" | "t" | "b")
                | (
                    "t",
                    Some("http://www.w3.org/XML/1998/namespace"),
                    "space",
                    "preserve" | "default",
                ) => {}
                _ => return Err(Error::Unsupported),
            }
        }
        match (parent.tag_name().name(), tag) {
            ("txBody", "bodyPr") if !props => props = true,
            ("txBody", "lstStyle") if props && !list && paragraphs == 0 => list = true,
            ("txBody", "p") if props => {
                if paragraphs != 0 {
                    append("\n")?;
                }
                paragraphs += 1;
            }
            ("p", "pPr") if n.prev_sibling_element().is_none() => {}
            // §21.1.2.2.1. Break formatting is not part of the uniform style.
            ("p", "br") if n.first_element_child().is_none() => append("\n")?,
            ("p", "r") => {
                child(n, a, "t")?;
            }
            ("r", "rPr") if n.prev_sibling_element().is_none() => {}
            ("r", "t") => {}
            _ => return Err(Error::Unsupported),
        }
    }
    if paragraphs == 0 {
        return Err(Error::Broken);
    }
    if text.trim().is_empty() {
        text.clear();
    }
    if !text.is_empty() && shape.descendants().any(|n| n.has_tag_name((p, "ph"))) {
        return Err(Error::Unsupported);
    }
    let ink = paint::ink(shape, body, p, a)?;
    Ok((text, ink))
}

// A root coordinate mapping must be the identity before slide bounds can
// be used. Office also writes all four zero pairs on the root shape tree.
fn root_coordinates(props: N, a: &str) -> Result<()> {
    if !props.children().any(|v| v.has_tag_name((a, "xfrm"))) {
        return Ok(());
    }
    let t = child(props, a, "xfrm")?;
    if flag(t, "flipH")? || flag(t, "flipV")? || !matches!(t.attribute("rot"), None | Some("0")) {
        return Err(Error::Unsupported);
    }
    if t.first_element_child().is_none() {
        return Ok(());
    }
    let pair = |tag, x, y| -> Result<[f64; 2]> {
        let n = child(t, a, tag)?;
        Ok([number(n, x)?, number(n, y)?])
    };
    let off = pair("off", "x", "y")?;
    let ext = pair("ext", "cx", "cy")?;
    if off != pair("chOff", "x", "y")?
        || ext != pair("chExt", "cx", "cy")?
        || !(ext.iter().all(|v| *v > 0.) || (ext == [0.; 2] && off == [0.; 2]))
    {
        return Err(Error::Unsupported);
    }
    Ok(())
}

struct Scene<'a> {
    doc: &'a mut Document,
    slide: &'a Part,
    selected: BTreeSet<usize>,
    p: &'static str,
    a: &'static str,
    layout: Placeholders<'a>,
    master: N<'a>,
    title_ids: BTreeSet<u32>,
    mapping: N<'a>,
    scheme: N<'a>,
    items: Vec<SceneItem>,
    label_budget: usize,
    surface: Surface,
}
impl<'a> Scene<'a> {
    fn placeholder(&self, n: N) -> Result<N<'a>> {
        let id = placeholder_id(n, self.p)?.ok_or(Error::Broken)?;
        let source = *self.layout.get(&id).ok_or(Error::Broken)?;
        child(child(source, self.p, "spPr")?, self.a, "xfrm")
    }

    fn draw(&mut self, tree: N, parent: Matrix) -> Result<()> {
        let (p, a) = (self.p, self.a);
        for n in tree.children().filter(|v| v.is_element()) {
            let n = if n.has_tag_name((MC, "AlternateContent")) {
                let mut picked = n
                    .children()
                    .filter(|v| v.is_element())
                    .flat_map(|branch| branch.children())
                    .filter(|v| v.is_element() && self.selected.contains(&v.range().start));
                let first = picked.next().ok_or(Error::Broken)?;
                if picked.next().is_some() {
                    return Err(Error::Unsupported);
                }
                first
            } else {
                n
            };
            if n.tag_name().namespace() != Some(p) {
                return Err(Error::Unsupported);
            }
            match n.tag_name().name() {
                "nvGrpSpPr" => continue,
                "grpSpPr" => {
                    // Check the effective node, including a selected MCE branch.
                    if tree.has_tag_name((p, "spTree")) {
                        root_coordinates(n, a)?;
                    } else if n.parent() != Some(tree) {
                        // Nested group transforms are read from their direct properties.
                        return Err(Error::Unsupported);
                    }
                }
                "grpSp" => {
                    let t = child(child(n, p, "grpSpPr")?, a, "xfrm")?;
                    self.draw(n, parent.compose(transform(t, a, true)?.0))?;
                }
                "graphicFrame" | "pic" => {
                    let class = self.doc.conformance();
                    let r = class.relationships();
                    let c = slides::drawing(class).1;
                    let chart = n.has_tag_name((p, "graphicFrame"));
                    let (t, id) = if chart {
                        let data = child(child(n, a, "graphic")?, a, "graphicData")?;
                        if attr(data, "uri")? != c {
                            return Err(Error::Unsupported);
                        }
                        let reference = child(data, c, "chart")?;
                        (child(n, p, "xfrm")?, reference.attribute((r, "id")))
                    } else {
                        let blip = child(child(n, p, "blipFill")?, a, "blip")?;
                        (
                            child(child(n, p, "spPr")?, a, "xfrm")?,
                            blip.attribute((r, "embed")),
                        )
                    };
                    let (matrix, points) = place(t, a, parent)?;
                    if !self.surface.includes(&points)? {
                        continue;
                    }
                    let (draw, plot) =
                        self.doc
                            .resolve_painted(self.slide, chart, id.ok_or(Error::Broken)?)?;
                    let image = !chart
                        && paint::simple_picture(n, p, a, self.doc.conformance().relationships());
                    self.items.push(SceneItem::Media {
                        matrix,
                        points,
                        draw,
                        image,
                        plot,
                    });
                }
                "sp" => {
                    if let Some(kind) = placeholder::title_kind(n, p)? {
                        if !tree.has_tag_name((p, "spTree")) {
                            return Err(Error::Unsupported);
                        }
                        self.title(n, kind)?;
                        continue;
                    }
                    let prop = child(n, p, "spPr")?;
                    if attr(child(prop, a, "prstGeom")?, "prst")? != "rect" {
                        return Err(Error::Unsupported);
                    }
                    let t = if prop.children().any(|v| v.has_tag_name((a, "xfrm"))) {
                        child(prop, a, "xfrm")?
                    } else {
                        self.placeholder(n)?
                    };
                    let (matrix, points) = place(t, a, parent)?;
                    if !self.surface.includes(&points)? {
                        continue;
                    }
                    let paint = child(prop, a, "solidFill")?
                        .first_element_child()
                        .ok_or(Error::Broken)?;
                    if paint.children().any(|v| v.is_element()) {
                        return Err(Error::Unsupported);
                    }
                    let rgb = if paint.has_tag_name((a, "schemeClr")) {
                        let key = attr(self.mapping, attr(paint, "val")?)?;
                        child(child(self.scheme, a, key)?, a, "srgbClr")?
                    } else if paint.has_tag_name((a, "srgbClr")) {
                        paint
                    } else {
                        return Err(Error::Unsupported);
                    };
                    if rgb.children().any(|v| v.is_element()) {
                        return Err(Error::Unsupported);
                    }
                    let value = attr(rgb, "val")?;
                    if value.len() != 6 || !value.bytes().all(|x| x.is_ascii_hexdigit()) {
                        return Err(Error::Broken);
                    }
                    let (text, ink) = label(n, p, a, &mut self.label_budget)?;
                    let ink = if text.is_empty() { None } else { ink };
                    self.items.push(SceneItem::Rect(Rectangle {
                        matrix,
                        points,
                        color: format!("#{}", value.to_ascii_lowercase()),
                        text,
                        ink,
                    }));
                }
                _ => return Err(Error::Unsupported),
            }
        }
        Ok(())
    }
}
fn drawing(c: Conformance) -> &'static str {
    match c {
        Conformance::Strict => "http://purl.oclc.org/ooxml/drawingml/main",
        Conformance::Transitional => "http://schemas.openxmlformats.org/drawingml/2006/main",
    }
}
fn read(doc: &mut Document, part: &Part) -> Result<String> {
    String::from_utf8(doc.bytes(part, INPUT)?).map_err(|_| Error::Broken)
}
fn root<'a>(d: &'a roxmltree::Document<'a>, uri: &str, name: &str) -> Result<N<'a>> {
    let n = d.root_element();
    if !n.has_tag_name((uri, name)) {
        return Err(Error::Broken);
    }
    for v in n.descendants().filter(|v| v.is_element()) {
        if v.tag_name().namespace()
            == Some("http://schemas.openxmlformats.org/markup-compatibility/2006")
            || v.attributes().any(|a| {
                a.namespace() == Some("http://schemas.openxmlformats.org/markup-compatibility/2006")
            })
            || flag(v, "hidden")?
        {
            return Err(Error::Unsupported);
        }
    }
    Ok(n)
}
// Non-placeholder labels and titles both require a visibility guard. Styles
// may come from presentation defaults, master otherStyle or theme defaults.
// Without a full cascade, reject a potentially invisible inherited fill. Do
// not apply shape line/shadow properties from the theme to unrelated labels.
fn unsafe_inherited_text(root: N, p: &str, a: &str) -> bool {
    root.descendants().filter(|n| n.is_element()).any(|n| {
        let name = n.tag_name().name();
        let unsafe_value = name.starts_with("alpha")
            || matches!(
                name,
                "noFill"
                    | "gradFill"
                    | "blipFill"
                    | "pattFill"
                    | "grpFill"
                    | "hlinkClick"
                    | "hlinkMouseOver"
                    | "hlinkHover"
            )
            || n.attributes()
                .any(|x| matches!(x.name(), "vanish" | "action" | "href" | "hidden"));
        unsafe_value
            && n.ancestors().any(|v| {
                v.has_tag_name((p, "defaultTextStyle"))
                    || v.has_tag_name((p, "otherStyle"))
                    || v.has_tag_name((a, "clrScheme"))
                    || v.has_tag_name((a, "fontRef"))
                    || (v.has_tag_name((a, "lstStyle"))
                        && v.ancestors().any(|u| u.has_tag_name((a, "objectDefaults"))))
            })
    })
}

impl Document {
    pub fn rectangles(&mut self, index: usize) -> Result<Vec<Rectangle>> {
        self.ordered_scene(index)?
            .into_iter()
            .map(|item| match item {
                SceneItem::Rect(r) => Ok(r),
                _ => Err(Error::Unsupported),
            })
            .collect()
    }

    pub fn ordered_scene(&mut self, index: usize) -> Result<Vec<SceneItem>> {
        Ok(self.scene_page(index)?.0)
    }

    pub(super) fn scene_page(&mut self, index: usize) -> Result<(Vec<SceneItem>, [f64; 2])> {
        if self.format() != Format::PowerPoint {
            return Err(Error::Unsupported);
        }
        let class = self.conformance();
        let p = self.format().namespace(class);
        let a = drawing(class);
        let (id, mut label_unsafe, surface) = {
            let doc = parse(self.main_xml())?;
            let presentation = root(&doc, p, "presentation")?;
            let ids = child(presentation, p, "sldIdLst")?;
            let entry = ids
                .children()
                .filter(|v| v.has_tag_name((p, "sldId")))
                .nth(index)
                .ok_or(Error::Broken)?;
            let id = entry
                .attribute((class.relationships(), "id"))
                .ok_or(Error::Broken)?
                .to_owned();
            (
                id,
                unsafe_inherited_text(presentation, p, a),
                Surface::read(presentation, p)?,
            )
        };
        let main = self.main().clone();
        let Target::Internal(s) = self.resolve(&main, &id, "slide", SLIDE)? else {
            return Err(Error::Unsupported);
        };
        let l = self.unique_part(&s, "slideLayout", LAYOUT)?;
        let m = self.unique_part(&l, "slideMaster", MASTER)?;
        let t = self.unique_part(&m, "theme", THEME)?;
        let (sx, lx, mx, tx) = (
            read(self, &s)?,
            read(self, &l)?,
            read(self, &m)?,
            read(self, &t)?,
        );
        let (sd, ld, md, td) = (
            CheckedXml::parse(&sx)?,
            parse(&lx)?,
            parse(&mx)?,
            parse(&tx)?,
        );
        let slide = sd.root();
        if !slide.has_tag_name((p, "sld")) {
            return Err(Error::Broken);
        }
        if slide.attributes().any(|a| {
            a.name() == "show" && (a.namespace().is_some() || !matches!(a.value(), "1" | "true"))
        }) {
            return Err(Error::Unsupported);
        }
        // Keep the original coordinates and part ownership. Only offsets of
        // effective branch children enter the drawing traversal.
        let mut selected = BTreeSet::new();
        if slide
            .descendants()
            .any(|v| v.tag_name().namespace() == Some(MC))
        {
            sd.walk(
                &[p, a, slides::drawing(class).1, class.relationships()],
                |event| {
                    if let Event::Start { offset, .. } = event {
                        selected.insert(offset);
                    }
                    Ok(())
                },
            )?;
        }
        // walk omits MC wrappers. Check their placement from the selected
        // parent so discarded branches cannot affect the drawing decision.
        for n in slide.descendants().filter(|v| {
            v.is_element() && (selected.is_empty() || selected.contains(&v.range().start))
        }) {
            // Attributes on ancestors and non-visual properties can change
            // visibility or attach an action outside the actual text runs.
            label_unsafe |= matches!(
                n.tag_name().name(),
                "hlinkClick"
                    | "hlinkHover"
                    | "hlinkMouseOver"
                    | "timing"
                    | "alpha"
                    | "alphaMod"
                    | "alphaOff"
                    | "fld"
            ) || n.attributes().any(|x| {
                matches!(x.name(), "hidden" | "vanish" | "action" | "href")
                    && !matches!(
                        (x.namespace(), x.name(), x.value()),
                        (None, "hidden", "0" | "false")
                    )
            });
            if n.attributes().any(|attr| attr.namespace() == Some(MC)) || flag(n, "hidden")? {
                return Err(Error::Unsupported);
            }
            if !n.has_tag_name((p, "spTree"))
                && !n.has_tag_name((p, "grpSp"))
                && n.children()
                    .any(|v| v.has_tag_name((MC, "AlternateContent")))
            {
                return Err(Error::Unsupported);
            }
        }
        let layout = root(&ld, p, "sldLayout")?;
        let master = root(&md, p, "sldMaster")?;
        let theme = root(&td, a, "theme")?;
        label_unsafe |= [layout, master, theme]
            .into_iter()
            .any(|part| unsafe_inherited_text(part, p, a));
        let master_map = child(master, p, "clrMap")?;
        let mut mapping = master_map;
        for layer in [slide, layout] {
            if layer.children().any(|v| v.has_tag_name((p, "clrMapOvr"))) {
                let parent = child(layer, p, "clrMapOvr")?;
                let pick = parent.first_element_child().ok_or(Error::Broken)?;
                if pick.next_sibling_element().is_some() {
                    return Err(Error::Broken);
                }
                if pick.has_tag_name((a, "overrideClrMapping")) {
                    mapping = pick;
                } else if !pick.has_tag_name((a, "masterClrMapping")) {
                    return Err(Error::Broken);
                }
                break;
            }
        }
        let layout_tree = child(child(layout, p, "cSld")?, p, "spTree")?;
        for props in layout_tree
            .children()
            .filter(|n| n.has_tag_name((p, "grpSpPr")))
        {
            root_coordinates(props, a)?;
        }
        let mut scene = Scene {
            doc: self,
            slide: &s,
            selected,
            p,
            a,
            layout: index_layout(layout_tree, p)?,
            master,
            title_ids: BTreeSet::new(),
            mapping,
            scheme: child(child(theme, a, "themeElements")?, a, "clrScheme")?,
            items: vec![],
            label_budget: SLIDE_TEXT_BYTES,
            surface,
        };
        let tree = child(child(slide, p, "cSld")?, p, "spTree")?;
        scene.draw(tree, Matrix::ID)?;
        if label_unsafe
            && scene
                .items
                .iter()
                .any(|item| matches!(item,SceneItem::Rect(rect) if !rect.text.is_empty()))
        {
            return Err(Error::Unsupported);
        }
        if label_unsafe {
            // A timing instruction or an unmodelled opacity can hide a bitmap
            // or chart annotation. Keep just the pre-existing fallback.
            for item in &mut scene.items {
                if let SceneItem::Media { image, plot, .. } = item {
                    *image = false;
                    *plot = None;
                }
            }
        }
        Ok((scene.items, surface.0))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};
    const BOTH: [Conformance; 2] = [Conformance::Strict, Conformance::Transitional];
    const U: i32 = 9525;
    fn xfrm(x: i32, y: i32, w: i32, h: i32, attrs: &str, group: Option<(i32, i32)>) -> String {
        let nested = group
            .map(|(origin, size)| {
                format!(
                    "<a:chOff x='{0}' y='{0}'/><a:chExt cx='{1}' cy='{1}'/>",
                    origin * U,
                    size * U
                )
            })
            .unwrap_or_default();
        format!(
            "<a:xfrm {attrs}><a:off x='{}' y='{}'/><a:ext cx='{}' cy='{}'/>{nested}</a:xfrm>",
            x * U,
            y * U,
            w * U,
            h * U
        )
    }
    fn shape(id: u32, ph: bool, t: &str, paint: &str) -> String {
        let placeholder = if ph { "<ph idx='7'/>" } else { "" };
        format!("<sp><nvSpPr><cNvPr id='{id}' name='rect{id}'/><cNvSpPr/><nvPr>{placeholder}</nvPr></nvSpPr><spPr>{t}<a:prstGeom prst='rect'><a:avLst/></a:prstGeom><a:solidFill>{paint}</a:solidFill><a:ln><a:noFill/></a:ln></spPr></sp>")
    }
    fn deck(class: Conformance, replace: Option<(&str, &str)>) -> Vec<u8> {
        variant(class, replace, |_, xml| xml)
    }
    fn variant(
        class: Conformance,
        replace: Option<(&str, &str)>,
        edit: impl Fn(&str, String) -> String,
    ) -> Vec<u8> {
        build(class, replace, None, edit)
    }
    fn build(
        class: Conformance,
        replace: Option<(&str, &str)>,
        joint: Option<bool>,
        edit: impl Fn(&str, String) -> String,
    ) -> Vec<u8> {
        let f = Format::PowerPoint;
        let p = f.namespace(class);
        let r = class.relationships();
        let a = drawing(class);
        let rel = |kind: &str, path: &str| {
            format!("<Relationships xmlns='{}'><Relationship Id='r7' Type='{r}/{kind}' Target='{path}'/></Relationships>",crate::opc::REL)
        };
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let mut put = |name: &str, xml: String| {
            zip.start_file(name, FileOptions::default()).unwrap();
            zip.write_all(edit(name, xml).as_bytes()).unwrap();
        };
        let mut types = String::new();
        for (name, mime) in [
            ("presentation", f.mime()),
            ("slide", SLIDE),
            ("layout", LAYOUT),
            ("master", MASTER),
            ("theme", THEME),
        ] {
            types += &format!("<Override PartName='/ppt/{name}.xml' ContentType='{mime}'/>");
        }
        if joint.is_some() {
            types+=&format!("<Override PartName='/ppt/chart.xml' ContentType='{}'/><Default Extension='png' ContentType='image/png'/>",slides::CHART);
        }
        put("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>{types}</Types>"));
        put("_rels/.rels", rel("officeDocument", "ppt/presentation.xml"));
        put("ppt/presentation.xml",format!("<presentation xmlns='{p}' xmlns:r='{r}'><sldIdLst><sldId id='256' r:id='r7'/></sldIdLst><sldSz cx='3810000' cy='2857500'/><notesSz cx='2857500' cy='3810000'/></presentation>"));
        for (owner, kind, target) in [
            ("presentation", "slide", "slide"),
            ("slide", "slideLayout", "layout"),
            ("layout", "slideMaster", "master"),
            ("master", "theme", "theme"),
        ] {
            let mut links = rel(kind, &format!("{target}.xml"));
            if joint.is_some() && owner == "slide" {
                links=links.replace("</Relationships>",&format!("<Relationship Id='data' Type='{r}/chart' Target='chart.xml'/><Relationship Id='png' Type='{r}/image' Target='preview.png'/></Relationships>"));
            }
            put(&format!("ppt/_rels/{owner}.xml.rels"), links);
        }
        let base = shape(2, true, "", "<a:schemeClr val='accent1'/>");
        let outer = xfrm(50, 50, 200, 200, "rot='5400000'", Some((10, 100)));
        let inner = xfrm(30, 30, 60, 60, "flipH='1'", Some((0, 60)));
        let center = shape(
            5,
            false,
            &xfrm(10, 15, 30, 20, "", None),
            "<a:srgbClr val='EE5533'/>",
        );
        let center = if let Some(chart) = joint {
            let c = slides::drawing(class).1;
            let ser = |n: &str| {
                format!("<ser><val><numLit><ptCount val='1'/><pt idx='0'><v>{n}</v></pt></numLit></val></ser>")
            };
            put("ppt/chart.xml",format!("<chartSpace xmlns='{c}'><chart><plotArea><barChart>{}{}</barChart></plotArea></chart></chartSpace>",ser("12"),ser("-2.5")));
            let t = xfrm(10, 15, 30, 20, "", None);
            let frame = t.replace("a:xfrm", "xfrm");
            let requires = if chart { "c" } else { "u" };
            format!("<mc:AlternateContent xmlns:mc='{MC}' xmlns:c='{c}' xmlns:r='{r}' xmlns:u='urn:unsupported'><mc:Choice Requires='{requires}'><graphicFrame>{frame}<a:graphic><a:graphicData uri='{c}'><c:chart r:id='data'/></a:graphicData></a:graphic></graphicFrame></mc:Choice><mc:Fallback><pic><blipFill><a:blip r:embed='png'/></blipFill><spPr>{t}</spPr></pic></mc:Fallback></mc:AlternateContent>")
        } else {
            center
        };
        let front = shape(
            6,
            false,
            &xfrm(160, 160, 60, 40, "", None),
            "<a:srgbClr val='22AA66'/>",
        );
        let mut slide=format!("<sld xmlns='{p}' xmlns:a='{a}'><cSld><spTree>{base}<grpSp><grpSpPr>{outer}</grpSpPr><grpSp><grpSpPr>{inner}</grpSpPr>{center}</grpSp></grpSp>{front}</spTree></cSld><clrMapOvr><a:overrideClrMapping accent1='accent2'/></clrMapOvr></sld>");
        if let Some((from, to)) = replace {
            assert!(slide.contains(from));
            slide = slide.replacen(from, to, 1);
        }
        put("ppt/slide.xml", slide);
        let placeholder = shape(
            2,
            true,
            &xfrm(100, 100, 80, 60, "", None),
            "<a:srgbClr val='000000'/>",
        );
        put("ppt/layout.xml",format!("<sldLayout xmlns='{p}' xmlns:a='{a}'><cSld><spTree>{placeholder}</spTree></cSld><clrMapOvr><a:masterClrMapping/></clrMapOvr></sldLayout>"));
        put("ppt/master.xml",format!("<sldMaster xmlns='{p}'><cSld><spTree/></cSld><clrMap accent1='accent1'/></sldMaster>"));
        put("ppt/theme.xml",format!("<theme xmlns='{a}'><themeElements><clrScheme name='colors'><accent1><srgbClr val='993399'/></accent1><accent2><srgbClr val='3366CC'/></accent2></clrScheme></themeElements></theme>"));
        if joint.is_some() {
            zip.start_file("ppt/preview.png", FileOptions::default())
                .unwrap();
            zip.write_all(slides::SAMPLE_PNG).unwrap();
        }
        zip.finish().unwrap().into_inner()
    }

    #[test]
    fn p02_ok_index_once_for_twice_the_references() {
        for class in BOTH {
            for refs in [8, 16] {
                let data = variant(class, None, |name, xml| match name {
                    "ppt/layout.xml" => {
                        let ordinary = shape(
                            3,
                            false,
                            &xfrm(0, 0, 20, 20, "", None),
                            "<a:srgbClr val='112233'/>",
                        );
                        xml.replace("<spTree>", &format!("<spTree>{ordinary}"))
                    }
                    "ppt/slide.xml" => {
                        let extra = (1..refs)
                            .map(|i| shape(10 + i, true, "", "<a:schemeClr val='accent1'/>"))
                            .collect::<String>();
                        xml.replace("<spTree>", &format!("<spTree>{extra}"))
                    }
                    _ => xml,
                });
                LAYOUT_VISITS.with(|count| count.set(0));
                let items = Document::open(data).unwrap().rectangles(0).unwrap();
                assert_eq!(items.len(), refs as usize + 2);
                for item in items.iter().take(refs as usize) {
                    assert_eq!(item.color, "#3366cc");
                    assert_eq!(item.points[0], [952500., 952500.]);
                }
                assert_eq!(LAYOUT_VISITS.with(|count| count.get()), 2);
            }
        }
    }

    #[test]
    fn p02_reject_duplicate_placeholder_and_theme_modifier() {
        for class in BOTH {
            let data = variant(class, None, |name, xml| {
                if name == "ppt/layout.xml" {
                    let duplicate = shape(
                        3,
                        true,
                        &xfrm(30, 40, 10, 20, "", None),
                        "<a:srgbClr val='112233'/>",
                    );
                    xml.replace("</spTree>", &format!("{duplicate}</spTree>"))
                } else {
                    xml
                }
            });
            assert!(matches!(
                Document::open(data).unwrap().rectangles(0),
                Err(Error::Broken)
            ));
            let data = variant(class, None, |name, xml| {
                if name == "ppt/theme.xml" {
                    xml.replace(
                        "<srgbClr val='3366CC'/>",
                        "<srgbClr val='3366CC'><alpha val='50000'/></srgbClr>",
                    )
                } else {
                    xml
                }
            });
            assert!(matches!(
                Document::open(data).unwrap().rectangles(0),
                Err(Error::Unsupported)
            ));
        }
    }

    #[test]
    fn p02_ok_scene() {
        for class in BOTH {
            let bytes = deck(class, None);
            let items = Document::open(bytes.clone())
                .unwrap()
                .rectangles(0)
                .unwrap();
            let expected = [
                ("#3366cc", [[100, 100], [180, 100], [180, 160], [100, 160]]),
                ("#ee5533", [[180, 190], [180, 130], [140, 130], [140, 190]]),
                ("#22aa66", [[160, 160], [220, 160], [220, 200], [160, 200]]),
            ];
            assert_eq!(items.len(), expected.len());
            for (item, (color, points)) in items.iter().zip(expected) {
                assert_eq!(item.color, color);
                assert_eq!(item.points, points.map(|pt| pt.map(|n| (n * U) as f64)));
            }
            let u = U as f64;
            assert_eq!(
                items[1].matrix,
                Matrix([0., -2., -2., 0., 180. * u, 190. * u])
            );
            let a = drawing(class);
            let sample = format!(
                "<test xmlns:a='{a}'>{}</test>",
                xfrm(50, 50, 200, 200, "", Some((10, 100)))
            );
            let data = parse(&sample).unwrap();
            let t = child(data.root_element(), a, "xfrm").unwrap();
            assert_eq!(
                transform(t, a, true).unwrap().0.point(30. * u, 30. * u),
                [90. * u, 90. * u]
            );
            if class == Conformance::Transitional {
                if let Some(path) = std::env::var_os("MIRUPLEX_PROBE_DIR") {
                    let dir = std::path::PathBuf::from(path);
                    std::fs::create_dir_all(&dir).unwrap();
                    let scene = items
                        .iter()
                        .map(|rect| serde_json::json!({"points":rect.points,"color":rect.color}))
                        .collect::<Vec<_>>();
                    std::fs::write(dir.join("scene.json"), serde_json::to_vec(&scene).unwrap())
                        .unwrap();
                    std::fs::write(dir.join("deck.pptx"), bytes).unwrap();
                }
            }
        }
    }

    #[test]
    fn prepub_slide_root_coordinates_after_mce_and_layout() {
        for class in BOTH {
            let run = |which, props: &str| {
                let data = build(class, None, Some(true), |part, xml| {
                    let xml = if part == "ppt/slide.xml" {
                        let (before, tail) = xml.rsplit_once("</sp>").unwrap();
                        format!("{before}<txBody><a:bodyPr/><a:p><a:r><a:t>みなと</a:t></a:r></a:p></txBody></sp>{tail}")
                    } else {
                        xml
                    };
                    if part == which {
                        xml.replace("<spTree>", &format!("<spTree>{props}"))
                    } else {
                        xml
                    }
                });
                Document::open(data).unwrap().ordered_scene(0)
            };
            let props = |x, w, h| {
                format!("<grpSpPr><a:xfrm><a:off x='{x}' y='0'/><a:ext cx='{w}' cy='{h}'/><a:chOff x='0' y='0'/><a:chExt cx='{w}' cy='{h}'/></a:xfrm></grpSpPr>")
            };
            let moved = props(5000000, 3810000, 2857500);
            let zero = props(0, 0, 0);
            let identity = props(0, 3810000, 2857500);
            let choice = |requires: &str| {
                format!("<mc:AlternateContent xmlns:mc='{MC}' xmlns:u='urn:unknown'><mc:Choice Requires='{requires}'>{moved}</mc:Choice><mc:Fallback>{zero}</mc:Fallback></mc:AlternateContent>")
            };
            for part in ["ppt/slide.xml", "ppt/layout.xml"] {
                for bad in [
                    &moved,
                    &choice("a"),
                    &identity.replace("<a:xfrm>", "<a:xfrm flipV='1'>"),
                ] {
                    assert!(
                        matches!(run(part, bad), Err(Error::Unsupported)),
                        "{part}: {bad}"
                    );
                }
                for ok in [&identity, &zero] {
                    assert!(
                        matches!(&run(part,ok).unwrap()[..],[_,SceneItem::Media{draw:Draw::Chart{..},..},SceneItem::Rect(r)] if r.text=="みなと")
                    );
                }
            }
            assert_eq!(run("ppt/slide.xml", &choice("u")).unwrap().len(), 3);
        }
    }

    #[test]
    fn prepub_slide_extent_missing_duplicate_and_bounds() {
        const SIZE: &str = "<sldSz cx='3810000' cy='2857500'/>";
        for class in BOTH {
            for replacement in [
                "",
                &SIZE.repeat(2),
                "<sldSz cx='3810000'/>",
                "<sldSz cx='914399' cy='2857500'/>",
                "<sldSz cx='3810000' cy='51206401'/>",
            ] {
                let data = variant(class, None, |name, xml| {
                    if name == "ppt/presentation.xml" {
                        xml.replace(SIZE, replacement)
                    } else {
                        xml
                    }
                });
                assert!(
                    matches!(
                        Document::open(data).unwrap().ordered_scene(0),
                        Err(Error::Broken)
                    ),
                    "{replacement}"
                );
            }
            let xml = "<presentation xmlns='p'><sldSz cx='914400' cy='51206400'/></presentation>";
            assert_eq!(
                Surface::read(parse(xml).unwrap().root_element(), "p")
                    .unwrap()
                    .0,
                [914400., 51206400.]
            );
        }
    }

    #[test]
    fn prepub_slide_label_after_rotation() {
        for class in BOTH {
            let run = |x, y, rotation| {
                let data = build(class, None, Some(true), |name, xml| {
                    if name != "ppt/slide.xml" {
                        return xml;
                    }
                    let (before, tail) = xml.rsplit_once("</sp>").unwrap();
                    let before = before.replace(
                        &xfrm(160, 160, 60, 40, "", None),
                        &xfrm(x, y, 60, 40, rotation, None),
                    );
                    format!("{before}<txBody><a:bodyPr/><a:p><a:r><a:t>みなと</a:t></a:r></a:p></txBody></sp>{tail}")
                });
                Document::open(data).unwrap().ordered_scene(0)
            };
            // Touching from outside has no area. The selected chart stays visible.
            for (x, y, rot) in [
                (400, 10, ""),
                (500, 10, ""),
                (-60, 10, ""),
                (10, -40, ""),
                (10, 300, ""),
                (390, 20, "rot='5400000'"),
            ] {
                let items = run(x, y, rot).unwrap();
                assert!(
                    matches!(&items[..],[SceneItem::Rect(r),SceneItem::Media{draw:Draw::Chart{series,..},..}] if r.text.is_empty() && series[0]==[12.])
                );
            }
            for (x, y, rot) in [(340, 260, ""), (0, 0, ""), (350, 10, "rot='5400000'")] {
                assert!(
                    matches!(&run(x,y,rot).unwrap()[..], [_,_,SceneItem::Rect(r)] if r.text=="みなと")
                );
            }
            for (x, y, rot) in [
                (341, 20, ""),
                (-1, 20, ""),
                (10, -1, ""),
                (10, 261, ""),
                (340, 260, "rot='5400000'"),
            ] {
                assert!(matches!(run(x, y, rot), Err(Error::Unsupported)));
            }
        }
    }

    #[test]
    fn prepub_slide_chart_and_fallback_after_nested_groups() {
        for class in BOTH {
            for chart in [true, false] {
                // After two transforms the media spans [140,180] at origin 50.
                let run = |x| {
                    let old = xfrm(50, 50, 200, 200, "rot='5400000'", Some((10, 100)));
                    let new = xfrm(x, 50, 200, 200, "rot='5400000'", Some((10, 100)));
                    let data = build(class, Some((&old, &new)), Some(chart), |_, xml| xml);
                    Document::open(data).unwrap().ordered_scene(0)
                };
                assert!(matches!(
                    &run(270).unwrap()[..],
                    [_, SceneItem::Media { .. }, _]
                ));
                assert!(matches!(run(271), Err(Error::Unsupported)));
                for x in [310, 600] {
                    let items = run(x).unwrap();
                    assert!(
                        matches!(&items[..],[SceneItem::Rect(r), SceneItem::Rect(s)] if r.color=="#3366cc" && s.color=="#22aa66")
                    );
                }
            }
        }
    }

    #[test]
    fn preview_slides_reject_hidden() {
        for class in BOTH {
            for change in [
                ("<sld ", "<sld show='0' "),
                ("<sld ", "<sld show='false' "),
                ("<sld ", "<sld show='unknown' "),
                ("<cNvPr ", "<cNvPr hidden='1' "),
            ] {
                let mut doc = Document::open(deck(class, Some(change))).unwrap();
                assert!(
                    matches!(doc.ordered_scene(0), Err(Error::Unsupported)),
                    "{change:?}"
                );
            }
            let mut doc =
                Document::open(deck(class, Some(("<sld ", "<sld show='true' ")))).unwrap();
            assert!(doc.ordered_scene(0).is_ok());
        }
    }

    #[test]
    fn p02_reject_invalid_dependencies() {
        for class in BOTH {
            for change in [
                ("idx='7'", "idx='8'"),
                ("accent1='accent2'", "accent1='missing'"),
                ("chExt cx='952500'", "chExt cx='0'"),
                ("flipH='1'", "flipH='maybe'"),
                ("rot='5400000'", "rot='bad'"),
            ] {
                let mut doc = Document::open(deck(class, Some(change))).unwrap();
                assert!(doc.rectangles(0).is_err(), "{change:?}");
            }
        }
    }
    #[test]
    fn jointslides_ok_ordered_scene() {
        use serde_json::json;
        for class in BOTH {
            for chart in [true, false] {
                let bytes = build(class, None, Some(chart), |_, xml| xml);
                let mut doc = Document::open(bytes).unwrap();
                let items = doc.ordered_scene(0).unwrap();
                let result=items.iter().map(|item|match item{
                    SceneItem::Rect(rect)=>json!({"kind":"rect","color":rect.color,"points":rect.points}),
                    SceneItem::Media{points,draw:Draw::Chart{part,series},..}=>json!({"kind":"chart","points":points,"part":part.name(),"series":series}),
                    SceneItem::Media{points,draw:Draw::Image{part},..}=>json!({"kind":"image","points":points,"part":part.name()}),
                }).collect::<Vec<_>>();
                let points = |v: [[i32; 2]; 4]| v.map(|xy| xy.map(|n| (n * U) as f64));
                let middle = points([[180, 190], [180, 130], [140, 130], [140, 190]]);
                assert_eq!(
                    result,
                    vec![
                        json!({"kind":"rect","color":"#3366cc","points":points([[100,100],[180,100],[180,160],[100,160]])}),
                        if chart {
                            json!({"kind":"chart","part":"ppt/chart.xml","series":[[12.0],[-2.5]],"points":middle})
                        } else {
                            json!({"kind":"image","part":"ppt/preview.png","points":middle})
                        },
                        json!({"kind":"rect","color":"#22aa66","points":points([[160,160],[220,160],[220,200],[160,200]])})
                    ]
                );
                if chart {
                    if let Some(dir) = std::env::var_os("MIRUPLEX_PROBE_DIR") {
                        std::fs::create_dir_all(&dir).unwrap();
                        let name = if class == Conformance::Strict {
                            "joint-slides-strict.json"
                        } else {
                            "joint-slides.json"
                        };
                        std::fs::write(
                            std::path::Path::new(&dir).join(name),
                            serde_json::to_vec(&result).unwrap(),
                        )
                        .unwrap();
                    }
                }
            }
        }
    }

    #[test]
    fn jointslides_ok_ignore_unselected_frame_only() {
        for class in BOTH {
            for replacement in [
                "<graphicFrame mc:Ignorable='u'>",
                "<graphicFrame><mc:AlternateContent><mc:Choice Requires='c'><graphicFrame/></mc:Choice></mc:AlternateContent>",
            ] {
                for chart in [false,true] {
                    let data=build(class,Some(("<graphicFrame>",replacement)),Some(chart),|_,xml|xml);
                    let result=Document::open(data).unwrap().ordered_scene(0);
                    if chart {
                        assert!(matches!(result,Err(Error::Unsupported)));
                    }else{
                        let items=result.unwrap();
                        assert!(matches!(items.as_slice(),[SceneItem::Rect(_),SceneItem::Media{draw:Draw::Image{part},..},SceneItem::Rect(_)] if part.name()=="ppt/preview.png"));
                    }
                }
            }
        }
    }

    #[test]
    fn jointslides_reject_broken_selected_frame() {
        for class in BOTH {
            for (chart, before, after) in [
                (true, "r:id='data'", "r:id='wrong'"),
                (true, "<xfrm ", "<xfrm rot='bad' "),
                (false, "r:embed='png'", "r:embed='data'"),
                (true, "idx='7'", "idx='42'"),
                (false, "chExt cx='952500'", "chExt cx='0'"),
                (true, "22AA66", "zzzzzz"),
            ] {
                let bytes = build(class, Some((before, after)), Some(chart), |_, xml| xml);
                assert!(
                    Document::open(bytes).unwrap().ordered_scene(0).is_err(),
                    "{before}"
                );
            }
            for selected in [true, false] {
                let bytes = build(class, None, Some(selected), |name, xml| {
                    if name == "ppt/chart.xml" {
                        xml.replace("<v>12</v>", "<v>NaN</v>")
                    } else {
                        xml
                    }
                });
                assert_eq!(
                    Document::open(bytes).unwrap().ordered_scene(0).is_err(),
                    selected
                );
            }
        }
    }
    #[test]
    fn nextpptx_mce_parse_count_and_events() {
        use super::super::{mce::SLIDE_PARSES, walk};
        for class in BOTH {
            let p = Format::PowerPoint.namespace(class);
            let uris = [
                p,
                drawing(class),
                slides::drawing(class).1,
                class.relationships(),
            ];
            for chart in [true, false] {
                for extra in [0, 256] {
                    let bytes = build(class, None, Some(chart), |part, xml| {
                        if part != "ppt/slide.xml" {
                            return xml;
                        }
                        let shapes = (0..extra)
                            .map(|i| {
                                shape(
                                    20 + i,
                                    false,
                                    &xfrm(10, 20, 10, 20, "", None),
                                    "<a:srgbClr val='FF0011'/>",
                                )
                            })
                            .collect::<String>();
                        xml.replace("<spTree>", &format!("<spTree><!--位置-->{shapes}"))
                    });
                    let mut doc = Document::open(bytes).unwrap();
                    let main = doc.main().clone();
                    let Target::Internal(s) = doc.resolve(&main, "r7", "slide", SLIDE).unwrap()
                    else {
                        panic!()
                    };
                    let xml = read(&mut doc, &s).unwrap();
                    // Recreate the old simultaneous DOM + walk(xml) path.
                    SLIDE_PARSES.with(|n| n.set(0));
                    let checked = CheckedXml::parse(&xml).unwrap();
                    let mut baseline = Vec::new();
                    walk(&xml, &uris, |e| {
                        baseline.push(format!("{e:?}"));
                        Ok(())
                    })
                    .unwrap();
                    assert_eq!(SLIDE_PARSES.with(|n| n.get()), 2);
                    let mut cursor = baseline.iter();
                    checked
                        .walk(&uris, |e| {
                            assert_eq!(cursor.next(), Some(&format!("{e:?}")));
                            if let Event::Start { name, offset, .. } = e {
                                assert!(xml[offset..].starts_with('<'));
                                assert_ne!(name.local, if chart { "pic" } else { "graphicFrame" });
                            }
                            Ok(())
                        })
                        .unwrap();
                    assert!(cursor.next().is_none());
                    let nodes = checked.root().descendants().count();
                    drop(checked);
                    SLIDE_PARSES.with(|n| n.set(0));
                    let items = doc.ordered_scene(0).unwrap();
                    let calls = SLIDE_PARSES.with(|n| n.get());
                    assert_eq!(calls, 1);
                    assert_eq!(items.len(), extra as usize + 3);
                    assert!(matches!(
                        (&items[items.len() - 2], chart),
                        (
                            SceneItem::Media {
                                draw: Draw::Chart { .. },
                                ..
                            },
                            true
                        ) | (
                            SceneItem::Media {
                                draw: Draw::Image { .. },
                                ..
                            },
                            false
                        )
                    ));
                    println!("{class:?} chart={chart} bytes={} nodes={nodes} events={} slide parses=2->{calls}",xml.len(),baseline.len());
                }
            }
        }
    }

    #[test]
    fn nextpptx_reject_invalid_mce_theme_and_xml() {
        for class in BOTH {
            for chart in [true, false] {
                let bytes = build(class, None, Some(chart), |part, xml| {
                    if part == "ppt/theme.xml" {
                        xml.replace(
                            "<srgbClr val='3366CC'/>",
                            "<srgbClr val='3366CC'><alpha val='50000'/></srgbClr>",
                        )
                    } else {
                        xml
                    }
                });
                assert!(matches!(
                    Document::open(bytes).unwrap().ordered_scene(0),
                    Err(Error::Unsupported)
                ));
            }
            for (old, new) in [
                ("Requires='c'", "Requires='undeclared'"),
                ("<sld ", "<!DOCTYPE sld><sld "),
            ] {
                let bytes = build(class, Some((old, new)), Some(true), |_, xml| xml);
                assert!(matches!(
                    Document::open(bytes).unwrap().ordered_scene(0),
                    Err(Error::Broken)
                ));
            }
            let nested = format!("<mc:Fallback>{}{}", "<sp>".repeat(128), "</sp>".repeat(128));
            let bytes = build(
                class,
                Some(("<mc:Fallback>", &nested)),
                Some(true),
                |_, xml| xml,
            );
            assert!(matches!(
                Document::open(bytes).unwrap().ordered_scene(0),
                Err(Error::Limit)
            ));
        }
    }

    fn labelled(class: Conformance, body: &str) -> Vec<u8> {
        variant(class, None, |part, xml| {
            if part != "ppt/slide.xml" {
                return xml;
            }
            let (before, tail) = xml.rsplit_once("</sp>").unwrap();
            format!("{before}{body}</sp>{tail}")
        })
    }

    fn refresh_label(class: Conformance, attrs: &str, runs: &str) -> Result<Rectangle> {
        let body = format!(
            "<style><a:fontRef idx='minor'><a:srgbClr val='1F3255'/></a:fontRef></style>\
             <txBody><a:bodyPr {attrs}/><a:p>{runs}</a:p></txBody>"
        );
        match Document::open(labelled(class, &body))?
            .ordered_scene(0)?
            .pop()
        {
            Some(SceneItem::Rect(r)) => Ok(r),
            _ => panic!("expected the final rectangle"),
        }
    }

    #[test]
    fn refresh_slides_line_breaks() {
        for class in BOTH {
            let run = "<a:r><a:t>港</a:t></a:r>";
            let text = format!("{run}<a:br/><a:br/>{run}</a:p><a:p>{run}<a:br/>");
            let r = refresh_label(class, "", &text).unwrap();
            assert_eq!(r.text, "港\n\n港\n港\n");
            let lines = |n| format!("{run}{}", "<a:br/>".repeat(n));
            assert_eq!(
                refresh_label(class, "", &lines(255)).unwrap().text.len(),
                3 + 255
            );
            assert!(matches!(
                refresh_label(class, "", &lines(256)),
                Err(Error::Limit)
            ));
        }
    }

    #[test]
    fn refresh_slides_uniform_font_size() {
        for class in BOTH {
            for size in [100, 1200, 1800, 400000] {
                let run = format!("<a:r><a:rPr sz='{size}'/><a:t>港</a:t></a:r>");
                let r = refresh_label(class, "", &run.repeat(2)).unwrap();
                assert_eq!(r.text, "港港");
                let ink = r.ink.unwrap();
                assert_eq!(ink["size"], size);
                assert_eq!(ink.get("left"), Some(&serde_json::Value::Null));
            }
        }
    }

    #[test]
    fn refresh_slides_left_inset() {
        for class in BOTH {
            for left in [0, 91440, i32::MAX] {
                let attrs = format!("lIns='{left}'");
                let r = refresh_label(class, &attrs, "<a:r><a:t>港</a:t></a:r>").unwrap();
                let ink = r.ink.unwrap();
                assert_eq!(ink["left"], left);
                assert_eq!(ink.get("size"), Some(&serde_json::Value::Null));
            }
        }
    }

    #[test]
    fn refresh_slides_combined() {
        for class in BOTH {
            let run = "<a:r><a:rPr b='1' sz='1200'/><a:t>港</a:t></a:r>";
            let runs = format!("<a:pPr algn='ctr'/>{run}<a:br/>{run}");
            let r = refresh_label(class, "anchor='b' lIns='0'", &runs).unwrap();
            assert_eq!(r.text, "港\n港");
            assert_eq!(
                r.ink.unwrap(),
                serde_json::json!({"bold":true,"align":"ctr","anchor":"b","color":"1F3255",
                    "size":1200,"left":0})
            );
        }
    }

    #[test]
    fn refresh_slides_reject_unsafe_or_mixed() {
        for class in BOTH {
            let run = "<a:r><a:rPr sz='1200'/><a:t>港</a:t></a:r>";
            for left in ["-1", "2147483648", "1.5", "abc", "&#160;10"] {
                assert!(refresh_label(class, &format!("lIns='{left}'"), run).is_err());
            }
            for size in [
                "0",
                "99",
                "400001",
                "1800.5",
                "NaN",
                "4294968496",
                "1200&#160;",
            ] {
                assert!(refresh_label(class, "", &run.replace("1200", size)).is_err());
            }
            for extra in [
                "<a:r><a:t>SECRET</a:t></a:r>",
                "<a:r><a:rPr sz='1800'/><a:t>SECRET</a:t></a:r>",
                "</a:p><a:p><a:pPr algn='r'/><a:r><a:rPr sz='99'/><a:t>SECRET</a:t></a:r>",
                "<a:r><a:rPr sz='1200'><a:noFill/></a:rPr><a:t>SECRET</a:t></a:r>",
                "<a:r><a:rPr sz='1200'/><a:br/><a:t>SECRET</a:t></a:r>",
                "<a:br hidden='1'/>",
                "<a:br><a:rPr b='1'/></a:br>",
                "<a:br><a:t>SECRET</a:t></a:br>",
                "<br/>",
            ] {
                assert!(
                    refresh_label(class, "", &format!("{run}{extra}")).is_err(),
                    "{extra}"
                );
            }
        }
    }

    #[test]
    fn office_slide_bold_visibility_and_color() {
        for class in BOTH {
            for (b, expected) in [("true", true), ("1", true), ("0", false), ("false", false)] {
                let body=format!("<style><a:fontRef idx='minor'><a:srgbClr val='1F3255'/></a:fontRef></style><txBody><a:bodyPr anchor='ctr'/><a:p><a:pPr algn='r'/><a:r><a:rPr b='{b}'/><a:t>港</a:t></a:r></a:p></txBody>");
                let draws = Document::open(labelled(class, &body))
                    .unwrap()
                    .ordered_scene(0)
                    .unwrap();
                let Some(SceneItem::Rect(label)) = draws.last() else {
                    panic!()
                };
                assert_eq!(label.text, "港");
                assert_eq!(
                    label.ink,
                    Some(
                        serde_json::json!({"bold":expected,"align":"r","anchor":"ctr","color":"1F3255"})
                    )
                );
            }
            let theme="<style><a:fontRef idx='minor'><a:schemeClr val='lt1'/></a:fontRef></style><txBody><a:bodyPr/><a:p><a:r><a:rPr b='1'/><a:t>港</a:t></a:r></a:p></txBody>";
            let draws = Document::open(labelled(class, theme))
                .unwrap()
                .ordered_scene(0)
                .unwrap();
            let Some(SceneItem::Rect(r)) = draws.last() else {
                panic!()
            };
            assert_eq!(r.text, "港");
            assert_eq!(
                r.ink,
                Some(serde_json::json!({"color":null,"bold":true,"align":"l","anchor":"t"}))
            );
            for bad in [
                "<a:rPr b='on'/>",
                "<a:rPr b='1' hidden='1'/>",
                "<a:rPr b='1'><a:noFill/></a:rPr>",
                "<a:rPr/><a:rPr/>",
            ] {
                let body = format!(
                    "<txBody><a:bodyPr/><a:p><a:r>{bad}<a:t>SECRET</a:t></a:r></a:p></txBody>"
                );
                assert!(Document::open(labelled(class, &body))
                    .unwrap()
                    .ordered_scene(0)
                    .is_err());
            }
        }
    }

    #[test]
    fn interop_slide_ok_simple_and_empty() {
        for class in BOTH {
            for (paragraphs,expected) in [
                ("<a:p><a:r><a:t>みなと</a:t></a:r></a:p>","みなと"),
                ("<a:p><a:pPr algn='ctr'/></a:p>",""),
                ("<a:p><a:r><a:t>&lt;b&gt;</a:t></a:r><a:r><a:t>庭</a:t></a:r></a:p><a:p><a:r><a:t>港</a:t></a:r></a:p>","<b>庭\n港"),
            ]{
                let body=format!("<txBody><a:bodyPr rtlCol='0' anchor='ctr'/><a:lstStyle/>{paragraphs}</txBody>");
                let mut doc=Document::open(labelled(class,&body)).unwrap();
                let items=doc.ordered_scene(0).unwrap();
                assert!(matches!(&items[..], [SceneItem::Rect(x),SceneItem::Rect(y),SceneItem::Rect(z)] if x.text.is_empty() && y.text.is_empty() && z.text==expected));
                #[cfg(feature="ooxml-prototype")]
                {
                    let output=super::super::preview::scene(&mut doc,items,[3810000.,2857500.]).unwrap();
                    assert_eq!(output["items"][2]["color"],"22AA66");
                    assert!(output["items"][0].get("text").is_none());
                    if expected.is_empty(){assert!(output["items"][2].get("text").is_none());}
                    else{assert_eq!(output["items"][2]["text"],expected);}
                }
            }
        }
    }
    #[test]
    fn interop_slide_ok_branch_selection() {
        for class in BOTH {
            for chart in [false, true] {
                let bytes = build(class, None, Some(chart), |name, xml| {
                    if name != "ppt/slide.xml" {
                        return xml;
                    }
                    let shape = shape(
                        32,
                        false,
                        &xfrm(10, 10, 30, 20, "", None),
                        "<a:srgbClr val='001122'/>",
                    );
                    let visible = shape.replace(
                        "</sp>",
                        "<txBody><a:bodyPr/><a:p><a:r><a:t>読書</a:t></a:r></a:p></txBody></sp>",
                    );
                    let secret = visible
                        .replace("読書", "SECRET")
                        .replace("<a:r>", "<a:r hidden='1'>");
                    let (choice, rest) = xml.split_once("<graphicFrame>").unwrap();
                    let (_, fallback) = rest.split_once("</graphicFrame>").unwrap();
                    let (mid, rest) = fallback.split_once("<pic>").unwrap();
                    let (_, tail) = rest.split_once("</pic>").unwrap();
                    format!("{choice}{visible}{mid}{secret}{tail}")
                });
                let mut doc = Document::open(bytes).unwrap();
                let result = doc.ordered_scene(0);
                if chart {
                    let items = result.unwrap();
                    assert!(matches!(&items[1],SceneItem::Rect(r) if r.text=="読書"));
                    assert!(!format!("{items:?}").contains("SECRET"));
                } else {
                    assert!(matches!(result, Err(Error::Unsupported)));
                }
            }
        }
    }

    #[test]
    fn interop_slide_reject_unsafe_or_unknown_text() {
        for class in BOTH {
            for run in [
                "<a:fld><a:t>SECRET</a:t></a:fld>",
                "<a:r><a:rPr><a:hlinkClick/></a:rPr><a:t>SECRET</a:t></a:r>",
                "<a:r><a:rPr><a:noFill/></a:rPr><a:t>SECRET</a:t></a:r>",
                "<a:r hidden='1'><a:t>SECRET</a:t></a:r>",
                "<a:r><a:t><a:t>SECRET</a:t></a:t></a:r>",
                "<a:r><a:t>SECRET</a:t><a:t>second</a:t></a:r>",
                "<a:r><t>SECRET</t></a:r>",
                "<a:r><a:t>SECRET\u{202e}</a:t></a:r>",
            ] {
                let body = format!(
                    "<txBody><a:bodyPr/><a:p><a:r><a:t>prefix</a:t></a:r>{run}</a:p></txBody>"
                );
                assert!(Document::open(labelled(class, &body))
                    .unwrap()
                    .ordered_scene(0)
                    .is_err());
            }
            let text = "<txBody><a:bodyPr/><a:p><a:r><a:t>SECRET</a:t></a:r></a:p></txBody>";
            for unsafe_markup in [
                "<a:hlinkClick/>",
                "<a:hlinkHover/>",
                "<a:alpha val='0'/>",
                "<timing/>",
                text,
            ] {
                let data = labelled(class, &format!("{text}{unsafe_markup}"));
                assert!(Document::open(data).unwrap().ordered_scene(0).is_err());
            }
        }
    }

    #[test]
    fn interop_slide_reject_text_limits() {
        for class in BOTH {
            let body = |len| {
                format!(
                    "<txBody><a:bodyPr/><a:p><a:r><a:t>{}</a:t></a:r></a:p></txBody>",
                    "x".repeat(len)
                )
            };
            for len in [LABEL_BYTES, LABEL_BYTES + 1] {
                let mut doc = Document::open(labelled(class, &body(len))).unwrap();
                if len == LABEL_BYTES {
                    assert!(doc.ordered_scene(0).is_ok());
                } else {
                    assert!(matches!(doc.ordered_scene(0), Err(Error::Limit)));
                }
            }
            let bytes = variant(class, None, |name, xml| {
                if name != "ppt/slide.xml" {
                    return xml;
                }
                let mut labels = String::new();
                for i in 0..5 {
                    labels += &shape(
                        10 + i,
                        false,
                        &xfrm(0, 0, 30, 40, "", None),
                        "<a:srgbClr val='123456'/>",
                    )
                    .replace("</sp>", &format!("{}</sp>", body(LABEL_BYTES)));
                }
                xml.replace("</spTree>", &format!("{labels}</spTree>"))
            });
            assert!(matches!(
                Document::open(bytes).unwrap().ordered_scene(0),
                Err(Error::Limit)
            ));
        }
    }
    #[test]
    fn interop_slide_reject_invisible_inherited_labels() {
        for class in BOTH {
            let a = drawing(class);
            for source in ["ppt/presentation.xml", "ppt/master.xml", "ppt/theme.xml"] {
                for fill in [
                    "<a:noFill/>",
                    "<a:solidFill><a:schemeClr val='tx1'><a:alpha val='0'/></a:schemeClr></a:solidFill>",
                    "<a:solidFill><a:srgbClr val='223344'><a:alphaMod val='0'/></a:srgbClr></a:solidFill>",
                    "<a:solidFill><a:schemeClr val='tx1'/></a:solidFill>"
                ] {
                    let visible=fill.contains("val='tx1'/>");
                    let defaults=format!("<a:defPPr><a:defRPr lang='en-US'/></a:defPPr><a:lvl1pPr algn='l'><a:defRPr sz='1800'>{fill}<a:latin typeface='+mn-lt'/></a:defRPr></a:lvl1pPr>");
                    let data=variant(class,None,|part,xml|{
                        if part=="ppt/slide.xml"{
                            let (before,tail)=xml.rsplit_once("</sp>").unwrap();
                            return format!("{before}<txBody><a:bodyPr rtlCol='0' anchor='ctr'/><a:lstStyle/><a:p><a:r><a:t>みなと</a:t></a:r></a:p></txBody></sp>{tail}");
                        }
                        if part!=source{return xml;}
                        let (end,style)=match source{
                            "ppt/presentation.xml"=>("</presentation>",format!("<defaultTextStyle xmlns:a='{a}'>{defaults}</defaultTextStyle>")),
                            "ppt/master.xml"=>("</sldMaster>",format!("<txStyles xmlns:a='{a}'><otherStyle>{defaults}</otherStyle></txStyles>")),
                            _=>("</theme>",format!("<objectDefaults xmlns:a='{a}'><spDef><a:lstStyle>{defaults}</a:lstStyle></spDef></objectDefaults>")),
                        };
                        xml.replace(end,&format!("{style}{end}"))
                    });
                    let result=Document::open(data).unwrap().ordered_scene(0);
                    if visible {
                        assert!(matches!(&result.unwrap()[2],SceneItem::Rect(r) if r.text=="みなと"));
                    }else{
                        assert!(matches!(result,Err(Error::Unsupported)),"{source} {fill}");
                    }
                }
            }
        }
    }

    fn heading(class: Conformance, part: &str, from: &str, to: &str) -> Result<Rectangle> {
        let p = Format::PowerPoint.namespace(class);
        let a = drawing(class);
        let sp = |kind: &str, idx: &str, props: &str, body: &str| {
            format!("<sp><nvSpPr><cNvPr id='2' name='test'/><cNvSpPr/><nvPr><ph type='{kind}' {idx}/></nvPr></nvSpPr><spPr>{props}</spPr><txBody><a:bodyPr/><a:lstStyle/>{body}</txBody></sp>")
        };
        let slide = sp(
            "ctrTitle",
            "",
            "",
            "<a:p><a:r><a:t>Visible</a:t></a:r></a:p>",
        );
        let layout = sp(
            "ctrTitle",
            "idx='0'",
            &xfrm(10, 10, 200, 100, "", None),
            "<a:p><a:r><a:t>GUIDE</a:t></a:r></a:p>",
        );
        let master = sp("title", "idx='17'", "<a:prstGeom prst='rect'/>", "<a:p/>");
        let data = variant(class, None, |name, xml| {
            let mut xml= match name {
                "ppt/slide.xml"=> format!("<sld xmlns='{p}' xmlns:a='{a}'><cSld><spTree>{slide}</spTree></cSld></sld>"),
                "ppt/layout.xml"=> format!("<sldLayout xmlns='{p}' xmlns:a='{a}'><cSld><spTree>{layout}</spTree></cSld></sldLayout>"),
                "ppt/master.xml"=> format!("<sldMaster xmlns='{p}' xmlns:a='{a}'><cSld><spTree>{master}</spTree></cSld><clrMap tx1='accent1'/><txStyles><titleStyle><a:lvl1pPr algn='ctr'><a:defRPr sz='1800'><a:solidFill><a:schemeClr val='tx1'/></a:solidFill></a:defRPr></a:lvl1pPr></titleStyle></txStyles></sldMaster>"),
                _=>xml
            };
            if name == part {
                assert!(xml.contains(from));
                xml = xml.replacen(from, to, 1);
            }
            xml
        });
        let mut doc = Document::open(data)?;
        doc.rectangles(0)?.pop().ok_or(Error::Broken)
    }

    #[test]
    fn semantic_title_inheritance() {
        for class in BOTH {
            for idx in ["", "idx='0'"] {
                let r = heading(
                    class,
                    "ppt/slide.xml",
                    "type='ctrTitle'",
                    &format!("type='ctrTitle' {idx}"),
                )
                .unwrap();
                assert_eq!(r.text, "Visible");
                assert_eq!(r.points[0], [95250., 95250.]);
                assert_eq!(r.color, "none");
                let ink = r.ink.unwrap();
                assert_eq!(ink["align"], "ctr");
                assert_eq!(ink["size"], 1800);
                assert_eq!(ink["color"], "993399");
            }
            let omitted = heading(class, "ppt/layout.xml", "idx='0'", "").unwrap();
            assert_eq!(omitted.text, "Visible");
            assert_eq!(omitted.points[0], [95250., 95250.]);
            let direct = heading(
                class,
                "ppt/slide.xml",
                "<spPr></spPr>",
                &format!("<spPr>{}</spPr>", xfrm(20, 25, 200, 100, "", None)),
            )
            .unwrap();
            assert_eq!(direct.points[0], [190500., 238125.]);
            let restored = heading(class, "", "", "").unwrap();
            assert_eq!(restored.points, omitted.points);
            let r = heading(
                class,
                "ppt/layout.xml",
                "</spPr>",
                "<a:solidFill><a:srgbClr val='AABBCC'/></a:solidFill></spPr>",
            )
            .unwrap();
            assert_eq!(r.color, "#aabbcc");
            let r = heading(
                class,
                "ppt/layout.xml",
                "<a:lstStyle/>",
                "<a:lstStyle><a:lvl1pPr><a:defRPr sz='2400'/></a:lvl1pPr></a:lstStyle>",
            )
            .unwrap();
            let ink = r.ink.unwrap();
            assert_eq!(ink["size"], 2400);
            assert_eq!(ink["color"], "993399");
            let r = heading(
                class,
                "ppt/slide.xml",
                "<a:r>",
                "<a:r><a:rPr sz='2000' b='1'/>",
            )
            .unwrap();
            let ink = r.ink.unwrap();
            assert_eq!(ink["size"], 2000);
            assert_eq!(ink["bold"], true);
        }
    }

    #[test]
    fn semantic_title_rejects_unsafe() {
        for class in BOTH {
            assert!(heading(
                class,
                "ppt/slide.xml",
                "<a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>Visible</a:t></a:r></a:p>",
                "<a:p><a:r><a:t>Visible</a:t></a:r></a:p><a:bodyPr/>"
            )
            .is_err());
            for (name, from, to) in [
                ("ppt/slide.xml", "<a:bodyPr/><a:lstStyle/><a:p>", "<a:p>"),
                ("ppt/slide.xml", "<txBody>", "<txBody dirty='1'>"),
                ("ppt/slide.xml", "<a:p>", "<a:p>stray"),
                ("ppt/slide.xml", "<a:r>", "<a:pPr marL='100000000'/><a:r>"),
                ("ppt/slide.xml", "<a:r>", "<a:pPr indent='-1000000'/><a:r>"),
                (
                    "ppt/slide.xml",
                    "<a:bodyPr/>",
                    "<a:bodyPr spcFirstLastPara='1'/>",
                ),
                ("ppt/master.xml", "</sldMaster>", "<timing/></sldMaster>"),
                ("ppt/layout.xml", "</sldLayout>", "<timing/></sldLayout>"),
                ("ppt/layout.xml", "idx='0'", "idx='4'"),
                ("ppt/layout.xml", "ctrTitle", "dt"),
                ("ppt/slide.xml", "<spPr></spPr>", ""),
                (
                    "ppt/slide.xml",
                    "<txBody>",
                    "<x:txBody xmlns:x='urn:unsupported'/><txBody>",
                ),
                ("ppt/slide.xml", "<a:t>Visible", "<a:t>&#x202E;Visible"),
                (
                    "ppt/slide.xml",
                    "<a:r>",
                    "<a:r><a:rPr><a:hlinkClick/></a:rPr>",
                ),
                ("ppt/slide.xml", "</sld>", "<timing/></sld>"),
                ("ppt/slide.xml", "<cNvPr ", "<cNvPr hidden='true' "),
                ("ppt/layout.xml", "<cNvPr ", "<cNvPr hidden='1' "),
                (
                    "ppt/master.xml",
                    "<a:schemeClr val='tx1'/>",
                    "<a:schemeClr val='tx1'><a:alpha val='0'/></a:schemeClr>",
                ),
                (
                    "ppt/master.xml",
                    "<a:defRPr sz='1800'>",
                    "<a:defRPr sz='1800'><a:noFill/>",
                ),
                ("ppt/master.xml", "title' idx", "ftr' idx"),
                ("ppt/master.xml", "tx1='accent1'", "tx1='missing'"),
                ("ppt/_rels/slide.xml.rels", "layout.xml", "wrong.xml"),
            ] {
                assert!(heading(class, name, from, to).is_err(), "{name} {from}");
            }
            let huge = format!("{}</clrScheme>", "<extra/>".repeat(4096));
            assert!(matches!(
                heading(class, "ppt/theme.xml", "</clrScheme>", &huge),
                Err(Error::Limit)
            ));
            assert!(matches!(
                heading(
                    class,
                    "ppt/slide.xml",
                    "Visible",
                    &"x".repeat(LABEL_BYTES + 1)
                ),
                Err(Error::Limit)
            ));
        }
    }

    #[test]
    fn semantic_title_pages() {
        let mut doc =
            Document::open(include_bytes!("../../tests/fixtures/ppt-compat/title.pptx").to_vec())
                .unwrap();
        for page in 0..2 {
            let items = doc.rectangles(page).unwrap();
            assert_eq!(items.len(), 2);
            for (item, (size, color, anchor, face)) in items.iter().zip([
                (4400, "000000", "ctr", "calibri"),
                (3200, "898989", "t", "calibri"),
            ]) {
                assert_eq!(item.color, "none");
                assert!(!item.text.is_empty());
                let ink = item.ink.as_ref().unwrap();
                assert_eq!(ink["size"], size);
                assert_eq!(ink["color"], color);
                assert_eq!(ink["align"], "ctr");
                assert_eq!(ink["anchor"], anchor);
                assert_eq!(ink["latin"], face);
                assert_eq!(ink["ea"], "pgothic");
            }
        }
    }
}
