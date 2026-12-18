//! Only immutable layout, master and theme parts are shared across slides.
//! Each Deck owns its own slots. Never cache a rendered scene or slide media.
use super::{links, parse, related, Links, Package, Result};
use roxmltree::Document;
use std::rc::Rc;

self_cell::self_cell! {
    // The tree borrows its original UTF-8 text. Both are dropped together.
    pub(super) struct Parsed {
        owner: String,
        #[covariant]
        dependent: Document,
    }
}

// Retain one small part per role. Also bound the delimiter counts used by
// roxmltree to reserve node and attribute storage. Larger parts still render.
const XML_BYTES: usize = 32 * 1024;
const XML_DELIMITERS: usize = 2048;
const REL_BYTES: u64 = 16 * 1024;
const REL_COUNT: usize = 128;

struct Slot<T>(Option<(String, Rc<T>)>);

impl<T> Default for Slot<T> {
    fn default() -> Self {
        Self(None)
    }
}

impl<T> Slot<T> {
    fn get(
        &mut self,
        path: Option<&str>,
        read: impl FnOnce(&str) -> Result<(T, bool)>,
    ) -> Result<Option<Rc<T>>> {
        let Some(path) = path else {
            self.0 = None;
            return Ok(None);
        };
        if let Some((key, value)) = &self.0 {
            if key == path {
                return Ok(Some(Rc::clone(value)));
            }
        }
        self.0 = None;
        let (value, retain) = read(path)?;
        let value = Rc::new(value);
        if retain {
            self.0 = Some((path.to_owned(), Rc::clone(&value)));
        }
        Ok(Some(value))
    }
}

impl Slot<Links> {
    fn relations(&mut self, pkg: &mut Package, path: Option<&str>) -> Result<Option<Rc<Links>>> {
        self.get(path, |source| {
            let before = pkg.read_bytes;
            let refs = links(pkg, source, true)?;
            let small = pkg.read_bytes - before <= REL_BYTES && refs.len() <= REL_COUNT;
            Ok((refs, small))
        })
    }
}

impl Slot<Parsed> {
    fn document(&mut self, pkg: &mut Package, path: Option<&str>) -> Result<Option<Rc<Parsed>>> {
        self.get(path, |name| {
            let xml = pkg.xml(name)?;
            let small = xml.len() <= XML_BYTES
                && xml.bytes().filter(|c| matches!(c, b'<' | b'=')).count() <= XML_DELIMITERS;
            let doc = Parsed::try_new(xml, |s| parse(s))?;
            Ok((doc, small))
        })
    }
}

#[derive(Default)]
pub(super) struct Cache {
    layout_refs: Slot<Links>,
    master_refs: Slot<Links>,
    layout: Slot<Parsed>,
    master: Slot<Parsed>,
    theme: Slot<Parsed>,
}

pub(super) struct Parts {
    pub layout: Option<String>,
    pub master: Option<String>,
    pub theme: Option<String>,
    pub refs: [Option<Rc<Links>>; 2],
    pub docs: [Option<Rc<Parsed>>; 3],
}

impl Cache {
    pub(super) fn load(&mut self, pkg: &mut Package, refs: &Links) -> Result<Parts> {
        let layout = related(pkg, refs, "slideLayout")?;
        let layout_refs = self.layout_refs.relations(pkg, layout.as_deref())?;
        let master = match &layout_refs {
            Some(map) => related(pkg, map, "slideMaster")?,
            None => None,
        };
        let master_refs = self.master_refs.relations(pkg, master.as_deref())?;
        let theme = match &master_refs {
            Some(map) => related(pkg, map, "theme")?,
            None => None,
        };
        let docs = [
            self.layout.document(pkg, layout.as_deref())?,
            self.master.document(pkg, master.as_deref())?,
            self.theme.document(pkg, theme.as_deref())?,
        ];
        Ok(Parts {
            layout,
            master,
            theme,
            refs: [layout_refs, master_refs],
            docs,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::pptx::{Link, OFFICE, REL};
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    fn package(files: &[(&str, &str)]) -> Package {
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        for &(name, xml) in files {
            zip.start_file(name, FileOptions::default()).unwrap();
            zip.write_all(xml.as_bytes()).unwrap();
        }
        Package::open(zip.finish().unwrap().into_inner()).unwrap()
    }

    fn slide(path: &str) -> Links {
        Links::from([(
            "r1".into(),
            Link {
                kind: "slideLayout".into(),
                target: Some(path.into()),
                page: None,
            },
        )])
    }

    #[test]
    fn reuse_only_matching_parts_and_clear_missing_ancestors() {
        let rel = |kind: &str, target: &str| {
            format!(
            "<Relationships xmlns='{REL}'><Relationship Id='r1' Type='{}/{kind}' Target='{target}'/></Relationships>", OFFICE[0])
        };
        let mut pkg = package(&[
            ("a.xml", "<a/>"),
            ("b.xml", "<b/>"),
            ("master.xml", "<master/>"),
            ("theme.xml", "<theme/>"),
            ("_rels/a.xml.rels", &rel("slideMaster", "master.xml")),
            ("_rels/b.xml.rels", &rel("slideMaster", "master.xml")),
            ("_rels/master.xml.rels", &rel("theme", "theme.xml")),
        ]);
        let mut cache = Cache::default();
        let first = cache.load(&mut pkg, &slide("a.xml")).unwrap();
        let read = pkg.read_bytes;
        let again = cache.load(&mut pkg, &slide("a.xml")).unwrap();
        assert_eq!(read, pkg.read_bytes);
        assert_eq!(again.theme.as_deref(), Some("theme.xml"));
        let second = cache.load(&mut pkg, &slide("b.xml")).unwrap();
        let doc = |p: &Parts, i: usize| Rc::clone(p.docs[i].as_ref().unwrap());
        assert!(!Rc::ptr_eq(&doc(&first, 0), &doc(&second, 0)));
        for i in 1..=2 {
            assert!(Rc::ptr_eq(&doc(&first, i), &doc(&second, i)));
        }
        let empty = cache.load(&mut pkg, &Links::new()).unwrap();
        assert!(empty.docs.iter().all(Option::is_none));
        assert!(empty.refs.iter().all(Option::is_none));
        let before = pkg.read_bytes;
        cache.load(&mut pkg, &slide("a.xml")).unwrap();
        assert_eq!(pkg.read_bytes - before, read);
    }

    #[test]
    fn oversized_and_invalid_parts_are_not_retained() {
        let big = format!("<x>{}</x>", " ".repeat(XML_BYTES));
        let dense = format!("<x>{}</x>", "<y/>".repeat(XML_DELIMITERS));
        let rels = format!(
            "<Relationships xmlns='{REL}'>{}</Relationships>",
            " ".repeat(REL_BYTES as usize)
        );
        let mut pkg = package(&[
            ("big.xml", &big),
            ("dense.xml", &dense),
            ("bad.xml", "<bad>"),
            ("_rels/big.xml.rels", &rels),
        ]);
        let mut cache = Cache::default();
        for _ in 0..2 {
            let before = pkg.read_bytes;
            cache.load(&mut pkg, &slide("big.xml")).unwrap();
            cache.load(&mut pkg, &slide("big.xml")).unwrap();
            assert_eq!(pkg.read_bytes - before, 2 * (big.len() + rels.len()) as u64);
            cache.load(&mut pkg, &slide("dense.xml")).unwrap();
            assert!(cache.layout.0.is_none());
            assert!(cache.load(&mut pkg, &slide("bad.xml")).is_err());
            assert!(cache.layout.0.is_none());
        }
    }
}
