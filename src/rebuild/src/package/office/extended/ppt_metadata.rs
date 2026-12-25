//! CT_Presentation and CT_ShapeProperties extension points. Check only
//! inert editing metadata at its exact parent after MCE selection.
use super::*;
use crate::Element;

const SECTIONS: &str = "http://schemas.microsoft.com/office/powerpoint/2010/main";
const GUIDES: &str = "http://schemas.microsoft.com/office/powerpoint/2012/main";
const MAC: &str = "http://schemas.microsoft.com/office/mac/drawingml/2011/main";

fn named(e: &Element, ns: &str, tag: &str) -> bool {
    e.start.name.uri.as_deref() == Some(ns) && e.start.name.local == tag
}

fn check(e: &Element, ns: &str, tag: &str, attrs: usize, left: &mut usize) -> Checked<()> {
    if !named(e, ns, tag)
        || e.start.attributes.len() != attrs
        || !e.text.trim_matches([' ', '\t', '\r', '\n']).is_empty()
    {
        return Err(UNSUPPORTED);
    }
    *left = left.checked_sub(1 + attrs).ok_or(LIMIT)?;
    Ok(())
}

fn guid(s: &str) -> bool {
    s.len() == 38
        && s.bytes().enumerate().all(|(i, b)| match i {
            0 => b == b'{',
            37 => b == b'}',
            9 | 14 | 19 | 24 => b == b'-',
            _ => b.is_ascii_hexdigit(),
        })
}

fn sections(root: &mut Element, p: &str, left: &mut usize) -> Checked<()> {
    let Some(list) = root.children.last().filter(|n| named(n, p, "extLst")) else {
        return Ok(());
    };
    require(
        root.children
            .iter()
            .filter(|e| named(e, p, "extLst"))
            .count()
            == 1,
    )?;
    check(list, p, "extLst", 0, left)?;
    let [sections, guides] = list.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    check(sections, p, "ext", 1, left)?;
    check(guides, p, "ext", 1, left)?;
    if get(sections.start, "uri")? != "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"
        || get(guides.start, "uri")? != "{EFAFB233-063F-42B5-8137-9DF3F51BA10A}"
    {
        return Err(UNSUPPORTED);
    }
    let ([groups], [empty]) = (sections.children.as_slice(), guides.children.as_slice()) else {
        return Err(UNSUPPORTED);
    };
    check(empty, GUIDES, "sldGuideLst", 0, left)?;
    if !empty.children.is_empty() {
        return Err(UNSUPPORTED);
    }
    check(groups, SECTIONS, "sectionLst", 0, left)?;
    let slides = root
        .children
        .iter()
        .find(|n| named(n, p, "sldIdLst"))
        .ok_or(INVALID)?;
    let mut expected = slides.children.iter();
    let mut ids = BTreeSet::new();
    let mut seen = BTreeSet::new();
    require(!groups.children.is_empty())?;
    for group in &groups.children {
        check(group, SECTIONS, "section", 2, left)?;
        get(group.start, "name")?;
        let id = get(group.start, "id")?;
        require(guid(id) && ids.insert(id.to_ascii_uppercase()))?;
        let [members] = group.children.as_slice() else {
            return Err(UNSUPPORTED);
        };
        check(members, SECTIONS, "sldIdLst", 0, left)?;
        require(!members.children.is_empty())?;
        for member in &members.children {
            check(member, SECTIONS, "sldId", 1, left)?;
            let slide = expected.next().ok_or(INVALID)?;
            let id = get(member.start, "id")?
                .parse::<u32>()
                .map_err(|_| INVALID)?;
            require(
                member.children.is_empty()
                    && named(slide, p, "sldId")
                    && (256..=2147483647).contains(&id)
                    && seen.insert(id)
                    && get(slide.start, "id")?.parse::<u32>() == Ok(id),
            )?;
        }
    }
    require(expected.next().is_none())?;
    root.children.pop();
    Ok(())
}

