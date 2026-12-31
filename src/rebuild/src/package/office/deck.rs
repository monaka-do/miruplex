//! §§13.3.6, 13.3.8–10, 19.2–3, 20.1. 直指定の長方形とテンプレートの表題・副題。
//! H2/H3 継承試作の拡張仮説。副題は同じ idx の body と bodyStyle を採用し、
//! 親の a:p は案内文なので継承しない。内余白と垂直位置は属性ごとに継承。
//! 混在書式は単独テキストボックス、動的フィールドは明示スライド番号に限定。
//! 影のぼかし方・書体・文字の高さの忠実度は未評価。
use super::*;
use color::Palette;
use grammar::{coordinate, flag, num, rgb, SLOTS};
pub(super) use grammar::{percent_literal, validate};
mod color;
#[cfg(not(target_arch = "wasm32"))]
pub(super) mod diagnostics;
mod effects;
mod grammar;
pub(super) mod paragraph;
mod preset;
mod projection;
pub(super) use projection::{check_mixed_layers, check_text_layers};
pub(super) fn layer_fill(item: &Item) -> bool {
    item.image.is_none()
        && item.chart.is_none()
        && item.text.is_empty()
        && item.shadow.is_none()
        && item.angle.is_none()
        && item.fill.is_some()
        && item
            .preset
            .as_ref()
            .is_some_and(|p| p.layer_fill(item.rect))
}

pub(super) fn text_shadow(item: &Item) -> bool {
    item.preset
        .as_ref()
        .is_some_and(|p| p.is_text_box() && p.split.is_none())
        && !item.text.is_empty()
        && item.runs.is_empty()
        && item.angle.is_none()
        && !item.text.contains('\n')
}

mod rotation;
mod slide_picture;
pub(super) mod spacing;
mod table;
pub(super) use preset::Preset;

const EMU: f64 = 9525.;
type Origin = (u64, usize, bool);
fn source(item: &mut Item, key: &str, pos: Origin) {
    if !item.sources.contains(&pos.0) {
        item.sources.push(pos.0);
    }
    item.origin.insert(key.to_owned(), pos);
}
fn element(n: &Node) -> Origin {
    (n.part, n.byte, true)
}
fn placeholder(sp: &Node) -> Checked<Option<&Node>> {
    Ok(sp.one("p:nvSpPr")?.one("p:nvPr")?.child("p:ph"))
}
fn role(ph: &Node) -> &str {
    ph.attr("type").unwrap_or("obj")
}
fn index(ph: &Node) -> Checked<i64> {
    if ph.attr("idx").is_none() {
        Ok(0)
    } else {
        num(ph, "idx")
    }
}

// §19.3.1.36. An editing prompt flag is not a visibility flag. Limit
// this additional slide grammar to directly positioned text; leave the
// previous inheritance-only profile and its validation unchanged.
fn direct_text(sp: &Node) -> Checked<bool> {
    let Some(ph) = placeholder(sp)? else {
        return Ok(false);
    };
    Ok(matches!(role(ph), "title" | "body")
        && sp
            .child("p:txBody")
            .and_then(|t| t.child("a:bodyPr"))
            .is_some_and(|b| b.attr("wrap") == Some("square"))
        && sp.one("p:spPr")?.child("a:xfrm").is_some())
}

struct Sheet<'a> {
    root: &'a Node,
    shapes: Vec<&'a Node>,
    by_index: BTreeMap<i64, &'a Node>,
    labels: Vec<&'a Node>,
    has_body: bool,
    has_title: bool,
}
impl<'a> Sheet<'a> {
    fn parse(
        root: &'a Node,
        kind: &str,
        palette: &Palette,
        audit: Option<&mut Audit>,
    ) -> Checked<Self> {
        require(root.name == kind)?;
        if let Some(audit) = audit {
            grammar::slide(root, audit)?;
        } else {
            validate(root)?;
        }
        let common = root.one("p:cSld")?;
        if let Some(bg) = common
            .child("p:bg")
            .filter(|_| slide_picture::background_props(root).is_none())
        {
            palette.background(bg)?;
        }
        let tree = common.one("p:spTree")?;
        let group = tree.one("p:nvGrpSpPr")?;
        let props = group.one("p:cNvPr")?;
        if flag(props, "hidden", false)? || !group.one("p:nvPr")?.children.is_empty() {
            return Err(group.err(Fault::Unsupported));
        }
        if let Some(x) = tree.one("p:grpSpPr")?.child("a:xfrm") {
            x.check("a:xfrm", &[])?;
            order(x, "a:off a:ext a:chOff a:chExt")?;
            for point in &x.children {
                for attr in point.attrs.keys() {
                    let zero = match point.name.as_str() {
                        "a:off" | "a:chOff" => coordinate(point, attr)? == 0.,
                        _ => num(point, attr)? == 0,
                    };
                    if !zero {
                        return Err(point.err(Fault::Unsupported));
                    }
                }
            }
        }
        let mut ids = BTreeSet::from([num(props, "id")?]);
        let mut by_index = BTreeMap::new();
        let mut shapes = vec![];
        let mut labels = Vec::new();
        let mut title = false;
        let mut subtitle = false;
        let mut has_body = false;
        for sp in tree.children.iter().skip(2) {
            if sp.name == "p:pic" {
                let p = sp.one("p:nvPicPr")?.one("p:cNvPr")?;
                if !ids.insert(num(p, "id")?) {
                    return Err(p.err(Fault::Invalid));
                }
                shapes.push(sp);
                continue;
            }
            if sp.name == "p:graphicFrame" {
                let p = sp.one("p:nvGraphicFramePr")?.one("p:cNvPr")?;
                if !ids.insert(num(p, "id")?) {
                    return Err(p.err(Fault::Invalid));
                }
                shapes.push(sp);
                continue;
            }
            let p = sp.one("p:nvSpPr")?.one("p:cNvPr")?;
            if !ids.insert(num(p, "id")?) {
                return Err(p.err(Fault::Invalid));
            }
            if let Some(x) = sp.one("p:spPr")?.child("a:xfrm") {
                order(x, "a:off? a:ext?")?;
                if x.attr("rot").is_some() && (kind != "p:sld" || placeholder(sp)?.is_some()) {
                    return Err(x.err(Fault::Unsupported));
                }
            }
            if let Some(style) = sp.child("p:style") {
                palette.style(style)?;
            }
            if let Some(ph) = placeholder(sp)? {
                let r = role(ph);
                if kind == "p:sldMaster" && !matches!(r, "title" | "body" | "dt" | "ftr" | "sldNum")
                {
                    return Err(ph.err(Fault::Invalid));
                }
                let is_title = matches!(r, "title" | "ctrTitle");
                if (is_title && title)
                    || (r == "subTitle" && subtitle)
                    || by_index.insert(index(ph)?, sp).is_some()
                {
                    return Err(ph.err(Fault::Unsupported));
                }
                title |= is_title;
                has_body |= r == "body";
                subtitle |= r == "subTitle";
            } else if kind == "p:sldLayout" {
                if !flag(p, "hidden", false)? {
                    labels.push(sp);
                }
                continue;
            } else if kind != "p:sld" {
                return Err(sp.err(Fault::Unsupported));
            }
            shapes.push(sp);
        }
        Ok(Self {
            root,
            shapes,
            by_index,
            labels,
            has_body,
            has_title: title,
        })
    }
}

