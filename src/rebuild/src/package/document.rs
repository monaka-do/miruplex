//! R2 の有限対象。OPC が確認した関係を所有部品ごとに解決する。
//! 主要部品は MCE 選択後の型付き木、制御部品は限定した順序と属性を検査する。
//! 非表示の管理部品は XML 全体と根を検査し、内容を解釈・実行しない。
use super::relationships::Graph;
use super::Stage;
use super::{
    attr, get, metadata, number, reference, require, Checked, Entry, Files, Package, Tags, INVALID,
    MIME, STRICT, TRANS, UNSUPPORTED,
};
use crate::meaning::{self, Stop};
use crate::schema::uri;
use crate::structure::{self, Node};
use crate::xml::{self, Event, Part, Start};
use crate::{Error, Fault, Profile, Role};
use std::collections::BTreeSet;

pub(super) fn parse(entry: &Entry) -> Checked<Part<'_>> {
    parse_limited(entry, 4096)
}
pub(super) fn parse_limited(entry: &Entry, elements: usize) -> Checked<Part<'_>> {
    xml::parse(
        entry.id,
        &entry.bytes,
        xml::Limits {
            input_bytes: super::office::MAX_XML,
            depth: 64,
            elements,
            attributes_per_element: 64,
            value_bytes: 512 << 10,
        },
    )
    .map_err(|e| Error {
        part_id: e.part_id,
        byte: e.byte,
        kind: match e.kind() {
            xml::Kind::Limit => Fault::Limit,
            xml::Kind::Unsupported => Fault::Unsupported,
            xml::Kind::Forbidden => Fault::Forbidden,
            xml::Kind::Invalid => Fault::Invalid,
        },
    })
}

fn located(entry: &Entry, mut error: Error) -> Error {
    if error.part_id == 0 {
        error.part_id = entry.id;
    }
    error
}

fn data<'a>(files: &'a Files, path: &str) -> Checked<&'a Entry> {
    files.get(path).ok_or(INVALID)
}

fn links<'a>(graph: &'a Graph, owner: &str, kind: &str) -> Vec<(&'a str, &'a str)> {
    let expected = format!("{}/{kind}", uri(graph.profile, "r"));
    graph
        .links
        .get(owner)
        .into_iter()
        .flatten()
        .filter(|(_, link)| link.kind == expected)
        .map(|(id, link)| (id.as_str(), link.path.as_str()))
        .collect()
}

fn single<'a>(graph: &'a Graph, owner: &str, kind: &str) -> Checked<&'a str> {
    match links(graph, owner, kind).as_slice() {
        [(_, path)] => Ok(*path),
        _ => Err(INVALID),
    }
}

fn explicit<'a>(graph: &'a Graph, tag: &Start<'_>, kind: &str) -> Checked<&'a str> {
    let rel = uri(graph.profile, "r");
    let id = tag
        .attributes
        .iter()
        .find(|a| a.name.uri.as_deref() == Some(rel) && a.name.local == "id")
        .ok_or(INVALID)?;
    match links(graph, &graph.main, kind).as_slice() {
        [(key, path)] if *key == id.value => Ok(*path),
        _ => Err(Error {
            byte: id.byte,
            ..INVALID
        }),
    }
}

// 投影時に選択した原文の ZIP 順 ID を固定する。同一内容の部品をバイト比較で逆引きしない。
pub(super) struct Projection {
    pub(super) package: Package,
    // 文書本文・ワークシート・スライドのいずれか、Layout、Master、Theme。欠損は 0。
    pub(super) ids: [u64; 4],
    pub(super) layout_key: Option<String>,
}

fn single_part(graph: &Graph, role: Role, entry: &Entry) -> Projection {
    Projection {
        package: Package::single(graph.profile, role, entry.bytes.clone()),
        ids: [entry.id, 0, 0, 0],
        layout_key: None,
    }
}

