mod inherited;
mod render;
use crate::error::PreviewError;
use crate::package::{parse, resolve, Package, Result, BROKEN, LIMIT};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const REL: &str = "http://schemas.openxmlformats.org/package/2006/relationships";
const TYPES: &str = "http://schemas.openxmlformats.org/package/2006/content-types";
const OFFICE: [&str; 2] = [
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://purl.oclc.org/ooxml/officeDocument/relationships",
];
const P: [&str; 2] = [
    "http://schemas.openxmlformats.org/presentationml/2006/main",
    "http://purl.oclc.org/ooxml/presentationml/main",
];
const MAIN: &str =
    "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml";
const SLIDE: &str = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml";

struct Link {
    kind: String,
    target: Option<String>,
    page: Option<usize>,
}
type Links = BTreeMap<String, Link>;
fn links(pkg: &mut Package, source: &str, optional: bool) -> Result<Links> {
    let name = if source.is_empty() {
        "_rels/.rels".to_owned()
    } else if let Some((dir, leaf)) = source.rsplit_once('/') {
        format!("{dir}/_rels/{leaf}.rels")
    } else {
        format!("_rels/{source}.rels")
    };
    let mut result = Links::new();
    if optional && !pkg.names.contains(&name) {
        return Ok(result);
    }
    let xml = pkg.xml(&name)?;
    let doc = parse(&xml)?;
    let root = doc.root_element();
    if !root.has_tag_name((REL, "Relationships")) {
        return Err(BROKEN);
    }
    for n in root.children().filter(|n| n.is_element()) {
        if !n.has_tag_name((REL, "Relationship")) {
            return Err(BROKEN);
        }
        let id = n.attribute("Id").ok_or(BROKEN)?;
        let ty = n.attribute("Type").ok_or(BROKEN)?;
        let raw = n.attribute("Target").ok_or(BROKEN)?;
        if id.len() > 1024 || raw.len() > 4096 || result.len() >= 32768 {
            return Err(LIMIT);
        }
        let kind = if ty == "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing"
        {
            "diagramDrawing".to_owned()
        } else if ty == "http://schemas.microsoft.com/office/2014/relationships/chartEx" {
            "chartEx".to_owned()
        } else {
            ty.rsplit_once('/')
                .filter(|(base, _)| OFFICE.contains(base))
                .map(|(_, k)| k)
                .unwrap_or("")
                .to_owned()
        };
        let target = match n.attribute("TargetMode") {
            Some("External") => None,
            None | Some("Internal") => Some(resolve(source, raw)?),
            _ => return Err(BROKEN),
        };
        if id.is_empty()
            || result
                .insert(
                    id.to_owned(),
                    Link {
                        kind,
                        target,
                        page: None,
                    },
                )
                .is_some()
        {
            return Err(BROKEN);
        }
    }
    Ok(result)
}

fn related(pkg: &Package, links: &Links, kind: &str) -> Result<Option<String>> {
    let mut targets = links.values().filter(|l| l.kind == kind);
    let Some(link) = targets.next() else {
        return Ok(None);
    };
    if targets.next().is_some() {
        return Err(BROKEN);
    }
    let path = link
        .target
        .as_ref()
        .filter(|p| pkg.names.contains(*p))
        .ok_or(BROKEN)?;
    Ok(Some(path.clone()))
}

