//! P1/X1/D1. OPC graph first, then whole-document validation and placement.
use super::*;
/// Compressed package size for section rendering (independent of legacy load).
pub const MAX_INPUT: usize = 16 << 20;
pub(super) const MAX_XML: usize = 2 << 20;
use crate::schema::uri;
mod book;
mod charts;
mod compat;
mod deck;
pub(super) mod diagnostics;
#[cfg(not(target_arch = "wasm32"))]
pub use diagnostics::collect_diagnostics;
mod background;
mod extended;
mod guard;
mod media;
mod placements;
mod sheets;
mod slides;
mod story;
mod theme;
mod word;

struct Input {
    trial_safe: bool,
    profile: Profile,
    main: String,
    roots: BTreeMap<String, Node>,
    links: BTreeMap<String, BTreeMap<String, Link>>,
    types: BTreeMap<String, String>,
}
impl Input {
    // A JPEG thumbnail stays opaque unless it is also referenced as a picture.
    fn picture(&self, path: &str) -> bool {
        self.types[path] == "image/png"
            || self
                .links
                .values()
                .flat_map(|links| links.values())
                .any(|link| link.path == path && link.kind.ends_with("/image"))
    }
    fn image(&self, owner: &str, id: &str) -> Checked<u64> {
        let path = self.resolve(owner, id, "image")?;
        let n = self.root(path)?;
        require(matches!(n.name.as_str(), "image/png" | "image/jpeg"))?;
        Ok(n.part)
    }
    fn root(&self, path: &str) -> Checked<&Node> {
        self.roots.get(path).ok_or(INVALID)
    }
    fn related<'a>(&'a self, owner: &str, kind: &str) -> Vec<(&'a str, &'a str)> {
        let ty = format!("{}/{kind}", uri(self.profile, "r"));
        self.links
            .get(owner)
            .into_iter()
            .flatten()
            .filter(|(_, l)| l.kind == ty)
            .map(|(id, l)| (id.as_str(), l.path.as_str()))
            .collect()
    }
    fn resolve<'a>(&'a self, owner: &str, id: &str, kind: &str) -> Checked<&'a str> {
        self.related(owner, kind)
            .into_iter()
            .find(|(k, _)| *k == id)
            .map(|(_, path)| path)
            .ok_or(INVALID)
    }
    fn single<'a>(&'a self, owner: &str, kind: &str) -> Checked<&'a str> {
        match self.related(owner, kind).as_slice() {
            [(_, p)] => Ok(*p),
            _ => Err(INVALID),
        }
    }
}
// E2: a projection pattern is narrower than the XML Schema.
enum Mismatch {
    Pattern,
    MissingRequired,
    Type,
}
#[derive(Debug)]
struct Node {
    name: String,
    attrs: BTreeMap<String, (String, usize)>,
    children: Vec<Node>,
    text: String,
    part: u64,
    byte: usize,
}
impl Node {
    // CT_Worksheet ends in optional extLst; never discard that subtree when
    // consuming the verified relationship immediately before it.
    fn before_extensions(&self) -> Option<usize> {
        let len = self.children.len();
        let last = self.children.last()?;
        len.checked_sub(if last.name == "x:extLst" { 2 } else { 1 })
    }
    fn origin(&self, key: &str) -> (u64, usize, bool) {
        match self.attrs.get(key) {
            Some((_, at)) => (self.part, *at, true),
            None => (self.part, self.byte, false),
        }
    }
    fn attr(&self, key: &str) -> Option<&str> {
        self.attrs.get(key).map(|(s, _)| s.as_str())
    }
    fn get(&self, key: &str) -> Checked<&str> {
        self.attr(key)
            .ok_or_else(|| self.mismatch(Mismatch::MissingRequired))
    }
    fn child(&self, name: &str) -> Option<&Node> {
        self.children.iter().find(|n| n.name == name)
    }
    fn one(&self, name: &str) -> Checked<&Node> {
        let mut iter = self.children.iter().filter(|n| n.name == name);
        let n = iter.next().ok_or(self.err(Fault::Invalid))?;
        require(iter.next().is_none())?;
        Ok(n)
    }
    fn check(&self, name: &str, attrs: &[&str]) -> Checked<()> {
        if self.name != name || !self.text.trim_matches([' ', '\t', '\r', '\n']).is_empty() {
            return Err(self.err(Fault::Invalid));
        }
        if self.attrs.keys().any(|a| !attrs.contains(&a.as_str())) {
            return Err(self.mismatch(Mismatch::Pattern));
        }
        Ok(())
    }
    fn leaf(&self, name: &str, attrs: &[&str]) -> Checked<()> {
        self.check(name, attrs)?;
        require(self.children.is_empty())
    }
    fn mismatch(&self, cause: Mismatch) -> Error {
        self.err(match cause {
            Mismatch::Pattern => Fault::Unsupported,
            Mismatch::MissingRequired | Mismatch::Type => Fault::Invalid,
        })
    }
    fn err(&self, kind: Fault) -> Error {
        Error {
            kind,
            part_id: self.part,
            byte: self.byte,
        }
    }
}
#[derive(Debug, PartialEq)]
struct Page {
    background: Option<deck::Background>,
    size: Option<[f64; 2]>,
    part: u64,
    hidden: bool,
    items: Vec<Item>,
}
#[derive(Debug, PartialEq)]
struct TextRun {
    end: usize, // Unicode scalar position, excluding soft breaks
    px: f64,
    bold: bool,
    italic: bool,
    ink: String,
    underline: &'static str,
}