struct Master<'a> {
    sheet: Sheet<'a>,
    palette: Palette<'a>,
}
#[derive(Debug, PartialEq)]
pub(super) struct Background {
    pub(super) colors: Vec<String>,
    pub(super) origin: BTreeMap<String, Origin>,
}
impl Background {
    // Conservative coverage test. An uncovered text color must be outside the
    // component range of the interpolated background.
    fn may_hide(&self, ink: &str) -> bool {
        let [a, b] = self.colors.as_slice() else {
            return self.colors[0] == ink;
        };
        [0, 2, 4].into_iter().all(|i| {
            let (a, b, c) = (&a[i..i + 2], &b[i..i + 2], &ink[i..i + 2]);
            a.min(b) <= c && c <= a.max(b)
        })
    }
}
struct Plan {
    byte: usize,
    background: Option<Background>,
    part: u64,
    hidden: bool,
    items: Vec<Item>,
}

// §§19.3.1.26–27. Only the checked structure is needed for notes,
// never visible layout, inheritance or text extraction.
pub(super) fn private_part(root: &Node) -> Checked<()> {
    validate(root)
}

// CT_NotesMasterIdListEntry/@r:id belongs to this presentation, not
// to a slide or a note. A relationship without a matching ID is invalid.
pub(super) fn note_reference(doc: &Input, root: &Node) -> Checked<()> {
    let reference = if root.child("p:notesMasterIdLst").is_some() {
        let list = root.one("p:notesMasterIdLst")?;
        if list
            .children
            .iter()
            .filter(|c| c.name == "p:notesMasterId")
            .count()
            > 1
        {
            return Err(list.err(Fault::Invalid));
        }
        validate(list)?;
        list.child("p:notesMasterId")
    } else {
        None
    };
    match (reference, doc.related(&doc.main, "notesMaster").as_slice()) {
        (None, []) => Ok(()),
        (Some(entry), [(id, path)]) if entry.get("r:id")? == *id => {
            require(doc.root(path)?.name == "p:notesMaster")
        }
        (entry, _) => Err(entry.unwrap_or(root).err(Fault::Invalid)),
    }
}

pub(super) fn background_reference(root: &Node) -> Checked<Option<&str>> {
    slide_picture::background_props(root)
        .map(|p| slide_picture::background_blip(p)?.get("r:embed"))
        .transpose()
}

pub(super) fn check_picture_owners(
    doc: &Input,
    files: &Files,
    streaming: &background::Reservation,
) -> Checked<()> {
    let mut backgrounds = std::collections::BTreeSet::new();
    for path in doc.links.keys() {
        let images = doc.related(path, "image");
        if images.is_empty() {
            continue;
        }
        let root = doc.root(path)?;
        // drawing_references already bound every ID. Charge each picture
        // before the current single-placement renderer rejects multi-picture
        // slides, including repeated references to the same physical JPEG.
        if root.name == "p:sld"
            && images.len() > 1
            && images
                .iter()
                .all(|(_, dest)| doc.types[*dest] == "image/jpeg")
        {
            let mut screen = media::Screen::default();
            for pic in root
                .one("p:cSld")?
                .one("p:spTree")?
                .children
                .iter()
                .filter(|c| c.name == "p:pic")
            {
                let id = pic.one("p:blipFill")?.one("a:blip")?.get("r:embed")?;
                let target = doc.resolve(path, id, "image")?;
                let entry = files.get(target).ok_or(INVALID)?;
                let (w, h) = media::bounds(&doc.types[target], &entry.bytes)?;
                screen.add(entry.bytes.len(), w, h).map_err(|e| Error {
                    part_id: entry.id,
                    ..e
                })?;
            }
        }
        if root.name != "p:sld"
            || images.len() != 1
            || doc
                .related(&doc.main, "slide")
                .iter()
                .filter(|(_, p)| *p == path)
                .count()
                != 1
        {
            return Err(root.err(Fault::Unsupported));
        }
        let tree = root.one("p:cSld")?.one("p:spTree")?;
        if background_reference(root)?.is_some() {
            if !streaming.matches_tree(files.get(images[0].1).ok_or(INVALID)?.id, root)?
                || doc.profile != Profile::Transitional
            {
                return Err(tree.err(Fault::Unsupported));
            }
            let entry = files.get(images[0].1).ok_or(INVALID)?;
            // Only direct RGB8 PNGs. Reuse the verified picture pipeline;
            // do not expand the set of accepted codecs or ignore hidden alpha.
            if doc.types[images[0].1] != "image/png" {
                return Err(tree.err(Fault::Unsupported));
            }
            if backgrounds.insert(entry.id) && !streaming.contains(entry.id) {
                // No inflation until prepare_pictures has charged all placements.
                media::rgb_stream(&entry.bytes).map_err(|e| Error {
                    part_id: entry.id,
                    ..e
                })?;
            }
            continue;
        }
        tree.one("p:pic")?;
        // Rich table cells paint in spTree order. Keep every other frame
        // (including charts) out of picture slides, regardless of visibility.
        for frame in tree.children.iter().filter(|n| n.name == "p:graphicFrame") {
            let data = frame.one("a:graphic")?.one("a:graphicData")?;
            if data.get("uri")? != "http://schemas.openxmlformats.org/drawingml/2006/table"
                || data.child("a:tbl").is_none()
            {
                return Err(tree.err(Fault::Unsupported));
            }
        }
    }
    Ok(())
}

