//! Office MCE preprocessing and AlternateContent selection.
use crate::xml::{Event, Part, Start};
use crate::{Element, Error, Fault};
use std::collections::BTreeSet;

const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
const MAX_DEPTH: usize = 128;

type Checked<T> = Result<T, (Fault, usize)>;

#[derive(Default)]
struct Alternate {
    choice_seen: bool,
    fallback_seen: bool,
    selected: bool,
}

// 入力の各開始タグに対応。選択した枝だけを出力木の親に直接展開する。
enum Frame {
    Element,
    Alternate(Alternate),
    Selected,
    Skip,
}

fn no_attributes(start: &Start<'_>) -> Checked<()> {
    if let Some(extra) = start.attributes.first() {
        return Err((Fault::Unsupported, extra.byte));
    }
    Ok(())
}

fn requires(
    part: &Part<'_>,
    index: usize,
    choice: &Start<'_>,
    knows: &dyn Fn(&str) -> bool,
) -> Checked<bool> {
    let required = choice
        .attributes
        .iter()
        .find(|a| a.name.uri.is_none() && a.name.local == "Requires")
        .ok_or((Fault::Invalid, choice.byte))?;
    let mut found = false;
    let mut supported = true;
    for prefix in required.value.split_ascii_whitespace() {
        found = true;
        let uri = part
            .namespace(index, prefix)
            .ok_or((Fault::Invalid, required.byte))?;
        // 先頭が未対応でも、残りの未束縛接頭辞を検出する。
        if uri == MC {
            return Err((Fault::Invalid, required.byte));
        }
        supported &= knows(uri);
    }
    if !found {
        return Err((Fault::Invalid, required.byte));
    }
    if let Some(extra) = choice.attributes.iter().find(|a| a.byte != required.byte) {
        return Err((Fault::Unsupported, extra.byte));
    }
    Ok(supported)
}

impl Alternate {
    fn branch(
        &mut self,
        part: &Part<'_>,
        index: usize,
        start: &Start<'_>,
        knows: &dyn Fn(&str) -> bool,
    ) -> Checked<Frame> {
        if self.fallback_seen || start.name.uri.as_deref() != Some(MC) {
            return Err((Fault::Invalid, start.byte));
        }
        let supported = match start.name.local {
            "Choice" => {
                self.choice_seen = true;
                // 採用済みでも後続 Choice 自身の Requires は解決する。
                requires(part, index, start, knows)?
            }
            "Fallback" if self.choice_seen => {
                no_attributes(start)?;
                self.fallback_seen = true;
                true
            }
            _ => return Err((Fault::Invalid, start.byte)),
        };
        if supported && !self.selected {
            self.selected = true;
            Ok(Frame::Selected)
        } else {
            Ok(Frame::Skip)
        }
    }
}

/// 語彙別の型検査前に、対応 URI 集合で選んだ内容だけを返す。
/// 混合内容の型は試作範囲外。直接の文字データは要素ごとに順に連結する。
pub fn select<'p, 'a>(part: &'p Part<'a>, capabilities: &[&str]) -> Result<Element<'p, 'a>, Error> {
    tree(part, &|ns| capabilities.contains(&ns), &[]).map_err(|(kind, byte)| Error {
        part_id: part.part_id,
        byte,
        kind,
    })
}

#[derive(Default, Clone, Copy)]
struct Action {
    skip: bool,
    unwrap: bool,
    mismatch: Option<usize>,
    opaque: bool,
}

const XML: &str = "http://www.w3.org/XML/1998/namespace";