#[derive(Debug, Default, PartialEq)]
struct Item {
    cell_border: Option<(String, u32)>,
    runs: Vec<TextRun>,
    conditional: Option<Value>,
    preset: Option<deck::Preset>,
    underline: Option<&'static str>,
    underlines: Vec<(usize, &'static str)>,
    chart: Option<Vec<Value>>,
    chart_anchor: Option<charts::Anchor>,
    flow: Option<story::Flow>,
    word_cell: Option<Value>,
    hanging: f64,
    rotation: u8,
    auto_border: bool,
    medium_top: bool,
    diagonal: u8,
    stripe: Option<String>,
    excel: Option<(bool, bool)>,
    indent: Option<(f64, bool, bool)>,
    insets: Option<[f64; 4]>,
    anchor: u8,
    shadow: Option<(f64, f64, f64, String, f64)>,
    align: u8,
    italic: bool,
    border: bool,
    image: Option<u64>,
    row_span: u32,
    line: f64,
    text: String,
    rect: [f64; 4],
    px: f64,
    bold: bool,
    fill: Option<String>,
    ink: String,
    row: u32,
    col: u32,
    span: u32,
    turn: u8,
    angle: Option<i32>,
    sources: Vec<u64>,
    origin: BTreeMap<String, (u64, usize, bool)>,
}

fn key(profile: Profile, name: &xml::Name<'_>) -> Checked<String> {
    let Some(ns) = name.uri.as_deref() else {
        return Ok(name.local.into());
    };
    let prefix = if ns == "http://www.w3.org/XML/1998/namespace" {
        "xml"
    } else {
        if ns == extended::xdr(profile) {
            return Ok(format!("xdr:{}", name.local));
        }
        if let Some(prefix) = extended::prefix(profile, ns) {
            return Ok(format!("{prefix}:{}", name.local));
        }
        ["w", "x", "p", "a", "r"]
            .into_iter()
            .find(|k| uri(profile, k) == ns)
            .ok_or(UNSUPPORTED)?
    };
    Ok(format!("{prefix}:{}", name.local))
}
fn node(profile: Profile, part: u64, e: crate::Element<'_, '_>, left: &mut usize) -> Checked<Node> {
    selected_node(profile, part, e, left, false)
}

// Extension names are confined to Transitional worksheet elements. Attributes
// still use the normal vocabulary; the book parser checks exact ancestry.
fn selected_node(
    profile: Profile,
    part: u64,
    e: crate::Element<'_, '_>,
    left: &mut usize,
    sheet: bool,
) -> Checked<Node> {
    *left = left
        .checked_sub(1 + e.start.attributes.len())
        .ok_or(LIMIT)?;
    Ok(Node {
        name: extended::element_key(profile, &e.start.name, sheet)?,
        part,
        byte: e.start.byte,
        text: e.text,
        attrs: e
            .start
            .attributes
            .iter()
            .map(|a| Ok((key(profile, &a.name)?, (a.value.clone(), a.byte))))
            .collect::<Checked<_>>()?,
        children: e
            .children
            .into_iter()
            .map(|c| selected_node(profile, part, c, left, sheet))
            .collect::<Checked<_>>()?,
    })
}

// Bare terms are required by the projection only. On a mismatch, check
// schema minima independently of order: an unknown child can precede a
// required element, and an omitted optional projection term can mask one.
fn order(n: &Node, pattern: &str) -> Checked<()> {
    let mismatch = |at: &Node| {
        let mut previous = "";
        let mut minimum = 0;
        for term in pattern.split_ascii_whitespace() {
            // ! marks a mandatory XSD element. Repetition expresses a
            // minimum greater than one (e.g. CT_GradientStopList).
            if let Some(tag) = term.strip_prefix('!') {
                let tag = tag.trim_end_matches('+');
                minimum = if previous == tag { minimum + 1 } else { 1 };
                previous = tag;
                if n.children
                    .iter()
                    .filter(|c| c.name == tag)
                    .nth(minimum - 1)
                    .is_none()
                {
                    return n.mismatch(Mismatch::MissingRequired);
                }
            }
            // ^ marks a mandatory choice with only some branches supported.
            // An empty parent proves absence; a different branch does not.
            if term.starts_with('^') && n.children.is_empty() {
                return n.mismatch(Mismatch::MissingRequired);
            }
        }
        at.mismatch(Mismatch::Pattern)
    };
    let mut iter = n.children.iter().peekable();
    for token in pattern.split_ascii_whitespace() {
        let tag = token
            .trim_start_matches(['!', '^'])
            .trim_end_matches(['?', '*', '+']);
        let mut matched = false;
        while let Some(c) = iter.peek() {
            if !tag.split('|').any(|s| s == c.name) {
                break;
            }
            iter.next();
            matched = true;
            if !token.ends_with(['*', '+']) {
                break;
            }
        }
        if !matched && !token.ends_with(['?', '*']) {
            return Err(mismatch(iter.peek().copied().unwrap_or(n)));
        }
    }
    if let Some(c) = iter.next() {
        return Err(mismatch(c));
    }
    Ok(())
}

fn expected(mime: &str) -> Checked<&'static str> {
    Ok(match mime.strip_prefix(MIME).ok_or(UNSUPPORTED)? {
        "wordprocessingml.document.main+xml" => "w:document",
        "wordprocessingml.header+xml" => "w:hdr",
        "wordprocessingml.footer+xml" => "w:ftr",
        "spreadsheetml.styles+xml" => "x:styleSheet",
        "spreadsheetml.sharedStrings+xml" => "x:sst",
        "drawing+xml" => "xdr:wsDr",
        "drawingml.chart+xml" => "c:chartSpace",
        "wordprocessingml.comments+xml" => "w:comments",
        "wordprocessingml.styles+xml" => "w:styles",
        "spreadsheetml.sheet.main+xml" => "x:workbook",
        "spreadsheetml.worksheet+xml" => "x:worksheet",
        "presentationml.presentation.main+xml" => "p:presentation",
        "presentationml.slide+xml" => "p:sld",
        "presentationml.notesSlide+xml" => "p:notes",
        "presentationml.notesMaster+xml" => "p:notesMaster",
        "presentationml.slideLayout+xml" => "p:sldLayout",
        "presentationml.slideMaster+xml" => "p:sldMaster",
        "theme+xml" => "a:theme",
        _ => return Err(UNSUPPORTED),
    })
}

// Outer Result means the complete document was validated; placement has
// a separate outcome even when its finite display policy stops the request.
type Projection = Checked<Vec<Page>>;
pub struct Book {
    gaps: BTreeMap<u64, Fault>,
    pictures: BTreeMap<u64, Vec<u8>>,
    trial: Option<Value>,
    compatibility: Option<Value>,
    model: Input,
    files: Files,
    kind: &'static str,
    pages: Projection,
}
fn at(stage: Stage) -> impl Fn(Error) -> LoadError {
    move |error| LoadError { stage, error }
}
pub fn read(bytes: &[u8]) -> Result<Book, LoadError> {
    read_with(bytes, Mode::Strict)
}
/// Synthetic compatibility evaluation only. The normal entry never invokes a rule.
pub fn read_trial(bytes: &[u8]) -> Result<Book, LoadError> {
    read_with(bytes, Mode::Trial)
}
// Independent approval record and withdrawal criteria: docs/rebuild/a2.md.
const DRAWING_IDS_APPROVED: bool = true;

const MASTER_OVERRIDE_APPROVED: bool = true;
const NOTES_ORDER_APPROVED: bool = true;
const LINE_PROFILE_APPROVED: bool = true;
const LINE_PROFILE: &str = "P-LINE-PROFILE-01/1.0";
const BAR_AXIS_APPROVED: bool = true;
const DUP_PPR_APPROVED: bool = true;
const BULLET_SIZE_APPROVED: bool = true;
const CHEVRON_INSET_APPROVED: bool = true;
const CHEVRON_INSET: &str = "P-CHEVRON-INSET-01/1.0";

fn detailed_presentation(root: &Node) -> bool {
    root.child("p:defaultTextStyle").is_some() || root.attr("saveSubsetFonts").is_some()
}

