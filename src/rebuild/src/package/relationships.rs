//! R2 早期群。ISO/IEC 29500-2 の部品型・所有者別関係と Part 1 §9.3。
//! 関係表自体も全件検査し、ZIP に孤立した部品や閉路を残さない。
use super::*;

pub(super) struct Graph {
    pub(super) disabled_web: BTreeMap<String, BTreeSet<String>>,
    pub(super) jpeg_aliases: Vec<u64>,
    pub(super) links: BTreeMap<String, BTreeMap<String, Link>>,
    pub(super) types: BTreeMap<String, String>,
    pub(super) profile: Profile,
    pub(super) main: String,
}

const REL_TYPE: &str = "application/vnd.openxmlformats-package.relationships+xml";
const CORE: &str = "application/vnd.openxmlformats-package.core-properties+xml";
const EFFECTS: &str = "application/vnd.ms-word.stylesWithEffects+xml";
const XML: &str = "application/xml";
const JPEG: &str = "image/jpeg";
const PRINTER: &str =
    "application/vnd.openxmlformats-officedocument.presentationml.printerSettings";

// Part 2:2021 §§6.2.3, 7.2.3.2.1. Validate the declaration even if no
// member will consume it. Never use a media type as a dispatch instruction.
fn media_type(value: &str) -> Checked<()> {
    fn name(s: &str) -> bool {
        (1..=127).contains(&s.len())
            && s.as_bytes()[0].is_ascii_alphanumeric()
            && s.bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"!#$&^_.+-".contains(&b))
    }
    fn token(b: u8) -> bool {
        b.is_ascii_graphic() && !br#"()<>@,;:\"/[]?="#.contains(&b)
    }
    let end = value.find(';').unwrap_or(value.len());
    let base = &value[..end];
    let (kind, subtype) = base.split_once('/').ok_or(INVALID)?;
    require(name(kind) && name(subtype))?;
    let mut rest = &value[end..];
    if rest.is_empty() {
        return Ok(());
    }
    // OPC-defined media types have no parameters (§6.2.3).
    require(
        !base
            .to_ascii_lowercase()
            .starts_with("application/vnd.openxmlformats-package."),
    )?;
    let mut keys = BTreeSet::new();
    while !rest.is_empty() {
        rest = rest
            .strip_prefix(';')
            .ok_or(INVALID)?
            .trim_start_matches([' ', '\t']);
        let (key, tail) = rest.split_once('=').ok_or(INVALID)?;
        require(
            !key.is_empty() && key.bytes().all(token) && keys.insert(key.to_ascii_lowercase()),
        )?;
        if let Some(quoted) = tail.strip_prefix('"') {
            let mut bytes = quoted.bytes();
            loop {
                match bytes.next().ok_or(INVALID)? {
                    b'"' => break,
                    b'\\' => require(matches!(bytes.next(), Some(32..=126)))?,
                    32..=126 => (),
                    _ => return Err(INVALID),
                }
            }
            rest = &quoted[quoted.len() - bytes.len()..];
        } else {
            let len = tail.bytes().take_while(|&b| token(b)).count();
            require(len > 0)?;
            rest = &tail[len..];
        }
    }
    Ok(())
}

// The archive reader accepts ASCII part names. A suffix is taken only from
// the final segment, and ASCII case is insignificant (§7.2.3.5).
fn extension(path: &str) -> Checked<String> {
    let file = path.rsplit('/').next().ok_or(INVALID)?;
    Ok(file.rsplit_once('.').ok_or(INVALID)?.1.to_ascii_lowercase())
}

fn check_default(ext: &str, mime: &str, multi: bool) -> Checked<()> {
    match ext {
        "rels" => require(mime == REL_TYPE),
        "xml" => require(mime == XML),
        "jpeg" => require(mime == JPEG),
        "jpg" if multi => require(mime == JPEG),
        "bin" => require(mime == PRINTER),
        "png" if multi => require(mime == PNG),
        "xlsx" if multi => require(mime == EMBEDDED),
        "vml" if multi => require(mime == VML),
        _ => Err(UNSUPPORTED),
    }
}

