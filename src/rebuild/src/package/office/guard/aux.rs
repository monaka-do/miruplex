//! Additional narrow value and particle checks on unprojected parts only.
//! Validation consumes existing events and counts children without subtree copies.
use super::*;
fn hex(value: &str, n: usize) -> bool {
    value.len() == n && value.bytes().all(|b| b.is_ascii_hexdigit())
}
fn natural(value: &str) -> bool {
    value.bytes().all(|b| b.is_ascii_digit()) && value.parse::<u32>().is_ok()
}
fn boolean(value: &str) -> bool {
    matches!(value, "0" | "1" | "true" | "false")
}
fn value(name: &str, attr: &str, x: &str) -> bool {
    match (name, attr) {
        (_, "Ignorable") => true,
        ("charset", "val")
        | (_, "themeTint" | "themeShade" | "themeFillShade" | "themeFillTint") => hex(x, 2),
        ("panose1", "val") => hex(x, 20),
        ("sig", _) | ("rsid" | "nsid" | "tmpl", "val") => hex(x, 8),
        ("color", "val") | (_, "color" | "fill") => x == "auto" || hex(x, 6),
        (_, "themeColor" | "themeFill") => matches!(
            x,
            "text1"
                | "text2"
                | "background1"
                | "background2"
                | "accent1"
                | "accent2"
                | "accent3"
                | "accent4"
                | "accent5"
                | "accent6"
        ),
        ("font" | "lsdException", "name")
        | ("name" | "basedOn" | "next" | "link" | "pStyle" | "rStyle" | "lvlText", "val")
        | ("style", "styleId")
        | ("rFonts", "ascii" | "hAnsi" | "eastAsia") => !x.is_empty() && x.len() <= 256,
        ("style", "type") => matches!(x, "character" | "paragraph" | "numbering" | "table"),
        ("tblStylePr", "type") => matches!(
            x,
            "band1Horz"
                | "band2Horz"
                | "band1Vert"
                | "band2Vert"
                | "firstCol"
                | "firstRow"
                | "lastCol"
                | "lastRow"
                | "neCell"
                | "nwCell"
                | "seCell"
                | "swCell"
        ),
        ("rFonts", "asciiTheme" | "hAnsiTheme") => matches!(x, "majorHAnsi" | "minorHAnsi"),
        ("rFonts", "eastAsiaTheme") => matches!(x, "majorEastAsia" | "minorEastAsia"),
        ("rFonts", "cstheme") => matches!(x, "majorBidi" | "minorBidi"),
        ("rFonts", "hint") => x == "default",
        ("lang", _) => {
            x.len() == 5
                && x.as_bytes()[2] == b'-'
                && x.bytes()
                    .enumerate()
                    .all(|(i, b)| i == 2 || b.is_ascii_alphabetic())
        }
        ("family", "val") => matches!(
            x,
            "auto" | "modern" | "roman" | "swiss" | "script" | "decorative"
        ),
        ("pitch", "val") => matches!(x, "default" | "fixed" | "variable"),
        ("tab", "val") => matches!(x, "left" | "center" | "right" | "num"),
        ("multiLevelType", "val") => x == "singleLevel",
        ("numFmt", "val") => matches!(x, "bullet" | "decimal"),
        ("lvlJc" | "jc", "val") => matches!(x, "left" | "center" | "right"),
        ("spacing", "lineRule") => x == "auto",
        ("top" | "bottom" | "left" | "right" | "insideH" | "insideV", "val") => {
            matches!(x, "double" | "single" | "nil")
        }
        ("u", "val") => x == "single",
        ("shd", "val") => x == "clear",
        (_, "type") => x == "dxa",
        (
            _,
            "customStyle" | "default" | "defLockedState" | "defQFormat" | "defSemiHidden"
            | "defUnhideWhenUsed" | "qFormat" | "semiHidden" | "unhideWhenUsed",
        )
        | (
            "b"
            | "bCs"
            | "i"
            | "iCs"
            | "vanish"
            | "keepLines"
            | "keepNext"
            | "contextualSpacing"
            | "smallCaps"
            | "notTrueType"
            | "qFormat"
            | "semiHidden"
            | "unhideWhenUsed"
            | "allowPNG"
            | "doNotSaveAsSingleFile"
            | "pageBreakBefore",
            "val",
        ) => boolean(x) || matches!(x, "on" | "off"),
        (_, "ilvl") | ("ilvl" | "outlineLvl", "val") => natural(x) && x.len() == 1,
        (
            "defaultTabStop"
            | "sz"
            | "szCs"
            | "uiPriority"
            | "spacing"
            | "kern"
            | "numId"
            | "abstractNumId"
            | "start"
            | "tblStyleColBandSize"
            | "tblStyleRowBandSize",
            "val",
        )
        | (
            _,
            "pos" | "defUIPriority" | "count" | "uiPriority" | "numId" | "abstractNumId" | "sz"
            | "space" | "w" | "after" | "before" | "line" | "hanging" | "left" | "right",
        ) => natural(x),
        _ => false,
    }
}