// CT_Presentation (Part 1 §19.2.1.26). Only swap the two whole lists, never
// entries. Keep each node's original byte position for all downstream checks.
fn repair_list_order(root: &mut Node, part: &xml::Part<'_>) -> Option<Value> {
    let [first, slides, notes, ..] = root.children.as_slice() else {
        return None;
    };
    if first.name != "p:sldMasterIdLst"
        || slides.name != "p:sldIdLst"
        || notes.name != "p:notesMasterIdLst"
        || root.children[3..]
            .iter()
            .any(|n| matches!(n.name.as_str(), "p:sldIdLst" | "p:notesMasterIdLst"))
    {
        return None;
    }
    const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
    if part.events().iter().any(|e| matches!(e, Event::Start(s)
        if s.name.uri.as_deref() == Some(MC) || s.attributes.iter().any(|a| a.name.uri.as_deref() == Some(MC)))) {
        return None;
    }
    // Require the ordinary validator to have stopped at this inversion.
    let err = if detailed_presentation(root) {
        deck::validate(root)
    } else {
        slides::presentation_root(root)
    }
    .err()?;
    if err.byte != notes.byte || !matches!(err.kind, Fault::Unsupported | Fault::Invalid) {
        return None;
    }
    let detail = json!({
        "rule":"P-NOTES-ORDER-01/1.0",
        "original":{"stage":"Structure","status":err.kind.code(),"part":root.part,"byte":err.byte},
        "changes":[slides.byte,notes.byte],
        "notice":"スライド一覧とノートマスター一覧の配置順を閲覧時だけ補正しました。スライド順と原本は変更していません"
    });
    root.children.swap(1, 2);
    Some(detail)
}

/// Opt-in rules only. The ordinary reader remains strict.
pub fn read_compatible(bytes: &[u8]) -> Result<Book, LoadError> {
    read_with(
        bytes,
        if DRAWING_IDS_APPROVED
            || MASTER_OVERRIDE_APPROVED
            || NOTES_ORDER_APPROVED
            || LINE_PROFILE_APPROVED
            || BAR_AXIS_APPROVED
            || DUP_PPR_APPROVED
            || BULLET_SIZE_APPROVED
            || CHEVRON_INSET_APPROVED
        {
            Mode::Compatible
        } else {
            Mode::Strict
        },
    )
}

/// Browser opt-in for PPTX only. Never enters the Word ID recovery path.
pub fn read_pptx_compatible(bytes: &[u8]) -> Result<Book, LoadError> {
    read_with(bytes, Mode::PptxCompatible)
}

pub fn read_display(bytes: &[u8]) -> Result<Book, LoadError> {
    read_with(bytes, Mode::Display)
}
enum Mode {
    Display,
    Strict,
    Trial,
    Compatible,
    PptxCompatible,
}

fn read_with(bytes: &[u8], mode: Mode) -> Result<Book, LoadError> {
    read_record(
        bytes,
        mode,
        &mut Default::default(),
        &mut Stop::default(),
        None,
    )
}

/// Synthetic observations only. No original bytes, paths, or display items.
pub fn image_report(bytes: &[u8]) -> Value {
    let mut images = media::support::Trace::default();
    let result = read_record(bytes, Mode::Strict, &mut images, &mut Stop::default(), None);
    let status = match result {
        Ok(_) => "strict",
        Err(e) => e.error.kind.code(),
    };
    images.report(status)
}

pub fn image_table() -> Value {
    media::support::table()
}

/// Same entry path, with an input-local, redacted first-stop witness.
#[cfg(not(target_arch = "wasm32"))]
pub fn diagnose(bytes: &[u8], compatible: bool) -> (Result<Book, LoadError>, Value) {
    let mut stop = Stop::default();
    let result = read_record(
        bytes,
        if compatible {
            Mode::Compatible
        } else {
            Mode::Strict
        },
        &mut Default::default(),
        &mut stop,
        None,
    );
    (result, stop.report())
}

/// Independent, host-only A14 observations from the same checked package.
#[cfg(not(target_arch = "wasm32"))]
pub fn excel_diagnostics(bytes: &[u8], compatible: bool) -> (Result<Book, LoadError>, Value) {
    diagnostics(bytes, compatible, "x:workbook")
}

/// A18-2: inspect layout placeholders even when projection fails later.
#[cfg(not(target_arch = "wasm32"))]
pub fn pptx_diagnostics(bytes: &[u8], compatible: bool) -> (Result<Book, LoadError>, Value) {
    diagnostics(bytes, compatible, "p:presentation")
}

#[cfg(not(target_arch = "wasm32"))]
pub fn chart_diagnostics(bytes: &[u8]) -> (Result<Book, LoadError>, Value) {
    diagnostics(bytes, false, "xdr:wsDr")
}

#[cfg(not(target_arch = "wasm32"))]
fn diagnostics(bytes: &[u8], compatible: bool, expected: &str) -> (Result<Book, LoadError>, Value) {
    let mut output = Value::Null;
    let mode = if compatible {
        Mode::Compatible
    } else {
        Mode::Strict
    };
    let result = read_record(
        bytes,
        mode,
        &mut Default::default(),
        &mut Stop::default(),
        Some((expected, &mut output)),
    );
    (result, output)
}

