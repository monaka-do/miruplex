//! DrawingML §§20.1.4, 20.1.6. Retain unpainted effects. Only the base
//! palette, font slots and matrix references are interpreted here.
use super::*;
fn lexical(n: &Node, k: &str, s: &str) -> Checked<()> {
    let bad = n.mismatch(Mismatch::Type);
    let range = |lo: i64, hi: i64| {
        let x = s
            .trim_matches([' ', '\t', '\n', '\r'])
            .parse::<i64>()
            .map_err(|_| bad)?;
        if (lo..=hi).contains(&x) {
            Ok(())
        } else {
            Err(bad)
        }
    };
    let choice = |allowed: &str| {
        if allowed.split_ascii_whitespace().any(|v| v == s) {
            Ok(())
        } else {
            Err(n.mismatch(Mismatch::Pattern))
        }
    };
    match (n.name.as_str(),k){
 ("a:schemeClr","val")=>choice("bg1 tx1 bg2 tx2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink phClr dk1 lt1 dk2 lt2"),
 ("a:alpha","val") if deck::percent_literal(s)=>Err(n.mismatch(Mismatch::Pattern)),
 ("a:srgbClr","val")=>{
    let value=s.trim_matches([' ', '\t', '\r', '\n']);
    require(value.len()==6&&value.bytes().all(|b|b.is_ascii_hexdigit()))
 },
 ("a:prstDash","val")=>choice("solid"),
 ("a:satMod","val")=>range(0,i32::MAX.into()),
 ("a:fontRef","idx")=>choice("major minor none"),
 ("a:lightRig","dir")=>choice("tl t tr l r bl b br"),
 ("a:ln","w")=>range(0,20116800),
 (_,"idx")=>range(0,u32::MAX.into()),
 (_,"val"|"pos")=>range(0,100000),
 (_,"ang"|"dir"|"lat"|"lon"|"rev")=>range(0,21599999),
 (_,"scaled"|"rotWithShape")=>choice("0 1 true false"),
 (_,"t"|"b"|"l"|"r")=>range(i32::MIN.into(),i32::MAX.into()),
 (_,"w"|"h"|"dist"|"blurRad")=>range(0,27273042316900),
 (_,"cap")=>choice("flat rnd sq"),(_,"cmpd")=>choice("sng dbl thickThin thinThick tri"),(_,"algn")=>choice("ctr in"),
 (_,"path")=>choice("circle rect shape"),(_,"prst")=>choice("orthographicFront"),(_,"rig")=>choice("threePt"),
 _=>Err(n.mismatch(Mismatch::Pattern)),
 }
}

// Transitional dml-main.xsd §§20.1.10.40, .46. The integer member is
// xsd:int (thousandths of a percent). The string member preserves spaces.
fn percentage(s: &str, positive: bool) -> bool {
    if let Some(s) = s.strip_suffix('%') {
        let s = if positive {
            s
        } else {
            s.strip_prefix('-').unwrap_or(s)
        };
        let digits = |v: &str| !v.is_empty() && v.bytes().all(|b| b.is_ascii_digit());
        return match s.split_once('.') {
            Some((whole, fraction)) => digits(whole) && digits(fraction),
            None => digits(s),
        };
    }
    s.trim_matches([' ', '\t', '\n', '\r'])
        .parse::<i32>()
        .is_ok_and(|n| !positive || n >= 0)
}

