//! pml.xsd, dml-main.xsd の限定粒子。表示対象以外にも同じ検査を行う。
//! 参照リストの子は slides::listing が型・順序・ID・参照を一括検査。
use super::*;

pub(super) const SLOTS: &str =
    "dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink";
const MAP: &str = "bg1 tx1 bg2 tx2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink";
const LEVELS:&str="a:defPPr? a:lvl1pPr? a:lvl2pPr? a:lvl3pPr? a:lvl4pPr? a:lvl5pPr? a:lvl6pPr? a:lvl7pPr? a:lvl8pPr? a:lvl9pPr?";
const FILL: &str = "a:srgbClr|a:schemeClr";
const INT: &str = "int";

pub(super) fn flag(n: &Node, k: &str, default: bool) -> Checked<bool> {
    match n.attr(k).map(|s| s.trim_matches([' ', '\t', '\r', '\n'])) {
        Some("1" | "true") => Ok(true),
        Some("0" | "false") => Ok(false),
        None => Ok(default),
        _ => Err(n.mismatch(Mismatch::Type)),
    }
}
pub(super) fn num(n: &Node, k: &str) -> Checked<i64> {
    n.get(k)?
        .trim_matches([' ', '\t', '\r', '\n'])
        .parse()
        .map_err(|_| n.mismatch(Mismatch::Type))
}
fn range(n: &Node, k: &str, low: i64, high: i64) -> Checked<()> {
    if !(low..=high).contains(&num(n, k)?) {
        return Err(n.mismatch(Mismatch::Type));
    }
    Ok(())
}
fn words(list: &str, word: &str) -> bool {
    list.split_ascii_whitespace().any(|s| s == word)
}
fn subset(n: &Node, k: &str, list: &str) -> Checked<()> {
    if !words(list, n.get(k)?) {
        return Err(n.mismatch(Mismatch::Pattern));
    }
    Ok(())
}
pub(super) fn rgb(n: &Node, k: &str) -> Checked<String> {
    let s = n.get(k)?.trim_matches([' ', '\t', '\r', '\n']);
    if s.len() != 6 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(n.mismatch(Mismatch::Type));
    }
    Ok(s.to_ascii_uppercase())
}

// Transitional unions also admit s:ST_UniversalMeasure and
// s:ST_PositiveFixedPercentage strings. Recognise the alternative lexical
// spaces before trying to parse an integer so these remain unsupported,
// not malformed. The two string members preserve whitespace.
fn unsigned_decimal(s: &str, percent: bool) -> bool {
    let digits = |v: &str| !v.is_empty() && v.bytes().all(|b| b.is_ascii_digit());
    let (whole, fraction) = s.split_once('.').unwrap_or((s, "0"));
    digits(whole)
        && digits(fraction)
        && (!percent || (fraction.len() <= 2 && (whole.len() <= 2 || whole == "100")))
}
pub(in super::super) fn percent_literal(s: &str) -> bool {
    s.strip_suffix('%')
        .is_some_and(|s| unsigned_decimal(s, true))
}
// ISO 29500-1 §§20.1.10.16, 22.9.2.15. Do not coerce integers or
// dimension attributes into lengths, or silently round lengths to EMUs.
fn length(s: &str) -> Option<(&str, f64)> {
    let (number, unit) = s.split_at_checked(s.len().checked_sub(2)?)?;
    let scale = match unit {
        "in" => 914400.,
        "pt" => 12700.,
        "pc" | "pi" => 152400.,
        "mm" => 36000.,
        "cm" => 360000.,
        _ => return None,
    };
    unsigned_decimal(number.strip_prefix('-').unwrap_or(number), false).then_some((number, scale))
}