fn read_record(
    bytes: &[u8],
    mode: Mode,
    trace: &mut media::support::Trace,
    stop: &mut Stop,
    mut _diagnostic: Option<(&str, &mut Value)>,
) -> Result<Book, LoadError> {
    let try_ids =
        matches!(mode, Mode::Trial) || (DRAWING_IDS_APPROVED && matches!(mode, Mode::Compatible));
    trace.display = matches!(mode, Mode::Display);
    let mut files = unpack_record(
        bytes,
        Budget {
            extended: true,
            entries: 512,
            input: MAX_INPUT,
            part: MAX_XML,
            total: 24 << 20,
            ..archive::EXPANDED
        },
        stop,
        ZipScope::Detail,
    )
    .map_err(at(Stage::Zip))?;
    let mut offsets = Vec::new();
    let allow_pptx = matches!(mode, Mode::Compatible | Mode::PptxCompatible);
    let allow_master = MASTER_OVERRIDE_APPROVED && allow_pptx;
    let graph =
        relationships::parse_graph_record(&files, true, stop, allow_master.then_some(&mut offsets))
            .map_err(at(Stage::Opc))?;
    #[cfg(not(target_arch = "wasm32"))]
    if !offsets.is_empty() {
        stop.warn("P-MASTER-OVERRIDE-01/1.0");
    }
    let web = graph.disabled_web;
    let jpeg_aliases = graph.jpeg_aliases;
    let mut doc = Input {
        trial_safe: try_ids && graph.profile == Profile::Transitional,
        profile: graph.profile,
        main: graph.main,
        roots: BTreeMap::new(),
        links: graph.links,
        types: graph.types,
    };
    if matches!(mode, Mode::PptxCompatible)
        && doc
            .types
            .get(&doc.main)
            .and_then(|mime| expected(mime).ok())
            != Some("p:presentation")
    {
        return Err(at(Stage::Structure)(UNSUPPORTED));
    }
    // Budget every distinct display part before any pixel plane is allocated.
    let mut pixels = media::DocumentPixels::default();
    let mut streaming = background::Reservation::default();
    for (path, entry) in &files {
        if path == MANIFEST || !doc.picture(path) {
            continue;
        }
        let (w, h) = streaming
            .reserve(&doc, &doc.types[path], entry.id, &entry.bytes, allow_pptx)
            .map_err(|err| {
                at(Stage::Structure)(Error {
                    part_id: entry.id,
                    ..err
                })
            })?;
        if pixels.add(w, h).is_err() {
            return Err(at(Stage::Opc)(Error {
                part_id: entry.id,
                ..LIMIT
            }));
        }
    }
    let witness = match _diagnostic.as_mut() {
        Some(("xdr:wsDr", out)) => Some(&mut **out),
        _ => None,
    };
    let mut order_notice = None;
    let mut plain_slides = BTreeSet::new();
    let allow_ppr = DUP_PPR_APPROVED && allow_pptx && doc.profile == Profile::Transitional;
    let allow_bullet = BULLET_SIZE_APPROVED && allow_pptx && doc.profile == Profile::Transitional;
    let allow_inset = CHEVRON_INSET_APPROVED && allow_pptx && doc.profile == Profile::Transitional;
    let allow_order = NOTES_ORDER_APPROVED && allow_pptx && doc.profile == Profile::Transitional;
    let mut plots = extended::Plots::new(
        BAR_AXIS_APPROVED && allow_pptx && doc.profile == Profile::Transitional,
        LINE_PROFILE_APPROVED && allow_pptx && doc.profile == Profile::Transitional,
    );
    let candidates = streaming
        .preflight(&doc, &files)
        .map_err(at(Stage::Structure))?;
    let frames = extended::parse_with_charts(
        &mut doc,
        &files,
        witness,
        stop,
        allow_order.then_some(&mut order_notice),
        (allow_ppr || allow_bullet || allow_inset).then_some(&mut plain_slides),
        &mut plots,
        &web,
        candidates,
    );
    #[cfg(not(target_arch = "wasm32"))]
    {
        if order_notice.is_some() {
            stop.warn("P-NOTES-ORDER-01/1.0");
        }
        if plots.axis_notice().is_some() {
            stop.warn("P-BAR-AXIS-01/1.0");
        }
        if frames.is_err() {
            stop.dependencies(&doc, &files);
        }
    }
    let frames = frames?;
    streaming
        .owners(&doc, &files)
        .map_err(at(Stage::Structure))?;
    let web_notice = (!web.is_empty()).then(|| {
        const RULE: &str = "P-WEB-OFF-01/1.0";
        #[cfg(not(target_arch = "wasm32"))]
        stop.warn(RULE);
        json!({"rule":RULE,"original":{"stage":"Opc","status":"forbidden","a0":"S04"},
               "notice":"外部Webリンクを無効化しました。原本は変更していません"})
    });
    let paragraph_notice = allow_ppr
        .then(|| deck::paragraph::repair(&mut doc, &plain_slides))
        .flatten();
    #[cfg(not(target_arch = "wasm32"))]
    if paragraph_notice.is_some() {
        stop.warn(deck::paragraph::RULE);
    }
    let bullet_notice = allow_bullet
        .then(|| deck::spacing::repair(&mut doc, &plain_slides))
        .flatten();
    #[cfg(not(target_arch = "wasm32"))]
    if bullet_notice.is_some() {
        stop.warn(deck::spacing::RULE);
    }
    let mut layers = charts::project(&mut doc, frames).map_err(at(Stage::Structure))?;
    if !layers.is_empty() && !pixels.is_empty() {
        return Err(at(Stage::Structure)(UNSUPPORTED));
    }
    if !pixels.is_empty() && expected(&doc.types[&doc.main]) != Ok("w:document") {
        drawing_references(&doc).map_err(at(Stage::Structure))?;
        if doc.profile == Profile::Transitional
            && expected(&doc.types[&doc.main]) == Ok("p:presentation")
            && detailed_presentation(doc.root(&doc.main).map_err(at(Stage::Structure))?)
        {
            // Rich slides place pictures in spTree order. Do not route a codec
            // failure to the partial-frame renderer in this profile.
            trace.display = false;
            deck::check_picture_owners(&doc, &files, &streaming).map_err(at(Stage::Structure))?;
        } else if trace.display {
            layers = placements::extract(&mut doc).map_err(at(Stage::Structure))?;
        } else {
            let result = checked_pictures(&Err(UNSUPPORTED), &files, &doc, None, trace);
            if result.as_ref().err().is_none_or(|e| {
                matches!(
                    e.error.kind,
                    Fault::UnsupportedCmykJpeg | Fault::UnsupportedPng16
                )
            }) {
                trace.placement = Some("unsupported");
            }
            result?;
            // Image support alone cannot imply placement support.
            return Err(at(Stage::Structure)(UNSUPPORTED));
        }
    }
    let main = doc.root(&doc.main).map_err(at(Stage::Structure))?;
    if main.name == "p:presentation" {
        deck::note_reference(&doc, main).map_err(at(Stage::Structure))?;
    }
    #[cfg(not(target_arch = "wasm32"))]
    if let Some((_, out)) = _diagnostic.filter(|(expected, _)| main.name == *expected) {
        *out = match main.name.as_str() {
            "x:workbook" => book::diagnostics::inspect(&doc, main),
            "p:presentation" => deck::diagnostics::inspect(&doc),
            _ => Value::Null,
        };
    }
    let mut inset_changes = Vec::new();
    let mut trial = None;
    let (kind, pages) = match main.name.as_str() {
        "p:presentation" => (
            "pptx",
            if detailed_presentation(main) {
                if doc.profile == Profile::Transitional {
                    deck::read(
                        &doc,
                        stop,
                        &mut plots,
                        allow_inset.then_some(&mut inset_changes),
                        &plain_slides,
                        &streaming,
                    )
                } else {
                    Err(UNSUPPORTED)
                }
            } else {
                slides::read(&doc)
            },
        ),
        "x:workbook" => (
            "excel",
            if doc.related(&doc.main, "styles").is_empty()
                && doc.related(&doc.main, "sharedStrings").is_empty()
                && !(doc.profile == Profile::Transitional && sheets::needs_grid(&doc))
            {
                sheets::read(&doc)
            } else if doc.profile == Profile::Transitional {
                book::read_record(&doc, stop, &mut layers)
            } else {
                Err(UNSUPPORTED)
            },
        ),
        "w:document" => (
            "word",
            if !doc.related(&doc.main, "styles").is_empty()
                && !doc.related(&doc.main, "settings").is_empty()
            {
                if try_ids && doc.trial_safe {
                    compat::project(&doc, &files).map(|(pages, detail)| {
                        trial = detail;
                        pages
                    })
                } else {
                    story::read(&doc)
                }
            } else if ["header", "footer", "image"]
                .iter()
                .any(|key| !doc.related(&doc.main, key).is_empty())
            {
                Err(UNSUPPORTED)
            } else {
                word::read(&doc)
            },
        ),
        _ => return Err(at(Stage::Structure)(INVALID)),
    };
    let mut pages = pages.map_err(at(Stage::Structure))?;
    require(plots.is_empty()).map_err(at(Stage::Structure))?;
    placements::attach(layers, &mut pages).map_err(at(Stage::Structure))?;
    if !pixels.is_empty() {
        trace.placement = Some("inline");
    }
    let originals = streaming
        .project(&pages, &mut files, &doc)
        .map_err(at(Stage::Structure))?;
    let stream_notice = originals.keys().map(|k| files[k].id).min().map(|id| {
        const RULE: &str = "P-PNG-STREAM-01/1.0";
        #[cfg(not(target_arch = "wasm32"))]
        stop.warn(RULE);
        json!({"rule":RULE,"original":{"stage":"Structure","status":"limit","part":id},
            "notice":"背景PNGを行単位で読み込み、表示用に縦横を半分に縮小しました。"})
    });
    let pictures = checked_pictures(&pages, &files, &doc, trial.as_ref(), trace)?;
    for (path, bytes) in originals {
        files.get_mut(&path).expect("reserved part").bytes = bytes;
    }
    let pages = pages.and_then(|pages| {
        // Accepted trials have already passed validate under the original ID diagnostic.
        if trial.is_none() {
            validate(kind, &pages, &files, &doc)?;
        }
        Ok(pages)
    });
    // Native projection is a candidate. Reader checks the actual glyph masks
    // before exposing a corrected label or its notice.
    let inset_notice = (pages.is_ok() && !inset_changes.is_empty()).then(|| {
        #[cfg(not(target_arch = "wasm32"))]
        stop.warn(CHEVRON_INSET);
        json!({
            "rule":CHEVRON_INSET,
            "original":{"stage":"Layout","status":"unsupported"},
            "changes":inset_changes,
            "notice":"山形の切り欠きにかかる番号付きラベルの左右余白を閲覧時だけ広げました。原本は変更していません"
        })
    });
    // Only after complete JPEG validation, including entropy and exact EOI.
    let jpeg_notice=(!jpeg_aliases.is_empty() && pages.is_ok()).then(||json!({
        "rule":"P-JPG-MIME-01/1.0",
        "original":{"stage":"Opc","status":"invalid","part":files[MANIFEST].id,"a0":"U03","rule":"jpg-mime"},
        "changes":jpeg_aliases,
        "notice":"画像の型指定 image/jpg を検査し、閲覧時だけ JPEG として扱いました。原本は変更していません"
    }));
    if !jpeg_aliases.is_empty() && pages.is_err() {
        return Err(at(Stage::Opc)(INVALID));
    }
    let line_notice = plots.line_notice();
    #[cfg(not(target_arch = "wasm32"))]
    if line_notice.is_some() {
        stop.warn(LINE_PROFILE);
    }
    let mut compatibility = (!offsets.is_empty()).then(|| json!({
        "rule":"P-MASTER-OVERRIDE-01/1.0",
        "original":{"stage":"Opc","status":"invalid","part":files[MANIFEST].id,"a0":"U03","rule":"override-without-part"},
        "changes":offsets,
        "notice":"実体も参照もないスライドマスターの型宣言を閲覧時だけ除外しました。原本は変更していません"
    }));
    for detail in order_notice
        .into_iter()
        .chain(plots.axis_notice())
        .chain(paragraph_notice)
        .chain(bullet_notice)
        .chain(inset_notice)
        .chain(web_notice)
        .chain(jpeg_notice)
        .chain(line_notice)
        .chain(stream_notice)
    {
        if let Some(first) = &mut compatibility {
            first["notice"] = json!(format!(
                "{}。{}",
                first["notice"].as_str().unwrap(),
                detail["notice"].as_str().unwrap()
            ));
            if let Some(more) = first["additional"].as_array_mut() {
                more.push(detail);
            } else {
                first["additional"] = json!([detail]);
            }
        } else {
            compatibility = Some(detail);
        }
    }
    if matches!(mode, Mode::Compatible) {
        if let Some(t) = trial.take() {
            let mut detail = t.details;
            // A picture-only conflict does not qualify for this rule.
            if !detail["changes"]
                .as_array()
                .is_some_and(|rows| rows.iter().any(|d| d["kind"] == "docPr"))
            {
                return Err(at(Stage::Structure)(t.original));
            }
            detail["rule"] = json!("W-DRAW-ID-01/1.0");
            detail["notice"] =
                json!("描画番号の重複を閲覧中だけ調整しました。原本は変更していません");
            detail["original"] = json!({"stage":"Structure","status":t.original.kind.code(),"part":t.original.part_id,"byte":t.original.byte});
            compatibility = Some(detail);
        }
    }
    Ok(Book {
        gaps: std::mem::take(&mut trace.gaps),
        pictures,
        compatibility,
        trial: trial.map(|t| t.details),
        files,
        kind,
        pages,
        model: doc,
    })
}