fn attributes(s: &xml::Start<'_>) -> bool {
    let key = s.name.local;
    let required = match key {
        "defaultTabStop"
        | "panose1"
        | "charset"
        | "family"
        | "pitch"
        | "color"
        | "name"
        | "basedOn"
        | "link"
        | "next"
        | "uiPriority"
        | "rsid"
        | "sz"
        | "szCs"
        | "kern"
        | "pStyle"
        | "rStyle"
        | "ilvl"
        | "outlineLvl"
        | "nsid"
        | "tmpl"
        | "start"
        | "lvlJc"
        | "numFmt"
        | "abstractNumId"
        | "multiLevelType"
        | "numId"
        | "tblStyleRowBandSize"
        | "tblStyleColBandSize"
        | "shd" => "val",
        "sig" => "usb0 usb1 usb2 usb3 csb0 csb1",
        "font" | "lsdException" => "name",
        "style" => "type styleId",
        "tblStylePr" => "type",
        "abstractNum" => "abstractNumId",
        "num" => "numId",
        "lvl" => "ilvl",
        "tab" => "val pos",
        _ => "",
    };
    required
        .split_ascii_whitespace()
        .all(|k| s.attributes.iter().any(|a| a.name.local == k))
        && s.attributes
            .iter()
            .all(|a| value(key, a.name.local, &a.value))
}

fn timestamp(s: &str) -> bool {
    // UTC seconds only. Reject decomposed, local or invalid Gregorian timestamps.
    if s.len() != 20
        || !s.is_ascii()
        || &s[4..5] != "-"
        || &s[7..8] != "-"
        || &s[10..11] != "T"
        || &s[13..14] != ":"
        || &s[16..17] != ":"
        || !s.ends_with('Z')
    {
        return false;
    }
    let number = |x: &str| {
        if natural(x) {
            x.parse::<u32>().unwrap_or(99999)
        } else {
            99999
        }
    };
    let year = number(&s[..4]);
    let days = match number(&s[5..7]) {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if year % 400 == 0 || year % 4 == 0 && year % 100 != 0 {
                29
            } else {
                28
            }
        }
        _ => return false,
    };
    (1..=9999).contains(&year)
        && (1..=days).contains(&number(&s[8..10]))
        && number(&s[11..13]) < 24
        && number(&s[14..16]) < 60
        && number(&s[17..19]) < 60
}

