//! OPC closure for the office profile. Only project content parts. Auxiliary
//! XML and opaque resources remain addressable, but never become visible nodes.
use super::*;
mod embedded;
mod ppt_charts;
mod slide_frame;
pub(super) use slide_frame::Plots;
mod notes;
mod ppt_metadata;
mod word_aux;
mod word_private;

pub(super) fn xdr(profile: Profile) -> &'static str {
    match profile {
        Profile::Strict => "http://purl.oclc.org/ooxml/drawingml/spreadsheetDrawing",
        Profile::Transitional => {
            "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
        }
    }
}

pub(super) fn prefix(profile: Profile, ns: &str) -> Option<&'static str> {
    match (profile, ns) {
        (
            Profile::Transitional,
            "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
        )
        | (Profile::Strict, "http://purl.oclc.org/ooxml/drawingml/wordprocessingDrawing") => {
            Some("wp")
        }
        (Profile::Transitional, "http://schemas.openxmlformats.org/drawingml/2006/picture")
        | (Profile::Strict, "http://purl.oclc.org/ooxml/drawingml/picture") => Some("pic"),
        (Profile::Transitional, "http://schemas.openxmlformats.org/drawingml/2006/chart")
        | (Profile::Strict, "http://purl.oclc.org/ooxml/drawingml/chart") => Some("c"),
        (Profile::Transitional, "http://schemas.microsoft.com/office/powerpoint/2010/main") => {
            Some("p14")
        }
        _ => None,
    }
}
pub(super) fn element_key(profile: Profile, name: &xml::Name<'_>, sheet: bool) -> Checked<String> {
    if sheet && profile == Profile::Transitional {
        let local = name.local;
        match name.uri.as_deref() {
            Some("http://schemas.microsoft.com/office/spreadsheetml/2009/9/main")
                if matches!(
                    local,
                    "id" | "conditionalFormattings"
                        | "conditionalFormatting"
                        | "cfRule"
                        | "dataBar"
                        | "cfvo"
                        | "borderColor"
                        | "negativeFillColor"
                        | "negativeBorderColor"
                        | "axisColor"
                ) =>
            {
                return Ok(format!("x14:{local}"))
            }
            Some("http://schemas.microsoft.com/office/excel/2006/main") if local == "sqref" => {
                return Ok("xm:sqref".into())
            }
            _ => (),
        }
    }
    key(profile, name)
}
fn marker(id: u64, name: &str, byte: usize) -> Node {
    Node {
        part: id,
        byte,
        name: name.to_owned(),
        attrs: BTreeMap::new(),
        text: String::new(),
        children: vec![],
    }
}
fn at_part(id: u64, stage: Stage) -> impl Fn(Error) -> LoadError {
    move |mut error| {
        if error.part_id == 0 {
            error.part_id = id
        }
        LoadError { stage, error }
    }
}

