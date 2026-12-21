//! W-DRAW-ID-01/0.2. A read-only filter over the ORIGINAL XML events,
//! before MCE selection. Closed vocabulary, no second expansion/parsing.
//! A miss only disqualifies the optional trial, never the strict reader.
use super::*;
mod aux;
mod word;

const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
const BIB: &str = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography";
const STORE: &str = "http://schemas.openxmlformats.org/officeDocument/2006/customXml";
const CORE: &str = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties";
const DC: &str = "http://purl.org/dc/elements/1.1/";
const TERMS: &str = "http://purl.org/dc/terms/";
const XSI: &str = "http://www.w3.org/2001/XMLSchema-instance";
const APP: &str = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties";
const VT: &str = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes";

// Local bibliography style names only. A name is never a URI to fetch,
// a call to a stylesheet processor or a drawing reference.
fn style_name(s: &str) -> bool {
    (1..=64).contains(&s.len())
        && s.starts_with(|c: char| c.is_ascii_alphabetic())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
}

fn metadata(part: &xml::Part<'_>, index: usize, parent: &str, s: &xml::Start<'_>) -> bool {
    let attrs = &s.attributes;
    let Some(ns) = s.name.uri.as_deref() else {
        return false;
    };
    match (ns, parent, s.name.local) {
        (BIB, "", "Sources") => attrs.iter().all(|a| {
            a.name.uri.is_none()
                && match a.name.local {
                    "SelectedStyle" => a
                        .value
                        .strip_prefix('/')
                        .and_then(|s| s.strip_suffix(".XSL"))
                        .is_some_and(style_name),
                    "StyleName" => style_name(&a.value),
                    _ => false,
                }
        }),
        (STORE, "", "datastoreItem") => {
            matches!(attrs.as_slice(),[a] if a.name.uri.as_deref()==Some(STORE)
        && a.name.local=="itemID" && a.value.len()==38 && a.value.bytes().enumerate().all(|(i,b)|
            match i {0=>b==b'{',37=>b==b'}',9|14|19|24=>b==b'-',_=>b.is_ascii_hexdigit()}))
        }
        (STORE, "datastoreItem", "schemaRefs") => attrs.is_empty(),
        (STORE, "schemaRefs", "schemaRef") => {
            matches!(attrs.as_slice(),[a] if a.name.uri.as_deref()==Some(STORE)
        && a.name.local=="uri" && a.value==BIB)
        }
        (CORE, "", "coreProperties")
        | (CORE, "coreProperties", "keywords" | "lastModifiedBy" | "revision" | "category")
        | (DC, "coreProperties", "title" | "subject" | "creator" | "description") => {
            attrs.is_empty()
        }
        (TERMS, "coreProperties", "created" | "modified") => {
            matches!(attrs.as_slice(),[a] if a.name.uri.as_deref()==Some(XSI)
        && a.name.local=="type" && a.value.split_once(':').is_some_and(|(pre,ty)|!pre.is_empty() &&
            part.namespace(index,pre)==Some(TERMS) && ty=="W3CDTF"))
        }
        (APP, "", "Properties")
        | (
            APP,
            "Properties",
            "Template"
            | "TotalTime"
            | "Pages"
            | "Words"
            | "Characters"
            | "Application"
            | "DocSecurity"
            | "Lines"
            | "Paragraphs"
            | "ScaleCrop"
            | "HeadingPairs"
            | "TitlesOfParts"
            | "Manager"
            | "Company"
            | "LinksUpToDate"
            | "CharactersWithSpaces"
            | "SharedDoc"
            | "HyperlinkBase"
            | "HyperlinksChanged"
            | "AppVersion",
        )
        | (VT, "vector", "variant" | "lpstr")
        | (VT, "variant", "lpstr" | "i4") => attrs.is_empty(),
        (VT, "HeadingPairs" | "TitlesOfParts", "vector") => {
            attrs.len() == 2
                && attrs.iter().all(|a| {
                    a.name.uri.is_none()
                        && match a.name.local {
                            "size" => a.value.parse::<u32>().is_ok(),
                            "baseType" => {
                                a.value
                                    == if parent == "HeadingPairs" {
                                        "variant"
                                    } else {
                                        "lpstr"
                                    }
                            }
                            _ => false,
                        }
                })
        }
        _ => false,
    }
}

fn literal(ns: &str, key: &str) -> bool {
    match ns {
        APP => !matches!(
            key,
            "Properties" | "HeadingPairs" | "TitlesOfParts" | "HyperlinkBase"
        ),
        CORE => key != "coreProperties",
        DC | TERMS => true,
        VT => matches!(key, "lpstr" | "i4"),
        _ => ns == uri(Profile::Transitional, "w") && key == "t",
    }
}

