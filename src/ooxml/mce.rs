//! Bounded DOM traversal. Output is provisional until walk returns Ok.
use super::{Error, Result};
use crate::package;
use roxmltree::Node;

const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
const XML: &str = "http://www.w3.org/XML/1998/namespace";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Name<'a> {
    pub uri: &'a str,
    pub local: &'a str,
}
#[derive(Debug)]
pub struct Attr<'a> {
    pub name: Name<'a>,
    pub value: &'a str,
}
#[derive(Debug)]
pub enum Event<'a> {
    Start {
        name: Name<'a>,
        attrs: Vec<Attr<'a>>,
        offset: usize,
    },
    Text {
        value: &'a str,
        offset: usize,
    },
    End {
        name: Name<'a>,
        offset: usize,
    },
}

/// Byte offsets in the decoded XML, End points just past the element.
/// The callback may abort by returning Err. Only copy values needed later.
pub fn walk(
    xml: &str,
    understood: &[&str],
    emit: impl FnMut(Event<'_>) -> Result<()>,
) -> Result<()> {
    CheckedXml::parse(xml)?.walk(understood, emit)
}

/// Only this module can construct the wrapper. Both the byte ceiling and
/// package XML preflight apply even to branches discarded by MCE.
pub(super) struct CheckedXml<'a>(roxmltree::Document<'a>);

impl<'a> CheckedXml<'a> {
    pub(super) fn parse(xml: &'a str) -> Result<Self> {
        if xml.len() > package::INPUT {
            return Err(Error::Limit);
        }
        let doc = package::parse(xml)?;
        #[cfg(test)]
        if doc.root_element().tag_name().name() == "sld" {
            SLIDE_PARSES.with(|n| n.set(n.get() + 1));
        }
        Ok(Self(doc))
    }

    pub(super) fn root(&self) -> Node<'_, 'a> {
        self.0.root_element()
    }

    pub(super) fn walk(
        &self,
        understood: &[&str],
        mut emit: impl FnMut(Event<'_>) -> Result<()>,
    ) -> Result<()> {
        Scope {
            understood,
            ignored: vec![],
            process: vec![],
        }
        .element(self.root(), &mut emit)
    }
}

#[cfg(test)]
thread_local! {
    pub(super) static SLIDE_PARSES: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

fn resolve<'a>(n: Node<'a, '_>, prefix: &str) -> Result<&'a str> {
    if prefix == "xml" {
        return Ok(XML);
    }
    n.lookup_namespace_uri(Some(prefix))
        .filter(|v| !v.is_empty())
        .ok_or(Error::Broken)
}

fn words(s: &str) -> Result<impl Iterator<Item = &str>> {
    if s.is_empty() || s.split_ascii_whitespace().next().is_none() {
        return Err(Error::Broken);
    }
    if s.len() > 4096 {
        return Err(Error::Limit);
    }
    Ok(s.split_ascii_whitespace())
}

#[derive(Clone)]
struct Scope<'a> {
    understood: &'a [&'a str],
    ignored: Vec<&'a str>,
    process: Vec<Name<'a>>,
}

impl<'a> Scope<'a> {
    fn knows(&self, uri: &str) -> bool {
        matches!(uri, XML | MC) || self.understood.contains(&uri)
    }

    fn scoped(&self, n: Node<'a, '_>) -> Result<Self> {
        let mut next = self.clone();
        if let Some(raw) = n.attribute((MC, "MustUnderstand")) {
            for prefix in words(raw)? {
                if !self.knows(resolve(n, prefix)?) {
                    return Err(Error::Unsupported);
                }
            }
        }
        if let Some(raw) = n.attribute((MC, "Ignorable")) {
            for prefix in words(raw)? {
                let uri = resolve(n, prefix)?;
                if matches!(uri, MC | XML) {
                    return Err(Error::Broken);
                }
                next.ignored.push(uri);
                if next.ignored.len() > 128 {
                    return Err(Error::Limit);
                }
            }
        }
        if let Some(raw) = n.attribute((MC, "ProcessContent")) {
            for token in words(raw)? {
                let (prefix, local) = token.split_once(':').ok_or(Error::Broken)?;
                let uri = resolve(n, prefix)?;
                if local.is_empty() || local.contains(':') || !next.ignored.contains(&uri) {
                    return Err(Error::Broken);
                }
                if local.contains('*') {
                    return Err(Error::Unsupported);
                }
                next.process.push(Name { uri, local });
                if next.process.len() > 128 {
                    return Err(Error::Limit);
                }
            }
        }
        Ok(next)
    }