// Part 1 §§15.2.14, 18.3.1.36, 20.5, 19.3. The graph has already
// verified owner and destination types. Bind each non-Word relationship
// to its own selected XML part before reporting an image verdict.
fn drawing_references(doc: &Input) -> Checked<()> {
    // Only selected, namespace-resolved chains can supply a reference.
    // In particular, an arbitrary blip in an extension cannot bind a part.
    for owner in doc.links.keys() {
        for kind in ["drawing", "image"] {
            let links = doc.related(owner, kind);
            if links.is_empty() {
                continue;
            }
            let root = doc.root(owner)?;
            let mut pending = vec![root];
            let mut seen = BTreeSet::new();
            if kind == "image"
                && root.name == "p:sld"
                && doc.profile == Profile::Transitional
                && detailed_presentation(doc.root(&doc.main)?)
            {
                if let Some(id) = deck::background_reference(root)? {
                    doc.resolve(owner, id, "image")?;
                    seen.insert(id);
                }
            }
            while let Some(parent) = pending.pop() {
                for child in &parent.children {
                    let key = match (parent.name.as_str(), child.name.as_str()) {
                        ("x:worksheet", "x:drawing") if kind == "drawing" => "r:id",
                        ("p:blipFill" | "xdr:blipFill", "a:blip") if kind == "image" => "r:embed",
                        ("p:sld", "p:cSld")
                        | ("p:cSld", "p:spTree")
                        | ("p:spTree" | "p:grpSp", "p:grpSp" | "p:pic")
                        | ("p:pic", "p:blipFill")
                        | (
                            "xdr:wsDr",
                            "xdr:absoluteAnchor" | "xdr:oneCellAnchor" | "xdr:twoCellAnchor",
                        )
                        | (
                            "xdr:absoluteAnchor" | "xdr:oneCellAnchor" | "xdr:twoCellAnchor"
                            | "xdr:grpSp",
                            "xdr:grpSp" | "xdr:pic",
                        )
                        | ("xdr:pic", "xdr:blipFill") => {
                            pending.push(child);
                            continue;
                        }
                        _ => continue,
                    };
                    require(child.attrs.keys().filter(|k| k.starts_with("r:")).count() == 1)?;
                    let id = child.get(key)?;
                    doc.resolve(owner, id, kind)?;
                    seen.insert(id);
                }
            }
            // An unused relationship is outside our placement subset. An
            // explicit reference in the wrong XML context is malformed.
            if links.iter().any(|(id, _)| !seen.contains(id)) {
                let attr = if kind == "drawing" { "r:id" } else { "r:embed" };
                let mut rest = vec![root];
                while let Some(node) = rest.pop() {
                    if node.attr(attr).is_some_and(|id| {
                        !seen.contains(id) && links.iter().any(|(key, _)| *key == id)
                    }) {
                        return Err(INVALID);
                    }
                    rest.extend(&node.children);
                }
                return Err(UNSUPPORTED);
            }
        }
    }
    Ok(())
}

