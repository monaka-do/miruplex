//! Optional presentation details for the already selected scene. Never evaluate a
//! formula, follow a link, or use metadata from a different compatibility branch.
use super::{child, flag, Error, Result, N};
use serde_json::{json, Value};

fn rgb<'a>(n: N<'a>, a: &str) -> Option<&'a str> {
    let color = child(n, a, "srgbClr").ok()?;
    let value = color.attribute("val")?;
    (n.children().filter(|x| x.is_element()).count() == 1
        && color.first_element_child().is_none()
        && value.len() == 6
        && value.bytes().all(|v| v.is_ascii_hexdigit()))
    .then_some(value)
}

// §21.1.2.3.10 and §20.1.4.1.17. One style for the entire label.
pub(super) fn ink(shape: N, body: N, p: &str, a: &str) -> Result<Option<Value>> {
    let props = child(body, a, "bodyPr")?;
    let anchor = props.attribute("anchor").unwrap_or("t");
    // §21.1.2.1.1. Support nonnegative integer EMUs, not unit-bearing measures.
    let left = props
        .attribute("lIns")
        .map(|v| {
            v.trim_matches([' ', '\t', '\n', '\r'])
                .parse::<i32>()
                .map_err(|_| Error::Unsupported)
        })
        .transpose()?;
    if left.is_some_and(|n| n < 0) {
        return Err(Error::Unsupported);
    }
    let mut uniform = None;
    let mut align = None;
    let mut mixed_alignment = false;
    for paragraph in body.children().filter(|v| v.has_tag_name((a, "p"))) {
        let alignment = child(paragraph, a, "pPr")
            .ok()
            .and_then(|v| v.attribute("algn"))
            .unwrap_or("l");
        if align.replace(alignment).is_some_and(|old| old != alignment) {
            mixed_alignment = true;
        }
        for run in paragraph.children().filter(|v| v.has_tag_name((a, "r"))) {
            let props = child(run, a, "rPr").ok();
            let bold = props.map(|v| flag(v, "b")).transpose()?.unwrap_or(false);
            // §20.1.10.68. Preserve hundredths of a point and distinguish
            // omitted sizes from explicit sizes across all runs.
            let size = props
                .and_then(|v| v.attribute("sz"))
                .map(|v| {
                    v.trim_matches([' ', '\t', '\n', '\r'])
                        .parse::<i32>()
                        .map_err(|_| Error::Broken)
                })
                .transpose()?;
            if size.is_some_and(|n| !(100..=400000).contains(&n)) {
                return Err(Error::Broken);
            }
            let style = (bold, size);
            if uniform.replace(style).is_some_and(|old| old != style) {
                return Err(Error::Unsupported);
            }
        }
    }
    let color = child(shape, p, "style")
        .ok()
        .and_then(|s| child(s, a, "fontRef").ok())
        .and_then(|n| rgb(n, a));
    let (bold, size) = uniform.unwrap_or((false, None));
    if mixed_alignment || (color.is_none() && !bold) {
        return Ok(None);
    }
    let mut ink = json!({"color":color,"bold":bold,"anchor":anchor,"align":align});
    if size.is_some() || left.is_some() {
        ink["size"] = json!(size);
        ink["left"] = json!(left);
    }
    Ok(Some(ink))
}

pub(super) fn simple_picture(n: N, p: &str, a: &str, r: &str) -> bool {
    let Ok(fill) = child(n, p, "blipFill") else {
        return false;
    };
    let (Ok(blip), Ok(stretch), Ok(props)) = (
        child(fill, a, "blip"),
        child(fill, a, "stretch"),
        child(n, p, "spPr"),
    ) else {
        return false;
    };
    // Only a top-level picture with no mask, crop, alternate style or effects.
    n.parent()
        .is_some_and(|tree| tree.has_tag_name((p, "spTree")))
        && n.children()
            .filter(|x| x.is_element())
            .all(|x| x.has_tag_name((p, "nvPicPr")) || x == fill || x == props)
        && n.descendants().all(|x| {
            !matches!(
                x.tag_name().name(),
                "extLst" | "ph" | "hlinkClick" | "hlinkHover" | "hlinkMouseOver"
            )
        })
        && fill.attributes().len() == 0
        && fill.children().filter(|x| x.is_element()).count() == 2
        && blip.attributes().len() == 1
        && blip.has_attribute((r, "embed"))
        && blip.first_element_child().is_none()
        && stretch.attributes().len() == 0
        && stretch.children().filter(|x| x.is_element()).count() == 1
        && child(stretch, a, "fillRect")
            .is_ok_and(|v| v.attributes().len() == 0 && v.first_element_child().is_none())
        && props.children().filter(|v| v.is_element()).count() == 2
        && child(props, a, "prstGeom").is_ok_and(|v| {
            v.attribute("prst") == Some("rect")
                && v.descendants()
                    .filter(|x| x.is_element())
                    .skip(1)
                    .all(|x| x.has_tag_name((a, "avLst")))
        })
}