pub(super) fn inspect(part: &xml::Part<'_>, mime: &str) -> bool {
    let role = match mime.strip_prefix(MIME).unwrap_or(mime) {
        "wordprocessingml.document.main+xml" => Some("document"),
        "wordprocessingml.header+xml" => Some("hdr"),
        "wordprocessingml.footer+xml" => Some("ftr"),
        "wordprocessingml.styles+xml" | "application/vnd.ms-word.stylesWithEffects+xml" => {
            Some("styles")
        }
        "wordprocessingml.fontTable+xml" => Some("fonts"),
        "wordprocessingml.settings+xml" => Some("settings"),
        "wordprocessingml.webSettings+xml" => Some("webSettings"),
        "wordprocessingml.numbering+xml" => Some("numbering"),
        "application/xml"
        | "customXmlProperties+xml"
        | "extended-properties+xml"
        | "application/vnd.openxmlformats-package.core-properties+xml" => None,
        "theme+xml" => Some("theme"),
        _ => return false,
    };
    // Parent stack is bounded by the same 64-level XML parser limit.
    let checked = !matches!(role, Some("document" | "hdr" | "ftr" | "theme"));
    let mut stack: Vec<aux::Frame<'_>> = Vec::new();
    for (i, event) in part.events().iter().enumerate() {
        match event {
            Event::Start(s) => {
                let Some(ns) = s.name.uri.as_deref() else {
                    return false;
                };
                let parent = if let Some(frame) = stack.last_mut() {
                    if checked && !frame.add(s.name.local) {
                        return false;
                    }
                    frame.key
                } else {
                    ""
                };
                let safe = match role {
                    // Theme components are exhaustively traversed by theme::check
                    // in the full-theme path. Only DrawingML with simple, local
                    // attributes reaches that validator. No MCE branches or links.
                    Some("theme") => {
                        ns == uri(Profile::Transitional, "a")
                            && s.attributes.iter().all(|a| a.name.uri.is_none())
                    }
                    Some(root) => word::element(part, i, root, parent, s),
                    None => metadata(part, i, parent, s),
                };
                if !safe {
                    return false;
                }
                let Some(frame) = aux::Frame::open(s, ns, checked) else {
                    return false;
                };
                stack.push(frame);
            }
            Event::Text { value, .. } => {
                if !value.trim_matches([' ', '\n', '\r', '\t']).is_empty()
                    && !stack.last_mut().is_some_and(|frame| frame.text(value))
                {
                    return false;
                }
            }
            Event::End { .. } => {
                if !stack.pop().is_some_and(|frame| frame.close()) {
                    return false;
                }
            }
        }
    }
    true
}

