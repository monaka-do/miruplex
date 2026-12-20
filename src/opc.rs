//! Office Open XML package metadata shared by document readers.
//! All reads use the caller's Package and its cumulative expansion budget.
use crate::package::{parse, resolve, Package, Result, BROKEN, LIMIT};
use std::collections::BTreeMap;

pub(crate) const REL: &str = "http://schemas.openxmlformats.org/package/2006/relationships";
const TYPES: &str = "http://schemas.openxmlformats.org/package/2006/content-types";
pub(crate) const OFFICE: [&str; 2] = [
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://purl.oclc.org/ooxml/officeDocument/relationships",
];

pub(crate) struct Relationship {
    pub kind: String,
    // External targets are never retained or fetched.
    pub target: Option<String>,
}

/// Scope IDs to the source part. Convert in place so format-specific
/// metadata never needs a second relationship map.
pub(crate) fn relationships<T: From<Relationship>>(
    pkg: &mut Package,
    source: &str,
    optional: bool,
) -> Result<BTreeMap<String, T>> {
    let name = if source.is_empty() {
        "_rels/.rels".to_owned()
    } else if let Some((dir, leaf)) = source.rsplit_once('/') {
        format!("{dir}/_rels/{leaf}.rels")
    } else {
        format!("_rels/{source}.rels")
    };
    let mut result = BTreeMap::new();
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
                .insert(id.to_owned(), Relationship { kind, target }.into())
                .is_some()
        {
            return Err(BROKEN);
        }
    }
    Ok(result)
}

/// A single internal officeDocument part, with package-wide type lookup.
/// The format reader must also validate its own root element and namespace.
pub(crate) struct OfficeDocument {
    pub main: String,
    overrides: BTreeMap<String, String>,
    defaults: BTreeMap<String, String>,
}