fn val<'a>(n: N<'a>, c: &str, key: &str) -> Option<&'a str> {
    child(n, c, key).ok()?.attribute("val")
}

fn strings<'a>(source: N<'a>, c: &str, count: usize) -> Option<Vec<&'a str>> {
    if source.children().filter(|v| v.is_element()).count() != 1 {
        return None;
    }
    let cache = child(child(source, c, "strRef").ok()?, c, "strCache").ok()?;
    if val(cache, c, "ptCount")?.parse::<usize>().ok()? != count {
        return None;
    }
    let mut out = Vec::new();
    for pt in cache.children().filter(|x| x.has_tag_name((c, "pt"))) {
        if pt.attribute("idx")?.parse::<usize>().ok()? != out.len() {
            return None;
        }
        let v = child(pt, c, "v").ok()?;
        let text = v.text()?;
        if v.children().count() != 1
            || text.trim().is_empty()
            || text.len() > 96
            || text.chars().any(|ch| {
                ch.is_control() || matches!(ch,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}')
            })
        {
            return None;
        }
        out.push(text);
    }
    (out.len() == count).then_some(out)
}

// §21.2. Only clustered columns with visible bottom legend, visible axes,
// explicit colors, a zero baseline, common categories and complete caches.
// Otherwise retain the existing numerical series view without extra strings.
pub(in crate::ooxml) fn columns(xml: &str, a: &str, c: &str, series: &[Vec<f64>]) -> Option<Value> {
    let count = series.first()?.len();
    if xml.len() > 256 * 1024 || !(1..=16).contains(&count) || series.len() > 6 {
        return None;
    }
    let dom = crate::package::parse(xml).ok()?;
    let root = dom.root_element();
    for n in dom.descendants().filter(|n| n.is_element()) {
        let tag = n.tag_name();
        if !matches!(tag.namespace(),Some(uri) if uri==a||uri==c)
            || n.attributes()
                .any(|attr| matches!(attr.name(), "hidden" | "vanish" | "action" | "href"))
            || (tag.name() == "delete" && !matches!(n.attribute("val"), Some("0" | "false")))
            || matches!(
                tag.name(),
                "legendEntry"
                    | "extLst"
                    | "noFill"
                    | "alpha"
                    | "alphaMod"
                    | "alphaOff"
                    | "dPt"
                    | "dLbl"
                    | "invertIfNegative"
                    | "hlinkClick"
                    | "hlinkHover"
                    | "manualLayout"
                    | "numFmt"
                    | "logBase"
                    | "skip"
                    | "tickLblSkip"
                    | "tickMarkSkip"
                    | "majorUnit"
                    | "minorUnit"
                    | "dispUnits"
                    | "lblOffsetOverride"
                    | "alphaModFix"
                    | "alphaRepl"
                    | "alphaInv"
            )
        {
            return None;
        }
    }
    let chart = child(root, c, "chart").ok()?;
    let legend = child(chart, c, "legend").ok()?;
    let area = child(chart, c, "plotArea").ok()?;
    let bars = child(area, c, "barChart").ok()?;
    let cat = child(area, c, "catAx").ok()?;
    let axis = child(area, c, "valAx").ok()?;
    if legend
        .children()
        .filter(|n| n.is_element())
        .any(|n| !(n.has_tag_name((c, "legendPos")) || n.has_tag_name((c, "overlay"))))
        || child(cat, c, "scaling")
            .ok()?
            .children()
            .filter(|n| n.is_element())
            .any(|n| !n.has_tag_name((c, "orientation")))
        || val(legend, c, "legendPos")? != "b"
        || val(bars, c, "barDir")? != "col"
        || val(bars, c, "grouping")? != "clustered"
        || val(cat, c, "axPos")? != "b"
        || val(axis, c, "axPos")? != "l"
    {
        return None;
    }
    for ax in [cat, axis] {
        let scale = child(ax, c, "scaling").ok()?;
        if !matches!(val(ax, c, "delete")?, "0" | "false")
            || val(ax, c, "tickLblPos")? != "nextTo"
            || scale
                .children()
                .filter(|n| n.has_tag_name((c, "orientation")))
                .any(|v| v.attribute("val") != Some("minMax"))
        {
            return None;
        }
    }
    // Some generators use negative axis IDs. Treat them as opaque references.
    let ids: Vec<_> = bars
        .children()
        .filter(|v| v.has_tag_name((c, "axId")))
        .map(|v| v.attribute("val"))
        .collect();
    let (x, y) = (val(cat, c, "axId")?, val(axis, c, "axId")?);
    if x == y
        || ids != [Some(x), Some(y)]
        || val(cat, c, "crossAx")? != y
        || val(axis, c, "crossAx")? != x
    {
        return None;
    }
    let scale = child(axis, c, "scaling").ok()?;
    let max = val(scale, c, "max")?.parse::<f64>().ok()?;
    if val(scale, c, "min")?.parse::<f64>().ok()? != 0. || !(1.0..=1e12).contains(&max) {
        return None;
    }
    let labels = match val(child(bars, c, "dLbls").ok()?, c, "showVal")? {
        "1" | "true" => true,
        _ => return None,
    };
    let mut names = Vec::new();
    let mut colors = Vec::new();
    let mut categories = Vec::new();
    for s in bars.children().filter(|v| v.has_tag_name((c, "ser"))) {
        let i = names.len();
        let values = series.get(i)?;
        if values.len() != count
            || values.iter().any(|v| *v < 0. || *v > max)
            || val(s, c, "order")?.parse::<usize>().ok()? != i
            || val(s, c, "idx")?.parse::<usize>().ok()? != i
            || s.children().any(|v| v.has_tag_name((c, "dLbls")))
        {
            return None;
        }
        let current = strings(child(s, c, "cat").ok()?, c, count)?;
        if i == 0 {
            categories = current;
        } else if categories != current {
            return None;
        }
        names.push(strings(child(s, c, "tx").ok()?, c, 1)?[0]);
        colors.push(rgb(
            child(child(s, c, "spPr").ok()?, a, "solidFill").ok()?,
            a,
        )?);
    }
    (names.len()==series.len()).then(||json!({"categories":categories,"colors":colors,"names":names,"min":0,"max":max,"labels":labels}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::{
        slides::drawing,
        Conformance::{Strict, Transitional},
        Format,
    };
    #[test]
    fn office_slide_no_cropped_or_modified_bitmap() {
        for class in [Strict, Transitional] {
            let p = Format::PowerPoint.namespace(class);
            let a = drawing(class).0;
            let r = class.relationships();
            let base=format!("<spTree xmlns='{p}' xmlns:a='{a}' xmlns:r='{r}'><pic><blipFill><a:blip r:embed='pic'/><a:stretch><a:fillRect/></a:stretch></blipFill><spPr><a:xfrm/><a:prstGeom prst='rect'/></spPr></pic></spTree>");
            let safe = |xml: &str| {
                let doc = crate::package::parse(xml).unwrap();
                simple_picture(child(doc.root_element(), p, "pic").unwrap(), p, a, r)
            };
            assert!(safe(&base));
            for bad in [
                base.replace("<a:stretch>", "<a:srcRect l='1'/><a:stretch>"),
                base.replace("<a:fillRect/>", "<a:fillRect b='50000'/>"),
                base.replace(
                    "r:embed='pic'/>",
                    "r:embed='pic'><a:alphaModFix amt='0'/></a:blip>",
                ),
                base.replace("r:embed", "r:link"),
                base.replace("prst='rect'", "prst='ellipse'"),
            ] {
                assert!(!safe(&bad));
            }
        }
    }

    #[test]
    fn office_slide_column_names_only_when_shown() {
        for class in [Strict, Transitional] {
            let (a, c) = drawing(class);
            let cache = |text: &str| {
                format!("<strRef><strCache><ptCount val='1'/><pt idx='0'><v>{text}</v></pt></strCache></strRef>")
            };
            let xml=format!("<chartSpace xmlns='{c}' xmlns:a='{a}'><chart><plotArea>
                <barChart><barDir val='col'/><grouping val='clustered'/>
                <ser><idx val='0'/><order val='0'/><tx>{}</tx><spPr><a:solidFill><a:srgbClr val='1A2C33'/></a:solidFill></spPr><cat>{}</cat></ser>
                <dLbls><showVal val='1'/></dLbls><axId val='-2'/><axId val='5'/></barChart>
                <catAx><axId val='-2'/><scaling/><delete val='0'/><axPos val='b'/><tickLblPos val='nextTo'/><crossAx val='5'/></catAx>
                <valAx><axId val='5'/><scaling><min val='0'/><max val='50'/></scaling><delete val='0'/><axPos val='l'/><tickLblPos val='nextTo'/><crossAx val='-2'/></valAx>
                </plotArea><legend><legendPos val='b'/></legend></chart></chartSpace>",cache("総数"),cache("秋"));
            let plot = |xml: &str| columns(xml, a, c, &[vec![25.]]);
            let out = plot(&xml).unwrap();
            assert_eq!(out["names"][0], "総数");
            assert_eq!(out["categories"][0], "秋");
            for bad in [
                xml.replace(
                    "<legend>",
                    "<legend><legendEntry><delete val='1'/></legendEntry>",
                ),
                xml.replace("nextTo", "none"),
                xml.replace("<scaling/>", "<scaling><min val='2'/></scaling>"),
                xml.replace("<delete val='0'/>", "<delete val='1'/>"),
                xml.replace("showVal val='1'", "showVal val='0'"),
                xml.replace("<pt idx='0'>", "<pt idx='2'>"),
                xml.replace("clustered", "stacked"),
            ] {
                assert!(plot(&bad).is_none());
            }
        }
    }
}