pub(super) fn verify(doc: &Input, files: &Files) -> Checked<()> {
    if !doc.trial_safe || doc.profile != Profile::Transitional {
        return Err(UNSUPPORTED);
    }
    // OPC part ownership and relationship domains were verified by parse_graph.
    // No opaque binaries except the validated images and inert thumbnail.
    for (path, n) in &doc.roots {
        if !path.ends_with(".xml") {
            let kind = match n.name.as_str() {
                "image/png" => "image",
                "image/jpeg" if doc.picture(path) => "image",
                "image/jpeg" => "thumbnail",
                _ => return Err(UNSUPPORTED),
            };
            require(
                !doc.links.contains_key(path) && files.get(path).is_some_and(|e| e.id == n.part),
            )?;
            require(doc.links.values().flatten().any(|(_, l)| {
                l.path == *path && l.kind.rsplit_once('/').is_some_and(|(_, k)| k == kind)
            }))?;
        } else if n.name == "a:theme" && n.child("a:objectDefaults").is_none() {
            // A reduced theme may have been checked by a different grammar.
            // Limit the trial to the existing closed full-theme grammar.
            return Err(UNSUPPORTED);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn eligible(mime: &str, src: &str) -> bool {
        inspect(
            &xml::parse(1, src.as_bytes(), xml::Limits::default()).unwrap(),
            mime,
        )
    }
    #[test]
    fn wml_is_closed_before_mce() {
        let w = uri(Profile::Transitional, "w");
        let mime = "application/vnd.ms-word.stylesWithEffects+xml";
        let wml = |inside: &str| {
            eligible(mime,&format!("<s:styles xmlns:s='{w}' xmlns:m='{MC}' xmlns:q='urn:declaration-only'>{inside}</s:styles>"))
        };
        assert!(wml(
            "<s:style s:styleId='1' s:type='paragraph'><s:name s:val='1'/><s:rPr><s:b/></s:rPr></s:style>"
        ));
        for unknown in [
        "<s:style s:id='1'/>","<s:style q:styleId='1'/>","<s:style><s:style/></s:style>",
        "<s:style><s:drawing/></s:style>","<s:style>1</s:style>",
        "<s:style><s:rPr><s:instrText>1</s:instrText></s:rPr></s:style>",
        "<m:AlternateContent><m:Choice Requires='q'><q:ref/></m:Choice><m:Fallback/></m:AlternateContent>"
    ]{assert!(!wml(unknown),"{unknown}")}
    }
    #[test]
    fn bibliography_is_not_arbitrary_xml() {
        let bibliography = |attrs: &str| {
            eligible(
                "application/xml",
                &format!("<Sources xmlns='{BIB}' {attrs}/>"),
            )
        };
        assert!(bibliography("StyleName='MLA' SelectedStyle='/MLA.XSL'"));
        assert!(!bibliography("StyleName='MLA' drawingId='1'"));
        assert!(!bibliography(
            "SelectedStyle='https://example.invalid/link.XSL'"
        ));
        assert!(!bibliography("SelectedStyle='/../file.XSL'"));
        let props = |uri: &str| {
            eligible("application/vnd.openxmlformats-officedocument.customXmlProperties+xml",&format!(
        "<ds:datastoreItem xmlns:ds='{STORE}' ds:itemID='{{00000000-0000-0000-0000-000000000001}}'><ds:schemaRefs><ds:schemaRef ds:uri='{uri}'/></ds:schemaRefs></ds:datastoreItem>"))
        };
        assert!(props(BIB));
        assert!(!props("urn:unknown"));
    }
    #[test]
    fn core_dates_check_namespace_binding_and_literals() {
        let core = |binding: &str| {
            eligible("application/vnd.openxmlformats-package.core-properties+xml",
        &format!("<cp:coreProperties xmlns:cp='{CORE}' xmlns:t='{TERMS}' xmlns:b='{binding}' xmlns:x='{XSI}'><cp:revision>1</cp:revision><t:created x:type='b:W3CDTF'>2026-01-01T00:00:00Z</t:created></cp:coreProperties>"))
        };
        assert!(core(TERMS));
        assert!(!core("urn:unknown"));
    }

    #[test]
    fn settings_and_font_table_values() {
        let w = uri(Profile::Transitional, "w");
        let tab = |s: &str| {
            eligible(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml",
                &format!("<w:settings xmlns:w='{w}'>{s}</w:settings>"),
            )
        };
        assert!(tab("<w:defaultTabStop w:val='720'/>"));
        assert!(!tab("<w:defaultTabStop w:val='abc'/>"));
        assert!(!tab(
            "<w:defaultTabStop w:val='720'/><w:defaultTabStop w:val='720'/>"
        ));
        let font = |s: &str| {
            eligible("application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml",
          &format!("<w:fonts xmlns:w='{w}'><w:font w:name='Example'><w:charset w:val='{s}'/></w:font></w:fonts>"))
        };
        assert!(font("FF"));
        assert!(!font("FF00"));
    }
    #[test]
    fn extended_properties_cardinality() {
        let vector = |s: &str| {
            eligible("application/vnd.openxmlformats-officedocument.extended-properties+xml",
        &format!("<Properties xmlns='{APP}' xmlns:v='{VT}'><HeadingPairs><v:vector size='{s}' baseType='variant'><v:variant><v:lpstr>A</v:lpstr></v:variant><v:variant><v:i4>1</v:i4></v:variant></v:vector></HeadingPairs></Properties>"))
        };
        assert!(vector("2"));
        for x in ["1", "200", "no"] {
            assert!(!vector(x));
        }
    }
    #[test]
    fn dates_use_real_calendar() {
        let core = |stamp: &str| {
            eligible("application/vnd.openxmlformats-package.core-properties+xml",
        &format!("<cp:coreProperties xmlns:cp='{CORE}' xmlns:t='{TERMS}' xmlns:x='{XSI}'><t:modified x:type='t:W3CDTF'>{stamp}</t:modified></cp:coreProperties>"))
        };
        assert!(core("2024-02-29T00:00:00Z"));
        for x in ["", "wrong", "2026-02-29T00:00:00Z", "2024-01-01T24:00:00Z"] {
            assert!(!core(x))
        }
    }
}