const EFFECTS: &str = "application/vnd.ms-word.stylesWithEffects+xml";
const EMBED: &str = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
fn auxiliary(part: &xml::Part<'_>, profile: Profile, mime: &str) -> Checked<Node> {
    let sub = mime.strip_prefix(MIME).unwrap_or(mime);
    let effects = mime == EFFECTS;
    if !effects {
        document::auxiliary(part, profile, sub)?;
    }
    let mut starts = part.events().iter().filter_map(|event| match event {
        Event::Start(s) => Some(s),
        _ => None,
    });
    let first = starts.next().ok_or(INVALID)?;
    if effects {
        require(
            first.name.uri.as_deref() == Some(uri(profile, "w")) && first.name.local == "styles",
        )?;
        // The alternate visual-effects vocabulary is retained, never used as
        // an alternate source of run content or visibility.
    }
    if !effects && !sub.starts_with("wordprocessingml.") {
        let known = |ns: &str| {
            Some(ns) == first.name.uri.as_deref()
                || match sub {
                    "extended-properties+xml" => {
                        ns == "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
                    }
                    "application/vnd.openxmlformats-package.core-properties+xml" => matches!(
                        ns,
                        "http://purl.org/dc/elements/1.1/"
                            | "http://purl.org/dc/terms/"
                            | "http://www.w3.org/2001/XMLSchema-instance"
                    ),
                    "presentationml.presProps+xml" => prefix(profile, ns) == Some("p14"),
                    "presentationml.viewProps+xml" => ns == uri(profile, "a"),
                    _ => false,
                }
        };
        for event in part.events() {
            if let Event::Start(s) = event {
                if !s.name.uri.as_deref().is_some_and(known)
                    || s.attributes
                        .iter()
                        .any(|a| a.name.uri.as_deref().is_some_and(|ns| !known(ns)))
                {
                    return Err(Error {
                        byte: s.byte,
                        ..UNSUPPORTED
                    });
                }
            }
        }
    }
    if effects || sub.starts_with("wordprocessingml.") {
        let settings = sub == "wordprocessingml.settings+xml";
        const W14: &str = "http://schemas.microsoft.com/office/word/2010/wordml";
        const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
        const MATH: &str = "http://schemas.openxmlformats.org/officeDocument/2006/math";
        const O: &str = "urn:schemas-microsoft-com:office:office";
        const V: &str = "urn:schemas-microsoft-com:vml";
        let mut allow_w14 = false;
        for (i, event) in part.events().iter().enumerate() {
            let Event::Start(s) = event else { continue };
            let ns = s.name.uri.as_deref();
            let error = Error {
                byte: s.byte,
                ..UNSUPPORTED
            };
            if ns != Some(uri(profile, "w"))
                && !(settings
                    && profile == Profile::Transitional
                    && match ns {
                        Some(MATH) => true,
                        Some(O) => {
                            matches!(s.name.local, "shapedefaults" | "shapelayout" | "idmap")
                        }
                        Some(W14) => {
                            allow_w14 && matches!(s.name.local, "docId" | "defaultImageDpi")
                        }
                        _ => false,
                    })
            {
                return Err(error);
            }
            for a in &s.attributes {
                match a.name.uri.as_deref() {
                    Some(u) if u == uri(profile, "w") => (),
                    Some(MC) if !effects && s.byte == first.byte && a.name.local == "Ignorable" => {
                        require(a.value.split_ascii_whitespace().next().is_some())?;
                        for v in a.value.split_ascii_whitespace() {
                            if part.namespace(i, v) != Some(W14) {
                                return Err(error);
                            }
                            allow_w14 = true;
                        }
                    }
                    Some(MATH) if ns == Some(MATH) => (),
                    Some(W14) if ns == Some(W14) && a.name.local == "val" => (),
                    Some(V) if ns == Some(O) && a.name.local == "ext" => (),
                    None if settings => (),
                    _ => return Err(error),
                }
            }
        }
    }
    if sub == "wordprocessingml.settings+xml" {
        let mut mapped = false;
        for s in starts {
            if s.name.local == "clrSchemeMapping" {
                require(!mapped)?;
                mapped = true;
                for a in &s.attributes {
                    let target = match a.name.local {
                        "bg1" => "light1",
                        "bg2" => "light2",
                        "t1" => "dark1",
                        "t2" => "dark2",
                        "accent1" | "accent2" | "accent3" | "accent4" | "accent5" | "accent6"
                        | "hyperlink" | "followedHyperlink" => a.name.local,
                        _ => return Err(UNSUPPORTED),
                    };
                    if a.name.uri.as_deref() != Some(uri(profile, "w")) || a.value != target {
                        return Err(UNSUPPORTED);
                    }
                }
            }

            if matches!(
                s.name.local,
                "evenAndOddHeaders"
                    | "showHiddenText"
                    | "displayBackgroundShape"
                    | "attachedTemplate"
                    | "mailMerge"
                    | "updateFields"
                    | "doNotUseHTMLParagraphAutoSpacing"
                    | "trackRevisions"
                    | "revisionView"
                    | "showFieldCodes"
                    | "mirrorMargins"
            ) {
                return Err(Error {
                    byte: s.byte,
                    ..UNSUPPORTED
                });
            }
        }
    }
    Ok(marker(part.part_id, first.name.local, first.byte))
}