#[cfg(test)]
fn content_types(files: &Files, multi: bool) -> Checked<BTreeMap<String, String>> {
    content_types_record(files, multi, &mut Stop::default(), None)
}
// A16-1: only conventional numbered slide master names and their exact MIME.
fn master_declaration(path: &str, mime: &str) -> bool {
    mime == MASTER
        && path
            .strip_prefix("ppt/slideMasters/slideMaster")
            .and_then(|s| s.strip_suffix(".xml"))
            .is_some_and(|n| {
                !n.is_empty() && !n.starts_with('0') && n.bytes().all(|b| b.is_ascii_digit())
            })
}

pub(super) fn content_types_record(
    files: &Files,
    multi: bool,
    stop: &mut Stop,
    changes: Option<&mut Vec<usize>>,
) -> Checked<BTreeMap<String, String>> {
    content_types_policy(files, multi, stop, changes, false)
}

fn content_types_policy(
    files: &Files,
    multi: bool,
    stop: &mut Stop,
    mut changes: Option<&mut Vec<usize>>,
    allow_jpg: bool,
) -> Checked<BTreeMap<String, String>> {
    let part = metadata(files.get(MANIFEST).ok_or(INVALID)?)?;
    let mut tags = Tags::root(&part, TYPES, "Types")?;
    // Inventory all physical members, including orphans and overridden parts.
    let mut names = BTreeSet::new();
    let mut present = BTreeSet::new();
    for path in files.keys().filter(|p| *p != MANIFEST) {
        require(names.insert(path.to_ascii_lowercase()))?;
        present.insert(extension(path)?);
    }
    let mut defaults = BTreeMap::new();
    let mut overrides = BTreeMap::new();
    while let Some(name) = tags.peek()? {
        match name {
            "Default" => {
                let row = tags.empty(name, &["Extension", "ContentType"])?;
                let ext = get(row, "Extension")?.to_ascii_lowercase();
                let mime = get(row, "ContentType")?;
                require(
                    !ext.is_empty()
                        && ext
                            .bytes()
                            .all(|b| b.is_ascii_alphanumeric() || b"!$&'()*+,-:;=@_~".contains(&b)),
                )?;
                media_type(mime)?;
                require(defaults.insert(ext, mime).is_none())?;
            }
            "Override" => {
                let row = tags.empty(name, &["PartName", "ContentType"])?;
                let path = get(row, "PartName")?.strip_prefix('/').ok_or(INVALID)?;
                let key = path.to_ascii_lowercase();
                if !names.contains(&key) {
                    if let Some(offsets) = changes.as_mut().filter(|_| {
                        attr(row, "ContentType").is_some_and(|mime| master_declaration(path, mime))
                    }) {
                        // Provisional only. Keep the name in the uniqueness check.
                        offsets.push(row.byte);
                    } else {
                        stop.set(
                            "U03",
                            "override-without-part",
                            MANIFEST,
                            files[MANIFEST].id,
                            None,
                        );
                        return Err(INVALID);
                    }
                }
                let mime = get(row, "ContentType")?;
                media_type(mime)?;
                require(overrides.insert(key, mime).is_none())?;
            }
            _ => return Err(UNSUPPORTED),
        }
    }
    tags.end()?;

    // The original stream remains in Files. Only absent extensions bypass
    // the capability check, never declaration syntax or uniqueness.
    for (ext, mime) in &defaults {
        if present.contains(ext) {
            // A28-25. Provisional only: validate all effective types, package
            // profile, owners and image bytes before committing a notice.
            if allow_jpg && ext == "jpg" && *mime == "image/jpg" {
                continue;
            }
            check_default(ext, mime, multi)?;
        }
    }
    let mut types = BTreeMap::new();
    for path in files.keys().filter(|p| *p != MANIFEST) {
        let ext = extension(path)?;
        let mime = *overrides
            .get(&path.to_ascii_lowercase())
            .or_else(|| defaults.get(&ext))
            .ok_or(INVALID)?;
        // XML 部品の正確な MIME は下で所有者・関係型と一緒に検査。
        if allow_jpg && ext == "jpg" && defaults.get("jpg") == Some(&"image/jpg") {
            require(!overrides.contains_key(&path.to_ascii_lowercase()))?;
        } else if ext == "xml" {
            require(mime == XML || mime.ends_with("+xml") && mime != REL_TYPE)?;
        } else {
            check_default(&ext, mime, multi)?;
        }
        types.insert(path.clone(), mime.to_owned());
    }
    Ok(types)
}

