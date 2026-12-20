//! Closed, non-drawing WML for the trial. Attribute words in these tables
//! are in WML, never unqualified. The section/drawing exceptions are below.
use super::*;

// §§17.7–9. No numPicBullet, extension, field, drawing or hyperlink.
// Style, numbering and font identifiers have their own reference domains.
fn properties(parent: &str, key: &str) -> Option<&'static str> {
    Some(match (parent, key) {
        ("pPr", "spacing") => "after before line lineRule",
        ("pPr", "ind") => "hanging left right",
        (
            "pPr",
            "contextualSpacing" | "keepLines" | "keepNext" | "outlineLvl" | "pageBreakBefore"
            | "jc" | "pStyle",
        ) => "val",
        ("pPr", "numPr" | "tabs" | "pBdr") => "",
        ("tabs", "tab") => "pos val",
        ("numPr", "numId" | "ilvl") => "val",
        ("rPr", "rFonts") => {
            "ascii asciiTheme cstheme eastAsia eastAsiaTheme hAnsi hAnsiTheme hint"
        }
        ("rPr", "lang") => "bidi eastAsia val",
        ("rPr", "color") => "val themeColor themeShade themeTint",
        (
            "rPr",
            "b" | "bCs" | "i" | "iCs" | "smallCaps" | "spacing" | "sz" | "szCs" | "kern" | "u"
            | "vanish" | "rStyle",
        ) => "val",
        ("tcPr", "shd") => "color fill themeFill themeFillShade themeFillTint val",
        ("tcPr", "tcBorders") => "",
        ("tblPr", "tblBorders" | "tblCellMar") => "",
        ("tblPr", "tblInd") => "type w",
        ("tblPr", "tblStyleColBandSize" | "tblStyleRowBandSize") => "val",
        ("tblCellMar", "left" | "right" | "top" | "bottom") => "type w",
        (
            "pBdr" | "tcBorders" | "tblBorders",
            "left" | "right" | "top" | "bottom" | "insideH" | "insideV",
        ) => "color space sz themeColor themeShade themeTint val",
        _ => return None,
    })
}

fn style(parent: &str, key: &str) -> Option<&'static str> {
    Some(match (parent, key) {
        ("styles", "docDefaults")
        | ("docDefaults", "rPrDefault" | "pPrDefault")
        | ("rPrDefault", "rPr")
        | ("pPrDefault", "pPr") => "",
        ("styles", "latentStyles") => {
            "count defLockedState defQFormat defSemiHidden defUIPriority defUnhideWhenUsed"
        }
        ("latentStyles", "lsdException") => "name qFormat semiHidden uiPriority unhideWhenUsed",
        ("styles", "style") => "customStyle default styleId type",
        (
            "style",
            "name" | "basedOn" | "next" | "link" | "qFormat" | "rsid" | "semiHidden" | "uiPriority"
            | "unhideWhenUsed",
        ) => "val",
        ("style", "tblStylePr") => "type",
        ("style" | "tblStylePr", "pPr" | "rPr" | "tblPr" | "tcPr") => "",
        _ => return properties(parent, key),
    })
}

fn numbering(parent: &str, key: &str) -> Option<&'static str> {
    Some(match (parent, key) {
        ("numbering", "abstractNum") => "abstractNumId",
        ("numbering", "num") => "numId",
        ("abstractNum", "multiLevelType" | "nsid" | "tmpl") | ("num", "abstractNumId") => "val",
        ("abstractNum", "lvl") => "ilvl",
        ("lvl", "lvlJc" | "lvlText" | "numFmt" | "pStyle" | "start") => "val",
        ("lvl", "pPr" | "rPr") => "",
        _ => return properties(parent, key),
    })
}

fn story(parent: &str, key: &str) -> Option<&'static str> {
    Some(match (parent, key) {
        ("document", "body")
        | ("body" | "hdr" | "ftr" | "tc", "p")
        | ("p", "pPr" | "r")
        | ("r", "drawing" | "rPr")
        | ("body", "tbl")
        | ("tbl", "tblGrid" | "tblPr" | "tr")
        | ("tr", "tc" | "trPr")
        | ("tc", "tcPr") => "",
        ("r", "br") => "type",
        ("body", "sectPr") => "rsidR rsidRPr rsidSect",
        ("sectPr", "cols") => "space",
        ("sectPr", "docGrid") => "linePitch",
        ("sectPr", "pgMar") => "bottom footer gutter header left right top",
        ("sectPr", "pgSz") => "h w",
        ("tblPr", "tblLook") => "firstColumn firstRow lastColumn lastRow noHBand noVBand val",
        ("tblGrid", "gridCol") => "w",
        ("tblPr", "tblW") | ("tcPr", "tcW") => "type w",
        ("tblPr", "tblStyle") | ("tcPr", "gridSpan" | "vMerge") | ("trPr", "tblHeader") => "val",
        _ => return properties(parent, key),
    })
}