fn sequence(key: &str) -> &'static str {
    match key{
 "settings"=>"defaultTabStop","webSettings"=>"allowPNG doNotSaveAsSingleFile",
 "fonts"=>"font*","font"=>"panose1 charset family notTrueType pitch sig",
 "numbering"=>"abstractNum* num*","num"=>"abstractNumId","abstractNum"=>"nsid multiLevelType tmpl lvl",
 "lvl"=>"start numFmt pStyle lvlText lvlJc pPr rPr",
 "styles"=>"docDefaults latentStyles style*","docDefaults"=>"rPrDefault pPrDefault",
 "rPrDefault"=>"rPr","pPrDefault"=>"pPr","latentStyles"=>"lsdException*",
 "style"=>"name basedOn next link uiPriority semiHidden unhideWhenUsed qFormat rsid pPr rPr tblPr tcPr tblStylePr*",
 "tblStylePr"=>"pPr rPr tblPr tcPr",
 "pPr"=>"pStyle keepNext keepLines pageBreakBefore numPr pBdr tabs spacing ind contextualSpacing jc outlineLvl",
 "rPr"=>"rStyle rFonts b bCs i iCs smallCaps vanish color spacing kern sz szCs u lang",
 "tblPr"=>"tblStyleRowBandSize tblStyleColBandSize tblInd tblBorders tblCellMar",
 "tcPr"=>"tcBorders shd","numPr"=>"ilvl numId","tabs"=>"tab*",
 "pBdr"|"tblBorders"|"tcBorders"=>"top left bottom right insideH insideV","tblCellMar"=>"top left bottom right",
 "datastoreItem"=>"schemaRefs","schemaRefs"=>"schemaRef",
 "HeadingPairs"|"TitlesOfParts"=>"vector","variant"=>"lpstr i4",
 "coreProperties"=>"title subject creator keywords description lastModifiedBy revision created modified category",
 "Properties"=>"Template TotalTime Pages Words Characters Application DocSecurity Lines Paragraphs ScaleCrop HeadingPairs TitlesOfParts Manager Company LinksUpToDate CharactersWithSpaces SharedDoc HyperlinkBase HyperlinksChanged AppVersion",
 _=>""
 }
}

pub(super) struct Frame<'a> {
    pub(super) ns: &'a str,
    pub(super) key: &'a str,
    rank: usize,
    count: usize,
    limit: Option<usize>,
    child: &'a str,
    typed: bool,
    seen: bool,
}
impl<'a> Frame<'a> {
    pub(super) fn open(s: &'a xml::Start<'_>, ns: &'a str, checked: bool) -> Option<Self> {
        let key = s.name.local;
        if checked && ns == uri(Profile::Transitional, "w") && !attributes(s) {
            return None;
        }
        let (limit, child) = if ns == VT && key == "vector" {
            let get = |k: &str| {
                s.attributes
                    .iter()
                    .find(|a| a.name.local == k)
                    .map(|a| a.value.as_str())
            };
            (Some(get("size")?.parse::<usize>().ok()?), get("baseType")?)
        } else {
            (None, "")
        };
        let typed = matches!(
            key,
            "created"
                | "modified"
                | "revision"
                | "TotalTime"
                | "Pages"
                | "Words"
                | "Characters"
                | "DocSecurity"
                | "Lines"
                | "Paragraphs"
                | "CharactersWithSpaces"
                | "ScaleCrop"
                | "LinksUpToDate"
                | "SharedDoc"
                | "HyperlinksChanged"
                | "i4"
        ) && checked;
        Some(Self {
            key,
            ns,
            rank: 0,
            count: 0,
            limit,
            child,
            typed,
            seen: false,
        })
    }
    pub(super) fn add(&mut self, key: &str) -> bool {
        self.count += 1;
        if let Some(limit) = self.limit {
            return key == self.child && self.count <= limit;
        }
        let Some((idx, name)) = sequence(self.key)
            .split_ascii_whitespace()
            .enumerate()
            .find(|(_, s)| s.trim_end_matches('*') == key)
        else {
            return false;
        };
        let rank = idx + 1;
        if rank < self.rank || rank == self.rank && !name.ends_with('*') {
            return false;
        }
        self.rank = rank;
        true
    }
    pub(super) fn text(&mut self, s: &str) -> bool {
        if !self.typed {
            return literal(self.ns, self.key);
        }
        if self.seen {
            return false;
        }
        self.seen = true;
        match self.key {
            "created" | "modified" => timestamp(s),
            "ScaleCrop" | "LinksUpToDate" | "SharedDoc" | "HyperlinksChanged" => boolean(s),
            "i4" => s.parse::<i32>().is_ok(),
            _ => natural(s),
        }
    }
    pub(super) fn close(&self) -> bool {
        if self.typed && !self.seen {
            return false;
        }
        if let Some(n) = self.limit {
            return n == self.count;
        }
        !matches!(
            self.key,
            "HeadingPairs" | "TitlesOfParts" | "variant" | "num"
        ) || self.count == 1
    }
}