macro_rules! office {
    ($suffix:literal) => {
        concat!("application/vnd.openxmlformats-officedocument.", $suffix)
    };
}

const PNG: &str = "image/png";
const EMBEDDED: &str = office!("spreadsheetml.sheet");
const HDR: &str = office!("wordprocessingml.header+xml");
const FTR: &str = office!("wordprocessingml.footer+xml");
pub(super) const DRAWING: &str = office!("drawing+xml");
const CHART: &str = office!("drawingml.chart+xml");
const WORD: &str = office!("wordprocessingml.document.main+xml");
const EXCEL: &str = office!("spreadsheetml.sheet.main+xml");
const PPT: &str = office!("presentationml.presentation.main+xml");
pub(super) const VML: &str = office!("vmlDrawing");
pub(super) const NOTES: &str = office!("spreadsheetml.comments+xml");
const SHEET: &str = office!("spreadsheetml.worksheet+xml");
const SLIDE: &str = office!("presentationml.slide+xml");
const LAYOUT: &str = office!("presentationml.slideLayout+xml");
const MASTER: &str = office!("presentationml.slideMaster+xml");
const NOTE: &str = office!("presentationml.notesSlide+xml");
const NOTE_MASTER: &str = office!("presentationml.notesMaster+xml");

// 所有元の MIME、関係型 URI、宛先の MIME を同時に照合。
// 受理範囲外の関係を「未使用」として落とさない。
fn check_edge(owner: &str, uri: &str, dest: &str, ns: &str) -> Checked<()> {
    match uri {
        "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" => {
            return require(owner.is_empty() && dest == CORE)
        }
        "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail" => {
            return require(owner.is_empty() && dest == JPEG)
        }
        "http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects" => {
            return require(ns == TRANS && owner == WORD && dest == EFFECTS)
        }
        _ => (),
    }
    let (space, name) = uri.rsplit_once('/').ok_or(INVALID)?;
    require(space == ns)?;
    let (source, expected) = match name {
        "officeDocument" => return require(owner.is_empty() && matches!(dest, WORD | EXCEL | PPT)),
        "extended-properties" => ("", office!("extended-properties+xml")),
        "theme" => {
            return require(
                matches!(owner, WORD | EXCEL | PPT | MASTER) && dest == office!("theme+xml"),
            )
        }
        "styles" if owner == WORD => (WORD, office!("wordprocessingml.styles+xml")),
        "settings" => (WORD, office!("wordprocessingml.settings+xml")),
        "webSettings" => (WORD, office!("wordprocessingml.webSettings+xml")),
        "fontTable" => (WORD, office!("wordprocessingml.fontTable+xml")),
        "numbering" => (WORD, office!("wordprocessingml.numbering+xml")),
        "customXml" => (WORD, XML),
        "customXmlProps" => (XML, office!("customXmlProperties+xml")),
        "worksheet" => (EXCEL, SHEET),
        "styles" => (EXCEL, office!("spreadsheetml.styles+xml")),
        "sharedStrings" => (EXCEL, office!("spreadsheetml.sharedStrings+xml")),
        "slide" => (PPT, SLIDE),
        "slideMaster" => return require(matches!(owner, PPT | LAYOUT) && dest == MASTER),
        "slideLayout" => return require(matches!(owner, MASTER | SLIDE) && dest == LAYOUT),
        "printerSettings" => (PPT, PRINTER),
        "presProps" => (PPT, office!("presentationml.presProps+xml")),
        "viewProps" => (PPT, office!("presentationml.viewProps+xml")),
        "tableStyles" => (PPT, office!("presentationml.tableStyles+xml")),
        _ => return Err(UNSUPPORTED),
    };
    require(owner == source && dest == expected)
}

