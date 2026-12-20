//! Hand-audited main-part subset of ECMA-376 5e wml/sml/pml.
//! Structural projection only, never a certificate of full XSD validity.
use super::{walk, Attr, Conformance, Document, Error, Event, Format, Result};
use Kind::*;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Doc,
    Body,
    Paragraph,
    Run,
    Text,
    BlockControl,
    InlineControl,
    Blocks,
    Inlines,
    Book,
    Sheets,
    Sheet,
    Presentation,
    SlideList,
    SlideId,
    NotesSize,
}
#[derive(Debug, PartialEq, Eq)]
pub struct Declaration {
    pub kind: Kind,
    pub offset: usize,
    pub depth: usize,
    pub default_visible: bool,
}
#[derive(Clone, Copy)]
struct Frame {
    kind: Kind,
    last: Option<Kind>,
}
impl Frame {
    fn child(&mut self, tag: &str) -> Result<Kind> {
        let prev = self.last;
        let k = match (self.kind, tag) {
            (Doc, "body") if prev.is_none() => Body,
            (Body | Blocks, "p") => Paragraph,
            (Paragraph | Inlines, "r") => Run,
            (Run, "t") => Text,
            (Body | Blocks, "sdt") => BlockControl,
            (Paragraph | Inlines, "sdt") => InlineControl,
            (BlockControl, "sdtContent") if prev.is_none() => Blocks,
            (InlineControl, "sdtContent") if prev.is_none() => Inlines,
            (Book, "sheets") if prev.is_none() => Sheets,
            (Sheets, "sheet") => Sheet,
            (Presentation, "sldIdLst") if prev.is_none() => SlideList,
            (SlideList, "sldId") => SlideId,
            (Presentation, "notesSz") if prev != Some(NotesSize) => NotesSize,
            (
                _,
                "body" | "p" | "r" | "t" | "sdt" | "sdtContent" | "sheets" | "sheet" | "sldIdLst"
                | "sldId" | "notesSz",
            ) => return Err(Error::Broken),
            _ => return Err(Error::Unsupported),
        };
        self.last = Some(k);
        Ok(k)
    }
    fn close(self) -> Result<()> {
        match (self.kind, self.last) {
            (Book | Sheets, None) => Err(Error::Broken),
            (Presentation, k) if k != Some(NotesSize) => Err(Error::Broken),
            _ => Ok(()),
        }
    }
}

fn attributes(k: Kind, rel: &str, attrs: &[Attr<'_>]) -> Result<bool> {
    let mut fields = 0;
    for a in attrs {
        let v = a.value;
        let field = match (k, a.name.uri, a.name.local) {
            (Sheet | SlideId, u, "id") if u == rel && !v.is_empty() => 1,
            (Sheet, "", "name") if !v.is_empty() => 2,
            (Sheet, "", "sheetId") if v.parse::<u32>().is_ok() => 4,
            (Sheet, "", "state") if matches!(v, "visible" | "hidden" | "veryHidden") => 8,
            (SlideId, "", "id") if matches!(v.parse::<u32>(), Ok(256..=2147483647)) => 2,
            (NotesSize, "", "cx" | "cy") if matches!(v.parse::<u64>(), Ok(0..=27273042316900)) => {
                if a.name.local == "cx" {
                    1
                } else {
                    2
                }
            }
            (
                Sheet | SlideId | NotesSize,
                "",
                "name" | "id" | "sheetId" | "state" | "cx" | "cy",
            ) => return Err(Error::Broken),
            _ => return Err(Error::Unsupported),
        };
        if fields & field != 0 {
            return Err(Error::Broken);
        }
        fields |= field;
    }
    let required = match k {
        Sheet => 7,
        SlideId | NotesSize => 3,
        _ => 0,
    };
    if fields & required != required {
        return Err(Error::Broken);
    }
    Ok(k == Sheet && fields & 8 == 0)
}

#[derive(Debug, Clone, Copy)]
pub enum Reader {
    Tree,
    Sequential,
}

/// The sequential path accepts a restricted plain-XML vocabulary. The tree
/// path also accepts MCE. Neither exposes provisional declarations on error.
pub fn inspect(
    xml: &str,
    format: Format,
    class: Conformance,
    reader: Reader,
) -> Result<Vec<Declaration>> {
    let uri = format.namespace(class);
    let rel = class.relationships();
    let mut frames: Vec<Frame> = Vec::new();
    let mut out = Vec::new();
    let emit = |e: Event<'_>| {
        match e {
            Event::Start {
                name,
                attrs,
                offset,
            } => {
                if name.uri != uri {
                    return Err(Error::Unsupported);
                }
                let kind = match frames.last_mut() {
                    Some(f) => f.child(name.local)?,
                    None if out.is_empty() && name.local == format.root() => match format {
                        Format::Word => Doc,
                        Format::Excel => Book,
                        Format::PowerPoint => Presentation,
                    },
                    None => return Err(Error::Broken),
                };
                let default_visible = attributes(kind, rel, &attrs)?;
                out.try_reserve(1).map_err(|_| Error::Limit)?;
                out.push(Declaration {
                    kind,
                    offset,
                    depth: frames.len(),
                    default_visible,
                });
                frames.push(Frame { kind, last: None });
            }
            Event::End { .. } => frames.pop().ok_or(Error::Broken)?.close()?,
            Event::Text { value, .. }
                if !matches!(frames.last().map(|x| x.kind), Some(Text))
                    && !value.trim_matches([' ', '\t', '\n', '\r']).is_empty() =>
            {
                return Err(Error::Broken)
            }
            _ => {}
        }
        Ok(())
    };
    match reader {
        Reader::Tree => walk(xml, &[uri, rel], emit)?,
        Reader::Sequential => super::stream::walk_plain(xml, emit)?,
    }
    if out.is_empty() || !frames.is_empty() {
        return Err(Error::Broken);
    }
    Ok(out)
}

