//! P-DUP-PPR-01. ISO 29500-1 §§21.1.2.2.6–7 permit one leading pPr.
//! This explicitly opted-in repair is narrower than generic last-wins handling.
use super::*;

pub(in super::super) const RULE: &str = "P-DUP-PPR-01/1.0";

fn supported(n: &Node) -> bool {
    n.check("a:pPr", &["algn", "indent", "marL"]).is_ok()
        && n.attr("algn") == Some("ctr")
        && n.attr("indent") == Some("0")
        && n.attr("marL") == Some("0")
        && matches!(n.children.as_slice(), [child] if child.leaf("a:buNone", &[]).is_ok())
}

fn duplicate(shape: &Node) -> Option<usize> {
    if shape.name != "p:sp" {
        return None;
    }
    let nv = shape.one("p:nvSpPr").ok()?;
    if flag(nv.one("p:cNvPr").ok()?, "hidden", false).ok()?
        || nv.one("p:cNvSpPr").ok()?.attr("txBox") != Some("1")
        || !nv.one("p:nvPr").ok()?.children.is_empty()
    {
        return None;
    }
    let para = shape.one("p:txBody").ok()?.one("a:p").ok()?;
    let [a, first, b, second, end] = para.children.as_slice() else {
        return None;
    };
    (supported(a)
        && supported(b)
        && first.name == "a:r"
        && second.name == "a:r"
        && end.name == "a:endParaRPr")
        .then_some(b.byte)
}

fn slide(root: &mut Node, changes: &mut Vec<(u64, usize)>) -> Option<()> {
    if root.name != "p:sld" || !flag(root, "show", true).ok()? {
        return None;
    }
    let tree = root.one("p:cSld").ok()?.one("p:spTree").ok()?;
    if flag(
        tree.one("p:nvGrpSpPr").ok()?.one("p:cNvPr").ok()?,
        "hidden",
        false,
    )
    .ok()?
    {
        return None;
    }
    let at = tree.children.iter().find_map(duplicate)?;
    // Never attribute a preceding structural failure to this exception.
    let err = validate(root).err()?;
    if err.byte != at || err.kind != Fault::Unsupported {
        return None;
    }
    let tree = child_mut(child_mut(root, "p:cSld")?, "p:spTree")?;
    for shape in &mut tree.children {
        if let Some(byte) = duplicate(shape) {
            let para = child_mut(child_mut(shape, "p:txBody")?, "a:p")?;
            changes.push((para.part, byte));
            para.children.remove(2);
        }
    }
    // Sheet::parse validates the entire resulting tree before projection.
    Some(())
}

fn child_mut<'a>(n: &'a mut Node, name: &str) -> Option<&'a mut Node> {
    n.children.iter_mut().find(|c| c.name == name)
}

pub(in super::super) fn repair(doc: &mut Input, plain: &BTreeSet<u64>) -> Option<Value> {
    if plain.is_empty()
        || doc.profile != Profile::Transitional
        || !detailed_presentation(doc.root(&doc.main).ok()?)
    {
        return None;
    }
    let paths: Vec<_> = slides::listing(
        doc,
        &doc.main,
        "p:sldIdLst",
        "p:sldId",
        "slide",
        &mut BTreeSet::new(),
    )
    .ok()?
    .into_iter()
    .map(str::to_owned)
    .collect();
    let mut changes = Vec::new();
    for path in paths {
        if let Some(root) = doc.roots.get_mut(&path).filter(|r| plain.contains(&r.part)) {
            slide(root, &mut changes);
        }
    }
    let &(part, byte) = changes.first()?;
    Some(json!({
        "rule": RULE,
        "original":{"stage":"Structure","status":"unsupported","part":part,"byte":byte},
        "changes": changes,
        "notice":"重複した同一の段落設定を閲覧時だけ除外しました。原本は変更していません"
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a289_profile_scope_and_revalidation() {
        for profile in [Profile::Transitional, Profile::Strict] {
            let parse = |id, body: &str| {
                let xml = xml::parse(id, body.as_bytes(), Default::default()).unwrap();
                let tree = crate::mce::select(&xml, &[]).unwrap();
                node(profile, id, tree, &mut 256).unwrap()
            };
            let p = uri(profile, "p");
            let a = uri(profile, "a");
            let r = uri(profile, "r");
            let main = parse(
                1,
                &format!(
                    r#"<p:presentation xmlns:p="{p}" xmlns:r="{r}" saveSubsetFonts="1">
                <p:sldIdLst><p:sldId id="256" r:id="test"/></p:sldIdLst></p:presentation>"#
                ),
            );
            let props = r#"<a:pPr algn="ctr" indent="0" marL="0"><a:buNone/></a:pPr>"#;
            let xml = format!(
                r#"<p:sld xmlns:p="{p}" xmlns:a="{a}"><p:cSld><p:spTree>
                <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
                <p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="2" name=""/><p:cNvSpPr txBox="1"/>
                <p:nvPr/></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>
                <a:p>{props}<a:r><a:t>A</a:t></a:r>{props}<a:r><a:t>B</a:t></a:r><a:endParaRPr/></a:p>
                </p:txBody></p:sp></p:spTree></p:cSld></p:sld>"#
            );
            let link = Link {
                kind: format!("{r}/slide"),
                path: "slide".into(),
            };
            let mut doc = Input {
                trial_safe: false,
                profile,
                main: "main".into(),
                roots: BTreeMap::from([("main".into(), main), ("slide".into(), parse(2, &xml))]),
                links: BTreeMap::from([("main".into(), BTreeMap::from([("test".into(), link)]))]),
                types: BTreeMap::new(),
            };
            let offset = xml.rfind(props).unwrap();
            assert_eq!(validate(&doc.roots["slide"]).unwrap_err().byte, offset);
            assert!(repair(&mut doc, &BTreeSet::new()).is_none());
            let result = repair(&mut doc, &BTreeSet::from([2]));
            if profile == Profile::Strict {
                assert!(result.is_none());
                assert_eq!(validate(&doc.roots["slide"]).unwrap_err().byte, offset);
            } else {
                assert_eq!(result.unwrap()["changes"], json!([[2, offset]]));
                validate(&doc.roots["slide"]).unwrap();
            }
        }
    }
}