fn owner_of(path: &str) -> Checked<String> {
    if path == "_rels/.rels" {
        return Ok(String::new());
    }
    let (dir, name) = path.rsplit_once('/').ok_or(INVALID)?;
    let name = name.strip_suffix(".rels").ok_or(INVALID)?;
    require(name.ends_with(".xml"))?;
    if dir == "_rels" {
        Ok(name.to_owned())
    } else {
        let parent = dir.strip_suffix("/_rels").ok_or(INVALID)?;
        Ok(format!("{parent}/{name}"))
    }
}

pub(super) fn parse(files: &Files) -> Checked<Graph> {
    parse_graph(files, false)
}

pub(super) fn parse_graph(files: &Files, multi: bool) -> Checked<Graph> {
    parse_graph_record(files, multi, &mut Stop::default(), None)
}
pub(super) fn parse_graph_record(
    files: &Files,
    multi: bool,
    stop: &mut Stop,
    mut changes: Option<&mut Vec<usize>>,
) -> Checked<Graph> {
    let mut disabled_web = BTreeMap::new();
    let allow_jpg = multi && changes.is_some();
    let mut types = content_types_policy(files, multi, stop, changes.as_deref_mut(), allow_jpg)?;
    let mut jpeg_aliases = Vec::new();
    let mut links = BTreeMap::new();
    // At 48 entries, even a manifest, root relationships and 23 pairs
    // (owner + relationships) had at most 24 * 127 edges. Bound both
    // cumulative source bytes and owner-prefix amplification independently.
    let mut sources = Ledger::new(24 * (64 << 10));
    let mut edges = Ledger::new(24 * 127);
    for (name, entry) in files.iter().filter(|(name, _)| name.ends_with(".rels")) {
        let owner = owner_of(name)?;
        require(owner.is_empty() || types.contains_key(&owner))?;
        if !sources.charge(0, 0, 0, entry.bytes.len() as u64) {
            stop.set("S01", "relationship-bytes", name, entry.id, None);
            return Err(LIMIT);
        }
        let eligible =
            multi && changes.is_some() && types.get(&owner).is_some_and(|ty| ty == SLIDE);
        let mut rows = read_links_with_policy(&owner, entry, stop, &mut edges, eligible)
            .inspect_err(|_| stop.locate(name))?;
        if eligible {
            let mut ids = BTreeSet::new();
            rows.retain(|id, link| {
                if link.path.is_empty() {
                    ids.insert(id.clone());
                    false
                } else {
                    true
                }
            });
            if !ids.is_empty() {
                disabled_web.insert(owner.clone(), ids);
            }
        }
        // ISO/IEC 29500-2:2021 §6.5.3.3: zero or more Relationship
        // elements. Retain the owner in the graph for closure accounting.
        if rows.is_empty()
            && !(multi
                && types
                    .get(&owner)
                    .is_some_and(|ty| ty.starts_with(office!("wordprocessingml."))))
        {
            stop.set("U03", "empty-relationships", name, entry.id, None);
            return Err(INVALID);
        }
        require(links.insert(owner, rows).is_none())?;
    }
    let mut candidates = links.get("").ok_or(INVALID)?.values().filter_map(|link| {
        link.kind
            .strip_suffix("/officeDocument")
            .map(|ns| (ns, &link.path))
    });
    let (ns, main) = candidates.next().ok_or(INVALID)?;
    require(candidates.next().is_none())?;
    let profile = match ns {
        STRICT => Profile::Strict,
        TRANS => Profile::Transitional,
        _ => return Err(UNSUPPORTED),
    };
    let main = main.clone();

    let word_profile =
        multi && profile == Profile::Transitional && types.get(&main).is_some_and(|t| t == WORD);
    let excel_profile =
        multi && profile == Profile::Transitional && types.get(&main).is_some_and(|t| t == EXCEL);
    let transitional_ppt =
        multi && profile == Profile::Transitional && types.get(&main).is_some_and(|t| t == PPT);
    if !disabled_web.is_empty() && !transitional_ppt {
        return Err(Error {
            kind: Fault::Forbidden,
            ..INVALID
        });
    }
    for (path, mime) in &mut types {
        if mime == "image/jpg" {
            require(transitional_ppt && extension(path)? == "jpg")?;
            jpeg_aliases.push(files[path].id);
            *mime = JPEG.to_string();
            stop.jpeg_observation("jpg-mime", "U03", files[MANIFEST].id, files[path].id);
        }
    }
    if changes.is_some_and(|v| !v.is_empty()) {
        // All relationship tables were read above, including unreachable owners.
        // A missing target can never qualify as an unused declaration.
        if !transitional_ppt
            || links
                .values()
                .flat_map(|rows| rows.values())
                .any(|l| !types.contains_key(&l.path))
        {
            stop.set(
                "U03",
                "override-without-part",
                MANIFEST,
                files[MANIFEST].id,
                None,
            );
            return Err(INVALID);
        }
    }
    let note_master = links.get(&main).into_iter().flatten().find_map(|(_, l)| {
        (l.kind.rsplit_once('/') == Some((ns, "notesMaster"))).then_some(&l.path)
    });
    // ルートから有限回の探索。共有の Theme、Master と Layout の往復は一度だけ展開。
    let mut seen = BTreeSet::new();
    let mut pending = vec![("", "")];
    while let Some((path, owner)) = pending.pop() {
        let mut roles = BTreeSet::new();
        let mut targets = BTreeSet::new();
        for link in links.get(path).into_iter().flat_map(|rows| rows.values()) {
            let dest = types.get(&link.path).ok_or(INVALID)?.as_str();
            let extra = multi
                .then(|| link.kind.rsplit_once('/'))
                .flatten()
                .filter(|(uri, _)| *uri == ns)
                .map(|(_, name)| name);
            match extra {
                // ISO/IEC 29500-1 §15.2.12.3. The spelling below is
                // Transitional. No outgoing relationships or duplicate roles.
                Some("custom-properties") if word_profile => {
                    require(owner.is_empty() && dest == office!("custom-properties+xml"))?;
                    require(links.get(&link.path).is_none_or(BTreeMap::is_empty))?;
                }
                // §§11.3.4, 11.3.7. Only non-display separator definitions
                // are supported, so no outgoing resources may be consumed.
                Some(role @ ("footnotes" | "endnotes")) if word_profile => {
                    let mime = if role == "footnotes" {
                        office!("wordprocessingml.footnotes+xml")
                    } else {
                        office!("wordprocessingml.endnotes+xml")
                    };
                    require(owner == WORD && dest == mime)?;
                    require(links.get(&link.path).is_none_or(BTreeMap::is_empty))?;
                }
                // ISO/IEC 29500-1 §§13.3.4–5, 14.2.8. The slide owns
                // this private part exclusively. Its master, if present, is
                // the very one declared by the presentation.
                Some("notesSlide") if transitional_ppt => {
                    require(owner == SLIDE && dest == NOTE && !seen.contains(link.path.as_str()))?;
                    let rows = links.get(&link.path);
                    let find = |kind: &str| {
                        rows.into_iter().flatten().find_map(|(_, l)| {
                            (l.kind.rsplit_once('/') == Some((ns, kind))).then_some(&l.path)
                        })
                    };
                    require(find("notesMaster") == note_master)?;
                    // MS-OI29500 §2.1.17: the additional implicit slide
                    // relationship is optional and must point back to its owner.
                    require(find("slide").is_none_or(|back| back == path))?;
                }
                Some("notesMaster") if transitional_ppt => {
                    require(matches!(owner, PPT | NOTE) && dest == NOTE_MASTER)?;
                }
                Some("slide") if transitional_ppt && owner == NOTE => require(dest == SLIDE)?,
                Some("theme") if transitional_ppt && owner == NOTE_MASTER => {
                    require(dest == office!("theme+xml"))?;
                }
                // §§12.3.3, 12.3.24: one pair per worksheet. No secondary
                // relationships and no reuse of private data across sheets.
                Some(kind @ ("comments" | "vmlDrawing")) if excel_profile => {
                    let expected = if kind == "comments" { NOTES } else { VML };
                    require(owner == SHEET && dest == expected)?;
                    require(!seen.contains(link.path.as_str()) && !links.contains_key(&link.path))?;
                }
                Some("comments") => {
                    require(owner == WORD && dest == office!("wordprocessingml.comments+xml"))?
                }
                Some("header") => require(owner == WORD && dest == HDR)?,
                Some("footer") => require(owner == WORD && dest == FTR)?,
                Some("drawing") => {
                    require(owner == SHEET && dest == DRAWING)?;
                    // A17-2: drawings must have a supported outgoing role.
                    // Actual chart anchors and references are bound before display.
                    if !links.get(&link.path).is_some_and(|rows| {
                        rows.values().any(|r| {
                            r.kind.rsplit_once('/') == Some((ns, "image"))
                                || excel_profile && r.kind.rsplit_once('/') == Some((ns, "chart"))
                        })
                    }) {
                        stop.set(
                            "U05",
                            "drawing-without-picture",
                            &link.path,
                            files[&link.path].id,
                            Some(&link.kind),
                        );
                        return Err(UNSUPPORTED);
                    }
                }
                Some("image") => require(
                    matches!(owner, WORD | HDR | FTR | SLIDE | DRAWING)
                        && matches!(dest, PNG | JPEG),
                )?,
                Some("chart") => {
                    require(
                        (owner == SLIDE || excel_profile && owner == DRAWING) && dest == CHART,
                    )?;
                    if owner == DRAWING {
                        require(
                            !seen.contains(link.path.as_str()) && !links.contains_key(&link.path),
                        )?;
                    }
                }
                Some("package") => require(owner == CHART && dest == EMBEDDED)?,
                _ => check_edge(owner, &link.kind, dest, ns).inspect_err(|e| {
                    if *e == UNSUPPORTED
                        && matches!(
                            extra,
                            Some(
                                "notesSlide"
                                    | "notesMaster"
                                    | "footnotes"
                                    | "endnotes"
                                    | "custom-properties"
                            )
                        )
                    {
                        stop.set(
                            "U05",
                            "unsupported-edge",
                            &link.path,
                            files[&link.path].id,
                            Some(&link.kind),
                        );
                    }
                })?,
            }
            let slide_jpeg =
                transitional_ppt && owner == SLIDE && extra == Some("image") && dest == JPEG;
            if dest == JPEG && jpeg_aliases.contains(&files[&link.path].id) {
                require(slide_jpeg)?;
            }
            // ISO 29500-2 §6.5.3.4: identifiers are unique per source.
            // Keep distinct IDs and charge each reference, never merge them.
            if !targets.insert(&link.path) {
                require(slide_jpeg)?;
                stop.jpeg_observation(
                    "jpeg-target-reuse",
                    "U04",
                    files[path].id,
                    files[&link.path].id,
                );
            }
            // 早期群では1シート・1スライド・1マスターまで。マスター下は複数可。
            if !(roles.insert(dest)
                || owner == MASTER && dest == LAYOUT
                || extra == Some("image")
                || multi && matches!(dest, CHART | HDR | FTR)
                || multi && matches!((owner, dest), (EXCEL, SHEET) | (PPT, SLIDE) | (PPT, MASTER)))
            {
                return Err(
                    if matches!((owner, dest), (EXCEL, SHEET) | (PPT, SLIDE) | (PPT, MASTER)) {
                        UNSUPPORTED
                    } else {
                        INVALID
                    },
                );
            }
            if seen.insert(link.path.as_str()) {
                pending.push((&link.path, dest));
            }
        }
        match owner {
            EXCEL => require(roles.contains(SHEET))?,
            SHEET => require(roles.contains(NOTES) == roles.contains(VML))?,
            PPT => require(roles.contains(SLIDE) && roles.contains(MASTER))?,
            MASTER | SLIDE => require(roles.contains(LAYOUT))?,
            LAYOUT => require(roles.contains(MASTER))?,
            _ => (),
        }
    }
    require(seen.len() + links.len() == types.len())?;
    Ok(Graph {
        disabled_web,
        jpeg_aliases,
        links,
        types,
        profile,
        main,
    })
}