fn workbook(files: &Files, graph: &Graph, part: &Part<'_>) -> Checked<Projection> {
    let mut tags = Tags::root(part, uri(graph.profile, "x"), "workbook")?;
    if matches!(
        tags.peek()?,
        Some("fileVersion" | "fileSharing" | "workbookPr" | "workbookProtection" | "bookViews")
    ) {
        return Err(UNSUPPORTED);
    }
    tags.begin("sheets")?;
    let sheet = tags.start(
        "sheet",
        &["name", "sheetId", "state"],
        Some(uri(graph.profile, "r")),
    )?;
    require(!get(sheet, "name")?.is_empty() && number(sheet, "sheetId")? > 0)?;
    if attr(sheet, "state").unwrap_or("visible") != "visible" {
        return Err(UNSUPPORTED);
    }
    tags.end()?;
    tags.end()?;
    tags.end()?;
    let path = explicit(graph, sheet, "worksheet")?;
    Ok(single_part(graph, Role::Worksheet, data(files, path)?))
}

fn presentation(files: &Files, graph: &Graph, part: &Part<'_>) -> Checked<Projection> {
    let rel = uri(graph.profile, "r");
    let mut tags = Tags::root(part, uri(graph.profile, "p"), "presentation")?;
    let master_id = reference(&mut tags, "sldMasterIdLst", "sldMasterId", rel)?;
    let slide_id = reference(&mut tags, "sldIdLst", "sldId", rel)?;
    for (name, cx, cy) in [("sldSz", 9144000, 6858000), ("notesSz", 6858000, 9144000)] {
        let size = tags.empty(name, &["cx", "cy"])?;
        if number(size, "cx")? != cx || number(size, "cy")? != cy {
            return Err(UNSUPPORTED);
        }
    }
    tags.end()?;

    let master = explicit(graph, master_id, "slideMaster")?;
    let slide = explicit(graph, slide_id, "slide")?;
    // 表示対象はスライドの暗黙の関係で決める。Master の列挙順には依存しない。
    let layout = single(graph, slide, "slideLayout")?;
    require(single(graph, layout, "slideMaster")? == master)?;
    let layout_key = links(graph, master, "slideLayout")
        .into_iter()
        .find_map(|(key, path)| (path == layout).then_some(key))
        .ok_or(INVALID)?;
    let theme = match links(graph, master, "theme").as_slice() {
        [] => None,
        [(_, path)] => Some(*path),
        _ => return Err(INVALID),
    };
    match links(graph, &graph.main, "theme").as_slice() {
        [] => (),
        [(_, path)] if Some(*path) == theme => (),
        _ => return Err(INVALID),
    }
    let slide = data(files, slide)?;
    let layout = data(files, layout)?;
    let master = data(files, master)?;
    let theme = theme.map(|path| data(files, path)).transpose()?;
    Ok(Projection {
        package: Package {
            profile: graph.profile,
            role: Role::Slide,
            content: slide.bytes.clone(),
            layout: Some(layout.bytes.clone()),
            master: Some(master.bytes.clone()),
            theme: theme.map(|entry| entry.bytes.clone()),
        },
        ids: [
            slide.id,
            layout.id,
            master.id,
            theme.map_or(0, |entry| entry.id),
        ],
        layout_key: Some(layout_key.to_owned()),
    })
}

// Master の明示リストと暗黙の逆向き関係を全件照合。数値は字句でなく値で比較。
fn layout_list(graph: &Graph, master: &str, root: &Node<'_, '_>) -> Checked<()> {
    let list = root.child("sldLayoutIdLst").ok_or(INVALID)?;
    let mut pending = links(graph, master, "slideLayout");
    require(!pending.is_empty() && pending.len() == list.children.len())?;
    let mut ids = BTreeSet::new();
    let mut targets = BTreeSet::new();
    for child in &list.children {
        if let Some(id) = child.attr("id") {
            require(ids.insert(id.parse::<u32>().map_err(|_| INVALID)?))?;
        }
        let key = child
            .attr_ns(Some(uri(graph.profile, "r")), "id")
            .ok_or(INVALID)?;
        let index = pending
            .iter()
            .position(|(id, _)| *id == key)
            .ok_or(INVALID)?;
        let (_, layout) = pending.swap_remove(index);
        require(targets.insert(layout) && single(graph, layout, "slideMaster")? == master)?;
    }
    require(pending.is_empty())
}

fn needs_theme(node: &Node<'_, '_>) -> bool {
    node.start.name.local == "schemeClr" || node.children.iter().any(needs_theme)
}