// ISO/IEC 29500-3 §§7.2–7.4, 9.2–9.4. Keep input event indices stable
// (including namespace parents) and defer MU until branch selection.
fn plan(
    part: &Part<'_>,
    profile: crate::Profile,
    knows: impl Fn(&str) -> bool,
) -> Checked<(Vec<Action>, BTreeSet<usize>)> {
    let mut actions = vec![Action::default(); part.events().len()];
    let mut remove = BTreeSet::new();
    let mut scopes: Vec<(usize, usize, bool)> = Vec::new();
    let mut ignore = Vec::new();
    let mut process = Vec::new();
    let mut tokens = 0;
    for (i, event) in part.events().iter().enumerate() {
        let start = match event {
            Event::Text { .. } => continue,
            Event::End { byte, .. } => {
                let (a, b, ..) = scopes.pop().ok_or((Fault::Invalid, *byte))?;
                ignore.truncate(a);
                process.truncate(b);
                continue;
            }
            Event::Start(s) => s,
        };
        if scopes.len() >= MAX_DEPTH {
            return Err((Fault::Limit, start.byte));
        }
        // Part 3 §9.4. Identify application extensions before any wrappers
        // or alternate branches are removed. DrawingML also calls a size
        // "ext", so only the extension form with its required URI is opaque.
        let ns = start.name.uri.as_deref();
        let opaque = scopes.last().is_some_and(|s| s.2)
            || (start.name.local == "ext"
                && (ns == Some(crate::schema::uri(profile, "p"))
                    || ns == Some(crate::schema::uri(profile, "x"))
                    || (ns == Some(crate::schema::uri(profile, "a"))
                        && start
                            .attributes
                            .iter()
                            .any(|a| a.name.uri.is_none() && a.name.local == "uri"))));
        scopes.push((ignore.len(), process.len(), opaque));
        let action = &mut actions[i];
        if opaque {
            action.opaque = true;
            continue;
        }
        for directive in ["Ignorable", "ProcessContent", "MustUnderstand"] {
            let Some(attr) = start
                .attributes
                .iter()
                .find(|a| a.name.uri.as_deref() == Some(MC) && a.name.local == directive)
            else {
                continue;
            };
            remove.insert(attr.byte);
            let invalid = (Fault::Invalid, attr.byte);
            for token in attr.value.split_ascii_whitespace() {
                tokens += 1;
                if tokens > 1024 {
                    return Err((Fault::Limit, attr.byte));
                }
                let (prefix, local) = if directive == "ProcessContent" {
                    token.split_once(':').ok_or(invalid)?
                } else {
                    (token, "")
                };
                if prefix.is_empty() {
                    return Err(invalid);
                }
                let ns = part
                    .namespace(i, prefix)
                    .filter(|&s| s != MC)
                    .ok_or(invalid)?;
                match directive {
                    "Ignorable" => ignore.push(ns),
                    "ProcessContent" => {
                        let mut stream = xmlparser::Stream::from(local);
                        if !ignore.contains(&ns)
                            || (local != "*"
                                && (local.contains(':')
                                    || stream.consume_name().is_err()
                                    || !stream.at_end()))
                        {
                            return Err(invalid);
                        }
                        process.push((ns, local));
                    }
                    _ if !knows(ns) => action.mismatch = Some(attr.byte),
                    _ => {}
                }
            }
        }
        let ignored = |ns: &str| !knows(ns) && ignore.contains(&ns);
        if let Some(ns) = start.name.uri.as_deref().filter(|ns| ignored(ns)) {
            action.unwrap =
                process.contains(&(ns, "*")) || process.contains(&(ns, start.name.local));
            action.skip = !action.unwrap;
            if scopes.len() == 1
                || (action.unwrap
                    && start.attributes.iter().any(|a| {
                        a.name.uri.as_deref() == Some(XML)
                            && matches!(a.name.local, "lang" | "base" | "space")
                    }))
            {
                return Err((Fault::Unsupported, start.byte));
            }
        }
        for attr in &start.attributes {
            if attr.name.uri.as_deref().is_some_and(ignored) {
                remove.insert(attr.byte);
            }
        }
    }
    Ok((actions, remove))
}

pub(crate) fn office<'p, 'a>(
    part: &'p mut Part<'a>,
    profile: crate::Profile,
    extension: impl Fn(&str) -> bool,
) -> Result<Element<'p, 'a>, Error> {
    let caps = ["w", "x", "p", "a", "r"].map(|key| crate::schema::uri(profile, key));
    let part_id = part.part_id;
    let error = |(kind, byte)| Error {
        part_id,
        kind,
        byte,
    };
    let knows = |ns: &str| ns == XML || caps.contains(&ns) || extension(ns);
    let (actions, remove) = plan(part, profile, knows).map_err(error)?;
    part.remove_attributes(&remove);
    tree(part, &knows, &actions).map_err(error)
}