#[cfg(test)]
#[test]
fn ct_245_two_distinct_thumbnails_are_invalid() {
    // Only the relationship graph is under test. The payloads are opaque here.
    let types = format!(
        r#"<Types xmlns="{TYPES}"><Default Extension="rels" ContentType="{REL_TYPE}"/><Default Extension="jpeg" ContentType="{JPEG}"/><Override PartName="/word/document.xml" ContentType="{WORD}"/></Types>"#
    );
    let rels = |extra: &str| {
        format!(r#"<Relationships xmlns="{RELS}"><Relationship Id="doc" Type="{TRANS}/officeDocument" Target="word/document.xml"/><Relationship Id="one" Type="{RELS}/metadata/thumbnail" Target="one.jpeg"/>{extra}</Relationships>"#).into_bytes()
    };
    let mut files = Files::from([
        (
            MANIFEST.into(),
            Entry {
                id: 1,
                bytes: types.into_bytes(),
            },
        ),
        (
            "_rels/.rels".into(),
            Entry {
                id: 2,
                bytes: rels(""),
            },
        ),
        (
            "word/document.xml".into(),
            Entry {
                id: 3,
                bytes: vec![],
            },
        ),
        (
            "one.jpeg".into(),
            Entry {
                id: 4,
                bytes: vec![],
            },
        ),
    ]);
    assert!(parse_graph(&files, true).is_ok());
    files.insert(
        "two.jpeg".into(),
        Entry {
            id: 5,
            bytes: vec![],
        },
    );
    files.get_mut("_rels/.rels").unwrap().bytes = rels(&format!(
        r#"<Relationship Id="two" Type="{RELS}/metadata/thumbnail" Target="two.jpeg"/>"#
    ));
    assert_eq!(parse_graph(&files, true).err(), Some(INVALID));
}

#[cfg(test)]
mod content_type_tests {
    use super::*;

    // Exercise OPC directly. Some unsupported extensions would already stop
    // at the independent ZIP admission check in an end-to-end test.
    fn files(path: &str, rows: &str) -> Files {
        Files::from([
            (
                MANIFEST.into(),
                Entry {
                    id: 1,
                    bytes: format!(r#"<Types xmlns="{TYPES}">{rows}</Types>"#).into_bytes(),
                },
            ),
            (
                path.into(),
                Entry {
                    id: 2,
                    bytes: vec![],
                },
            ),
        ])
    }

    const MAIN: &str = r#"<Override PartName="/main.xml" ContentType="application/xml"/>"#;

    #[test]
    fn ct_320_withdraw_master_rule() {
        let row = format!(
            r#"<Override PartName="/ppt/slideMasters/slideMaster2.xml" ContentType="{MASTER}"/>"#
        );
        let parts = files("main.xml", &format!("{MAIN}{row}"));
        let mut changes = Vec::new();
        let types =
            content_types_record(&parts, true, &mut Stop::default(), Some(&mut changes)).unwrap();
        assert_eq!(types, BTreeMap::from([("main.xml".into(), XML.into())]));
        assert_eq!(changes.len(), 1);
        let mut stop = Stop::default();
        assert_eq!(
            content_types_record(&parts, true, &mut stop, None),
            Err(INVALID)
        );
        assert_eq!(stop.report()["a0"], "U03");
    }

    #[test]
    fn ct_224_absent_extension_only() {
        let row = r#"<Default Extension="webp" ContentType="image/webp"/>"#;
        let mut parts = files("main.xml", &format!("{MAIN}{row}"));
        let original = parts[MANIFEST].bytes.clone();
        let types = content_types(&parts, true).unwrap();
        assert_eq!(types.len(), 1);
        assert_eq!(types["main.xml"], XML);
        assert_eq!(parts[MANIFEST].bytes, original);
        parts.insert(
            "drawings/a.WeBP".into(),
            Entry {
                id: 3,
                bytes: vec![],
            },
        );
        assert_eq!(content_types(&parts, true), Err(UNSUPPORTED));

        // Even if the final type comes from Override, this extension exists.
        let png = r#"<Override PartName="/p.png" ContentType="image/png"/>"#;
        let bad = r#"<Default Extension="png" ContentType="image/webp"/>"#;
        assert_eq!(
            content_types(&files("p.PNG", &format!("{bad}{png}")), true),
            Err(INVALID)
        );
        let bad_jpg = r#"<Default Extension="jpg" ContentType="image/jpg"/>"#;
        assert_eq!(content_types(&files("p.jpg", bad_jpg), true), Err(INVALID));
        assert_eq!(content_types(&files("p.jpg", MAIN), true), Err(INVALID));
        assert_eq!(content_types(&files("p.jpg", row), true), Err(INVALID));
    }

    #[test]
    fn ct_225_override_ascii_and_uniqueness() {
        let lower = r#"<Default Extension="xml" ContentType="application/xml"/>"#;
        let upper = format!(r#"<Override PartName="/MAIN.XML" ContentType="{WORD}"/>"#);
        for rows in [format!("{lower}{upper}"), format!("{upper}{lower}")] {
            let parts = files("main.xml", &rows);
            assert_eq!(content_types(&parts, true).unwrap()["main.xml"], WORD);
        }
        for rows in [
            format!("{MAIN}{upper}"),
            format!(
                "{lower}{}",
                lower.replace("Extension=\"xml\"", "Extension=\"Xml\"")
            ),
        ] {
            assert_eq!(content_types(&files("main.xml", &rows), true), Err(INVALID));
        }
    }

    #[test]
    fn validate_even_unapplied_rows() {
        for value in [
            "image/webp",
            "application/x-test",
            "text/plain; charset=utf-8",
            r#"application/x-a;v="a;b";z=two"#,
        ] {
            assert!(media_type(value).is_ok(), "{value}");
        }
        for value in [
            "image/*",
            "/png",
            "image",
            "image/",
            "image/a/b",
            "image/x y",
            "text/plain;",
            "text/plain;v=",
            "text/plain;v=1;V=2",
            r#"text/plain;v="open"#,
            r#"text/plain;v="x"bad"#,
        ] {
            assert!(media_type(value).is_err(), "{value}");
        }
        assert!(media_type(&format!("{REL_TYPE};x=y")).is_err());
        let invalid = r#"<Default Extension="nope" ContentType="bad"/>"#;
        assert_eq!(
            content_types(&files("main.xml", &format!("{MAIN}{invalid}")), true),
            Err(INVALID)
        );
    }
}