// Never return a partial plan. A collector can continue only past local
// failures and cannot replace the first error, even at a later hard stop.
struct Audit<'a> {
    stop: &'a mut Stop,
    first: Option<Error>,
    reported: bool,
    halted: bool,
}

impl Audit<'_> {
    fn report(&mut self, phase: &'static str, node: &Node, error: Error) -> Checked<()> {
        self.reported = true;
        let first = *self.first.get_or_insert(error);
        if !self.stop.deck_error(phase, node.part, node.byte, error) {
            self.halted = true;
            return Err(first);
        }
        Ok(())
    }
}

// Count direct children in the already parsed trees; no relationship
// traversal, decompression or guesses for ambiguous group headers.
fn shape_count(doc: &Input, paths: &[&str]) -> Option<usize> {
    paths.iter().try_fold(0usize, |total, path| {
        let root = doc.roots.get(*path)?;
        let tree = root.one("p:cSld").ok()?.one("p:spTree").ok()?;
        let [nv, props, shapes @ ..] = tree.children.as_slice() else {
            return None;
        };
        if root.name != "p:sld"
            || nv.name != "p:nvGrpSpPr"
            || props.name != "p:grpSpPr"
            || shapes.iter().any(|sp| {
                !matches!(
                    sp.name.as_str(),
                    "p:sp" | "p:graphicFrame" | "p:pic" | "p:grpSp" | "p:cxnSp" | "p:contentPart"
                )
            })
        {
            return None;
        }
        total.checked_add(shapes.len())
    })
}

pub(super) type InsetChange = (u64, usize, f64, f64);