// Same events as the strict namespace processor. Only unused ignorable
// declarations survive this pass, never a discarded MCE branch.
pub(super) fn element(
    part: &xml::Part<'_>,
    idx: usize,
    root: &str,
    parent: &str,
    s: &xml::Start<'_>,
) -> bool {
    let key = s.name.local;
    let w = uri(Profile::Transitional, "w");
    let story_part = matches!(root, "document" | "hdr" | "ftr");
    if s.name.uri.as_deref() != Some(w) {
        // Exact, closed chains and values are checked by story::picture.
        // Never allow a new kind of reference to bypass that validator.
        return story_part && picture(parent, s);
    }
    if parent.is_empty() {
        return key == root
            && s.attributes.iter().all(|a| {
                a.name.uri.as_deref() == Some(MC)
                    && a.name.local == "Ignorable"
                    && !a.value.is_empty()
                    && a.value.split_ascii_whitespace().all(|p| {
                        matches!(part.namespace(idx,p),
                Some("http://schemas.microsoft.com/office/word/2010/wordml"|
                "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing"))
                    })
            });
    }
    if story_part {
        match (parent, key) {
            ("r", "t") => {
                return s.attributes.iter().all(|a| {
                    a.name.local == "space"
                        && a.name.uri.as_deref() == Some("http://www.w3.org/XML/1998/namespace")
                        && matches!(a.value.as_str(), "default" | "preserve")
                })
            }
            ("sectPr", "headerReference" | "footerReference") => {
                return s.attributes.iter().all(|a| match a.name.local {
                    "type" => a.name.uri.as_deref() == Some(w) && a.value == "default",
                    "id" => a.name.uri.as_deref() == Some(TRANS),
                    _ => false,
                })
            }
            _ => (),
        }
    }
    let allowed = match root {
        "styles" => style(parent, key),
        "numbering" => numbering(parent, key),
        "fonts" => match (parent, key) {
            ("fonts", "font") => Some("name"),
            ("font", "charset" | "family" | "notTrueType" | "panose1" | "pitch") => Some("val"),
            ("font", "sig") => Some("csb0 csb1 usb0 usb1 usb2 usb3"),
            _ => None,
        },
        "settings" if parent == root && key == "defaultTabStop" => Some("val"),
        "webSettings" if parent == root && matches!(key, "allowPNG" | "doNotSaveAsSingleFile") => {
            Some("val")
        }
        _ if story_part => story(parent, key),
        _ => None,
    };
    allowed.is_some_and(|attrs| {
        s.attributes.iter().all(|a| {
            a.name.uri.as_deref() == Some(w)
                && attrs.split_ascii_whitespace().any(|it| it == a.name.local)
        })
    })
}

fn picture(parent: &str, s: &xml::Start<'_>) -> bool {
    let Some(ns) = s.name.uri.as_deref() else {
        return false;
    };
    let p = Profile::Transitional;
    let vocabulary = if ns == uri(p, "a") {
        Some("a")
    } else {
        extended::prefix(p, ns)
    };
    let attrs = match (vocabulary, parent, s.name.local) {
        (Some("wp"), "drawing", "inline")
        | (Some("wp"), "inline", "cNvGraphicFramePr")
        | (Some("a"), "inline", "graphic")
        | (Some("pic"), "graphicData", "pic")
        | (Some("pic"), "pic", "nvPicPr" | "blipFill" | "spPr")
        | (Some("pic"), "nvPicPr", "cNvPicPr")
        | (Some("a"), "blipFill", "stretch")
        | (Some("a"), "stretch", "fillRect")
        | (Some("a"), "spPr", "xfrm") => "",
        (Some("wp"), "inline", "docPr") | (Some("pic"), "nvPicPr", "cNvPr") => "id name hidden",
        (Some("wp"), "inline", "extent") | (Some("a"), "xfrm", "ext") => "cx cy",
        (Some("a"), "cNvGraphicFramePr", "graphicFrameLocks") => "noChangeAspect",
        (Some("a"), "graphic", "graphicData") => "uri",
        (Some("a"), "blipFill", "blip") => {
            return s.attributes.len() == 1
                && s.attributes[0].name.local == "embed"
                && s.attributes[0].name.uri.as_deref() == Some(TRANS)
        }
        (Some("a"), "spPr", "prstGeom") => "prst",
        (Some("a"), "xfrm", "off") => "x y",
        _ => return false,
    };
    s.attributes
        .iter()
        .all(|a| a.name.uri.is_none() && attrs.split_ascii_whitespace().any(|k| k == a.name.local))
}
