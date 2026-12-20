//! Experimental consumer. Do not ship the double DOM traversal.
use super::{
    schema::{Kind, Reader},
    *,
};
use std::io::{Cursor, Write};
use zip::{write::FileOptions, ZipWriter};

fn dependency(f: Format) -> (&'static str, &'static str) {
    match f {
        Format::Word => unreachable!(),
        Format::Excel => (
            "worksheet",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml",
        ),
        Format::PowerPoint => (
            "slide",
            "application/vnd.openxmlformats-officedocument.presentationml.slide+xml",
        ),
    }
}

fn outline(doc: &mut Document) -> Result<(usize, Vec<Part>)> {
    let declarations = doc.inspect_main(Reader::Tree)?;
    let paragraphs = declarations
        .iter()
        .filter(|d| d.kind == Kind::Paragraph)
        .count();
    let mut starts = declarations.iter();
    let uri = doc.format().namespace(doc.conformance());
    let rel = doc.conformance().relationships();
    let mut ids = Vec::new();
    walk(doc.main_xml(), &[uri, rel], |event| {
        if let Event::Start { attrs, offset, .. } = event {
            let d = starts.next().ok_or(Error::Broken)?;
            if offset != d.offset {
                return Err(Error::Broken);
            }
            if matches!(d.kind, Kind::Sheet | Kind::SlideId) {
                let id = attrs
                    .iter()
                    .find(|a| {
                        a.name
                            == (Name {
                                uri: rel,
                                local: "id",
                            })
                    })
                    .ok_or(Error::Broken)?;
                ids.push(id.value.to_owned());
            }
        }
        Ok(())
    })?;
    if starts.next().is_some() {
        return Err(Error::Broken);
    }
    let main = doc.main().clone();
    let mut children = Vec::new();
    for id in ids {
        let (kind, mime) = dependency(doc.format());
        match doc.resolve(&main, &id, kind, mime)? {
            Target::Internal(part) => children.push(part),
            Target::External => return Err(Error::Unsupported),
        }
    }
    Ok((paragraphs, children))
}

fn sample(f: Format, c: Conformance, wrong: bool) -> Document {
    let uri = f.namespace(c);
    let r = c.relationships();
    let root = f.root();
    let (open, chosen, hidden, close) = match f {
        Format::Word => (
            "<body>",
            "<sdt><sdtContent><p/></sdtContent></sdt>",
            "<p/><p/>",
            "</body>",
        ),
        Format::Excel => (
            "<sheets>",
            "<sheet name='A' sheetId='1' r:id='ref'/>",
            "<sheet name='B' sheetId='2' r:id='missing'/>",
            "</sheets>",
        ),
        Format::PowerPoint => (
            "<sldIdLst>",
            "<sldId id='256' r:id='ref'/>",
            "<sldId id='257' r:id='missing'/>",
            "</sldIdLst><notesSz cx='1' cy='2'/>",
        ),
    };
    let xml=format!("<{root} xmlns='{uri}' xmlns:r='{r}' xmlns:mc='http://schemas.openxmlformats.org/markup-compatibility/2006' xmlns:u='urn:future'>{open}<mc:AlternateContent><mc:Choice Requires='u'>{hidden}</mc:Choice><mc:Fallback>{chosen}</mc:Fallback></mc:AlternateContent>{close}</{root}>");
    let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
    let mut write = |path: &str, text: &str| {
        zip.start_file(path, FileOptions::default()).unwrap();
        zip.write_all(text.as_bytes()).unwrap();
    };
    let rels = |id: &str, kind: &str, target: &str| {
        format!("<Relationships xmlns='{}'><Relationship Id='{id}' Type='{r}/{kind}' Target='{target}'/></Relationships>",crate::opc::REL)
    };
    write(
        "_rels/.rels",
        &rels("office", "officeDocument", "doc/main.xml"),
    );
    write("doc/main.xml", &xml);
    let mut types=format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/doc/main.xml' ContentType='{}'/>",f.mime());
    if f != Format::Word {
        let (kind, mime) = dependency(f);
        let child = if f == Format::Excel {
            "worksheet"
        } else {
            "sld"
        };
        types.push_str(&format!(
            "<Override PartName='/doc/child.xml' ContentType='{mime}'/>"
        ));
        write(
            "doc/_rels/main.xml.rels",
            &rels("ref", if wrong { "image" } else { kind }, "child.xml"),
        );
        write(
            "doc/child.xml",
            &format!(
                "<{child} xmlns='{uri}'><!--{}--></{child}>",
                "x".repeat(20000)
            ),
        );
    }
    types.push_str("</Types>");
    write("[Content_Types].xml", &types);
    Document::open(zip.finish().unwrap().into_inner()).unwrap()
}

#[test]
fn integration_selected_content_only() {
    for c in [Conformance::Strict, Conformance::Transitional] {
        for f in [Format::Word, Format::Excel, Format::PowerPoint] {
            let mut doc = sample(f, c, false);
            let (paragraphs, parts) = outline(&mut doc).unwrap();
            if f == Format::Word {
                assert_eq!(paragraphs, 1);
                assert!(parts.is_empty());
                continue;
            }
            assert_eq!(parts.len(), 1);
            let lane = Lane::new(32000);
            let mut job = lane.start(&mut doc, &parts[0]).unwrap();
            let t = job.ticket();
            assert!(matches!(job.step(&t).unwrap(), Step::Pending(_)));
            while matches!(job.step(&t).unwrap(), Step::Pending(_)) {}
            let bytes = job.publish(&t).unwrap();
            let xml = roxmltree::Document::parse(std::str::from_utf8(&bytes).unwrap()).unwrap();
            assert!(xml.root_element().has_tag_name((
                f.namespace(c),
                if f == Format::Excel {
                    "worksheet"
                } else {
                    "sld"
                }
            )));
        }
    }
}

#[test]
fn integration_mistyped_selected_relationship() {
    for c in [Conformance::Strict, Conformance::Transitional] {
        for f in [Format::Excel, Format::PowerPoint] {
            assert!(matches!(
                outline(&mut sample(f, c, true)),
                Err(Error::Broken)
            ));
        }
    }
}