pub(super) fn read(
    doc: &Input,
    stop: &mut Stop,
    plots: &mut extended::Plots,
    insets: Option<&mut Vec<InsetChange>>,
    plain: &BTreeSet<u64>,
    streaming: &background::Reservation,
) -> Checked<Projection> {
    let root = doc.root(&doc.main)?;
    validate(root)?;
    // xs:int already checked. MS-OI29500 §2.1.1108(a) is a product
    // restriction, not an ISO schema error or a compatibility repair.
    if root.attr("firstSlideNum").is_some() && !(0..=9999).contains(&num(root, "firstSlideNum")?) {
        stop.set(
            "U20",
            "office-first-slide-range",
            &doc.main,
            root.part,
            None,
        );
        return Err(root.err(Fault::Unsupported));
    }
    let size = match root.child("p:sldSz") {
        Some(sz) => [num(sz, "cx")?, num(sz, "cy")?],
        // Optional CT_Presentation particle. MS-OI29500 §2.1.1110(d).
        None => [9144000, 6858000],
    }
    .map(|v| v as f64 / EMU);
    let mut masters = BTreeMap::new();
    let mut layouts = BTreeMap::new();
    let mut layout_ids = BTreeSet::new();
    for path in slides::listing(
        doc,
        &doc.main,
        "p:sldMasterIdLst",
        "p:sldMasterId",
        "slideMaster",
        &mut BTreeSet::new(),
    )? {
        let m = doc.root(path)?;
        let palette = Palette::parse(m, doc.root(doc.single(path, "theme")?)?)?;
        let sheet = Sheet::parse(m, "p:sldMaster", &palette, None)?;
        for l in slides::listing(
            doc,
            path,
            "p:sldLayoutIdLst",
            "p:sldLayoutId",
            "slideLayout",
            &mut layout_ids,
        )? {
            require(doc.single(l, "slideMaster")? == path)?;
            let layout = Sheet::parse(doc.root(l)?, "p:sldLayout", &palette, None)?;
            require(layouts.insert(l, (layout, path)).is_none())?;
        }
        masters.insert(path, Master { sheet, palette });
    }
    let mut plans = Vec::new();
    let mut repeated = LabelBudget::default();
    let paths = slides::listing(
        doc,
        &doc.main,
        "p:sldIdLst",
        "p:sldId",
        "slide",
        &mut BTreeSet::new(),
    )?;
    let collecting = stop.deck_collecting();
    if collecting {
        stop.deck_inventory(paths.len(), shape_count(doc, &paths));
    }
    let mut audit = Audit {
        stop,
        first: None,
        reported: false,
        halted: false,
    };
    for (ordinal, path) in paths.iter().copied().enumerate() {
        audit.stop.deck_slide();
        audit.reported = false;
        let plan = (|| -> Checked<(Plan, projection::Projection<'_>)> {
            let (layout, key) = layouts
                .get(doc.single(path, "slideLayout")?)
                .ok_or(INVALID)?;
            let master = masters.get(key).ok_or(INVALID)?;
            let root_slide = doc.root(path)?;
            let selected = master.palette.override_for(root_slide, layout.root);
            let palette = selected.as_ref().unwrap_or(&master.palette);
            let slide = Sheet::parse(
                root_slide,
                "p:sld",
                palette,
                collecting.then_some(&mut audit),
            )?;
            let image_bg = slide_picture::background_props(root_slide);
            let background = if image_bg.is_some() {
                None
            } else {
                [root_slide, layout.root, master.sheet.root]
                    .iter()
                    .find_map(|n| n.child("p:cSld")?.child("p:bg"))
                    .map(|bg| palette.background(bg))
                    .transpose()?
                    .flatten()
            };
            let hidden = !flag(slide.root, "show", true)?;
            let mut items = Vec::new();
            if let Some(props) = image_bg {
                // Never transfer a full background plane beneath unverified foreground ink.
                for root in [root_slide, layout.root, master.sheet.root] {
                    if hidden
                        || (root.one("p:cSld")?.one("p:spTree")?.children.len() != 2
                            && (root.part != root_slide.part || !streaming.has_layers(root.part)))
                    {
                        return Err(props.err(Fault::Unsupported));
                    }
                }
                let bg = slide_picture::background_item(doc, path, props, size)?;
                if !streaming.matches_tree(bg.image.ok_or(INVALID)?, root_slide)? {
                    return Err(UNSUPPORTED);
                }
                items.push(bg);
            }
            // §19.3.1.45. The selected layout paints below all slide content.
            // Never project master decorations, placeholders or hidden text.
            if !hidden {
                for &label in &layout.labels {
                    let mut item = resolve(label, layout, &master.sheet, root, palette, None)?;
                    let [x, y, w, h] = item.rect;
                    if x < 0. || y < 0. || x + w > size[0] + 1e-7 || y + h > size[1] + 1e-7 {
                        return Err(label.err(Fault::Unsupported));
                    }
                    preset::text_box(
                        &mut item,
                        label.one("p:spPr")?,
                        label.one("p:txBody")?.one("a:bodyPr")?,
                    )?;
                    repeated.charge(item.text.len())?;
                    items.push(item);
                }
            }
            let layered = streaming.has_layers(root_slide.part);
            let mut unpainted = 0;
            // Sheet::parse takes the children after the two tree headers.
            let tree = root_slide.one("p:cSld")?.one("p:spTree")?;
            let mut projection = projection::Projection::new(&tree.children[2..], items.len());
            for (index, sp) in slide.shapes.into_iter().enumerate() {
                let start = items.len();
                let mut kind = None;
                audit.stop.deck_shape();
                let resolved = (|| -> Checked<()> {
                    let text_layer = layered
                        && (background::TEXT_TRIAL
                            || (background::mixed() && sp.child("p:txBody").is_some()));
                    if text_layer {
                        let props = sp.one("p:spPr")?;
                        order(props, "a:xfrm a:prstGeom a:noFill a:ln?")?;
                        props.one("a:xfrm")?.check("a:xfrm", &[])?;
                        if let Some(line) = props.child("a:ln") {
                            line.leaf("a:ln", &[])?;
                        }
                        let nv = sp.one("p:nvSpPr")?;
                        if sp.child("p:txBody").is_none()
                            || sp.child("p:style").is_some()
                            || placeholder(sp)?.is_some()
                            || !flag(nv.one("p:cNvSpPr")?, "txBox", false)?
                            || flag(nv.one("p:cNvPr")?, "hidden", false)?
                            || props.one("a:prstGeom")?.get("prst")? != "rect"
                        {
                            return Err(UNSUPPORTED);
                        }
                    } else if layered {
                        // Only direct solid fills with an explicit no-stroke contract.
                        let props = sp.one("p:spPr")?;
                        let line = props.one("a:ln")?;
                        if background::mixed() {
                            props.one("a:xfrm")?.check("a:xfrm", &[])?;
                            if props.one("a:prstGeom")?.get("prst")? != "rect" {
                                return Err(UNSUPPORTED);
                            }
                        }
                        if sp.child("p:txBody").is_some()
                            || sp.child("p:style").is_some()
                            || placeholder(sp)?.is_some()
                            || props.child("a:effectLst").is_some()
                            || props.child("a:extLst").is_some()
                            || line.child("a:noFill").is_none()
                            || flag(sp.one("p:nvSpPr")?.one("p:cNvPr")?, "hidden", false)?
                        {
                            return Err(UNSUPPORTED);
                        }
                        props.one("a:solidFill")?.one("a:srgbClr")?.one("a:alpha")?;
                    }
                    if sp.name == "p:pic" {
                        if hidden {
                            return Err(sp.err(Fault::Unsupported));
                        }
                        items.push(slide_picture::picture(doc, path, sp)?);
                        return Ok(());
                    }
                    if sp.name == "p:graphicFrame" {
                        if sp
                            .one("a:graphic")?
                            .one("a:graphicData")?
                            .child("a:tbl")
                            .is_some()
                        {
                            return table::append(sp, &mut items, &mut unpainted, hidden);
                        }
                        let chart = plots.take(sp)?;
                        if !hidden
                            && !flag(
                                sp.one("p:nvGraphicFramePr")?.one("p:cNvPr")?,
                                "hidden",
                                false,
                            )?
                        {
                            items.push(chart);
                        }
                        return Ok(());
                    }
                    if let Some(list) = spacing::list(sp, palette)? {
                        if !hidden && !flag(sp.one("p:nvSpPr")?.one("p:cNvPr")?, "hidden", false)? {
                            kind = Some(projection::Kind::Rows);
                            items.extend(list);
                        }
                        return Ok(());
                    }
                    let mut item =
                        resolve(sp, layout, &master.sheet, root, palette, Some(ordinal))?;
                    if text_layer {
                        let para = sp.one("p:txBody")?.one("a:p")?;
                        let first = para
                            .children
                            .iter()
                            .find(|n| n.name == "a:r")
                            .ok_or(UNSUPPORTED)?;
                        source(&mut item, "text", element(first.one("a:t")?));
                    }
                    if (!item.text.is_empty() || item.fill.is_some() || item.preset.is_some())
                        && !hidden
                        && !flag(sp.one("p:nvSpPr")?.one("p:cNvPr")?, "hidden", false)?
                    {
                        kind = Some(projection::Kind::Single);
                        items.push(item)
                    }

                    Ok(())
                })();
                if unpainted > 0 && items.len() > 4096 - unpainted {
                    audit.report("shape", sp, sp.err(Fault::Limit))?;
                }
                if let Err(e) = resolved {
                    audit.report("shape", sp, e)?;
                } else if items.len() <= 4096 && audit.first.is_none() {
                    if let Some(kind) = kind {
                        projection.record(index, start, items.len(), kind)?;
                    } else if start != items.len() {
                        projection.record(index, start, items.len(), projection::Kind::Other)?;
                    }
                }
            }
            Ok((
                Plan {
                    background: if hidden { None } else { background },
                    byte: slide.root.byte,
                    part: slide.root.part,
                    hidden,
                    items,
                },
                projection,
            ))
        })();
        match plan {
            Ok(plan) if audit.first.is_none() => plans.push(plan),
            Ok(_) => (),
            Err(e) if audit.halted => return Err(e),
            // Grammar reports its own failed siblings, once per shape.
            Err(_) if audit.reported => (),
            Err(e) => {
                let Some(node) = doc.roots.get(path) else {
                    return Err(audit.first.unwrap_or(e));
                };
                audit.report("slide", node, e)?;
            }
        }
    }
    if let Some(first) = audit.first {
        return Err(first);
    }
    if plans.is_empty() {
        return Err(UNSUPPORTED);
    }
    let mut pages = Ok(Vec::new());
    let mut pending = Vec::new();
    for ((mut plan, projection), path) in plans.into_iter().zip(paths) {
        audit.stop.deck_layout();
        let part = plan.part;
        let byte = plan.byte;
        if insets.is_some() && plain.contains(&part) && doc.profile == Profile::Transitional {
            preset::fit_labels(&mut plan, doc.root(path)?, size, &mut pending);
        }
        // Leave the existing over-limit rejection and diagnostic order intact.
        if plan.items.len() <= 4096 {
            projection.check(part, &plan.items)?;
        }
        let placed = if streaming.checked_layers(part, &plan.items, doc)? {
            let id = plan.items[0].image.ok_or(INVALID)?;
            place_with_plane(plan, size, Some((id, &projection)))
        } else {
            place(plan, size)
        };
        match placed {
            Ok(page) => {
                projection.check(page.part, &page.items)?;
                if let Ok(pages) = &mut pages {
                    pages.push(page);
                }
            }
            Err(e) => {
                if pages.is_ok() {
                    pages = Err(e);
                }
                if !audit.stop.deck_error("layout", part, byte, e) {
                    break;
                }
            }
        }
    }
    // No warning or partial correction is committed for rejected placement.
    if let (Ok(_), Some(changes)) = (&pages, insets) {
        changes.extend(pending);
    }
    Ok(pages)
}