    fn attrs(&self, n: Node<'a, '_>, wrapper: bool) -> Result<Vec<Attr<'a>>> {
        let mut attrs = vec![];
        for a in n.attributes() {
            let uri = a.namespace().unwrap_or("");
            let local = a.name();
            if uri == MC {
                if matches!(local, "MustUnderstand" | "Ignorable" | "ProcessContent") {
                    continue;
                }
                return Err(Error::Unsupported);
            }
            if wrapper && uri.is_empty() {
                if n.has_tag_name((MC, "Choice")) && local == "Requires" {
                    continue;
                }
                return Err(Error::Broken);
            }
            if !uri.is_empty() && !self.knows(uri) {
                if self.ignored.contains(&uri) {
                    continue;
                }
                return Err(Error::Unsupported);
            }
            if wrapper {
                return Err(Error::Unsupported);
            }
            attrs.push(Attr {
                name: Name { uri, local },
                value: a.value(),
            });
        }
        Ok(attrs)
    }

    fn alternate(
        &self,
        n: Node<'a, '_>,
        emit: &mut impl FnMut(Event<'_>) -> Result<()>,
    ) -> Result<()> {
        let mut picked = None;
        let mut choice = false;
        let mut fallback = false;
        for child in n.children() {
            if child.is_text()
                && !child
                    .text()
                    .unwrap_or("")
                    .trim_matches([' ', '\t', '\r', '\n'])
                    .is_empty()
            {
                return Err(Error::Broken);
            }
            if !child.is_element() {
                continue;
            }
            if fallback {
                return Err(Error::Broken);
            }
            if child.has_tag_name((MC, "Choice")) {
                choice = true;
                let mut eligible = true;
                for prefix in words(child.attribute("Requires").ok_or(Error::Broken)?)? {
                    eligible &= self.knows(resolve(child, prefix)?);
                }
                if eligible && picked.is_none() {
                    picked = Some(child)
                }
            } else if choice && child.has_tag_name((MC, "Fallback")) {
                fallback = true;
                picked.get_or_insert(child);
            } else {
                return Err(Error::Broken);
            }
        }
        if !choice {
            return Err(Error::Broken);
        }
        if let Some(branch) = picked {
            let scope = self.scoped(branch)?;
            scope.attrs(branch, true)?;
            scope.children(branch, emit)?;
        }
        Ok(())
    }

    fn element(
        &self,
        n: Node<'a, '_>,
        emit: &mut impl FnMut(Event<'_>) -> Result<()>,
    ) -> Result<()> {
        let tag = n.tag_name();
        let name = Name {
            uri: tag.namespace().unwrap_or(""),
            local: tag.name(),
        };
        let scope = self.scoped(n)?;
        if name.uri == MC {
            if name.local != "AlternateContent" {
                return Err(Error::Unsupported);
            }
            scope.attrs(n, true)?;
            return scope.alternate(n, emit);
        }
        if name.uri.is_empty() || name.uri == XML {
            return Err(Error::Unsupported);
        }
        if !scope.knows(name.uri) {
            if !scope.ignored.contains(&name.uri) {
                return Err(Error::Unsupported);
            }
            if scope.process.contains(&name) {
                return scope.children(n, emit);
            }
            return Ok(());
        }
        emit(Event::Start {
            name,
            attrs: scope.attrs(n, false)?,
            offset: n.range().start,
        })?;
        scope.children(n, emit)?;
        emit(Event::End {
            name,
            offset: n.range().end,
        })
    }

    fn children(
        &self,
        n: Node<'a, '_>,
        emit: &mut impl FnMut(Event<'_>) -> Result<()>,
    ) -> Result<()> {
        for child in n.children() {
            if child.is_element() {
                self.element(child, emit)?
            } else if child.is_text() {
                emit(Event::Text {
                    value: child.text().unwrap_or(""),
                    offset: child.range().start,
                })?
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::{Conformance, Format};
    const BOTH: [Conformance; 2] = [Conformance::Strict, Conformance::Transitional];

    fn doc(c: Conformance, body: &str) -> String {
        format!("<w:document xmlns:w='{}' xmlns:r='{}' xmlns:m='{MC}' xmlns:x='urn:unknown'>{body}</w:document>",Format::Word.namespace(c),c.relationships())
    }

    fn read(c: Conformance, xml: &str) -> Result<(String, Vec<String>)> {
        let mut text = String::new();
        let mut ids = vec![];
        let mut stack = vec![];
        walk(
            xml,
            &[Format::Word.namespace(c), c.relationships()],
            |event| {
                match event {
                    Event::Start {
                        name,
                        attrs,
                        offset,
                    } => {
                        assert!(xml[offset..].starts_with('<'));
                        stack.push(name.local.to_string());
                        for a in attrs {
                            if a.name.uri == c.relationships() && a.name.local == "id" {
                                ids.push(a.value.to_owned())
                            }
                            assert_ne!(a.name.uri, "urn:unknown");
                        }
                    }
                    Event::End { name, offset } => {
                        assert_eq!(stack.pop().as_deref(), Some(name.local));
                        assert!(xml[..offset].ends_with('>'));
                    }
                    Event::Text { value, .. } => text.push_str(value),
                }
                Ok(())
            },
        )?;
        assert!(stack.is_empty());
        Ok((text, ids))
    }

    #[test]
    fn c02_namespace_and_attribute_identity() {
        for c in BOTH {
            let uri = Format::Word.namespace(c);
            for prefix in ["w", "other"] {
                let xml = format!(
                    "<{prefix}:p xmlns:{prefix}='{uri}' xmlns='{uri}' val='a' {prefix}:val='b'/>"
                );
                let mut starts = 0;
                walk(&xml, &[uri], |event| {
                    if let Event::Start { name, attrs, .. } = event {
                        starts += 1;
                        assert_eq!(name, Name { uri, local: "p" });
                        assert_eq!(
                            attrs[0].name,
                            Name {
                                uri: "",
                                local: "val"
                            }
                        );
                        assert_eq!(attrs[1].name, Name { uri, local: "val" });
                    }
                    Ok(())
                })
                .unwrap();
                assert_eq!(starts, 1);
            }
            assert_eq!(read(c, &doc(c, "<x:p/>")), Err(Error::Unsupported));
            assert_eq!(
                read(c, &doc(c, "<w:p x:val='bad'/>")),
                Err(Error::Unsupported)
            );
        }
    }

    #[test]
    fn c02_first_choice_all_requires_and_fallback() {
        for c in BOTH {
            let xml=doc(c,"<m:AlternateContent><m:Choice Requires='w x'><w:t r:id='hidden1'>secret</w:t></m:Choice><m:Choice Requires='w r'><w:t r:id='one'>first</w:t></m:Choice><m:Choice Requires='r'><w:t r:id='hidden2'>secret</w:t></m:Choice><m:Fallback><w:t r:id='other'>fallback</w:t></m:Fallback></m:AlternateContent>");
            assert_eq!(read(c, &xml), Ok(("first".into(), vec!["one".into()])));
            let fallback = xml
                .replace("Requires='w r'", "Requires='x'")
                .replace("Requires='r'", "Requires='x'");
            assert_eq!(
                read(c, &fallback),
                Ok(("fallback".into(), vec!["other".into()]))
            );
            assert_eq!(read(c,&doc(c,"<m:AlternateContent><m:Choice Requires='x'><w:t r:id='hidden'>secret</w:t></m:Choice></m:AlternateContent>")),Ok((String::new(),vec![])));
        }
    }

    #[test]
    fn c02_scoped_ignorable_process_content_and_must_understand() {
        for c in BOTH {
            let xml=doc(c,"<w:p m:Ignorable='x' m:ProcessContent='x:keep' m:MustUnderstand='w' x:val='ignored'><x:skip><w:t r:id='hidden'>secret</w:t></x:skip><x:keep><w:t>ok</w:t></x:keep></w:p>");
            assert_eq!(read(c, &xml), Ok(("ok".into(), vec![])));
            for bad in [
                xml.replace("MustUnderstand='w'", "MustUnderstand='x'"),
                xml.replace("<x:keep>", "<x:keep xmlns:x='urn:new'>"),
                xml.replace("</w:p>", "</w:p><x:keep/>"),
            ] {
                assert_eq!(read(c, &bad), Err(Error::Unsupported));
            }
        }
    }

    #[test]
    fn c02_invalid_branches_limits_and_abort() {
        for c in BOTH {
            for bad in [
                "<m:Fallback/>",
                "<m:Choice/>",
                "<m:Choice Requires='undeclared'/>",
                "<m:Choice Requires='w'/><m:Fallback/><m:Fallback/>",
                "<x:Choice Requires='w'/>",
            ] {
                assert_eq!(
                    read(
                        c,
                        &doc(
                            c,
                            &format!("<m:AlternateContent>{bad}</m:AlternateContent>")
                        )
                    ),
                    Err(Error::Broken)
                );
            }
            let deep=doc(c,&format!("<m:AlternateContent><m:Choice Requires='x'>{}{}</m:Choice></m:AlternateContent>","<w:p>".repeat(126),"</w:p>".repeat(126)));
            assert_eq!(read(c, &deep), Err(Error::Limit));
            let mut calls = 0;
            assert_eq!(
                walk(&doc(c, "<w:p/>"), &[Format::Word.namespace(c)], |_| {
                    calls += 1;
                    Err(Error::Limit)
                }),
                Err(Error::Limit)
            );
            assert_eq!(calls, 1);
        }
    }
}