impl OfficeDocument {
    pub fn read(pkg: &mut Package) -> Result<Self> {
        let roots = relationships::<Relationship>(pkg, "", false)?;
        let mut mains = roots.into_values().filter(|r| r.kind == "officeDocument");
        let main = mains.next().and_then(|r| r.target).ok_or(BROKEN)?;
        if mains.next().is_some() || !pkg.names.contains(&main) {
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
                if overrides.insert(path.to_owned(), t.to_owned()).is_some() {
                    return Err(BROKEN);
                }
            } else if n.has_tag_name((TYPES, "Default")) {
                let ext = n.attribute("Extension").ok_or(BROKEN)?;
                if defaults.insert(ext.to_owned(), t.to_owned()).is_some() {
                    return Err(BROKEN);
                }
            }
        }
        Ok(Self {
            main,
            overrides,
            defaults,
        })
    }

    /// A declaration alone is enough to make an optional sensitive part
    /// suspect. Do not infer its absence from an unmatched ZIP path or suffix.
    #[cfg(any(test, feature = "ooxml-prototype"))]
    pub(crate) fn declares_content_type(&self, mime: &str) -> bool {
        self.overrides
            .values()
            .chain(self.defaults.values())
            .any(|ty| {
                ty.split(';')
                    .next()
                    .unwrap_or_default()
                    .trim()
                    .eq_ignore_ascii_case(mime)
            })
    }

    pub fn content_type(&self, name: &str) -> Option<&str> {
        self.overrides
            .get(name)
            .or_else(|| self.defaults.get(name.rsplit_once('.')?.1))
            .map(String::as_str)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    fn package(files: &[(&str, &str)]) -> Package {
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        for &(name, text) in files {
            zip.start_file(name, FileOptions::default()).unwrap();
            zip.write_all(text.as_bytes()).unwrap();
        }
        Package::open(zip.finish().unwrap().into_inner()).unwrap()
    }

    fn root_rels(path: &str) -> String {
        format!("<Relationships xmlns='{REL}'><Relationship Id='r1' Type='{}/officeDocument' Target='{path}'/></Relationships>", OFFICE[0])
    }

    #[test]
    fn word_main_needs_no_part_relationships() {
        let path = "word/document.xml";
        let mime =
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml";
        let root = root_rels(path);
        let ct = format!("<Types xmlns='{TYPES}'><Default Extension='xml' ContentType='application/xml'/><Override PartName='/{path}' ContentType='{mime}'/></Types>");
        let mut pkg = package(&[
            ("_rels/.rels", &root),
            ("[Content_Types].xml", &ct),
            (path, "<document/>"),
        ]);
        let doc = OfficeDocument::read(&mut pkg).unwrap();
        assert_eq!(doc.main, path);
        assert_eq!(doc.content_type(path), Some(mime));
        assert_eq!(doc.content_type("word/other.xml"), Some("application/xml"));
        assert!(relationships::<Relationship>(&mut pkg, path, true)
            .unwrap()
            .is_empty());
        assert!(relationships::<Relationship>(&mut pkg, path, false).is_err());
        assert_eq!(pkg.read_bytes, (ct.len() + root.len()) as u64);
    }

    #[test]
    fn workbook_relationship_ids_are_local_and_external_targets_are_discarded() {
        let path = "xl/workbook.xml";
        let mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml";
        let ct = format!(
            "<Types xmlns='{TYPES}'><Override PartName='/{path}' ContentType='{mime}'/></Types>"
        );
        let rels = format!("<Relationships xmlns='{REL}'><Relationship Id='r1' Type='{0}/worksheet' Target='worksheets/sheet1.xml'/><Relationship Id='r2' Type='{0}/externalLink' TargetMode='External' Target='https://example.invalid/external'/></Relationships>", OFFICE[1]);
        let mut pkg = package(&[
            ("_rels/.rels", &root_rels(path)),
            ("[Content_Types].xml", &ct),
            (path, "<workbook/>"),
            ("xl/_rels/workbook.xml.rels", &rels),
            ("xl/worksheets/sheet1.xml", "<worksheet/>"),
        ]);
        let doc = OfficeDocument::read(&mut pkg).unwrap();
        assert_eq!(doc.content_type(&doc.main), Some(mime));
        let refs = relationships::<Relationship>(&mut pkg, &doc.main, false).unwrap();
        assert_eq!(refs["r1"].kind, "worksheet");
        assert_eq!(
            refs["r1"].target.as_deref(),
            Some("xl/worksheets/sheet1.xml")
        );
        assert_eq!(refs["r2"].target, None);
    }

    #[test]
    fn reject_ambiguous_external_and_missing_main() {
        let main = "word/document.xml";
        let root = root_rels(main);
        let ct = format!("<Types xmlns='{TYPES}'><Default Extension='xml' ContentType='application/xml'/></Types>");
        let extra = format!(
            "<Relationship Id='r2' Type='{}/officeDocument' Target='{main}'/>",
            OFFICE[0]
        );
        for rels in [
            root_rels("../outside"),
            root_rels("missing"),
            root.replace("Target=", "TargetMode='External' Target="),
            root.replace("</Relationships>", &format!("{extra}</Relationships>")),
            root.replace("</Relationships>", &format!("{extra}</Relationships>"))
                .replace("r2", "r1"),
        ] {
            let mut pkg = package(&[
                ("_rels/.rels", &rels),
                ("[Content_Types].xml", &ct),
                (main, "<document/>"),
            ]);
            assert!(matches!(OfficeDocument::read(&mut pkg), Err(BROKEN)));
        }
    }

    #[test]
    fn nextopc_detect_declared_type_without_guessing_names() {
        let path = "word/main.xml";
        let ct = format!("<Types xmlns='{TYPES}'><Default Extension='StY' ContentType='application/test; p=1'/><Override PartName='/other.XML' ContentType='application/other'/></Types>");
        let mut pkg = package(&[
            ("_rels/.rels", &root_rels(path)),
            ("[Content_Types].xml", &ct),
            (path, "<document/>"),
        ]);
        let doc = OfficeDocument::read(&mut pkg).unwrap();
        assert!(doc.declares_content_type("application/TEST"));
        assert!(doc.declares_content_type("application/other"));
        assert!(!doc.declares_content_type("application/unknown"));
    }

    #[test]
    fn reject_duplicate_content_types() {
        for entry in [
            "<Override PartName='/xl/workbook.xml' ContentType='application/xml'/>",
            "<Default Extension='xml' ContentType='application/xml'/>",
        ] {
            let ct = format!("<Types xmlns='{TYPES}'>{entry}{entry}</Types>");
            let mut pkg = package(&[
                ("_rels/.rels", &root_rels("xl/workbook.xml")),
                ("[Content_Types].xml", &ct),
                ("xl/workbook.xml", "<workbook/>"),
            ]);
            assert!(matches!(OfficeDocument::read(&mut pkg), Err(BROKEN)));
        }
    }
}