impl Document {
    pub fn inspect_main(&self, reader: Reader) -> Result<Vec<Declaration>> {
        inspect(self.main_xml(), self.format(), self.conformance(), reader)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn both(format: Format, content: &str, expect: Result<Vec<Kind>>) {
        for class in [Conformance::Strict, Conformance::Transitional] {
            let xml = format!(
                "<{0} xmlns='{1}' xmlns:r='{2}'>{3}</{0}>",
                format.root(),
                format.namespace(class),
                class.relationships(),
                content
            );
            let tree = inspect(&xml, format, class, Reader::Tree);
            assert_eq!(
                tree,
                inspect(&xml, format, class, Reader::Sequential),
                "{xml}"
            );
            assert_eq!(
                tree.map(|v| v.iter().map(|d| d.kind).collect()),
                expect,
                "{xml}"
            );
        }
    }
    #[test]
    fn c03_control_context() {
        both(Format::Word,"<body><sdt><sdtContent><p><sdt><sdtContent><r><t>A</t></r></sdtContent></sdt></p></sdtContent></sdt></body>",
            Ok(vec![Doc,Body,BlockControl,Blocks,Paragraph,InlineControl,Inlines,Run,Text]));
        both(Format::Word, "<body/><body/>", Err(Error::Broken));
        both(
            Format::Word,
            "<body><p><sdt><sdtContent><p/></sdtContent></sdt></p></body>",
            Err(Error::Broken),
        );
        both(Format::Word, "<body><tbl/></body>", Err(Error::Unsupported));
    }
    #[test]
    fn c03_sheets() {
        both(
            Format::Excel,
            "<sheets><sheet name='Data' sheetId='1' r:id='s'/></sheets>",
            Ok(vec![Book, Sheets, Sheet]),
        );
        for bad in [
            "",
            "<sheets/>",
            "<sheets><sheet name='x' sheetId='1'/></sheets>",
            "<sheets><sheet name='x' sheetId='1' state='bad' r:id='a'/></sheets>",
        ] {
            both(Format::Excel, bad, Err(Error::Broken));
        }
        let f = Format::Excel;
        let c = Conformance::Strict;
        let xml=format!("<x:workbook xmlns:x='{}' xmlns:q='{}'><x:sheets><x:sheet name='A' sheetId='1' q:id='s'/><x:sheet name='B' sheetId='2' q:id='t' state='visible'/></x:sheets></x:workbook>",f.namespace(c),c.relationships());
        for reader in [Reader::Tree, Reader::Sequential] {
            let decls = inspect(&xml, f, c, reader).unwrap();
            assert!(decls[2].default_visible);
            assert!(!decls[3].default_visible);
        }
    }
    #[test]
    fn c03_order_and_bounds() {
        let good = "<sldIdLst><sldId id='256' r:id='s1'/></sldIdLst><notesSz cx='1' cy='2'/>";
        both(
            Format::PowerPoint,
            good,
            Ok(vec![Presentation, SlideList, SlideId, NotesSize]),
        );
        for bad in [
            good.replace("256", "255"),
            good.replace("256", "2147483648"),
            good.replace("r:id", "id"),
            "<sldIdLst/>".into(),
            "<notesSz cx='1' cy='2'/><sldIdLst/>".into(),
        ] {
            both(Format::PowerPoint, &bad, Err(Error::Broken));
        }
    }
    #[test]
    fn c03_stream_limits() {
        let class = Conformance::Strict;
        let f = Format::Word;
        let root = format!("<document xmlns='{}'>", f.namespace(class));
        for suffix in [
            "<body></document>",
            "<body/></document><document/>",
            "<body/><body/></document>",
        ] {
            assert!(inspect(&(root.clone() + suffix), f, class, Reader::Sequential).is_err());
        }
        both(
            f,
            &format!(
                "<body>{}<p/>{}</body>",
                "<sdt><sdtContent>".repeat(64),
                "</sdtContent></sdt>".repeat(64)
            ),
            Err(Error::Limit),
        );
    }
}
