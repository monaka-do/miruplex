//! Token-at-a-time adapter over a bounded UTF-8 part. Namespace bindings are
//! restricted to the root. Unsupported XML features must not be approximated.
use super::{Attr, Error, Event, Name, Result};
use std::collections::BTreeMap;
use xmlparser::{ElementEnd, Token, Tokenizer};

fn plain(s: &str) -> Result<&str> {
    if s.contains(['&', '\r']) {
        return Err(Error::Unsupported);
    }
    Ok(s)
}

pub(super) fn walk_plain(xml: &str, mut emit: impl FnMut(Event<'_>) -> Result<()>) -> Result<()> {
    if xml.len() > crate::package::INPUT {
        return Err(Error::Limit);
    }
    let mut stack = Vec::new();
    let mut pending = None;
    let mut attributes = Vec::new();
    let mut bindings = BTreeMap::new();
    let mut nodes = 0;
    for item in Tokenizer::from(xml) {
        let token = item.map_err(|_| Error::Broken)?;
        if !matches!(token, Token::ElementEnd { .. } | Token::Declaration { .. }) {
            nodes += 1;
            if nodes > 200_000 {
                return Err(Error::Limit);
            }
        }
        match token {
            Token::Declaration {
                version, encoding, ..
            } => {
                if version.as_str() != "1.0"
                    || encoding.is_some_and(|v| !v.as_str().eq_ignore_ascii_case("utf-8"))
                {
                    return Err(Error::Unsupported);
                }
            }
            Token::ElementStart {
                prefix,
                local,
                span,
            } => {
                if stack.len() >= 128 {
                    return Err(Error::Limit);
                }
                pending = Some((prefix.as_str(), local.as_str(), span.start()));
            }
            Token::Attribute {
                prefix,
                local,
                value,
                ..
            } => {
                let (p, l, v) = (prefix.as_str(), local.as_str(), plain(value.as_str())?);
                if v.contains(['\n', '\t']) {
                    return Err(Error::Unsupported);
                }
                if p == "xmlns" || (p.is_empty() && l == "xmlns") {
                    if !stack.is_empty() {
                        return Err(Error::Unsupported);
                    }
                    let key = if p.is_empty() { "" } else { l };
                    if matches!(key, "xml" | "xmlns")
                        || v.is_empty()
                        || matches!(
                            v,
                            "http://www.w3.org/2000/xmlns/"
                                | "http://www.w3.org/XML/1998/namespace"
                        )
                    {
                        return Err(Error::Unsupported);
                    }
                    if bindings.insert(key, v).is_some() {
                        return Err(Error::Broken);
                    }
                } else {
                    if attributes.len() >= 128 {
                        return Err(Error::Limit);
                    }
                    attributes.push((p, l, v));
                }
            }
            Token::ElementEnd {
                end: ElementEnd::Close(p, l),
                span,
            } => {
                let (prefix, name): (&str, Name) = stack.pop().ok_or(Error::Broken)?;
                if prefix != p.as_str() || name.local != l.as_str() {
                    return Err(Error::Broken);
                }
                emit(Event::End {
                    name,
                    offset: span.end(),
                })?;
            }
            Token::ElementEnd { end, span } => {
                let (p, local, offset) = pending.take().ok_or(Error::Broken)?;
                let uri = *bindings.get(p).ok_or(if p.is_empty() {
                    Error::Unsupported
                } else {
                    Error::Broken
                })?;
                let name = Name { uri, local };
                let mut attrs = Vec::<Attr>::new();
                for (prefix, local, value) in attributes.drain(..) {
                    let uri = if prefix.is_empty() {
                        ""
                    } else {
                        *bindings.get(prefix).ok_or(Error::Broken)?
                    };
                    let name = Name { uri, local };
                    if attrs.iter().any(|a| a.name == name) {
                        return Err(Error::Broken);
                    }
                    attrs.push(Attr { name, value });
                }
                emit(Event::Start {
                    name,
                    attrs,
                    offset,
                })?;
                if end == ElementEnd::Empty {
                    emit(Event::End {
                        name,
                        offset: span.end(),
                    })?
                } else {
                    stack.push((p, name));
                }
            }
            Token::Text { text } => emit(Event::Text {
                value: plain(text.as_str())?,
                offset: text.start(),
            })?,
            Token::Comment { .. } => {}
            Token::DtdStart { .. } | Token::EmptyDtd { .. } | Token::EntityDeclaration { .. } => {
                return Err(Error::Broken)
            }
            _ => return Err(Error::Unsupported),
        }
    }
    if !stack.is_empty() || pending.is_some() {
        return Err(Error::Broken);
    }
    Ok(())
}
