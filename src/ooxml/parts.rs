use crate::{
    error::PreviewError,
    opc::{self, OfficeDocument, Relationship},
    package::{parse, Package},
};
use std::{collections::BTreeMap, rc::Rc};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Error {
    Broken,
    Unsupported,
    Limit,
    Cycle,
}

pub type Result<T> = std::result::Result<T, Error>;

impl From<PreviewError> for Error {
    fn from(e: PreviewError) -> Self {
        match e {
            PreviewError::LimitExceeded => Self::Limit,
            PreviewError::UnsupportedDocument => Self::Unsupported,
            _ => Self::Broken,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Conformance {
    Transitional,
    Strict,
}

impl Conformance {
    pub fn relationships(self) -> &'static str {
        opc::OFFICE[self as usize]
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    Word,
    Excel,
    PowerPoint,
}

impl Format {
    pub fn namespace(self, class: Conformance) -> &'static str {
        use Conformance::*;
        match (self, class) {
            (Self::Word, Transitional) => {
                "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            }
            (Self::Word, Strict) => "http://purl.oclc.org/ooxml/wordprocessingml/main",
            (Self::Excel, Transitional) => {
                "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            }
            (Self::Excel, Strict) => "http://purl.oclc.org/ooxml/spreadsheetml/main",
            (Self::PowerPoint, Transitional) => {
                "http://schemas.openxmlformats.org/presentationml/2006/main"
            }
            (Self::PowerPoint, Strict) => "http://purl.oclc.org/ooxml/presentationml/main",
        }
    }

    pub fn root(self) -> &'static str {
        match self {
            Self::Word => "document",
            Self::Excel => "workbook",
            Self::PowerPoint => "presentation",
        }
    }

    pub fn mime(self) -> &'static str {
        match self {
            Self::Word => {
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
            }
            Self::Excel => {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
            }
            Self::PowerPoint => crate::pptx::MAIN,
        }
    }
}

/// Only a Document can mint handles. Equal names in two sessions are distinct.
#[derive(Clone, Debug)]
pub struct Part {
    owner: Rc<()>,
    name: Rc<str>,
}

impl Part {
    pub fn name(&self) -> &str {
        &self.name
    }
}

impl PartialEq for Part {
    fn eq(&self, other: &Self) -> bool {
        Rc::ptr_eq(&self.owner, &other.owner) && self.name == other.name
    }
}
impl Eq for Part {}

#[derive(Debug, PartialEq, Eq)]
pub enum Target {
    Internal(Part),
    External,
}

pub struct Document {
    package: Package,
    types: OfficeDocument,
    main: Part,
    xml: String,
    format: Format,
    class: Conformance,
    links: BTreeMap<Rc<str>, BTreeMap<String, Relationship>>,
    path: Vec<(&'static str, Part)>,
}

impl Document {
    pub fn open(input: Vec<u8>) -> Result<Self> {
        let mut package = Package::resume(input, 0)?;
        let types = OfficeDocument::read(&mut package)?;
        let mime = types.content_type(&types.main).ok_or(Error::Broken)?;
        let format = [Format::Word, Format::Excel, Format::PowerPoint]
            .into_iter()
            .find(|f| f.mime() == mime)
            .ok_or(Error::Unsupported)?;
        let xml = package.xml(&types.main)?;
        let class = {
            let doc = parse(&xml)?;
            let root = doc.root_element();
            [Conformance::Transitional, Conformance::Strict]
                .into_iter()
                .find(|&c| root.has_tag_name((format.namespace(c), format.root())))
                .ok_or(Error::Broken)?
        };
        let main = Part {
            owner: Rc::new(()),
            name: Rc::from(types.main.as_str()),
        };
        Ok(Self {
            package,
            types,
            main,
            xml,
            format,
            class,
            links: BTreeMap::new(),
            path: Vec::new(),
        })
    }

    pub fn main(&self) -> &Part {
        &self.main
    }
    pub fn main_xml(&self) -> &str {
        &self.xml
    }
    pub fn format(&self) -> Format {
        self.format
    }
    pub fn conformance(&self) -> Conformance {
        self.class
    }
    pub fn expanded_bytes(&self) -> u64 {
        self.package.read_bytes
    }

    fn check(&self, part: &Part) -> Result<()> {
        if !Rc::ptr_eq(&self.main.owner, &part.owner) {
            return Err(Error::Broken);
        }
        Ok(())
    }

    pub(super) fn raw_member(
        &mut self,
        part: &Part,
    ) -> Result<(zip::read::ZipFile<'_>, &mut u64, u64)> {
        self.check(part)?;
        Ok(self.package.raw_member(part.name())?)
    }

    pub fn bytes(&mut self, part: &Part, limit: usize) -> Result<Vec<u8>> {
        self.check(part)?;
        Ok(self.package.bounded_bytes(part.name(), limit)?)
    }

    /// A required relationship must resolve to exactly one internal part.
    pub fn unique_part(&mut self, source: &Part, kind: &str, mime: &str) -> Result<Part> {
        self.optional_part(source, kind, mime)?.ok_or(Error::Broken)
    }

    /// Only absence at this source is optional. A malformed relationship,
    /// ambiguity (including external targets), or a missing part is an error.
    pub fn optional_part(&mut self, source: &Part, kind: &str, mime: &str) -> Result<Option<Part>> {
        if kind.is_empty() || mime.is_empty() {
            return Err(Error::Broken);
        }
        self.load_links(source)?;
        let mut ids = self.links[source.name()]
            .iter()
            .filter(|(_, rel)| rel.kind == kind)
            .map(|(id, _)| id);
        let Some(id) = ids.next().cloned() else {
            return Ok(None);
        };
        if ids.next().is_some() {
            return Err(Error::Broken);
        }
        match self.resolve(source, &id, kind, mime)? {
            Target::Internal(part) => Ok(Some(part)),
            Target::External => Err(Error::Unsupported),
        }
    }

    /// Even a declaration whose target is missing or misnamed is significant.
    pub(super) fn has_content_type(&self, mime: &str) -> bool {
        self.types.declares_content_type(mime)
    }

    fn load_links(&mut self, source: &Part) -> Result<()> {
        self.check(source)?;
        if !self.links.contains_key(source.name()) {
            // Missing .rels means no links. Explicit IDs and required kinds
            // still fail on a missing entry, even after a cached optional lookup.
            let links = opc::relationships(&mut self.package, source.name(), true)?;
            self.links.insert(source.name.clone(), links);
        }
        Ok(())
    }

    /// Relationship IDs and relative targets are scoped to their source.
    /// OPC discards external URLs and returns only the external marker.
    pub fn resolve(&mut self, source: &Part, id: &str, kind: &str, mime: &str) -> Result<Target> {
        if kind.is_empty() || mime.is_empty() {
            return Err(Error::Broken);
        }
        self.load_links(source)?;
        let rel = self.links[source.name()].get(id).ok_or(Error::Broken)?;
        if rel.kind != kind {
            return Err(Error::Broken);
        }
        let Some(name) = rel.target.as_deref() else {
            return Ok(Target::External);
        };
        if !self.package.names.contains(name) || self.types.content_type(name) != Some(mime) {
            return Err(Error::Broken);
        }
        Ok(Target::Internal(Part {
            owner: source.owner.clone(),
            name: Rc::from(name),
        }))
    }

    /// Enter only dependencies that require acyclic traversal. Sibling paths
    /// may reuse the same part, even after a failed visit.
    pub fn visit<T>(
        &mut self,
        role: &'static str,
        part: &Part,
        body: impl FnOnce(&mut Self) -> Result<T>,
    ) -> Result<T> {
        self.check(part)?;
        if self.path.iter().any(|(r, p)| *r == role && p == part) {
            return Err(Error::Cycle);
        }
        if self.path.len() >= 128 {
            return Err(Error::Limit);
        }
        self.path.push((role, part.clone()));
        let result = body(self);
        self.path.pop();
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    const BOTH: [Conformance; 2] = [Conformance::Transitional, Conformance::Strict];
    const SLIDE: &str = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml";

    fn fixture(class: Conformance, mime: &str, root: &str, extra: &str) -> Vec<u8> {
        let ns = class.relationships();
        let rels = |s: &str| format!("<Relationships xmlns='{}'>{s}</Relationships>", opc::REL);
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let mut write = |path: &str, xml: &str| {
            zip.start_file(path, FileOptions::default()).unwrap();
            zip.write_all(xml.as_bytes()).unwrap();
        };
        write("[Content_Types].xml",&format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/doc/start.xml' ContentType='{mime}'/><Default Extension='xml' ContentType='{SLIDE}'/><Default Extension='png' ContentType='image/png'/></Types>"));
        write(
            "_rels/.rels",
            &rels(&format!(
                "<Relationship Id='rId1' Type='{ns}/officeDocument' Target='doc/start.xml'/>"
            )),
        );
        write("doc/start.xml", root);
        write("doc/_rels/start.xml.rels", &rels(&format!("<Relationship Id='s' Type='{ns}/slide' Target='slides/a.xml'/><Relationship Id='rId1' Type='{ns}/image' Target='a.png'/><Relationship Id='ext' Type='{ns}/image' TargetMode='External' Target='https://example.invalid/x'/>{extra}")));
        write("doc/slides/a.xml", "<sld/>");
        write("doc/slides/_rels/a.xml.rels",&rels(&format!("<Relationship Id='rId1' Type='{ns}/image' Target='../b.png'/><Relationship Id='same' Type='{ns}/image' Target='../a.png'/><Relationship Id='back' Type='{ns}/officeDocument' Target='../start.xml'/>")));
        write("doc/a.png", "a");
        write("doc/b.png", "bb");
        zip.finish().unwrap().into_inner()
    }

    fn deck(class: Conformance, extra: &str) -> Document {
        let f = Format::PowerPoint;
        Document::open(fixture(
            class,
            f.mime(),
            &format!("<presentation xmlns='{}'/>", f.namespace(class)),
            extra,
        ))
        .unwrap()
    }

    fn internal(target: Result<Target>) -> Part {
        let Target::Internal(p) = target.unwrap() else {
            panic!("internal part expected")
        };
        p
    }

    #[test]
    fn nextpart_ok_optional_is_source_scoped_and_required_stays_required() {
        for class in BOTH {
            let ns = class.relationships();
            let mut doc = deck(
                class,
                &format!("<Relationship Id='arbitrary' Type='{ns}/styles' Target='slides/a.xml'/>"),
            );
            let main = doc.main().clone();
            let slide = doc.unique_part(&main, "slide", SLIDE).unwrap();
            assert_eq!(
                doc.optional_part(&main, "styles", SLIDE),
                Ok(Some(slide.clone()))
            );
            // A source with only unrelated links cannot inherit the main part's styles.
            assert_eq!(doc.optional_part(&slide, "styles", SLIDE), Ok(None));
            assert_eq!(doc.unique_part(&slide, "styles", SLIDE), Err(Error::Broken));
            let image = internal(doc.resolve(&slide, "rId1", "image", "image/png"));
            // This part has no .rels file at all.
            for _ in 0..2 {
                assert_eq!(doc.optional_part(&image, "styles", SLIDE), Ok(None));
                assert_eq!(doc.unique_part(&image, "styles", SLIDE), Err(Error::Broken));
                assert_eq!(
                    doc.resolve(&image, "rId1", "image", "image/png"),
                    Err(Error::Broken)
                );
            }
            assert_eq!(doc.unique_part(&main, "styles", SLIDE), Ok(slide));
            assert!(doc.has_content_type("IMAGE/PNG"));
            assert!(!doc.has_content_type("text/plain"));
        }
    }

    #[test]
    fn nextpart_reject_damaged_ambiguous_or_foreign_dependency() {
        for class in BOTH {
            let ns = class.relationships();
            let one = format!("<Relationship Id='x' Type='{ns}/styles' Target='slides/a.xml'/>");
            let external = format!("<Relationship Id='y' Type='{ns}/styles' TargetMode='External' Target='https://example.invalid/external'/>");
            for (rels, expected) in [
                (one.replace("a.xml", "missing.xml"), Error::Broken),
                (one.replace("slides/a.xml", "a.png"), Error::Broken),
                (one.replace("Id='x'", "Id='s'"), Error::Broken),
                (
                    format!("{one}{}", one.replace("Id='x'", "Id='y'")),
                    Error::Broken,
                ),
                (format!("{one}{external}"), Error::Broken),
                (external, Error::Unsupported),
                ("<Relationship/>".into(), Error::Broken),
                ("<bad>".into(), Error::Broken),
            ] {
                let mut doc = deck(class, &rels);
                let main = doc.main().clone();
                assert_eq!(doc.optional_part(&main, "styles", SLIDE), Err(expected));
                assert_eq!(doc.unique_part(&main, "styles", SLIDE), Err(expected));
            }
            let mut doc = deck(class, "");
            let main = doc.main().clone();
            assert_eq!(doc.optional_part(&main, "", SLIDE), Err(Error::Broken));
            assert_eq!(doc.optional_part(&main, "styles", ""), Err(Error::Broken));
            assert_eq!(
                deck(class, "").optional_part(&main, "styles", SLIDE),
                Err(Error::Broken)
            );
        }
    }

    #[test]
    fn implicit_ok_arbitrary_id() {
        for class in BOTH {
            let ns = class.relationships();
            for id in ["arbitrary", "rId804"] {
                let mut doc = deck(
                    class,
                    &format!("<Relationship Id='{id}' Type='{ns}/styles' Target='slides/a.xml'/>"),
                );
                let main = doc.main().clone();
                assert_eq!(
                    doc.unique_part(&main, "styles", SLIDE).unwrap().name(),
                    "doc/slides/a.xml"
                );
            }
        }
    }

    #[test]
    fn implicit_reject_ambiguous_external_missing_and_mime() {
        for class in BOTH {
            let ns = class.relationships();
            let one = format!("<Relationship Id='a' Type='{ns}/styles' Target='slides/a.xml'/>");
            let external = format!("<Relationship Id='b' Type='{ns}/styles' TargetMode='External' Target='https://example.invalid/x'/>");
            for extra in [
                String::new(),
                external.clone(),
                format!("{one}{external}"),
                format!("{one}{}", one.replace("Id='a'", "Id='b'")),
            ] {
                let mut doc = deck(class, &extra);
                let main = doc.main().clone();
                assert!(doc.unique_part(&main, "styles", SLIDE).is_err());
            }
            let mut doc = deck(class, &one);
            let main = doc.main().clone();
            assert!(doc.unique_part(&main, "styles", "image/png").is_err());
            assert!(deck(class, &one)
                .unique_part(&main, "styles", SLIDE)
                .is_err());
        }
    }

    #[test]
    fn c01_three_main_types_both_classes() {
        for (format, name, stem, mime) in [
            (
                Format::Word,
                "document",
                "wordprocessingml",
                "wordprocessingml.document",
            ),
            (
                Format::Excel,
                "workbook",
                "spreadsheetml",
                "spreadsheetml.sheet",
            ),
            (
                Format::PowerPoint,
                "presentation",
                "presentationml",
                "presentationml.presentation",
            ),
        ] {
            for class in BOTH {
                let ns = match class {
                    Conformance::Strict => format!("http://purl.oclc.org/ooxml/{stem}/main"),
                    Conformance::Transitional => {
                        format!("http://schemas.openxmlformats.org/{stem}/2006/main")
                    }
                };
                let mime = format!("application/vnd.openxmlformats-officedocument.{mime}.main+xml");
                let xml = format!("<z:{name} xmlns:z='{ns}'/>");
                let d = Document::open(fixture(class, &mime, &xml, "")).unwrap();
                assert_eq!((d.format(), d.conformance()), (format, class));
                assert_eq!(d.main_xml(), xml);
                assert_eq!(d.main().name(), "doc/start.xml");
                assert!(d.expanded_bytes() > xml.len() as u64);
                for bad in [
                    xml.replace(&ns, "urn:wrong"),
                    xml.replace(&format!("z:{name}"), "z:wrong"),
                ] {
                    assert!(matches!(
                        Document::open(fixture(class, &mime, &bad, "")),
                        Err(Error::Broken)
                    ));
                }
                assert!(matches!(
                    Document::open(fixture(class, "application/xml", &xml, "")),
                    Err(Error::Unsupported)
                ));
            }
        }
    }

    #[test]
    fn c01_source_local_ids_external_and_budget() {
        for class in BOTH {
            let mut d = deck(class, "");
            let main = d.main().clone();
            let slide = internal(d.resolve(&main, "s", "slide", SLIDE));
            let a = internal(d.resolve(&main, "rId1", "image", "image/png"));
            let b = internal(d.resolve(&slide, "rId1", "image", "image/png"));
            assert_ne!(a, b);
            let before = d.expanded_bytes();
            assert_eq!(
                d.resolve(&main, "ext", "image", "image/png"),
                Ok(Target::External)
            );
            assert_eq!(d.bytes(&b, 1), Err(Error::Limit));
            assert_eq!(d.expanded_bytes(), before);
            assert_eq!(d.bytes(&a, 1).unwrap(), b"a");
            assert_eq!(d.bytes(&b, 2).unwrap(), b"bb");
            assert_eq!(d.expanded_bytes(), before + 3);
            let mut other = deck(class, "");
            assert_ne!(other.main(), &main);
            assert_eq!(
                other.resolve(&main, "s", "slide", SLIDE),
                Err(Error::Broken)
            );
            assert_eq!(other.bytes(&a, 1), Err(Error::Broken));
        }
    }

    #[test]
    fn c01_reject_wrong_types_missing_duplicate_and_escape() {
        for class in BOTH {
            let mut d = deck(class, "");
            let main = d.main().clone();
            assert_eq!(d.resolve(&main, "s", "image", SLIDE), Err(Error::Broken));
            assert_eq!(
                d.resolve(&main, "s", "slide", "image/png"),
                Err(Error::Broken)
            );
            for (id, name) in [
                ("s", "a.png"),
                ("bad", "missing.png"),
                ("bad", "../../escape.png"),
            ] {
                let mut d = deck(
                    class,
                    &format!(
                        "<Relationship Id='{id}' Type='{}/image' Target='{name}'/>",
                        class.relationships()
                    ),
                );
                let main = d.main().clone();
                assert_eq!(
                    d.resolve(&main, id, "image", "image/png"),
                    Err(Error::Broken)
                );
            }
        }
    }

    #[test]
    fn c01_path_cycle_and_shared_descendant() {
        for class in BOTH {
            let mut d = deck(class, "");
            let main = d.main().clone();
            let slide = internal(d.resolve(&main, "s", "slide", SLIDE));
            let back =
                internal(d.resolve(&slide, "back", "officeDocument", Format::PowerPoint.mime()));
            let image = internal(d.resolve(&main, "rId1", "image", "image/png"));
            let same = internal(d.resolve(&slide, "same", "image", "image/png"));
            assert_eq!(image, same);
            assert_eq!(
                d.visit("tree", &main, |d| d.visit("tree", &slide, |d| d.visit(
                    "tree",
                    &back,
                    |_| Ok(())
                ))),
                Err(Error::Cycle)
            );
            d.visit("tree", &main, |d| {
                d.visit("metadata", &back, |_| Ok(()))?;
                d.visit("tree", &image, |_| Ok(()))?;
                d.visit("tree", &slide, |d| d.visit("tree", &same, |_| Ok(())))
            })
            .unwrap();
        }
    }

    #[test]
    fn c04_cumulative_bound_including_repeated_reads() {
        use crate::ooxml::{Lane, Step};
        for class in BOTH {
            let mut doc = deck(class, "");
            let part = doc.main().clone();
            let len = doc.main_xml().len();
            let lane = Lane::new(len);
            let max = 512u64 << 20;
            doc.package.read_bytes = max - len as u64;
            let mut job = lane.start(&mut doc, &part).unwrap();
            let t = job.ticket();
            while let Step::Pending(_) = job.step(&t).unwrap() {}
            let xml = job.publish(&t).unwrap();
            drop(job);
            assert_eq!(doc.expanded_bytes(), max);
            assert_eq!(doc.main_xml().as_bytes(), xml);
            assert!(matches!(lane.start(&mut doc, &part), Err(Error::Limit)));
            assert_eq!((lane.reserved(), lane.returns()), (None, 1));
        }
    }
}