// Bound amplification from repeated layout text before retaining the plans.
// Each label has one run and no explicit line break. The full document gate
// also charges all slide items, chart primitives and any soft breaks.
#[derive(Default)]
struct LabelBudget {
    count: usize,
    bytes: usize,
}
impl LabelBudget {
    fn charge(&mut self, bytes: usize) -> Checked<()> {
        if self.count >= 4096 || bytes > (256 << 10) - self.bytes {
            return Err(LIMIT);
        }
        self.count += 1;
        self.bytes += bytes;
        Ok(())
    }
}

fn resolve(
    sp: &Node,
    layout: &Sheet,
    master: &Sheet,
    root: &Node,
    palette: &Palette,
    ordinal: Option<usize>,
) -> Checked<Item> {
    let mut chain = vec![sp];
    let mut item = Item::default();
    source(&mut item, "element", element(sp));
    let direct = direct_text(sp)?;
    let ph = placeholder(sp)?;
    let number = ph.filter(|p| role(p) == "sldNum");
    let style = if let Some(ph) = number {
        // MS-OI29500 §2.1.1127: the slide sentinel does not bind to
        // a layout, even when the layout has the same (reserved) idx.
        if index(ph)? != i64::from(u32::MAX)
            || ph.attr("orient") == Some("vert")
            || sp.child("p:style").is_some()
        {
            return Err(ph.err(Fault::Unsupported));
        }
        source(&mut item, "slideIdx", ph.origin("idx"));
        None
    } else if let Some(ph) = ph {
        let (parent, style) = match role(ph) {
            "title" | "ctrTitle" => ("title", "p:titleStyle"),
            "subTitle" => ("body", "p:bodyStyle"),
            "body" if direct => ("body", "p:bodyStyle"),
            _ => return Err(ph.err(Fault::Unsupported)),
        };
        let idx = index(ph)?;
        source(&mut item, "slideIdx", ph.origin("idx"));
        let absent = direct
            && !master.by_index.contains_key(&idx)
            && !(if parent == "body" {
                master.has_body
            } else {
                master.has_title
            });
        // MS-OI29500 §2.1.1127(b) matches slide to layout by idx.
        // Use the master's text styles even if no matching shape exists.
        // Never substitute an unrelated master shape or invent its origin.
        for (sheet, kind, key) in std::iter::once((layout, role(ph), "layoutIdx"))
            .chain((!absent).then_some((master, parent, "masterIdx")))
        {
            let shape = *sheet.by_index.get(&idx).ok_or(UNSUPPORTED)?;
            let from = placeholder(shape)?.ok_or(INVALID)?;
            if role(from) != kind
                || from.attr("orient") == Some("vert")
                || flag(shape.one("p:nvSpPr")?.one("p:cNvPr")?, "hidden", false)?
            {
                return Err(from.err(Fault::Unsupported));
            }
            source(&mut item, key, from.origin("idx"));
            chain.push(shape);
        }
        if ph.attr("orient") == Some("vert") {
            return Err(UNSUPPORTED);
        }
        Some(style)
    } else {
        Some("p:otherStyle")
    };
    let props = chain
        .iter()
        .map(|s| s.one("p:spPr"))
        .collect::<Checked<Vec<_>>>()?;
    let adopt = |name: &str| {
        props
            .iter()
            .find_map(|p| p.child("a:xfrm")?.child(name))
            .ok_or(UNSUPPORTED)
    };
    let off = adopt("a:off")?;
    let ext = adopt("a:ext")?;
    source(&mut item, "off", element(off));
    source(&mut item, "ext", element(ext));
    item.rect = [
        coordinate(off, "x")?,
        coordinate(off, "y")?,
        num(ext, "cx")? as f64,
        num(ext, "cy")? as f64,
    ]
    .map(|v| v / EMU);
    if let Some(transform) = props[0].child("a:xfrm").filter(|x| x.attr("rot").is_some()) {
        rotation::resolve(&mut item, transform)?;
    }
    let geom = props
        .iter()
        .find_map(|p| p.child("a:prstGeom"))
        .ok_or(UNSUPPORTED)?;
    source(&mut item, "geometry", geom.origin("prst"));
    if let Some(fill) = props
        .iter()
        .find_map(|p| p.child("a:solidFill").or_else(|| p.child("a:noFill")))
    {
        if fill.name == "a:solidFill" {
            item.fill = Some(palette.resolve(fill, &mut item, "fill")?);
        } else {
            source(&mut item, "fill", element(fill));
        }
    } else if chain.len() == 1 && number.is_none() {
        return Err(UNSUPPORTED);
    }
    if chain.iter().any(|s| s.child("p:style").is_some())
        && (chain.len() != 1 || props[0].child("a:ln").is_none())
    {
        return Err(UNSUPPORTED);
    }
    if sp.child("p:txBody").is_none() {
        if number.is_some() || chain.len() != 1 || sp.child("p:style").is_some() {
            return Err(sp.err(Fault::Unsupported));
        }
        preset::shape(&mut item, sp, props[0], geom, palette)?;
        effects::resolve(&mut item, &chain, palette)?;
        return Ok(item);
    }
    if geom.get("prst")? != "rect" {
        return Err(geom.err(Fault::Unsupported));
    }
    if let Some(style) = style {
        let tx = master.root.one("p:txStyles")?.child(style);
        text(
            &mut item,
            &chain,
            tx,
            root.child("p:defaultTextStyle"),
            palette,
        )?;
    } else {
        slide_number(&mut item, sp, root, ordinal.ok_or(UNSUPPORTED)?, palette)?;
    }
    effects::resolve(&mut item, &chain, palette)?;
    if flag(sp.one("p:nvSpPr")?.one("p:cNvSpPr")?, "txBox", false)? {
        if chain.len() != 1 || sp.child("p:style").is_some() {
            return Err(sp.err(Fault::Unsupported));
        }
        preset::text_box(&mut item, props[0], sp.one("p:txBody")?.one("a:bodyPr")?)?;
    }
    Ok(item)
}