// A later image failure cancels a trial with the original strict diagnostic.
fn checked_pictures(
    pages: &Projection,
    files: &Files,
    doc: &Input,
    trial: Option<&compat::Trial>,
    trace: &mut media::support::Trace,
) -> Result<BTreeMap<u64, Vec<u8>>, LoadError> {
    prepare_pictures(pages, files, doc, trace)
        .map_err(|error| at(Stage::Structure)(trial.map_or(error, |t| t.original)))
}

fn prepare_pictures(
    pages: &Projection,
    files: &Files,
    doc: &Input,
    trace: &mut media::support::Trace,
) -> Checked<BTreeMap<u64, Vec<u8>>> {
    // Count each placement on every page before allocating any pixel plane.
    // Preserve original package bytes for provenance and normalize only the wire data.
    let mut pictures = BTreeMap::new();
    if let Ok(pages) = pages {
        for page in pages {
            let mut budget = media::Screen::default();
            for id in page.items.iter().filter_map(|i| i.image) {
                let (path, entry) = files.iter().find(|(_, f)| f.id == id).ok_or(INVALID)?;
                if !doc.picture(path) {
                    return Err(INVALID);
                }
                let (w, h) = media::bounds(&doc.types[path], &entry.bytes)?;
                budget.add(entry.bytes.len(), w, h)?;
            }
        }
    }
    let mut unavailable = None;
    // A layout stop does not relax validation of unused or invisible images.
    for (path, entry) in files {
        if doc
            .types
            .get(path)
            .is_some_and(|ty| matches!(ty.as_str(), "image/png" | "image/jpeg"))
            && doc.picture(path)
        {
            use media::support::Decision;
            let id = entry.id;
            match media::support::classify(&doc.types[path], &entry.bytes, id, trace)
                .map_err(|e| Error { part_id: id, ..e })?
            {
                Decision::Drawable(bytes) => {
                    pictures.insert(id, bytes);
                }
                Decision::VerifiedUnsupported(kind) => {
                    if trace.display
                        && pages.as_ref().is_ok_and(|ps| {
                            ps.iter()
                                .any(|p| !p.hidden && p.items.iter().any(|i| i.image == Some(id)))
                        })
                    {
                        trace.gaps.insert(id, kind);
                        continue;
                    }
                    // A later bad member always takes precedence over a codec gap.
                    unavailable.get_or_insert(Error {
                        part_id: id,
                        kind,
                        ..INVALID
                    });
                }
            }
        }
    }
    if let Ok(pages) = pages {
        for page in pages {
            let total: usize = page
                .items
                .iter()
                .filter_map(|item| item.image)
                .filter_map(|id| pictures.get(&id).map(Vec::len))
                .sum();
            if total > media::BYTES {
                return Err(LIMIT);
            }
        }
    }
    if let Some(err) = unavailable {
        return Err(err);
    }
    Ok(pictures)
}