fn chart_axes(node: &Node, stop: &mut Stop, first: &mut Option<Error>) -> Checked<()> {
    if matches!(node.name.as_str(), "c:axId" | "c:crossAx") {
        let check = node
            .leaf(&node.name, &["val"])
            .and_then(|_| sheets::uint(node.get("val")?).map_err(|_| node.err(Fault::Invalid)));
        if let Err(e) = check {
            if !stop.observe(Stage::Structure, e, "chart-axis") {
                return Err(e);
            }
            first.get_or_insert(e);
        }
    }
    for child in &node.children {
        chart_axes(child, stop, first)?;
    }
    Ok(())
}
fn check_charts(
    doc: &Input,
    files: &Files,
    left: &mut usize,
    stop: &mut Stop,
    plots: &mut Plots,
) -> Checked<()> {
    let mut invalid = None;
    let mut budget = None;
    let mut found = None;
    for (owner, links) in &doc.links {
        for (id, link) in links {
            if !link.kind.ends_with("/chart") {
                continue;
            }
            let slide = doc.root(owner)?;
            if slide.name == "xdr:wsDr" {
                // Sheet anchors are checked separately by charts::bind.
                continue;
            }
            stop.visited(true, || files.get(&link.path).map_or(0, |f| f.id));
            let mut rule = "chart-reference";
            let mut axes = None;
            let result = (|| -> Checked<()> {
                require(slide.name == "p:sld")?;
                let tree = slide.one("p:cSld")?.one("p:spTree")?;
                let mut selected = None;
                for frame in tree.children.iter().filter(|n| n.name == "p:graphicFrame") {
                    let data = frame.one("a:graphic")?.one("a:graphicData")?;
                    if let Some(c) = data.child("c:chart") {
                        order(data, "c:chart")?;
                        c.leaf("c:chart", &["r:id"])?;
                        require(prefix(doc.profile, data.get("uri")?) == Some("c"))?;
                        let key = c.get("r:id")?;
                        doc.resolve(owner, key, "chart")?;
                        if id == key {
                            require(selected.replace(frame).is_none())?;
                        }
                    }
                }
                let frame = selected.ok_or(INVALID)?;
                let chart = doc.root(&link.path)?;
                let plot = chart.one("c:chart")?.one("c:plotArea")?;
                let embedded = if let Some(ext) = chart.child("c:externalData") {
                    let rel = chart.one("c:externalData")?.get("r:id")?;
                    let book = doc
                        .resolve(&link.path, rel, "package")
                        .map_err(|_| ext.err(Fault::Invalid))?;
                    require(doc.single(&link.path, "package")? == book)?;
                    Some((ext, book))
                } else {
                    require(doc.related(&link.path, "package").is_empty())?;
                    None
                };
                chart_axes(plot, stop, &mut axes)?;
                if let Some(e) = axes {
                    return Err(e);
                }
                rule = "chart-workbook";
                if let Some((ext, book)) = embedded {
                    if budget.is_none() {
                        budget = Some(embedded::Shared::new(doc, files)?);
                    }
                    let shared = budget.as_mut().ok_or(INVALID)?;
                    shared
                        .verify(files.get(book).ok_or(INVALID)?, chart, plot, left)
                        .map_err(|e| ext.err(e.kind))?;
                }
                let mut reason = None;
                if embedded.is_some()
                    && doc.profile == Profile::Transitional
                    && detailed_presentation(doc.root(&doc.main)?)
                {
                    rule = "chart-frame";
                    match plots.bind(!doc.related(owner, "image").is_empty(), frame, chart, plot) {
                        Ok(None) => return Ok(()),
                        Ok(detail) => reason = detail,
                        Err(e) if e.kind == Fault::Unsupported => (),
                        Err(e) => return Err(e),
                    }
                }
                let error = plot.err(Fault::Unsupported);
                found.get_or_insert(error);
                let kind = if plot.child("c:barChart").is_some() {
                    "plot-bar"
                } else if plot.child("c:doughnutChart").is_some() {
                    "plot-doughnut"
                } else {
                    "plot-area"
                };
                stop.observe_reason(Stage::Structure, error, kind, reason);
                Ok(())
            })();
            if let Err(e) = result {
                if axes.is_none() && !stop.observe(Stage::Structure, e, rule) {
                    return Err(invalid.unwrap_or(e));
                }
                invalid.get_or_insert(e);
            }
        }
    }
    // An unsigned axis is necessary, not sufficient for chart support.
    if let Some(error) = invalid.or(found) {
        Err(error)
    } else {
        Ok(())
    }
}