fn tree<'p, 'a>(
    part: &'p Part<'a>,
    knows: &dyn Fn(&str) -> bool,
    actions: &[Action],
) -> Checked<Element<'p, 'a>> {
    let mut frames = Vec::new();
    let mut elements: Vec<Element<'p, 'a>> = Vec::new();
    for (index, event) in part.events().iter().enumerate() {
        match event {
            Event::Start(start) => {
                // L1 が大きい上限で作った入力も、木の破棄を含め安全な深さに制限。
                if frames.len() == MAX_DEPTH {
                    return Err((Fault::Limit, start.byte));
                }
                let action = actions.get(index).copied().unwrap_or_default();
                let frame = match frames.last_mut() {
                    _ if action.skip => Frame::Skip,
                    Some(Frame::Skip) => Frame::Skip,
                    Some(Frame::Alternate(state)) => state.branch(part, index, start, knows)?,
                    _ if action.unwrap => Frame::Selected,
                    _ if !action.opaque && start.name.uri.as_deref() == Some(MC) => {
                        match start.name.local {
                            "AlternateContent" if !elements.is_empty() => {
                                no_attributes(start)?;
                                Frame::Alternate(Alternate::default())
                            }
                            "Choice" | "Fallback" => return Err((Fault::Invalid, start.byte)),
                            _ => return Err((Fault::Unsupported, start.byte)),
                        }
                    }
                    _ => {
                        if let Some(attr) = start
                            .attributes
                            .iter()
                            .find(|a| a.name.uri.as_deref() == Some(MC))
                        {
                            return Err((Fault::Unsupported, attr.byte));
                        }
                        elements.push(Element {
                            start,
                            children: Vec::new(),
                            text: String::new(),
                        });
                        Frame::Element
                    }
                };
                if !matches!(frame, Frame::Skip) {
                    if let Some(byte) = action.mismatch {
                        return Err((Fault::Unsupported, byte));
                    }
                }
                frames.push(frame);
            }
            Event::Text { value, byte } => match frames.last() {
                Some(Frame::Skip) => {}
                Some(Frame::Alternate(_)) => {
                    if !value.bytes().all(|b| b.is_ascii_whitespace()) {
                        return Err((Fault::Invalid, *byte));
                    }
                }
                _ => {
                    let element = elements.last_mut().ok_or((Fault::Invalid, *byte))?;
                    element.text.push_str(value);
                }
            },
            Event::End { byte, .. } => match frames.pop().ok_or((Fault::Invalid, *byte))? {
                Frame::Element => {
                    let child = elements.pop().ok_or((Fault::Invalid, *byte))?;
                    if let Some(parent) = elements.last_mut() {
                        parent.children.push(child);
                    } else {
                        // L1 は根を一つに限定し、末尾まで検査している。
                        return Ok(child);
                    }
                }
                Frame::Alternate(state) => {
                    if !state.choice_seen {
                        return Err((Fault::Invalid, *byte));
                    }
                    if !state.selected {
                        return Err((Fault::Unsupported, *byte));
                    }
                }
                Frame::Selected | Frame::Skip => {}
            },
        }
    }
    Err((Fault::Invalid, 0))
}

