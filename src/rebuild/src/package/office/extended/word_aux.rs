//! A9: bounded Transitional Word subsets. Never project auxiliary text or
//! turn a referenced list into plain paragraphs. Story rejects active numPr.
use super::*;

const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
const W14: &str = "http://schemas.microsoft.com/office/word/2010/wordml";
const WP14: &str = "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing";
const W15: &str = "http://schemas.microsoft.com/office/word/2012/wordml";
const FONTS: &[&str] = &[
    W14,
    WP14,
    W15,
    "http://schemas.microsoft.com/office/word/2015/wordml/symex",
    "http://schemas.microsoft.com/office/word/2016/wordml/cid",
    "http://schemas.microsoft.com/office/word/2018/wordml",
    "http://schemas.microsoft.com/office/word/2018/wordml/cex",
    "http://schemas.microsoft.com/office/word/2020/wordml/sdtdatahash",
];
const PROFILE: Profile = Profile::Transitional;

// Part 3 §§7.2–7.4, 9.2–9.4. Test expanded names, not prefix spelling.
// The only non-empty extension usage supported here is a false restart flag.
// Removing its attribute before unused_ignorable does not admit any other
// use of this namespace. The post-MCE particle check proves the direct parent.
fn declarations(part: &mut xml::Part<'_>, sub: &str) -> Checked<bool> {
    let (idx, root) = part
        .events()
        .iter()
        .enumerate()
        .find_map(|(i, e)| match e {
            Event::Start(s) => Some((i, s)),
            _ => None,
        })
        .ok_or(INVALID)?;
    let mut needs_validation = false;
    let mut w15 = false;
    if let Some(attr) = root
        .attributes
        .iter()
        .find(|a| a.name.uri.as_deref() == Some(MC) && a.name.local == "Ignorable")
    {
        for (i, token) in attr.value.split_ascii_whitespace().enumerate() {
            if i >= 1024 {
                return Err(LIMIT);
            }
            let ns = part.namespace(idx, token).ok_or(INVALID)?;
            w15 |= ns == W15;
            needs_validation |= !matches!(ns, W14 | WP14) || (sub == "settings" && ns == WP14);
        }
    }
    if sub == "settings" {
        needs_validation |= part.events().iter().any(|e| {
            matches!(e, Event::Start(s) if matches!(
                s.name.local, "evenAndOddHeaders" | "displayBackgroundShape"
            ))
        });
    }
    if !needs_validation {
        return Ok(false);
    }
    if sub == "numbering" && w15 {
        let mut removed = BTreeSet::new();
        for e in part.events() {
            let Event::Start(s) = e else { continue };
            if s.name.uri.as_deref() == Some(uri(PROFILE, "w")) && s.name.local == "abstractNum" {
                for a in &s.attributes {
                    if a.name.uri.as_deref() == Some(W15)
                        && a.name.local == "restartNumberingAfterBreak"
                        && matches!(a.value.as_str(), "0" | "false")
                    {
                        removed.insert(a.byte);
                    }
                }
            }
        }
        part.remove_attributes(&removed);
    }
    crate::mce::unused_ignorable(
        part,
        if sub == "fontTable" {
            FONTS
        } else {
            &[W14, WP14, W15]
        },
    )?;
    Ok(true)
}

pub(super) fn read(
    ty: &str,
    part: &mut xml::Part<'_>,
    left: &mut usize,
    show_background: &mut bool,
) -> Result<Option<Node>, LoadError> {
    let Some(mime) = ty.strip_prefix(MIME) else {
        return Ok(None);
    };
    let Some(sub) = mime
        .strip_prefix("wordprocessingml.")
        .and_then(|v| v.strip_suffix("+xml"))
    else {
        return Ok(None);
    };
    if !matches!(sub, "styles" | "fontTable" | "numbering" | "settings") {
        return Ok(None);
    }
    let id = part.part_id;
    let mce = at_part(id, Stage::Mce);
    let structure = at_part(id, Stage::Structure);
    if !declarations(part, sub).map_err(&mce)? || sub == "styles" {
        // Styles continue through the regular projection and inheritance path.
        return Ok(None);
    }
    document::auxiliary(part, PROFILE, mime).map_err(&structure)?;
    let selected = crate::mce::select(part, &[]).map_err(mce)?;
    let root = node(PROFILE, id, selected, left).map_err(&structure)?;
    match sub {
        "fontTable" => root.leaf("w:fonts", &[]).map_err(&structure)?,
        "numbering" => numbering(&root).map_err(&structure)?,
        "settings" => *show_background |= settings(&root).map_err(&structure)?,
        _ => return Err(structure(UNSUPPORTED)),
    }
    Ok(Some(marker(
        id,
        root.name.trim_start_matches("w:"),
        root.byte,
    )))
}

fn val(n: &Node) -> Checked<&str> {
    n.leaf(&n.name, &["w:val"])?;
    n.get("w:val")
}
fn flag(s: &str) -> Checked<bool> {
    match s {
        "1" | "true" | "on" => Ok(true),
        "0" | "false" | "off" => Ok(false),
        _ => Err(INVALID),
    }
}