// §21.1.2.2.4 and MS-OI29500 §2.1.1385(b). Generate the reserved
// field from the validated slide list. Its a:t cache is never projected.
fn slide_number(
    item: &mut Item,
    sp: &Node,
    root: &Node,
    ordinal: usize,
    palette: &Palette,
) -> Checked<()> {
    let body = sp.one("p:txBody")?;
    body.one("a:bodyPr")?.leaf("a:bodyPr", &[])?;
    let para = body.one("a:p").map_err(|_| body.err(Fault::Unsupported))?;
    order(para, "a:pPr a:fld a:endParaRPr?")?;
    let p = para.one("a:pPr")?;
    p.leaf("a:pPr", &["algn"])?;
    if p.attr("algn") != Some("r") {
        return Err(p.err(Fault::Unsupported));
    }
    let field = para.one("a:fld")?;
    if field.attr("type") != Some("slidenum") || field.child("a:pPr").is_some() {
        return Err(field.err(Fault::Unsupported));
    }
    let list = body.one("a:lstStyle")?;
    order(list, "a:lvl1pPr")?;
    let level = list.one("a:lvl1pPr")?;
    level.check("a:lvl1pPr", &[])?;
    order(level, "a:defRPr")?;
    let defaults = level.one("a:defRPr")?;
    defaults.check("a:defRPr", &["sz"])?;
    order(defaults, "a:solidFill")?;
    let fmt = field.child("a:rPr");
    if let Some(r) = fmt {
        r.leaf("a:rPr", &["b", "lang"])?;
    }
    let style = run_style(
        item,
        fmt,
        &[defaults],
        defaults.child("a:solidFill"),
        palette,
        "",
    )?;
    item.ink = style.ink;
    item.bold = style.bold;
    item.px = style.px;
    item.align = 2;
    source(item, "align", p.origin("algn"));
    source(item, "field", field.origin("type"));
    // plans includes hidden slides. Position is independent of numeric ID.
    let entry = root
        .one("p:sldIdLst")?
        .children
        .get(ordinal)
        .ok_or(INVALID)?;
    source(item, "slideOrder", element(entry));
    let first = if root.attr("firstSlideNum").is_some() {
        source(item, "firstSlideNum", root.origin("firstSlideNum"));
        num(root, "firstSlideNum")?
    } else {
        1
    };
    item.text = first
        .checked_add(i64::try_from(ordinal).map_err(|_| LIMIT)?)
        .ok_or(LIMIT)?
        .to_string();
    Ok(())
}