// CT_OfficeStyleSheet/extLst. Check only the Office theme-family leaf;
// do not register its namespace globally or enable it in MCE choices.
fn ppt_theme_family(theme: &mut crate::Element<'_, '_>, left: &mut usize) -> Checked<()> {
    let drawing = uri(Profile::Transitional, "a");
    let Some(list) = theme
        .children
        .last()
        .filter(|e| e.start.name.uri.as_deref() == Some(drawing) && e.start.name.local == "extLst")
    else {
        return Ok(());
    };
    let [ext] = list.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    let [family] = ext.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    if ext.start.name.uri.as_deref() != Some(drawing)
        || ext.start.name.local != "ext"
        || family.start.name.uri.as_deref()
            != Some("http://schemas.microsoft.com/office/thememl/2012/main")
        || family.start.name.local != "themeFamily"
        || !list.start.attributes.is_empty()
        || ext.start.attributes.len() != 1
        || attr(ext.start, "uri") != Some("{05A4C25C-085E-4340-85A3-A5531E510DB2}")
        || family.start.attributes.len() != 3
        || !family.children.is_empty()
        || [list, ext, family]
            .iter()
            .any(|e| !e.text.trim_matches([' ', '\t', '\r', '\n']).is_empty())
    {
        return Err(UNSUPPORTED);
    }
    get(family.start, "name")?;
    for key in ["id", "vid"] {
        let value = get(family.start, key)?;
        require(
            value.len() == 38
                && value.bytes().enumerate().all(|(i, b)| match i {
                    0 => b == b'{',
                    37 => b == b'}',
                    9 | 14 | 19 | 24 => b == b'-',
                    _ => b.is_ascii_hexdigit() && !b.is_ascii_lowercase(),
                }),
        )?;
    }
    // Same charge as node(): three elements, four attributes.
    *left = left.checked_sub(7).ok_or(LIMIT)?;
    theme.children.pop();
    Ok(())
}

#[cfg(test)]
pub(super) fn parse(doc: &mut Input, files: &Files) -> Result<(), LoadError> {
    parse_with_charts(
        doc,
        files,
        None,
        &mut Stop::default(),
        None,
        None,
        &mut Plots::default(),
        &BTreeMap::new(),
        BTreeMap::new(),
    )
    .map(|_| ())
}