/// Remove a root directive only when the caller's allowed extensions are
/// unused throughout the part. This must not discard any element or data.
pub(crate) fn unused_ignorable(part: &mut Part<'_>, allowed: &[&str]) -> Result<(), Error> {
    let Some((i, root)) = part.events().iter().enumerate().find_map(|(i, e)| match e {
        Event::Start(s) => Some((i, s)),
        _ => None,
    }) else {
        return Ok(());
    };
    let Some(attr) = root
        .attributes
        .iter()
        .find(|a| a.name.uri.as_deref() == Some(MC) && a.name.local == "Ignorable")
    else {
        return Ok(());
    };
    let err = Error {
        part_id: part.part_id,
        byte: attr.byte,
        kind: Fault::Unsupported,
    };
    let mut prefixes = attr.value.split_ascii_whitespace().peekable();
    if prefixes.peek().is_none() {
        return Err(err);
    }
    for prefix in prefixes {
        match part.namespace(i, prefix) {
            None => {
                return Err(Error {
                    kind: Fault::Invalid,
                    ..err
                })
            }
            Some(uri) if allowed.contains(&uri) => (),
            _ => return Err(err),
        }
    }
    let extension = |uri: Option<&str>| uri.is_some_and(|ns| allowed.contains(&ns));
    for event in part.events() {
        if let Event::Start(s) = event {
            if extension(s.name.uri.as_deref())
                || s.attributes
                    .iter()
                    .any(|a| extension(a.name.uri.as_deref()))
            {
                return Err(err);
            }
        }
    }
    part.remove_attributes(&BTreeSet::from([err.byte]));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::xml::{parse, Limits};
    use crate::Profile;

    #[test]
    fn unused_namespace_policy() {
        for (directive, body, expected) in [
            ("u", "", Ok(())),
            ("u v", "", Ok(())),
            ("missing", "", Err(Fault::Invalid)),
            ("", "", Err(Fault::Unsupported)),
            ("k", "", Err(Fault::Unsupported)),
            ("u", "<u:x/>", Err(Fault::Unsupported)),
            ("u", r#"<x u:a="1"/>"#, Err(Fault::Unsupported)),
        ] {
            let xml = format!(
                r#"<r xmlns:m="{MC}" xmlns:u="urn:u" xmlns:v="urn:v" xmlns:k="urn:k" m:Ignorable="{directive}" a="x">{body}</r>"#
            );
            let mut part = parse(1, xml.as_bytes(), Limits::default()).unwrap();
            let result = unused_ignorable(&mut part, &["urn:u", "urn:v"]).map_err(|e| e.kind);
            assert_eq!(result, expected);
            let Event::Start(start) = &part.events()[0] else {
                panic!()
            };
            assert_eq!(start.attributes.len(), if result.is_ok() { 1 } else { 2 });
            assert_eq!(start.attributes.last().unwrap().name.local, "a");
        }
    }

    fn check(body: &str) -> Result<String, Fault> {
        let xml = format!(
            r#"<r xmlns:m="{MC}" xmlns:u="urn:unknown" xmlns:k="urn:known" m:Ignorable="u" m:ProcessContent="u:wrap">{body}</r>"#
        );
        let mut part = parse(1, xml.as_bytes(), Limits::default()).unwrap();
        let root =
            office(&mut part, Profile::Strict, |ns| ns == "urn:known").map_err(|e| e.kind)?;
        Ok(root
            .children
            .iter()
            .map(|e| format!("{}:{}", e.start.name.local, e.start.attributes.len()))
            .collect::<Vec<_>>()
            .join(","))
    }

    #[test]
    fn ct_248_ignore_and_unwrap() {
        assert_eq!(
            check(r#"<u:wrap><a u:q="1"/></u:wrap><u:hidden><b/></u:hidden>"#).unwrap(),
            "a:0"
        );
        assert_eq!(
            check(r#"<u:wrap xml:space="preserve"/>"#),
            Err(Fault::Unsupported)
        );
        assert_eq!(
            check(r#"<a m:MustUnderstand="u"/>"#),
            Err(Fault::Unsupported)
        );
        assert_eq!(check(r#"<a m:ProcessContent="k:x"/>"#), Err(Fault::Invalid));
    }

    #[test]
    fn ct_250_same_capabilities() {
        assert_eq!(check(r#"<m:AlternateContent m:MustUnderstand="k"><m:Choice Requires="k"><a/></m:Choice><m:Fallback m:MustUnderstand="u"><b/></m:Fallback></m:AlternateContent>"#).unwrap(),"a:0");
        assert_eq!(
            check(r#"<m:AlternateContent><m:Choice Requires="m"/></m:AlternateContent>"#),
            Err(Fault::Invalid)
        );
    }

    #[test]
    fn ct_251_opaque_payload() {
        let xml = format!(
            r#"<k:extLst xmlns:k="http://purl.oclc.org/ooxml/presentationml/main" xmlns:m="{MC}" xmlns:u="urn:unknown" m:Ignorable="u" m:ProcessContent="u:wrap"><u:wrap><k:ext><u:wrap u:a="1"><k:item/></u:wrap></k:ext></u:wrap></k:extLst>"#
        );
        let mut part = parse(1, xml.as_bytes(), Limits::default()).unwrap();
        let root = office(&mut part, Profile::Strict, |ns| ns == "urn:known").unwrap();
        let payload = &root.children[0].children[0];
        assert_eq!(payload.start.name.local, "wrap");
        assert_eq!(payload.start.attributes.len(), 1);
    }
}