fn validate(kind: &str, pages: &[Page], files: &Files, doc: &Input) -> Checked<()> {
    let sizes: BTreeMap<_, _> = files.values().map(|e| (e.id, e.bytes.len())).collect();
    let mut count = 0;
    let mut total = 0;
    let mut lines = 0;
    for p in pages {
        require(!p.hidden || p.items.is_empty())?;
        let rich = p.size.is_some();
        let [width, height] = p.size.unwrap_or([960., 720.]);
        if !(24.0..=4096.0).contains(&width)
            || !(24.0..=4096.0).contains(&height)
            || width * height > 8388608.
        {
            return Err(LIMIT);
        }
        if let Some(bg) = &p.background {
            require(
                rich && kind == "pptx"
                    && !p.hidden
                    && (1..=2).contains(&bg.colors.len())
                    && bg
                        .origin
                        .values()
                        .all(|(id, at, _)| sizes.get(id).is_some_and(|len| at < len)),
            )?;
        }
        if rich && kind == "word" {
            story::check_page(&p.items, height)?;
        }
        let mut shadows = 0;
        let mut shadow_area = 0.;

        for item in &p.items {
            require(
                (!item.sources.is_empty() && (rich || item.sources.first() == Some(&p.part)))
                    && item.sources.iter().all(|id| sizes.contains_key(id))
                    && item
                        .origin
                        .values()
                        .all(|(id, at, _)| sizes.get(id).is_some_and(|len| at < len)),
            )?;
            if rich {
                require(item.origin.get("element").is_some_and(|(id, _, explicit)| {
                    *explicit && item.sources.first() == Some(id)
                }))?;
            }
            if let Some(id) = item.image {
                let (path, _) = files.iter().find(|(_, f)| f.id == id).ok_or(INVALID)?;
                require(
                    (rich || kind != "word")
                        && item.text.is_empty()
                        && item.sources.contains(&id)
                        && doc.picture(path),
                )?;
            }
            // The section wire adds one LF at a verified soft break. Charge
            // its byte and line to the document-wide limits before emitting it.
            let soft = usize::from(item.preset.as_ref().is_some_and(|p| p.split.is_some()));
            if let Some(series) = item.chart.as_ref().filter(|_| kind == "pptx") {
                // Reserve all plot labels and primitives, even for a small ring.
                count += 96;
                total += series
                    .iter()
                    .filter_map(Value::as_str)
                    .map(str::len)
                    .sum::<usize>();
            }
            if !item.runs.is_empty() {
                // A break inside a run can create one extra SVG span.
                count += item.runs.len() + soft;
            }
            total += item.text.len() + soft;
            count += 1;
            let n = usize::from(!item.text.is_empty()) + item.text.matches('\n').count() + soft;
            lines += n;
            if count > 4096 || total > 256 << 10 || lines > 4096 {
                return Err(LIMIT);
            }
            let [x, y, w, h] = item.rect;
            require(item.flow.is_some() == (rich && kind == "word"))?;
            let vertical_bound = item.flow.map_or(height, |flow| flow.vertical_bound(height));
            require(item.excel.is_some() == (rich && kind == "excel"))?;
            if let Some((px, _, _)) = item.indent {
                require(
                    (1.0..=512.).contains(&px)
                        && item.excel.is_some()
                        && item.align == 0
                        && item.rotation == 0,
                )?;
            }
            if let Some((_, true)) = item.excel {
                require(item.text.is_empty())?;
            }
            require(item.insets.is_some() == (rich && kind == "pptx"))?;
            if let Some([l, t, r, b]) = item.insets {
                require(
                    (item.turn == 0 || item.angle.is_some()) && !item.border && item.line == 0.,
                )?;
                if item.anchor > 2
                    || ![l, t, r, b].iter().all(|v| (0.0..=4096.0).contains(v))
                    || (!item.text.is_empty()
                        && (w <= l + r || h - t - b + 1e-7 < item.px * 1.25 * n as f64))
                {
                    return Err(UNSUPPORTED);
                }
            }
            if let Some((dx, dy, radius, color, opacity)) = &item.shadow {
                require(
                    item.insets.is_some()
                        && (item.fill.is_some() || deck::text_shadow(item))
                        && color.len() == 6
                        && color
                            .bytes()
                            .all(|b| b.is_ascii_digit() || (b'A'..=b'F').contains(&b))
                        && (0.0..=1.0).contains(opacity),
                )?;
                shadows += 1;
                shadow_area += item.shadow_area(*dx, *dy, *radius)?;
                if !(dx.abs() <= 256. && dy.abs() <= 256. && (0.0..=64.).contains(radius))
                    || shadows > 64
                    || shadow_area > 16777216.
                {
                    return Err(LIMIT);
                }
            }
            let (cx, cy) = (x + w / 2., y + h / 2.);
            let (a, b) = if item.angle.is_some() {
                let [_, _, bw, bh] = item.slide_bounds();
                (bw / 2., bh / 2.)
            } else if item.turn % 2 == 1 {
                (h / 2., w / 2.)
            } else {
                (w / 2., h / 2.)
            };
            if !(w > 0.
                && h > 0.
                && cx >= a
                && cy >= b
                && cx + a <= width + 1e-7
                && cy + b <= vertical_bound + 1e-7
                && item.px > 0.
                && item.px <= h
                && (item.text.is_empty() || w > 4.)
                && (rich || n <= 1 || kind == "word" && h >= (n * 24) as f64 && item.px <= 24.))
                || item.text.contains('\r')
            {
                return Err(UNSUPPORTED);
            }
        }
    }
    Ok(())
}
use serde_json::{json, Value};
impl Item {
    fn wire(&self, rich: bool, book: Option<&Book>) -> Value {
        let mut v = json!({"text":self.text,"rect":self.rect,"px":self.px,"bold":self.bold,"fill":self.fill,"ink":self.ink,
            "row":self.row,"col":self.col,"span":self.span,"turn":self.turn});
        if let Some(preset) = &self.preset {
            if self.origin.contains_key("chevronInset") {
                v["chevronInset"] = json!(true);
            }
            v["preset"] = if book.is_some() {
                if let Some(at) = preset.split {
                    let mut text = self.text.clone();
                    text.insert(at, '\n');
                    v["text"] = json!(text);
                }
                preset.section()
            } else {
                preset.wire()
            };
        }
        if let Some(chart) = &self.chart {
            v["chart"] = json!(chart);
        }
        if rich {
            if let Some(flow) = self.flow {
                if self.hanging > 0. {
                    v["hanging"] = json!(self.hanging);
                }
                if let Some(cell) = &self.word_cell {
                    v["wordCell"] = cell.clone();
                }
                v["flow"] = flow.wire();
                v["paging"] = flow.paging_wire();
            }
            if let Some((wrap, missing)) = self.excel {
                if let Some(cf) = &self.conditional {
                    v["conditional"] = cf.clone();
                }
                if let Some(font) = self.indent {
                    v["indent"] = json!(font);
                }
                if self.rotation != 0 {
                    v["rotation"] = json!(self.rotation);
                }
                if self.medium_top {
                    v["mediumTop"] = json!(true);
                }
                if self.auto_border {
                    v["autoBorder"] = json!(true);
                }
                if self.diagonal != 0 {
                    v["diagonal"] = json!(self.diagonal);
                }
                if let Some(rgb) = &self.stripe {
                    v["stripe"] = json!(rgb);
                }
                v["wrap"] = json!(wrap);
                v["missing"] = json!(missing);
            }
            if let Some(insets) = self.insets {
                if let Some(angle) = self.angle {
                    v["angle"] = json!(angle);
                }
                if !self.runs.is_empty() {
                    // Preserve the section depth bound, just as for underlines.
                    let values = self
                        .runs
                        .iter()
                        .flat_map(|run| {
                            [
                                json!(run.end),
                                json!(run.px),
                                json!(run.bold),
                                json!(run.italic),
                                json!(run.ink),
                                json!(run.underline),
                            ]
                        })
                        .collect();
                    v["runs"] = Value::Array(values);
                }
                if let Some(u) = self.underline {
                    v["underline"] = json!(u);
                }
                if !self.underlines.is_empty() {
                    // Flat pairs preserve the section JSON depth bound.
                    let values = self
                        .underlines
                        .iter()
                        .flat_map(|(end, u)| [json!(end), json!(u)])
                        .collect();
                    v["underlines"] = Value::Array(values);
                }
                if let Some((rgb, emu)) = &self.cell_border {
                    v["cellBorder"] = json!(rgb);
                    if *emu != 9525 {
                        v["cellBorderEmu"] = json!(emu);
                    }
                }
                v["insets"] = json!(insets);
                v["anchor"] = json!(self.anchor);
                v["shadow"] = json!(self.shadow);
            }
            v["align"] = json!(self.align);
            v["line"] = json!(self.line);
            v["italic"] = json!(self.italic);
            v["border"] = json!(self.border);
            v["rowSpan"] = json!(self.row_span);
            v["image"] = json!(self.image);
        }
        if let (Some(id), Some(book)) = (self.image, book) {
            v["image"] = if let Some(reason) = book.gaps.get(&id) {
                json!(reason.code())
            } else {
                json!(media::encode(&book.pictures[&id]))
            };
        }
        v
    }
}
impl Book {
    pub fn parts(&self) -> impl Iterator<Item = (&str, u64, &[u8])> {
        self.files
            .iter()
            .map(|(path, e)| (path.as_str(), e.id, e.bytes.as_slice()))
    }
    pub fn compatibility(&self) -> Option<&Value> {
        self.compatibility.as_ref()
    }
    pub fn is_trial(&self) -> bool {
        self.trial.is_some()
    }
    pub fn section(&self, position: u32) -> Value {
        let pages = match &self.pages {
            Ok(pages) => pages,
            Err(stop) => return json!({"layout":format!("{:?}",stop.kind).to_ascii_lowercase()}),
        };
        match position.checked_sub(1).and_then(|i| pages.get(i as usize)) {
            Some(p) if p.hidden => json!({"meaning":"suppressed"}),
            Some(p) => {
                let items: Vec<_> = p
                    .items
                    .iter()
                    .map(|i| i.wire(p.size.is_some(), Some(self)))
                    .collect();
                let mut v = json!({"kind":self.kind,"position":position,"items":items});
                // The document-level notice also appears on untouched pages.
                // Bind the markers and explicit background to this page only.
                let labels: Vec<_> = p
                    .items
                    .iter()
                    .enumerate()
                    .filter_map(|(i, item)| item.origin.contains_key("chevronInset").then_some(i))
                    .collect();
                if !labels.is_empty() {
                    v["chevronLabels"] = json!(labels);
                }
                if let Some(bg) = &p.background {
                    if bg.colors != ["FFFFFF"] || !labels.is_empty() {
                        v["background"] = json!(bg.colors);
                    }
                }
                if let Some(size) = p.size {
                    v["size"] = json!(size)
                }
                if let Some(detail) = self.compatibility() {
                    v["compatibility"] = detail.clone();
                }
                if let Some(detail) = &self.trial {
                    v["trial"] = json!({"rule":detail["rule"],"count":detail["changes"].as_array().map(Vec::len)});
                }
                v
            }
            None => json!({"meaning":"invalid-reference"}),
        }
    }
    pub fn profile(&self) -> Profile {
        self.model.profile
    }
    #[cfg(not(target_arch = "wasm32"))]
    pub fn report(&self) -> Value {
        let parts: BTreeMap<_, _> = self
            .model
            .roots
            .iter()
            .map(|(path, n)| {
                (
                    n.part.to_string(),
                    json!([n.name, n.byte, self.model.types[path]]),
                )
            })
            .collect();
        let mut links = Vec::new();
        for (owner, rels) in &self.model.links {
            let id = self.model.roots.get(owner).map_or(0, |n| n.part);
            for (key, link) in rels {
                links.push(json!([
                    id,
                    key,
                    link.kind,
                    self.model.roots[&link.path].part
                ]));
            }
        }
        let model = json!({"profile":format!("{:?}",self.profile()),"parts":parts,"links":links,"main":self.model.roots[&self.model.main].part});
        let projection = match &self.pages {
            Ok(pages) => pages,
            Err(stop) => {
                if let Some(detail) = self.compatibility() {
                    return json!({"kind":self.kind,"pages":[],"load":"compatible","compatibility":detail,"model":model,"stage":"Layout","status":stop.kind.code()});
                }
                return json!({"kind":self.kind,"pages":[],"load":"strict","model":model,"stage":"Layout","status":format!("{:?}",stop.kind).to_ascii_lowercase()});
            }
        };
        let pages = projection
            .iter()
            .map(|p| {
                let items = p
                    .items
                    .iter()
                    .map(|i| {
                        let mut item = i.wire(p.size.is_some(), None);
                        item["sources"] = json!(i.sources);
                        item["origin"] = json!(i.origin);
                        if i.angle.is_some() {
                            let (corners, bounds) = i.rotation_geometry();
                            item["corners"] = json!(corners);
                            item["bounds"] = json!(bounds);
                        }
                        item
                    })
                    .collect::<Vec<_>>();
                let mut page = json!({"part":p.part,"hidden":p.hidden,"items":items,"size":p.size});
                if let Some(bg) = &p.background {
                    page["background"] = json!(bg.colors);
                    page["backgroundOrigin"] = json!(bg.origin);
                }
                page
            })
            .collect::<Vec<_>>();
        if let Some(detail) = self.compatibility() {
            json!({"kind":self.kind,"pages":pages,"status":"compatible","model":model,"load":"compatible","compatibility":detail})
        } else if let Some(detail) = &self.trial {
            json!({"kind":self.kind,"pages":pages,"status":"trial","model":model,"load":"trial","trial":detail})
        } else {
            json!({"kind":self.kind,"pages":pages,"status":"strict","model":model,"load":"strict"})
        }
    }
}