pub(super) fn coordinate(n: &Node, k: &str) -> Checked<f64> {
    let Some((number, scale)) = length(n.get(k)?) else {
        let value = num(n, k)?;
        return if (-27273042329600..=27273042316900).contains(&value) {
            Ok(value as f64)
        } else {
            Err(n.mismatch(Mismatch::Type))
        };
    };
    let emu = number
        .parse::<f64>()
        .map_err(|_| n.err(Fault::Unsupported))?
        * scale;
    // Preserve the existing projection budget for the unit-bearing branch.
    // A nonzero group transform must not underflow to the identity.
    if !(-27273042329600.0..=27273042316900.0).contains(&emu)
        || (emu == 0. && number.bytes().any(|b| matches!(b, b'1'..=b'9')))
    {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(emu)
}
// "!" means required. No unchecked extra attributes or mixed content.
fn attrs(n: &Node, spec: &str) -> Checked<()> {
    n.check(
        &n.name,
        &spec
            .split_ascii_whitespace()
            .map(|t| t.split('=').next().unwrap_or("").trim_end_matches('!'))
            .collect::<Vec<_>>(),
    )?;
    for term in spec.split_ascii_whitespace() {
        let (name, ty) = term.split_once('=').unwrap_or((term, "str"));
        let key = name.trim_end_matches('!');
        if n.attr(key).is_none() && key == name {
            continue;
        }
        let val = n.get(key)?;
        match ty {
            "str" => (),
            "bool" => {
                flag(n, key, false)?;
            }
            INT if length(val).is_some() => return Err(n.mismatch(Mismatch::Pattern)),
            INT => range(n, key, i32::MIN as i64, i32::MAX as i64)?,
            "uint" => range(n, key, 0, u32::MAX as i64)?,
            "dim" => range(n, key, 914400, 51206400)?,
            "coord" => {
                coordinate(n, key)?;
            }
            "first" | "signedAngle" => range(n, key, i32::MIN as i64, i32::MAX as i64)?,
            "class" if val != "transitional" => return Err(n.mismatch(Mismatch::Type)),
            "class" => (),
            "extent" => range(n, key, 0, 27273042316900)?,
            "angle" => range(n, key, 0, 21599999)?,
            "margin" => range(n, key, 0, 51206400)?,
            "indent" => range(n, key, -51206400, 51206400)?,
            "sz" => range(n, key, 100, 400000)?,
            "kern" => range(n, key, 0, 400000)?,
            "lvl" => range(n, key, 0, 8)?,
            "pct" if percent_literal(val) => return Err(n.mismatch(Mismatch::Pattern)),
            "pct" => range(n, key, 0, 100000)?,
            "space"
                if val
                    .strip_suffix('%')
                    .is_some_and(|v| unsigned_decimal(v.strip_prefix('-').unwrap_or(v), false)) =>
            {
                return Err(n.mismatch(Mismatch::Pattern))
            }
            "space" => range(n, key, 0, 13200000)?,
            "rgb" => {
                rgb(n, key)?;
            }
            "scheme" => {
                if !words(SLOTS, val) && !words(MAP, val) {
                    return Err(n.mismatch(Mismatch::Pattern));
                }
            }
            "guid" => {
                // ST_Guid derives from xs:token. Internal whitespace can
                // never match the pattern, even after whitespace collapse.
                let val = val.trim_matches([' ', '\t', '\r', '\n']);
                if val.len() != 38
                    || !val.bytes().enumerate().all(|(i, b)| match i {
                        0 => b == b'{',
                        37 => b == b'}',
                        9 | 14 | 19 | 24 => b == b'-',
                        _ => b.is_ascii_hexdigit() && !b.is_ascii_lowercase(),
                    })
                {
                    return Err(n.mismatch(Mismatch::Type));
                }
            }
            opts => {
                if !opts.split('|').any(|s| s == val) {
                    return Err(n.mismatch(Mismatch::Pattern));
                }
            }
        }
    }
    Ok(())
}

pub(super) fn validate(n: &Node) -> Checked<()> {
    let (spec,pattern)=match n.name.as_str(){
        "p:presentation"=>("firstSlideNum=first conformance=class saveSubsetFonts=bool autoCompressPictures=bool","p:sldMasterIdLst p:notesMasterIdLst? p:sldIdLst p:sldSz? !p:notesSz p:defaultTextStyle?"),
        "p:sldMasterIdLst"|"p:sldIdLst"|"p:sldLayoutIdLst"=>return n.check(&n.name,&[]),
        "p:sldSz"=>("cx!=dim cy!=dim type=screen4x3|screen16x9|screen16x10|custom",""),
        "p:notesMasterIdLst"=>("","p:notesMasterId?"),
        "p:notesMasterId"=>("r:id!",""),
        "p:notes"=>("","!p:cSld p:clrMapOvr?"),
        "p:notesMaster"=>("","!p:cSld !p:clrMap"),
        "p:notesSz"=>("cx!=extent cy!=extent",""),
        "p:sldMaster"=>("","!p:cSld !p:clrMap p:sldLayoutIdLst p:txStyles"),
        "p:clrMap"|"a:overrideClrMapping"=>{
            n.leaf(&n.name,&MAP.split_ascii_whitespace().collect::<Vec<_>>())?;
            for key in MAP.split_ascii_whitespace(){subset(n,key,SLOTS)?;}
            return Ok(())
        },
        "p:txStyles"=>("","p:titleStyle? p:bodyStyle? p:otherStyle?"),
        "p:titleStyle"|"p:bodyStyle"|"p:otherStyle"|"p:defaultTextStyle"|"a:lstStyle"=>("",LEVELS),
        "p:sldLayout"=>("preserve=bool type=title|obj|secHead|twoObj|twoTxTwoObj|titleOnly|blank|objTx|picTx|vertTx|vertTitleAndTx","!p:cSld p:clrMapOvr?"),
        "p:sld"=>("show=bool","!p:cSld p:clrMapOvr?"),
        "p:clrMapOvr"=>("","^a:masterClrMapping|a:overrideClrMapping"),
        "p:cSld"=>("name","p:bg? !p:spTree p:extLst?"),
        "p:extLst"=>("","p:ext"),
        "p:ext"=>("uri!={BB962C8B-B14F-4D97-AF65-F5344CB8AC3E}","p14:creationId"),
        "p14:creationId"=>("val!=uint",""),
        "p:bg"=>("","^p:bgRef|p:bgPr"),
        "p:bgPr"=>("shadeToTitle=bool","^a:solidFill|a:gradFill a:effectLst?"),
        "a:gradFill"=>("rotWithShape=bool","a:gsLst a:lin"),
        "a:gsLst"=>("","!a:gs !a:gs+"),
        "a:gs"=>("pos!=pct",FILL),
        "a:lin"=>("ang=angle scaled=bool",""),
        "p:bgRef"=>("idx!=uint","a:srgbClr|a:schemeClr?"),
        "a:lnRef"|"a:fillRef"|"a:effectRef"=>("idx!=uint",FILL),
        "p:spTree"=>("","!p:nvGrpSpPr !p:grpSpPr p:sp*"),
        "p:nvGrpSpPr"=>("","!p:cNvPr !p:cNvGrpSpPr !p:nvPr"),
        "p:grpSpPr"=>("","a:xfrm?"),
        "p:sp"=>("","!p:nvSpPr !p:spPr p:style? p:txBody"),
        "p:nvSpPr"=>("","!p:cNvPr !p:cNvSpPr !p:nvPr"),
        "p:cNvPr"=>("id!=uint name! hidden=bool",""),
        "p:cNvSpPr"=>("","a:spLocks?"),
        "a:spLocks"=>("noGrp=bool",""),
        "p:nvPr"=>("","p:ph?"),
        "p:ph"=>("type=title|ctrTitle|subTitle|body|obj|pic|dt|ftr|sldNum idx=uint orient=horz|vert sz=full|half|quarter",""),
        "p:spPr"=>("","a:xfrm? a:prstGeom? a:solidFill|a:noFill? a:ln? a:effectLst? a:extLst?"),
        "a:extLst"=>("",""),
        "a:effectLst"=>return effects(n),
        "a:xfrm"=>("rot=signedAngle","a:off? a:ext? a:chOff? a:chExt?"),
        "a:off"|"a:chOff"=>("x!=coord y!=coord",""),
        "a:ext"|"a:chExt"=>("cx!=extent cy!=extent",""),
        "a:prstGeom"=>("prst!=rect","a:avLst?"),
        "a:ln"=>("","a:noFill"),
        "p:style"=>("","!a:lnRef !a:fillRef !a:effectRef !a:fontRef"),
        "a:fontRef"=>("idx!=major|minor",FILL),
        "p:txBody"=>("","!a:bodyPr a:lstStyle !a:p+"),
        "a:bodyPr"=>("anchor=t|ctr|b lIns=int rIns=int tIns=int bIns=int rtlCol=bool vert=horz|eaVert","a:normAutofit?"),
        "a:pPr"|"a:defPPr"|"a:lvl1pPr"|"a:lvl2pPr"|"a:lvl3pPr"|"a:lvl4pPr"|"a:lvl5pPr"|"a:lvl6pPr"|"a:lvl7pPr"|"a:lvl8pPr"|"a:lvl9pPr"=>
            ("lvl=lvl algn=l|ctr|r defTabSz=int eaLnBrk=bool hangingPunct=bool indent=indent latinLnBrk=bool marL=margin rtl=bool",
             "a:spcBef? a:buFont? a:buChar|a:buNone? a:defRPr?"),
        "a:spcBef"=>("","^a:spcPct"),
        "a:spcPct"=>("val!=space",""),
        "a:buChar"=>("char!",""),
        "a:buFont"|"a:latin"|"a:ea"|"a:cs"=>("typeface!",""),
        "a:rPr"|"a:endParaRPr"|"a:defRPr"=>("b=bool i=bool cap=all|none u=sng|none kern=kern lang sz=sz smtClean=bool","a:solidFill? a:latin? a:ea? a:cs?"),
        "a:solidFill"=>("",FILL),
        "a:srgbClr"=>("val!=rgb",""),
        "a:schemeClr"=>("val!=scheme","a:tint?"),
        "a:tint"=>("val!=pct",""),
        "a:p"=>("","a:pPr? a:r|a:br|a:fld* a:endParaRPr?"),
        "a:fld"=>("id!=guid type=datetimeFigureOut|slidenum","a:rPr? a:pPr? a:t?"),
        "a:r"=>("","a:rPr? !a:t"),
        "a:t"=>return if n.attrs.is_empty() && n.children.is_empty() {Ok(())}else{Err(n.mismatch(Mismatch::Pattern))},
        "a:br"|"a:buNone"|"a:avLst"|"a:noFill"|"a:normAutofit"|"p:cNvGrpSpPr"|"a:masterClrMapping"=>("",""),
        _=>return Err(n.mismatch(Mismatch::Pattern))
    };
    // CT_Shape has exactly one spPr. Preserve the explicit type
    // violation even when an extra spPr precedes the optional txBody.
    if n.name == "p:sp"
        && n.children
            .iter()
            .filter(|c| c.name == "p:spPr")
            .nth(1)
            .is_some()
    {
        return Err(n.mismatch(Mismatch::Type));
    }
    attrs(n, spec)?;
    order(n, pattern)?;
    for c in &n.children {
        validate(c)?;
    }
    if n.name == "p:bgPr" {
        // §§19.3.1.2, 20.1.8.33/41. Check the supported background
        // before inspecting unrelated foreground shapes in the same slide.
        if flag(n, "shadeToTitle", false)?
            || n.child("a:effectLst")
                .is_some_and(|e| !e.children.is_empty())
        {
            return Err(n.err(Fault::Unsupported));
        }
        if let Some(fill) = n.child("a:gradFill") {
            let lin = fill.one("a:lin")?;
            let [left, right] = fill.one("a:gsLst")?.children.as_slice() else {
                return Err(n.err(Fault::Unsupported));
            };
            if num(left, "pos")? != 0
                || num(right, "pos")? != 100000
                || lin.attr("ang").is_none()
                || num(lin, "ang")? != 0
            {
                return Err(n.err(Fault::Unsupported));
            }
        }
    }
    Ok(())
}

// CT_EffectList / CT_OuterShadowEffect. Alpha is scoped to the shadow,
// never admitted on a shape/text fill by the generic color grammar.
fn effects(list: &Node) -> Checked<()> {
    attrs(list, "")?;
    order(list, "a:outerShdw?")?;
    if let Some(shadow) = list.child("a:outerShdw") {
        attrs(
            shadow,
            "blurRad=extent dist=extent dir=angle rotWithShape=bool",
        )?;
        order(shadow, "^a:srgbClr")?;
        let color = shadow.one("a:srgbClr")?;
        attrs(color, "val!=rgb")?;
        order(color, "a:alpha?")?;
        if let Some(alpha) = color.child("a:alpha") {
            attrs(alpha, "val!=pct")?;
            order(alpha, "")?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check(body: &str) -> Result<(), Fault> {
        let profile = Profile::Transitional;
        let input = format!(r#"<a:p xmlns:a="{}">{body}</a:p>"#, uri(profile, "a"));
        let xml = xml::parse(7, input.as_bytes(), Default::default()).unwrap();
        let root = crate::mce::select(&xml, &[]).unwrap();
        validate(&node(profile, 7, root, &mut 128).unwrap()).map_err(|e| e.kind)
    }

    #[test]
    fn ct_261_field_pattern_accepts_all_optional_children() {
        for mask in 0..8 {
            let mut body = String::from(r#"<a:fld id="{12345678-1234-1234-1234-123456789ABC}">"#);
            for (i, tag) in ["<a:rPr/>", "<a:pPr/>", "<a:t>1</a:t>"].iter().enumerate() {
                if mask & (1 << i) != 0 {
                    body.push_str(tag);
                }
            }
            body.push_str("</a:fld>");
            assert_eq!(check(&body), Ok(()), "{body}");
        }
    }

    #[test]
    fn ct_262_pattern_vs_schema() {
        for (body, expected) in [
            ("<a:r/>", Fault::Invalid),
            ("<a:r><a:extLst/><a:t/></a:r>", Fault::Unsupported),
            ("<a:r><a:t/><a:rPr/></a:r>", Fault::Unsupported),
            ("<a:pPr><a:spcBef/></a:pPr>", Fault::Invalid),
            (
                "<a:pPr><a:spcBef><a:spcPts val=\"100\"/></a:spcBef></a:pPr>",
                Fault::Unsupported,
            ),
            ("<a:pPr defTabSz=\"bad\"/>", Fault::Invalid),
            ("<a:pPr defTabSz=\"2.5cm\"/>", Fault::Unsupported),
            (
                "<a:pPr><a:spcBef><a:spcPct val=\"120%\"/></a:spcBef></a:pPr>",
                Fault::Unsupported,
            ),
        ] {
            assert_eq!(check(body), Err(expected), "{body}");
        }
    }
}