fn shape(props: &mut Element, left: &mut usize) -> Checked<()> {
    let a = uri(Profile::Transitional, "a");
    let Some(list) = props.children.last().filter(|n| named(n, a, "extLst")) else {
        return Ok(());
    };
    if list.children.is_empty() {
        return Ok(());
    }
    require(
        props
            .children
            .iter()
            .filter(|e| named(e, a, "extLst"))
            .count()
            == 1,
    )?;
    check(list, a, "extLst", 0, left)?;
    let [ext] = list.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    check(ext, a, "ext", 1, left)?;
    let [flag] = ext.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    check(flag, MAC, "wrappingTextBoxFlag", 1, left)?;
    if get(ext.start, "uri")? != "{C572A759-6A51-4108-AA02-DFA0A04FC94B}"
        || get(flag.start, "val")? != "0"
        || !flag.children.is_empty()
    {
        return Err(UNSUPPORTED);
    }
    props.children.pop();
    Ok(())
}

pub(super) fn project(root: &mut Element, left: &mut usize) -> Checked<()> {
    let p = uri(Profile::Transitional, "p");
    if named(root, p, "presentation") {
        return sections(root, p, left);
    }
    if root.start.name.uri.as_deref() != Some(p)
        || !matches!(root.start.name.local, "sld" | "sldLayout" | "sldMaster")
    {
        return Ok(());
    }
    fn visit(n: &mut Element, p: &str, path: &[&str], left: &mut usize) -> Checked<()> {
        let Some((first, tail)) = path.split_first() else {
            return shape(n, left);
        };
        for child in n.children.iter_mut().filter(|c| named(c, p, first)) {
            visit(child, p, tail, left)?;
        }
        Ok(())
    }
    visit(root, p, &["cSld", "spTree", "sp", "spPr"], left)
}

// Part 1 §20.1.2.2.15. Remove click metadata only at the two observed
// locations, after binding every occurrence to a discarded web edge.
pub(super) fn disable_web(
    root: &mut Element,
    ids: &BTreeSet<String>,
    left: &mut usize,
) -> Checked<()> {
    let mut seen = BTreeSet::new();
    fn walk(
        n: &mut Element,
        path: &[&str],
        ids: &BTreeSet<String>,
        seen: &mut BTreeSet<String>,
        left: &mut usize,
    ) -> Checked<()> {
        let a = uri(Profile::Transitional, "a");
        if let Some((name, rest)) = path.split_first() {
            let (ns, tag) = name.split_once(':').ok_or(INVALID)?;
            for child in &mut n.children {
                if named(child, uri(Profile::Transitional, ns), tag) {
                    walk(child, rest, ids, seen, left)?;
                }
            }
            return Ok(());
        }
        let Some(index) = n.children.iter().position(|c| named(c, a, "hlinkClick")) else {
            return Ok(());
        };
        let click = &n.children[index];
        check(click, a, "hlinkClick", click.start.attributes.len(), left)?;
        let mut id = None;
        for attr in &click.start.attributes {
            match (
                attr.name.uri.as_deref(),
                attr.name.local,
                attr.value.as_str(),
            ) {
                (Some(TRANS), "id", v) if ids.contains(v) => id = Some(v),
                (None, "invalidUrl" | "action" | "tgtFrame" | "tooltip", "")
                | (None, "history", "1")
                | (None, "highlightClick" | "endSnd", "0") => (),
                _ => return Err(UNSUPPORTED),
            }
        }
        if let [list] = click.children.as_slice() {
            check(list, a, "extLst", 0, left)?;
            let [ext] = list.children.as_slice() else {
                return Err(UNSUPPORTED);
            };
            check(ext, a, "ext", 1, left)?;
            require(get(ext.start, "uri")? == "{A12FA001-AC4F-418D-AE19-62706E023703}")?;
            let [clr] = ext.children.as_slice() else {
                return Err(UNSUPPORTED);
            };
            check(
                clr,
                "http://schemas.microsoft.com/office/drawing/2018/hyperlinkcolor",
                "hlinkClr",
                1,
                left,
            )?;
            require(clr.children.is_empty() && get(clr.start, "val")? == "tx")?;
        } else {
            require(click.children.is_empty())?;
        }
        seen.insert(id.ok_or(INVALID)?.to_owned());
        n.children.remove(index);
        require(!n.children.iter().any(|c| named(c, a, "hlinkClick")))
    }
    for path in [
        &["p:cSld", "p:spTree", "p:sp", "p:nvSpPr", "p:cNvPr"][..],
        &[
            "p:cSld", "p:spTree", "p:sp", "p:txBody", "a:p", "a:r", "a:rPr",
        ],
    ] {
        walk(root, path, ids, &mut seen, left)?;
    }
    require(&seen == ids)
}