#[cfg(test)]
mod image_tests {
    use super::*;

    #[test]
    fn ct_254_late_failure_wins() {
        let mut files = Files::new();
        let mut doc = Input {
            trial_safe: false,
            profile: Profile::Transitional,
            main: "word/document.xml".into(),
            roots: BTreeMap::new(),
            links: BTreeMap::new(),
            types: BTreeMap::new(),
        };
        for (index, depth) in [png::BitDepth::Sixteen, png::BitDepth::Eight]
            .into_iter()
            .enumerate()
        {
            let mut bytes = Vec::new();
            let mut enc = png::Encoder::new(&mut bytes, 1, 1);
            enc.set_color(png::ColorType::Grayscale);
            enc.set_depth(depth);
            let mut writer = enc.write_header().unwrap();
            writer.write_image_data(&[0, 0][..2 - index]).unwrap();
            writer.finish().unwrap();
            let key = format!("image{index}.png");
            doc.types.insert(key.clone(), "image/png".into());
            files.insert(
                key,
                Entry {
                    id: index as u64 + 1,
                    bytes,
                },
            );
        }
        let check = |files: &Files| {
            prepare_pictures(&Err(UNSUPPORTED), files, &doc, &mut Default::default()).unwrap_err()
        };
        assert_eq!(check(&files).kind, Fault::UnsupportedPng16);
        let data = &mut files.get_mut("image1.png").unwrap().bytes;
        data.truncate(data.len() - 12);
        assert_eq!(
            check(&files),
            Error {
                part_id: 2,
                ..INVALID
            }
        );
    }

    #[test]
    fn ct_255_bind_to_drawing_owner() {
        let profile = Profile::Transitional;
        let r = uri(profile, "r");
        let owner = "draw.xml".to_string();
        let image = Link {
            kind: format!("{r}/image"),
            path: "tile.png".into(),
        };
        let mut doc = Input {
            trial_safe: false,
            profile,
            main: "book.xml".into(),
            roots: BTreeMap::new(),
            links: BTreeMap::from([(owner.clone(), BTreeMap::from([("i".into(), image)]))]),
            types: BTreeMap::from([(owner.clone(), relationships::DRAWING.into())]),
        };
        let mut check = |body: &str| {
            let xml = format!(
                r#"<wsDr xmlns="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="{}" xmlns:r="{r}">{body}</wsDr>"#,
                uri(profile, "a")
            );
            let files = Files::from([(
                owner.clone(),
                Entry {
                    id: 1,
                    bytes: xml.into_bytes(),
                },
            )]);
            extended::parse(&mut doc, &files).map_err(|e| e.error)?;
            drawing_references(&doc)
        };
        let blip = r#"<a:blip r:embed="i"/>"#;
        let anchor =
            format!("<absoluteAnchor><pic><blipFill>{blip}</blipFill></pic></absoluteAnchor>");
        assert!(check(&anchor).is_ok());
        assert_eq!(check(""), Err(UNSUPPORTED));
        assert_eq!(check(blip), Err(INVALID));
        assert_eq!(check(&format!("<extLst>{anchor}</extLst>")), Err(INVALID));
        assert_eq!(check(&anchor.replace("blipFill", "other")), Err(INVALID));
    }
}