// 数値シートの参照・明示値・省略は L3 と同じ判定を通す。非表示行も
// 全件照合した後の Suppressed は表示上の結論なので読込自体を拒否しない。
fn worksheet(part: &structure::TypedPart<'_, '_>) -> Checked<()> {
    match meaning::resolve(part, None) {
        Ok(_) | Err(Stop::Suppressed) => Ok(()),
        Err(Stop::InvalidReference(e) | Stop::Failure(e)) => Err(e),
    }
}

// §19.3.1.12、§19.3.1.36。部品ごとに、グループを含む図形 ID と
// プレースホルダーの idx を別の集合で照合する。未使用 Layout も対象。
fn drawing_keys(root: &Node<'_, '_>) -> Checked<()> {
    let mut ids = BTreeSet::new();
    let mut indices = BTreeSet::new();
    let mut pending = vec![root];
    while let Some(node) = pending.pop() {
        pending.extend(node.children.iter().rev());
        let (key, keys) = match node.xsd_type {
            "a:CT_NonVisualDrawingProps" => ("id", &mut ids),
            "p:CT_Placeholder" => ("idx", &mut indices),
            _ => continue,
        };
        let error = Error {
            byte: node.start.byte,
            ..INVALID
        };
        // XSD の unsignedInt は +0 と -0 も 0。idx 省略には既定値を使う。
        let value = node
            .attr(key)
            .or_else(|| node.default_value(key))
            .and_then(|s| s.parse::<i64>().ok())
            .and_then(|v| u32::try_from(v).ok())
            .ok_or(error)?;
        if !keys.insert(value) {
            return Err(error);
        }
    }
    Ok(())
}

fn empty(part: &Part<'_>, ns: &'static str, local: &str, keys: &[&str]) -> Checked<()> {
    let mut tags = Tags {
        ns,
        events: part.events(),
    };
    let root = tags.empty(local, keys)?;
    for key in keys {
        if attr(root, key).is_some() && number(root, key)? != 0 {
            return Err(UNSUPPORTED);
        }
    }
    Ok(())
}

pub(super) fn auxiliary(part: &Part<'_>, profile: Profile, mime: &str) -> Checked<()> {
    let strict = profile == Profile::Strict;
    let expected = match mime {
        "wordprocessingml.styles+xml" | "application/vnd.ms-word.stylesWithEffects+xml" => {
            return empty(part, uri(profile, "w"), "styles", &[])
        }
        "spreadsheetml.styles+xml" => return empty(part, uri(profile, "x"), "styleSheet", &[]),
        "spreadsheetml.sharedStrings+xml" => {
            return empty(part, uri(profile, "x"), "sst", &["count", "uniqueCount"])
        }
        "application/vnd.openxmlformats-package.core-properties+xml" => (
            "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
            "coreProperties",
        ),
        "extended-properties+xml" => (
            if strict {
                "http://purl.oclc.org/ooxml/officeDocument/extendedProperties"
            } else {
                "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
            },
            "Properties",
        ),
        "customXmlProperties+xml" => (
            if strict {
                "http://purl.oclc.org/ooxml/officeDocument/customXml"
            } else {
                "http://schemas.openxmlformats.org/officeDocument/2006/customXml"
            },
            "datastoreItem",
        ),
        "application/xml" => (
            if strict {
                "http://purl.oclc.org/ooxml/officeDocument/bibliography"
            } else {
                "http://schemas.openxmlformats.org/officeDocument/2006/bibliography"
            },
            "Sources",
        ),
        "wordprocessingml.settings+xml" => (uri(profile, "w"), "settings"),
        "wordprocessingml.webSettings+xml" => (uri(profile, "w"), "webSettings"),
        "wordprocessingml.numbering+xml" => (uri(profile, "w"), "numbering"),
        "wordprocessingml.fontTable+xml" => (uri(profile, "w"), "fonts"),
        "theme+xml" => (uri(profile, "a"), "theme"),
        "presentationml.presProps+xml" => (uri(profile, "p"), "presentationPr"),
        "presentationml.viewProps+xml" => (uri(profile, "p"), "viewPr"),
        "presentationml.tableStyles+xml" => (uri(profile, "a"), "tblStyleLst"),
        _ => return Err(UNSUPPORTED),
    };
    const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
    let mut root = true;
    for (index, event) in part.events().iter().enumerate() {
        let Event::Start(start) = event else { continue };
        if root {
            require(
                start.name.uri.as_deref() == Some(expected.0) && start.name.local == expected.1,
            )?;
            root = false;
        }
        if start.name.uri.as_deref() == Some(MC) {
            return Err(UNSUPPORTED);
        }
        for a in &start.attributes {
            match a.name.uri.as_deref() {
                Some(STRICT | TRANS) => return Err(UNSUPPORTED),
                Some(MC) if a.name.local == "Ignorable" => {
                    require(
                        a.value
                            .split_ascii_whitespace()
                            .all(|p| part.namespace(index, p).is_some()),
                    )?;
                }
                Some(MC) => return Err(UNSUPPORTED),
                _ => (),
            }
        }
    }
    require(!root)
}