pub struct Deck {
    inherited: inherited::Cache,
    table_path: Result<Option<String>>,
    pkg: Package,
    paths: Vec<String>,
    media: Vec<String>,
    width: u32,
    height: u32,
}
impl Deck {
    pub fn expanded_bytes(&self) -> u32 {
        self.pkg.read_bytes.try_into().unwrap_or(u32::MAX)
    }
    pub fn open(bytes: Vec<u8>, prior: u32) -> Result<Self> {
        let mut pkg = Package::resume(bytes, prior)?;
        let roots = links(&mut pkg, "", false)?;
        let mut mains = roots.values().filter(|r| r.kind == "officeDocument");
        let main = mains
            .next()
            .and_then(|r| r.target.as_deref())
            .ok_or(BROKEN)?;
        if mains.next().is_some() {
            return Err(BROKEN);
        }
        let ct = pkg.xml("[Content_Types].xml")?;
        let types = parse(&ct)?;
        let root = types.root_element();
        if !root.has_tag_name((TYPES, "Types")) {
            return Err(BROKEN);
        }
        let mut overrides = BTreeMap::new();
        let mut defaults = BTreeMap::new();
        for n in root.children().filter(|n| n.is_element()) {
            let t = n.attribute("ContentType").ok_or(BROKEN)?;
            if n.has_tag_name((TYPES, "Override")) {
                let path = n
                    .attribute("PartName")
                    .and_then(|k| k.strip_prefix('/'))
                    .ok_or(BROKEN)?;
                if overrides.insert(path, t).is_some() {
                    return Err(BROKEN);
                }
            } else if n.has_tag_name((TYPES, "Default")) {
                let ext = n.attribute("Extension").ok_or(BROKEN)?;
                if defaults.insert(ext, t).is_some() {
                    return Err(BROKEN);
                }
            }
        }
        let content = |name: &str| {
            overrides
                .get(name)
                .or_else(|| defaults.get(name.rsplit_once('.')?.1))
                .copied()
        };
        if content(main) != Some(MAIN) {
            return Err(PreviewError::UnsupportedDocument);
        }
        let rels = links(&mut pkg, main, false)?;
        let xml = pkg.xml(main)?;
        let doc = parse(&xml)?;
        let r = doc.root_element();
        let ns = r
            .tag_name()
            .namespace()
            .filter(|s| P.contains(s))
            .ok_or(BROKEN)?;
        if !r.has_tag_name((ns, "presentation")) {
            return Err(BROKEN);
        }
        let child = |tag: &str| {
            r.children()
                .find(|n| n.has_tag_name((ns, tag)))
                .ok_or(BROKEN)
        };
        let size = child("sldSz")?;
        let dim = |attr: &str| {
            size.attribute(attr)
                .and_then(|v| v.parse::<u32>().ok())
                .filter(|v| *v > 0)
                .ok_or(BROKEN)
        };
        let (width, height) = (dim("cx")?, dim("cy")?);
        let mut paths = Vec::new();
        let mut ids = BTreeSet::new();
        let mut targets = BTreeSet::new();
        for n in child("sldIdLst")?
            .children()
            .filter(|n| n.has_tag_name((ns, "sldId")))
        {
            let id = n
                .attribute("id")
                .and_then(|v| v.parse::<u32>().ok())
                .ok_or(BROKEN)?;
            let rid = OFFICE
                .iter()
                .find_map(|uri| n.attribute((*uri, "id")))
                .ok_or(BROKEN)?;
            let part = rels
                .get(rid)
                .filter(|r| r.kind == "slide")
                .and_then(|r| r.target.as_ref())
                .ok_or(BROKEN)?;
            if !ids.insert(id)
                || !targets.insert(part)
                || !pkg.names.contains(part)
                || content(part) != Some(SLIDE)
            {
                return Err(BROKEN);
            }
            paths.push(part.clone());
        }
        if paths.is_empty() {
            return Err(PreviewError::EmptyPresentation);
        }
        // A missing table style part must not prevent opening unrelated slides.
        let table_path = related(&pkg, &rels, "tableStyles");
        Ok(Self {
            table_path,
            pkg,
            paths,
            media: Vec::new(),
            inherited: inherited::Cache::default(),
            width,
            height,
        })
    }
    pub fn info(&self) -> Value {
        json!({"count":self.paths.len(),"width":self.width,"height":self.height,"expanded":self.pkg.read_bytes})
    }
    pub fn resource(&mut self, id: usize) -> Result<Vec<u8>> {
        let path = self.media.get(id).ok_or(BROKEN)?;
        self.pkg.bytes(path)
    }
    pub fn inspect(&mut self, index: usize) -> Result<Value> {
        self.media.clear();
        let path = self
            .paths
            .get(index)
            .ok_or(PreviewError::InvalidSlideIndex)?;
        let mut refs = links(&mut self.pkg, path, true)?;
        // CT-113. Resolve slide relationships by presentation order, never by
        // parsing filenames. External and unlisted parts have no page number.
        if refs.values().any(|link| link.kind == "slide") {
            let pages: BTreeMap<_, _> = self
                .paths
                .iter()
                .enumerate()
                .map(|(i, name)| (name, i + 1))
                .collect();
            for link in refs.values_mut().filter(|link| link.kind == "slide") {
                link.page = link
                    .target
                    .as_ref()
                    .and_then(|name| pages.get(name).copied());
            }
        }
        let xml = self.pkg.xml(path)?;
        let doc = parse(&xml)?;
        let root = doc.root_element();
        let ns = root
            .tag_name()
            .namespace()
            .filter(|s| P.contains(s))
            .ok_or(BROKEN)?;
        if !root.has_tag_name((ns, "sld")) {
            return Err(BROKEN);
        }
        let tree = root
            .children()
            .find(|n| n.has_tag_name((ns, "cSld")))
            .and_then(|n| n.children().find(|e| e.has_tag_name((ns, "spTree"))))
            .ok_or(BROKEN)?;
        let mut elements = 0;
        for n in root.descendants().filter(|n| n.is_element()) {
            for a in n
                .attributes()
                .filter(|a| a.namespace().is_some_and(|uri| OFFICE.contains(&uri)))
            {
                if a.value().is_empty() {
                    continue;
                }
                let link = refs.get(a.value()).ok_or(BROKEN)?;
                if let Some(t) = &link.target {
                    if !self.pkg.names.contains(t) {
                        return Err(BROKEN);
                    }
                } else if link.kind != "hyperlink" {
                    return Err(PreviewError::ExternalResource);
                }
            }
        }
        for n in tree.descendants().filter(|n| n.is_element()) {
            if n.tag_name().namespace() == Some(ns)
                && matches!(
                    n.tag_name().name(),
                    "sp" | "pic" | "cxnSp" | "graphicFrame" | "grpSp"
                )
            {
                elements += 1;
                if elements > 50000 {
                    return Err(LIMIT);
                }
            }
        }
        let mut parts = self.inherited.load(&mut self.pkg, &refs)?;
        if tree.descendants().any(|n| n.has_tag_name("tbl")) {
            parts.tables = self.inherited.tables(
                &mut self.pkg,
                self.table_path.as_ref().map_err(|e| *e)?.as_deref(),
            )?;
        }
        let render::Rendered {
            svg,
            warning,
            diagnostics,
            reasons,
        } = render::slide(
            &mut self.pkg,
            tree,
            &refs,
            &parts,
            self.width,
            self.height,
            &mut self.media,
        )?;
        Ok(
            json!({"svg":svg,"warning":warning,"diagnostics":diagnostics,"reasons":reasons,"media":self.media.len(),"index":index,"path":path,"layout":parts.layout,"master":parts.master,"theme":parts.theme,"elements":elements,
            "relationships":refs.len(),"expanded":self.pkg.read_bytes}),
        )
    }
}