// §§17.10.1, 17.15.1.26, 17.15.3.4. An explicit false is equivalent to
// omission. A true background flag needs a separate main-document check.
fn settings(n: &Node) -> Checked<bool> {
    n.check("w:settings", &[])?;
    order(
        n,
        "w:displayBackgroundShape? w:defaultTabStop? w:evenAndOddHeaders? w:compat?",
    )?;
    let mut display = false;
    for c in &n.children {
        match c.name.as_str() {
            "w:displayBackgroundShape" | "w:evenAndOddHeaders" => {
                c.leaf(&c.name, &["w:val"])?;
                let on = flag(c.attr("w:val").unwrap_or("true"))?;
                if c.name == "w:evenAndOddHeaders" {
                    if on {
                        return Err(c.err(Fault::Unsupported));
                    }
                } else {
                    display = on;
                }
            }
            "w:defaultTabStop" => {
                sheets::uint(val(c)?)?;
            }
            "w:compat" => {
                c.check("w:compat", &[])?;
                order(c, "w:compatSetting?")?;
                for entry in &c.children {
                    entry.leaf("w:compatSetting", &["w:val", "w:name", "w:uri"])?;
                    if entry.get("w:name")? != "compatibilityMode"
                        || entry.get("w:uri")? != "http://schemas.microsoft.com/office/word"
                        || entry.get("w:val")? != "15"
                    {
                        return Err(entry.err(Fault::Unsupported));
                    }
                }
            }
            _ => return Err(c.err(Fault::Unsupported)),
        }
    }
    Ok(display)
}

// §17.9. A closed definition subset, with independent abstract and instance
// ID spaces. The nine-level limit also applies to overrides.
fn numbering(n: &Node) -> Checked<()> {
    n.check("w:numbering", &[])?;
    order(n, "w:abstractNum* w:num*")?;
    let mut definitions = BTreeMap::new();
    let mut instances = BTreeSet::new();
    for c in &n.children {
        if c.name == "w:abstractNum" {
            c.check("w:abstractNum", &["w:abstractNumId"])?;
            let id = sheets::uint(c.get("w:abstractNumId")?)?;
            order(c, "w:multiLevelType? w:lvl*")?;
            let mut levels = BTreeSet::new();
            for part in &c.children {
                if part.name == "w:multiLevelType" {
                    if !matches!(
                        val(part)?,
                        "singleLevel" | "multilevel" | "hybridMultilevel"
                    ) {
                        return Err(UNSUPPORTED);
                    }
                } else {
                    check_level(part, &mut levels)?;
                }
            }
            require(definitions.insert(id, levels).is_none())?;
        } else {
            c.check("w:num", &["w:numId"])?;
            order(c, "!w:abstractNumId w:lvlOverride*")?;
            require(instances.insert(sheets::uint(c.get("w:numId")?)?))?;
            let id = sheets::uint(val(c.one("w:abstractNumId")?)?)?;
            let levels = definitions.get(&id).ok_or(INVALID)?;
            let mut overrides = BTreeSet::new();
            for item in &c.children[1..] {
                item.check("w:lvlOverride", &["w:ilvl"])?;
                let level = sheets::uint(item.get("w:ilvl")?)?;
                require(levels.contains(&level) && overrides.insert(level))?;
                order(item, "w:startOverride?")?;
                if let Some(start) = item.child("w:startOverride") {
                    sheets::uint(val(start)?)?;
                }
            }
        }
    }
    Ok(())
}

fn check_level(part: &Node, levels: &mut BTreeSet<u32>) -> Checked<()> {
    part.check("w:lvl", &["w:ilvl", "w:tentative"])?;
    let level = sheets::uint(part.get("w:ilvl")?)?;
    require(level < 9 && levels.insert(level))?;
    if let Some(value) = part.attr("w:tentative") {
        flag(value)?;
    }
    order(part, "w:start? w:numFmt? w:lvlText? w:lvlJc? w:pPr?")?;
    for prop in &part.children {
        match prop.name.as_str() {
            "w:start" => {
                sheets::uint(val(prop)?)?;
            }
            "w:numFmt" => {
                if !matches!(val(prop)?, "bullet" | "decimalEnclosedCircle" | "decimal") {
                    return Err(prop.err(Fault::Unsupported));
                }
            }
            "w:lvlText" => {
                val(prop)?;
            }
            "w:lvlJc" if matches!(val(prop)?, "left" | "center" | "right") => (),
            "w:pPr" => {
                prop.check("w:pPr", &[])?;
                order(prop, "w:ind?")?;
                if let Some(ind) = prop.child("w:ind") {
                    ind.leaf("w:ind", &["w:left", "w:hanging"])?;
                    for (x, _) in ind.attrs.values() {
                        sheets::uint(x)?;
                    }
                }
            }
            _ => return Err(prop.err(Fault::Unsupported)),
        }
    }
    Ok(())
}