fn text(
    item: &mut Item,
    chain: &[&Node],
    style: Option<&Node>,
    default: Option<&Node>,
    palette: &Palette,
) -> Checked<()> {
    let body = chain[0].one("p:txBody")?;
    let para = body.one("a:p").map_err(|_| body.err(Fault::Unsupported))?;
    let mut cascade = Vec::new();
    if let Some(p) = para.child("a:pPr") {
        if p.attr("lvl").is_some() && num(p, "lvl")? != 0 {
            return Err(p.err(Fault::Unsupported));
        }
        cascade.push(p);
    }
    let mut lists = Vec::new();
    for sp in chain {
        let body = sp.one("p:txBody")?;
        if body.one("a:bodyPr")?.attr("vert") == Some("eaVert") {
            return Err(body.err(Fault::Unsupported));
        }
        lists.push(body.one("a:lstStyle")?);
    }
    let mut local_end = 0;
    for (i, list) in lists.into_iter().chain(style).chain(default).enumerate() {
        cascade.extend(list.child("a:lvl1pPr"));
        cascade.extend(list.child("a:defPPr"));
        if i == 0 {
            local_end = cascade.len();
        }
    }
    if cascade
        .iter()
        .find_map(|p| p.child("a:buChar").or_else(|| p.child("a:buNone")))
        .is_some_and(|b| b.name == "a:buChar")
    {
        return Err(UNSUPPORTED);
    }
    if let Some(a) = cascade.iter().find(|n| n.attr("algn").is_some()) {
        source(item, "align", a.origin("algn"));
        item.align = match a.get("algn")? {
            "ctr" => 1,
            "r" => 2,
            _ => 0,
        };
    }
    if let Some(a) = cascade.iter().find(|n| n.attr("rtl").is_some()) {
        if flag(a, "rtl", false)? {
            return Err(a.err(Fault::Unsupported));
        }
    }
    let mut run = None;
    let mut mixed = false;
    for r in &para.children {
        match r.name.as_str() {
            "a:br" => item.text.push('\n'),
            "a:r" => {
                let fmt = r.child("a:rPr");
                if let Some(first) = run {
                    if !same_style(first, fmt) {
                        if chain.len() != 1
                            || placeholder(chain[0])?.is_some()
                            || !flag(chain[0].one("p:nvSpPr")?.one("p:cNvSpPr")?, "txBox", false)?
                            // Font selection and per-run kerning have no wire fields.
                            || first.and_then(|n| n.attr("kern")) != fmt.and_then(|n| n.attr("kern"))
                            || ["a:latin", "a:ea", "a:cs"].iter().any(|k| {
                                !same_style(
                                    first.and_then(|n| n.child(k)),
                                    fmt.and_then(|n| n.child(k)),
                                )
                            })
                        {
                            return Err(r.err(Fault::Unsupported));
                        }
                        mixed = true;
                    }
                } else {
                    run = Some(fmt);
                }
                item.text.push_str(&r.one("a:t")?.text);
            }
            "a:fld" => return Err(r.err(Fault::Unsupported)),
            _ => (),
        }
    }
    if item.text.is_empty() {
        item.px = 1.;
        item.ink = "000000".into();
        return Ok(());
    }
    // §§21.1.2.3.3, .9, .10. Each run resolves against paragraph defaults,
    // never against the preceding run. Keep legacy uniform and underline-only wire.
    let defaults = cascade
        .iter()
        .filter_map(|p| p.child("a:defRPr"))
        .collect::<Vec<_>>();
    let inherited = defaults.iter().copied().find(|p| p.attr("u").is_some());
    let local = cascade[..local_end]
        .iter()
        .find_map(|p| p.child("a:defRPr")?.child("a:solidFill"));
    let color = local
        .or_else(|| chain[0].child("p:style")?.child("a:fontRef"))
        .or_else(|| {
            cascade[local_end..]
                .iter()
                .find_map(|p| p.child("a:defRPr")?.child("a:solidFill"))
        });
    if !mixed {
        underline(item, para, inherited)?;
        let style = run_style(item, run.flatten(), &defaults, color, palette, "")?;
        item.px = style.px;
        item.bold = style.bold;
        item.italic = style.italic;
        item.ink = style.ink;
        return Ok(());
    }
    let mut end = 0;
    for r in para.children.iter().filter(|n| n.name == "a:r") {
        let t = r.one("a:t")?;
        if t.text.is_empty() {
            return Err(r.err(Fault::Unsupported));
        }
        let i = item.runs.len();
        if i >= 4096 {
            return Err(LIMIT);
        }
        end += t.text.chars().count();
        let mut style = run_style(
            item,
            r.child("a:rPr"),
            &defaults,
            color,
            palette,
            &i.to_string(),
        )?;
        style.end = end;
        source(item, &format!("text{i}"), element(t));
        if i == 0 {
            item.bold = style.bold;
            item.italic = style.italic;
            item.ink = style.ink.clone();
            for k in ["bold", "italic", "ink", "inkMap", "inkTheme", "inkTint"] {
                if let Some(&pos) = item.origin.get(&format!("{k}0")) {
                    source(item, k, pos);
                }
            }
        }
        if style.px > item.px {
            item.px = style.px;
            source(item, "size", item.origin[&format!("size{i}")]);
        }
        item.runs.push(style);
    }
    if item.runs.len() < 2 || item.text.contains(['\r', '\n', '\t']) {
        return Err(para.err(Fault::Unsupported));
    }
    Ok(())
}

fn run_style(
    item: &mut Item,
    fmt: Option<&Node>,
    defaults: &[&Node],
    color: Option<&Node>,
    palette: &Palette,
    suffix: &str,
) -> Checked<TextRun> {
    let attr = |k: &str| {
        fmt.into_iter()
            .chain(defaults.iter().copied())
            .find(|p| p.attr(k).is_some())
    };
    if attr("cap").is_some_and(|p| p.attr("cap") == Some("all")) {
        return Err(UNSUPPORTED);
    }
    let sz = attr("sz").ok_or(UNSUPPORTED)?;
    source(item, &format!("size{suffix}"), sz.origin("sz"));
    let px = num(sz, "sz")? as f64 / 75.;
    if !suffix.is_empty() && !(1.0..=512.).contains(&px) {
        return Err(UNSUPPORTED);
    }
    let mut boolean = |key: &str, name: &str| {
        if let Some(owner) = attr(key) {
            source(item, &format!("{name}{suffix}"), owner.origin(key));
            flag(owner, key, false)
        } else {
            Ok(false)
        }
    };
    let bold = boolean("b", "bold")?;
    let italic = boolean("i", "italic")?;
    let underline = if let Some(owner) = attr("u") {
        if !suffix.is_empty() {
            source(item, &format!("underline{suffix}"), owner.origin("u"));
        }
        if owner.get("u")? == "sng" {
            "sng"
        } else {
            "none"
        }
    } else {
        "none"
    };
    let fill = fmt
        .and_then(|f| f.child("a:solidFill"))
        .or(color)
        .ok_or(UNSUPPORTED)?;
    let ink = palette.resolve(fill, item, &format!("ink{suffix}"))?;
    Ok(TextRun {
        end: 0,
        px,
        bold,
        italic,
        ink,
        underline,
    })
}
// §21.1.2.3.10. Resolve "none" as an explicit cancellation, preserving
// absolute Unicode scalar offsets when adjacent runs disagree.
fn underline(item: &mut Item, para: &Node, inherited: Option<&Node>) -> Checked<()> {
    let mut segments = Vec::new();
    let mut end = 0;
    for r in para.children.iter().filter(|n| n.name == "a:r") {
        let count = r.one("a:t")?.text.chars().count();
        if count == 0 {
            continue;
        }
        end += count;
        let owner = r
            .child("a:rPr")
            .filter(|p| p.attr("u").is_some())
            .or(inherited);
        let u = if owner.and_then(|p| p.attr("u")) == Some("sng") {
            "sng"
        } else {
            "none"
        };
        segments.push((end, u, owner));
    }
    if let Some(owner) = segments.iter().find_map(|s| s.2) {
        if segments.iter().all(|s| s.1 == segments[0].1) {
            source(item, "underline", owner.origin("u"));
            item.underline = Some(segments[0].1);
        } else {
            if item.text.contains('\n') {
                return Err(para.err(Fault::Unsupported));
            }
            if segments.len() > 4096 {
                return Err(LIMIT);
            }
            for (i, (offset, u, owner)) in segments.into_iter().enumerate() {
                if let Some(p) = owner {
                    source(item, &format!("underline{i}"), p.origin("u"));
                }
                item.underlines.push((offset, u));
            }
        }
    }
    Ok(())
}