#[allow(clippy::too_many_arguments)]
pub(super) fn parse_with_charts<'a>(
    doc: &mut Input,
    files: &'a Files,
    mut witness: Option<&mut Value>,
    stop: &mut Stop,
    mut order_notice: Option<&mut Option<Value>>,
    mut plain_slides: Option<&mut BTreeSet<u64>>,
    plots: &mut Plots,
    web: &BTreeMap<String, BTreeSet<String>>,
    mut candidates: BTreeMap<String, xml::Part<'a>>,
) -> Result<Vec<charts::Frame>, LoadError> {
    let mut left = 32768;
    let mut show_background = false;

    // Bind the drawing references first. An oversized chart must stop at
    // the normal XML budget, without concealing which frame referenced it.
    let mut frames = Vec::<charts::Frame>::new();
    let mut ordered: Vec<_> = files.iter().collect();
    ordered.sort_by_key(|(path, _)| {
        doc.related(path, "chart").is_empty()
            || doc
                .types
                .get(*path)
                .is_none_or(|t| t != relationships::DRAWING)
    });
    let mut first = None;
    for (path, entry) in ordered {
        if path == MANIFEST || path.ends_with(".rels") {
            continue;
        }
        stop.visited(false, || entry.id);
        let frame_count = frames.len();
        let result = (|| -> Result<(), LoadError> {
            let ty = &doc.types[path];
            let id = entry.id;
            let opc = at_part(id, Stage::Opc);
            let structure = at_part(id, Stage::Structure);
            if matches!(ty.as_str(), relationships::NOTES | relationships::VML) {
                // The pair is validated below in its owning worksheet context.
                doc.roots.insert(path.clone(), marker(id, ty, 0));
                return Ok(());
            }
            if !path.ends_with(".xml") {
                match ty.as_str() {
                    "image/png" | "image/jpeg" if doc.picture(path) => {}
                    EMBED => {
                        // Only check_charts may inspect a single internal workbook layer.
                        require(entry.bytes.starts_with(b"PK\x03\x04")).map_err(opc)?;
                    }
                    _ => binary_part(ty, &entry.bytes).map_err(opc)?,
                }
                doc.roots.insert(path.clone(), marker(id, ty, 0));
                return Ok(());
            }
            let role = expected(ty);
            let style = role == Ok("w:styles") || ty == EFFECTS;
            let mut part = candidates
                .remove(path)
                .map(Ok)
                .unwrap_or_else(|| document::parse_limited(entry, if style { 12000 } else { 4096 }))
                .inspect_err(|e| {
                    if e.kind == Fault::Limit && role == Ok("c:chartSpace") && !frames.is_empty() {
                        stop.set("S06", "chart-xml-limit", path, id, None);
                    }
                })
                .map_err(at_part(id, Stage::Xml))?;
            if doc.trial_safe {
                doc.trial_safe = guard::inspect(&part, ty);
            }
            if doc.profile == Profile::Transitional {
                if let Some(aux) = word_aux::read(ty, &mut part, &mut left, &mut show_background)? {
                    doc.roots.insert(path.clone(), aux);
                    return Ok(());
                }
            }
            let office_mce = matches!(
                role,
                Ok("w:document" | "w:hdr" | "w:ftr" | "x:worksheet" | "xdr:wsDr" | "p:sld")
            );
            if role == Ok("w:styles")
                || ty == EFFECTS
                || matches!(
                    ty.strip_prefix(MIME),
                    Some(
                        "wordprocessingml.numbering+xml"
                            | "wordprocessingml.fontTable+xml"
                            | "wordprocessingml.webSettings+xml"
                    )
                )
            {
                crate::mce::unused_ignorable(
                    &mut part,
                    &[
                        "http://schemas.microsoft.com/office/word/2010/wordml",
                        "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing",
                    ],
                )
                .map_err(at_part(id, Stage::Mce))?;
            }
            let n = if word_private::validate(ty, &mut part, doc.profile, &mut left)
                .map_err(&structure)?
            {
                marker(id, ty, 0)
            } else if let Ok(root) = role {
                // A28-9. Do not mistake nodes made adjacent by MCE processing
                // for adjacent properties in the unmodified paragraph.
                if root == "p:sld" {
                    if let Some(ids) = plain_slides.as_deref_mut() {
                        const MC: &str =
                            "http://schemas.openxmlformats.org/markup-compatibility/2006";
                        if !part.events().iter().any(|e| {
                            matches!(e, Event::Start(s)
                            if s.name.uri.as_deref() == Some(MC)
                            || s.attributes.iter().any(|a| a.name.uri.as_deref() == Some(MC)))
                        }) {
                            ids.insert(id);
                        }
                    }
                }
                let mut selected = if office_mce {
                    crate::mce::office(&mut part, doc.profile, |ns| {
                        prefix(doc.profile, ns).is_some()
                            || (root == "xdr:wsDr" && ns == xdr(doc.profile))
                    })
                } else {
                    crate::mce::select(&part, &[])
                }
                .map_err(at_part(id, Stage::Mce))?;
                // The selected sheet still has to pass normal namespace checks.
                // Identify the first unsupported name without exporting its URI.
                if root == "x:worksheet" && frames.iter().any(|f| f.owns(path)) {
                    let mut pending = vec![&selected];
                    while let Some(element) = pending.pop() {
                        let start = element.start;
                        if element_key(doc.profile, &start.name, true).is_err()
                            || start
                                .attributes
                                .iter()
                                .any(|a| key(doc.profile, &a.name).is_err())
                        {
                            stop.set("U07", "extension-namespace", path, id, None);
                            return Err(structure(Error {
                                byte: start.byte,
                                ..UNSUPPORTED
                            }));
                        }
                        pending.extend(element.children.iter().rev());
                    }
                }
                let ppt_theme = root == "a:theme"
                    && doc.profile == Profile::Transitional
                    && expected(&doc.types[&doc.main]) == Ok("p:presentation");
                if ppt_theme {
                    ppt_theme_family(&mut selected, &mut left).map_err(&structure)?;
                }
                if doc.profile == Profile::Transitional
                    && matches!(
                        root,
                        "p:presentation" | "p:sld" | "p:sldMaster" | "p:sldLayout"
                    )
                    && expected(&doc.types[&doc.main]) == Ok("p:presentation")
                {
                    if let Some(ids) = web.get(path) {
                        require(
                            root == "p:sld"
                                && plain_slides.as_deref().is_some_and(|set| set.contains(&id)),
                        )
                        .map_err(&structure)?;
                        ppt_metadata::disable_web(&mut selected, ids, &mut left)
                            .map_err(&structure)?;
                    }
                    ppt_metadata::project(&mut selected, &mut left).map_err(&structure)?;
                }
                let mut n =
                    selected_node(doc.profile, id, selected, &mut left, root == "x:worksheet")
                        .map_err(&structure)?;
                if path == &doc.main && root == "p:presentation" && n.name == root {
                    if let Some(out) = order_notice.take() {
                        *out = repair_list_order(&mut n, &part);
                    }
                }
                if root == "a:theme" {
                    if n.child("a:objectDefaults").is_some()
                        || n.child("a:extraClrSchemeLst").is_some()
                        || n.child("a:themeElements")
                            .and_then(|e| e.child("a:clrScheme"))
                            .is_some_and(|p| {
                                p.children.iter().any(|c| c.child("a:sysClr").is_some())
                            })
                    {
                        if doc.profile != Profile::Transitional {
                            return Err(structure(UNSUPPORTED));
                        }
                        // CT_StyleMatrix uses the same inert transforms and line joins.
                        theme::check(
                            &n,
                            ppt_theme || expected(&doc.types[&doc.main]) == Ok("w:document"),
                        )
                        .map_err(at_part(id, Stage::Xsd))?;
                    } else {
                        let checked =
                            crate::mce::select(&part, &[]).map_err(at_part(id, Stage::Mce))?;
                        crate::structure::selected(id, checked, doc.profile, Role::Theme)
                            .map_err(at_part(id, Stage::Xsd))?;
                    }
                }
                if n.name != root {
                    return Err(at(Stage::Structure)(n.err(Fault::Invalid)));
                }
                if matches!(root, "p:notes" | "p:notesMaster") {
                    deck::private_part(&n).map_err(&structure)?;
                    // Keep the XML and relationships in the original package.
                    // Store only the root's provenance in the projection input.
                    marker(id, root, n.byte)
                } else {
                    n
                }
            } else {
                auxiliary(&part, doc.profile, ty).map_err(&structure)?
            };
            if n.name == "xdr:wsDr" && !doc.related(path, "chart").is_empty() {
                charts::bind(doc, files, path, &n, &mut frames).map_err(structure)?;
                if let Some(out) = witness.as_deref_mut() {
                    *out = json!(frames
                        .iter()
                        .map(charts::Frame::witness)
                        .collect::<Vec<_>>());
                }
            }
            doc.roots.insert(path.clone(), n);
            Ok(())
        })();
        if let Err(e) = result {
            // No dependent validation with incomplete roots or half-bound frames.
            let recover = stop.observe(e.stage, e.error, "part");
            if !recover || frames.len() != frame_count {
                return Err(first.unwrap_or(e));
            }
            first.get_or_insert(e);
        }
    }
    if let Some(e) = first {
        return Err(e);
    }
    if show_background {
        // The main part can precede or follow settings in the package.
        let root = doc.root(&doc.main).map_err(at(Stage::Structure))?;
        if let Some(bg) = root.child("w:background") {
            return Err(at(Stage::Structure)(bg.err(Fault::Unsupported)));
        }
    }
    notes::validate(doc, files, &mut left)?;
    check_charts(doc, files, &mut left, stop, plots).map_err(at(Stage::Structure))?;
    Ok(frames)
}

#[cfg(test)]
mod tests;