fn check_part(
    graph: &Graph,
    package: &Package,
    path: &str,
    mime: &str,
    entry: &Entry,
    stage: &mut Stage,
) -> Checked<()> {
    *stage = Stage::Structure;
    let original_mime = mime;
    let mime = mime.strip_prefix(MIME).unwrap_or(mime);
    let role = match mime {
        "image/jpeg" | "presentationml.printerSettings" => {
            return super::binary_part(original_mime, &entry.bytes)
        }
        "wordprocessingml.document.main+xml" => Role::Document,
        "spreadsheetml.worksheet+xml" => Role::Worksheet,
        "presentationml.slide+xml" => Role::Slide,
        "presentationml.slideLayout+xml" => Role::Layout,
        "presentationml.slideMaster+xml" => Role::Master,
        "theme+xml" if package.role == Role::Slide => Role::Theme,
        _ => {
            *stage = Stage::Xml;
            let raw = parse(entry)?;
            *stage = Stage::Structure;
            return auxiliary(&raw, graph.profile, mime);
        }
    };
    *stage = Stage::Xml;
    let part = parse(entry)?;
    *stage = Stage::Mce;
    let selected = crate::mce::select(&part, &[])?;
    *stage = Stage::Xsd;
    let typed = structure::selected(part.part_id, selected, graph.profile, role)?;
    *stage = Stage::Structure;
    let root = &typed.root;
    match role {
        Role::Document => {
            if let Some(value) = root.attr("conformance") {
                require((value == "strict") == (graph.profile == Profile::Strict))?;
            }
        }
        Role::Worksheet => worksheet(&typed)?,
        Role::Master => layout_list(graph, path, root)?,
        _ => (),
    }
    if matches!(role, Role::Slide | Role::Layout | Role::Master) {
        drawing_keys(root)?;
        require(package.theme.is_some() || !needs_theme(root))?;
    }
    Ok(())
}

pub(super) fn validate(files: &Files, graph: &Graph, stage: &mut Stage) -> Checked<Projection> {
    let main = data(files, &graph.main)?;
    let kind = graph
        .types
        .get(&graph.main)
        .and_then(|s| s.strip_prefix(MIME))
        .ok_or(INVALID)?;
    let control = |stage: &mut Stage| {
        *stage = Stage::Xml;
        let xml = metadata(main)?;
        *stage = Stage::Structure;
        Ok::<_, Error>(xml)
    };
    let projection = match kind {
        "wordprocessingml.document.main+xml" => Ok(single_part(graph, Role::Document, main)),
        "spreadsheetml.sheet.main+xml" => workbook(files, graph, &control(stage)?),
        "presentationml.presentation.main+xml" => presentation(files, graph, &control(stage)?),
        _ => Err(UNSUPPORTED),
    }
    .map_err(|e| located(main, e))?;
    let package = &projection.package;
    // manifest と全関係表は OPC で検査済み。未使用の Layout もここで必ず検査。
    for (path, mime) in &graph.types {
        if mime == "application/vnd.openxmlformats-package.relationships+xml"
            || path == &graph.main && package.role != Role::Document
        {
            continue;
        }
        let entry = data(files, path)?;
        check_part(graph, package, path, mime, entry, stage).map_err(|e| located(entry, e))?;
    }
    Ok(projection)
}