fn inert(n: &Node, word_matrix: bool) -> Checked<()> {
    let (attributes, pattern) = match n.name.as_str() {
        "a:objectDefaults" => ("", "a:spDef? a:lnDef?"),
        "a:spDef" | "a:lnDef" => ("", "!a:spPr !a:bodyPr !a:lstStyle a:style?"),
        "a:bodyPr" | "a:lstStyle" | "a:spPr" => ("", ""),
        "a:style" => ("", "!a:lnRef !a:fillRef !a:effectRef !a:fontRef"),
        "a:lnRef" | "a:fillRef" | "a:effectRef" | "a:fontRef" => ("idx", "a:schemeClr"),
        // §§20.1.8.43, .45. No expansion of the live palette or object defaults.
        "a:ln" if word_matrix => ("w cap cmpd algn", "a:solidFill a:prstDash a:miter?"),
        "a:miter" if word_matrix => ("lim", ""),
        "a:outerShdw" if word_matrix => ("blurRad dir dist algn rotWithShape", "^a:srgbClr"),
        "a:ln" => ("w cap cmpd algn", "a:solidFill a:prstDash"),
        "a:gradFill" => ("rotWithShape", "a:gsLst a:lin|a:path"),
        "a:gsLst" => ("", "!a:gs !a:gs+"),
        "a:gs" => ("pos", "^a:schemeClr"),
        "a:lin" => ("ang scaled", ""),
        "a:path" => ("path", "a:fillToRect"),
        "a:fillToRect" => ("l r t b", ""),
        "a:effectStyle" => ("", "^a:effectLst a:scene3d? a:sp3d?"),
        "a:effectLst" => ("", "a:outerShdw?"),
        "a:scene3d" => ("", "!a:camera !a:lightRig"),
        "a:sp3d" => ("", "a:bevelT"),
        "a:bevelT" => ("w h", ""),
        "a:camera" => ("prst", "a:rot?"),
        "a:lightRig" => ("dir rig", "a:rot?"),
        "a:rot" => ("lat lon rev", ""),
        "a:outerShdw" => ("blurRad dir dist rotWithShape", "^a:srgbClr"),
        "a:srgbClr" => ("val", "a:alpha?"),
        "a:solidFill" => ("", "a:schemeClr"),
        // §20.1.2.3.20. CT_SchemeColor permits a repeated transform choice.
        // Validate in document order without applying it to the base colors.
        "a:schemeClr" if word_matrix => ("val", "a:tint|a:shade|a:satMod|a:lumMod*"),
        "a:lumMod" if word_matrix => ("val", ""),
        "a:schemeClr" => ("val", "a:tint? a:shade? a:satMod?"),
        "a:alpha" | "a:tint" | "a:shade" | "a:satMod" | "a:prstDash" => ("val", ""),
        _ => return Err(n.mismatch(Mismatch::Pattern)),
    };
    n.check(
        &n.name,
        &attributes.split_ascii_whitespace().collect::<Vec<_>>(),
    )?;
    if matches!(attributes, "val" | "idx" | "pos" | "prst") {
        n.get(attributes)?;
    }
    for required in match n.name.as_str() {
        "a:lightRig" => "rig dir",
        "a:rot" => "lat lon rev",
        _ => "",
    }
    .split_ascii_whitespace()
    {
        n.get(required)?;
    }
    for (attr, (value, _)) in &n.attrs {
        match (word_matrix, n.name.as_str(), attr.as_str()) {
            (true, "a:lumMod" | "a:satMod", "val") => {
                if !percentage(value, false) {
                    return Err(n.mismatch(Mismatch::Type));
                }
            }
            (true, "a:miter", "lim") => {
                if !percentage(value, true) {
                    return Err(n.mismatch(Mismatch::Type));
                }
            }
            (true, "a:outerShdw", "algn") => {
                if !matches!(
                    value.as_str(),
                    "tl" | "t" | "tr" | "l" | "ctr" | "r" | "bl" | "b" | "br"
                ) {
                    return Err(n.mismatch(Mismatch::Pattern));
                }
            }
            _ => lexical(n, attr, value)?,
        }
    }
    order(n, pattern)?;
    n.children.iter().try_for_each(|c| inert(c, word_matrix))
}
pub(super) fn check(n: &Node, word: bool) -> Checked<()> {
    n.check("a:theme", &["name"])?;
    order(n, "!a:themeElements a:objectDefaults? a:extraClrSchemeLst?")?;
    if let Some(d) = n.child("a:objectDefaults") {
        inert(d, false)?;
    }
    if let Some(extra) = n.child("a:extraClrSchemeLst") {
        extra.leaf("a:extraClrSchemeLst", &[])?;
    }
    let e = n.one("a:themeElements")?;
    e.check("a:themeElements", &[])?;
    order(e, "!a:clrScheme !a:fontScheme !a:fmtScheme")?;
    let palette = e.one("a:clrScheme")?;
    palette.check("a:clrScheme", &["name"])?;
    palette.get("name")?;
    order(palette,"!a:dk1 !a:lt1 !a:dk2 !a:lt2 !a:accent1 !a:accent2 !a:accent3 !a:accent4 !a:accent5 !a:accent6 !a:hlink !a:folHlink")?;
    for slot in &palette.children {
        slot.check(&slot.name, &[])?;
        let [c] = &slot.children[..] else {
            return Err(slot.err(Fault::Invalid));
        };
        let value = match c.name.as_str() {
            "a:sysClr" => {
                c.leaf("a:sysClr", &["val", "lastClr"])?;
                if !matches!(c.get("val")?, "window" | "windowText") {
                    return Err(c.err(Fault::Unsupported));
                }
                c.attr("lastClr").ok_or(UNSUPPORTED)?
            }
            "a:srgbClr" => {
                c.leaf("a:srgbClr", &["val"])?;
                c.get("val")?
            }
            _ => return Err(c.err(Fault::Unsupported)),
        };
        require(value.len() == 6 && value.bytes().all(|b| b.is_ascii_hexdigit()))?;
    }
    let f = e.one("a:fontScheme")?;
    f.check("a:fontScheme", &["name"])?;
    f.get("name")?;
    order(f, "!a:majorFont !a:minorFont")?;
    for group in &f.children {
        group.check(&group.name, &[])?;
        require(group.children.len() >= 3)?;
        for (i, font) in group.children.iter().enumerate() {
            if i < 3 {
                font.leaf(
                    ["a:latin", "a:ea", "a:cs"][i],
                    &["typeface", "panose", "pitchFamily", "charset"],
                )?;
            } else {
                font.leaf("a:font", &["typeface", "script"])?;
                font.get("script")?;
            }
            font.get("typeface")?;
        }
    }
    let fmt = e.one("a:fmtScheme")?;
    fmt.check("a:fmtScheme", &["name"])?;
    order(
        fmt,
        "!a:fillStyleLst !a:lnStyleLst !a:effectStyleLst !a:bgFillStyleLst",
    )?;
    for list in &fmt.children {
        list.check(&list.name, &[])?;
        require(list.children.len() >= 3)?;
        for style in &list.children {
            match list.name.as_str() {
                "a:lnStyleLst" => require(style.name == "a:ln")?,
                "a:effectStyleLst" => require(style.name == "a:effectStyle")?,
                _ => {
                    if !matches!(style.name.as_str(), "a:solidFill" | "a:gradFill") {
                        return Err(style.err(Fault::Unsupported));
                    }
                }
            }
            inert(style, word)?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests;