fn same_style(a: Option<&Node>, b: Option<&Node>) -> bool {
    let count = |n: &Node| n.attrs.len() - usize::from(n.name == "a:rPr" && n.attr("u").is_some());
    match (a, b) {
        (Some(a), Some(b)) => {
            a.name == b.name
                && count(a) == count(b)
                && a.attrs
                    .iter()
                    .all(|(k, (v, _))| (a.name == "a:rPr" && k == "u") || b.attr(k) == Some(v))
                && a.children.len() == b.children.len()
                && a.children
                    .iter()
                    .zip(&b.children)
                    .all(|(l, r)| same_style(Some(l), Some(r)))
        }
        (None, None) => true,
        (Some(n), None) | (None, Some(n)) => {
            n.name == "a:rPr" && count(n) == 0 && n.children.is_empty()
        }
    }
}

// §19.3.1.45. 元の順序で描く。先行する面を背景とする重なりだけを許可する。
fn place(plan: Plan, size: [f64; 2]) -> Checked<Page> {
    place_with_plane(plan, size, None)
}

fn place_with_plane(
    mut plan: Plan,
    size: [f64; 2],
    layers: Option<(u64, &projection::Projection<'_>)>,
) -> Checked<Page> {
    let plane = layers.map(|(id, _)| id);
    if plan.items.len() > 4096 {
        return Err(LIMIT);
    }
    for item in &mut plan.items {
        preset::visible_box(item, size)?;
    }
    let mixed = background::mixed() && plane.is_some();
    if let Some((_, projection)) = layers.filter(|_| mixed) {
        projection.check_mixed_placement(&plan.items)?;
    }
    let mut text_areas = Vec::new();
    let mut bounds: Vec<[f64; 4]> = Vec::with_capacity(plan.items.len());
    for (i, item) in plan.items.iter().enumerate() {
        let [x, y, w, h] = item.slide_bounds();
        if x < 0.
            || y < 0.
            || w <= 0.
            || h <= 0.
            || x + w > size[0] + 1e-7
            || y + h > size[1] + 1e-7
            || item.px > 512.
        {
            return Err(UNSUPPORTED);
        }
        effects::check_coverage(&mut text_areas, item)?;
        let mut background = None;
        let mut blended = false;
        let [x, y, w, h] = preset::paint_bounds(item);
        for (prior, &[a, b, c, d]) in plan.items[..i].iter().zip(&bounds) {
            if a + c > x + 1e-7 && b + d > y + 1e-7 && a < x + w - 1e-7 && b < y + h - 1e-7 {
                if plane.is_some() && prior.image == plane {
                    // Only the verified bottom plane. Foreground pairs retain all checks.
                    continue;
                }
                if prior.chart.is_some()
                    || item.chart.is_some()
                    || prior.image.is_some()
                    || item.image.is_some()
                {
                    return Err(UNSUPPORTED);
                }
                if i + 1 == plan.items.len()
                    && preset::highlight(item, prior, plan.background.as_ref())
                {
                    if plan.items[..i]
                        .iter()
                        .zip(&bounds)
                        .any(|(layer, &[l, t, w, h])| {
                            (layer.fill.is_some() || layer.shadow.is_some())
                                && (layer.shadow.is_some()
                                    || (l + w > a && a + c > l && t + h > b && b + d > t))
                        })
                    {
                        return Err(UNSUPPORTED);
                    }
                    continue;
                }
                if !prior.text.is_empty()
                    || (!item.text.is_empty()
                        && item.fill.is_none()
                        && (preset::matching_line(prior, &item.ink)
                            || item
                                .runs
                                .iter()
                                .any(|r| preset::matching_line(prior, &r.ink))))
                {
                    return Err(UNSUPPORTED);
                }
                if let Some(color) = prior.fill.as_deref() {
                    if item.text.is_empty() && item.preset.is_some() {
                        continue; // Shape-on-shape overlap does not select a text background.
                    }
                    // Only the mixed trial has proved the single preceding rect,
                    // XML parent frame and all placed rows (including bullets).
                    // The solid-colour readability estimate cannot model a PNG.
                    if mixed && !item.text.is_empty() {
                        continue;
                    }
                    if !item.text.is_empty() && item.fill.is_none() && !preset::covers(prior, item)
                    {
                        return Err(UNSUPPORTED);
                    }
                    // A rotated non-axis-aligned fill does not cover its entire bounding box.
                    if item.fill.is_none()
                        && (prior.angle.unwrap_or(0) % 5_400_000 != 0
                            || a > x
                            || b > y
                            || a + c < x + w
                            || b + d < y + h)
                    {
                        return Err(UNSUPPORTED);
                    }
                    if !item.text.is_empty()
                        && (blended
                            || (preset::translucent(prior) && background.is_some())
                            || preset::blended(prior, plan.background.as_ref(), &item.ink)
                            || item
                                .runs
                                .iter()
                                .any(|r| preset::blended(prior, plan.background.as_ref(), &r.ink)))
                    {
                        return Err(UNSUPPORTED);
                    }
                    blended = preset::translucent(prior);
                    background = Some(color);
                }
            }
        }
        bounds.push([x, y, w, h]);
        let hidden = |ink: &str| {
            item.fill.as_deref().or(background).map_or_else(
                || {
                    plan.background.as_ref().map_or_else(
                        || {
                            // Only the verified PNG plane, never an unknown slide backdrop.
                            !(mixed || (background::TEXT_TRIAL && plane.is_some()))
                                && ink == "FFFFFF"
                        },
                        |bg| bg.may_hide(ink),
                    )
                },
                |rgb| rgb == ink,
            )
        };
        if !item.text.is_empty()
            && (item.text.trim().is_empty()
                || hidden(&item.ink)
                || item.runs.iter().any(|r| hidden(&r.ink))
                || item.text.contains(['\t', '\r'])
                || item.text.split('\n').count() as f64 * 1.25 * item.px > item.rect[3])
        {
            return Err(UNSUPPORTED);
        }
    }
    Ok(Page {
        background: plan.background,
        part: plan.part,
        hidden: plan.hidden,
        items: plan.items,
        size: Some(size),
    })
}

#[cfg(test)]
#[test]
fn repeated_layout_text_limits() {
    let mut many = LabelBudget::default();
    for _ in 0..4096 {
        many.charge(1).unwrap();
    }
    assert_eq!(many.charge(1), Err(LIMIT));
    let mut large = LabelBudget::default();
    for _ in 0..128 {
        large.charge(2048).unwrap();
    }
    assert_eq!(large.charge(1), Err(LIMIT));
}
