//! X2 bounded workbook profile. ISO/IEC 29500-1 §§12.3, 18.2–4, 18.8, 18.17.
//! Validate and retain all sheets, even those not selected for display.
//! A formula is never executed. Keep its XML in the model and project only stored values.
use super::sheets::{column, flag, number, sequence, uint};
use super::*;
use std::collections::{BTreeMap, BTreeSet};

mod conditional;
mod definitions;
#[cfg(not(target_arch = "wasm32"))]
pub(super) mod diagnostics;
mod grid;
mod style;
#[cfg(test)]
mod tests;
mod validation;
mod value;

type Origin = (u64, usize, bool);
type Address = (u32, u32);
const MAX_ROW: u32 = 1_048_576;
const MAX_COL: u32 = 16_384;

fn explicit(n: &Node) -> Origin {
    (n.part, n.byte, true)
}
fn index(n: &Node, key: &str) -> Checked<usize> {
    Ok(uint(n.get(key)?)? as usize)
}
fn count(n: &Node) -> Checked<()> {
    if n.attr("count").is_some() {
        require(index(n, "count")? == n.children.len())?;
    }
    Ok(())
}
fn text<'a>(n: &'a Node, allowed: &[&str]) -> Checked<&'a str> {
    if !n.children.is_empty() || n.attrs.keys().any(|a| !allowed.contains(&a.as_str())) {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(&n.text)
}
fn plain(s: &str) -> Checked<&str> {
    // Preserve text verbatim. Never display an undecoded ST_Xstring escape.
    if s.as_bytes()
        .windows(7)
        .any(|w| w.starts_with(b"_x") && w[6] == b'_' && w[2..6].iter().all(u8::is_ascii_hexdigit))
        || s.contains(['\r', '\t'])
    {
        return Err(UNSUPPORTED);
    }
    Ok(s)
}
fn string(n: &Node) -> Checked<&str> {
    n.check(&n.name, &[])?;
    if n.children.len() != 1 || n.children[0].name != "x:t" {
        return Err(UNSUPPORTED);
    }
    let t = &n.children[0];
    if let Some(space) = t.attr("xml:space") {
        require(matches!(space, "default" | "preserve"))?;
    }
    plain(text(t, &["xml:space"])?)
}

fn related<'a>(doc: &'a Input, kind: &str) -> Checked<Option<&'a Node>> {
    match doc.related(&doc.main, kind).as_slice() {
        [] => Ok(None),
        [(_, p)] => doc.root(p).map(Some),
        _ => Err(INVALID),
    }
}

fn address(s: &str) -> Checked<Address> {
    let row = uint(s.trim_start_matches(|c: char| c == '$' || c.is_ascii_alphabetic()))?;
    require((1..=MAX_ROW).contains(&row))?;
    Ok((row, column(s, row)?))
}
fn area(s: &str) -> Checked<(Address, Address)> {
    let (left, right) = s.split_once(':').unwrap_or((s, s));
    let (a, b) = (address(left)?, address(right)?);
    require(a.0 <= b.0 && a.1 <= b.1)?;
    Ok((a, b))
}

struct Table<'a> {
    position: usize,
    root: &'a Node,
    entry: &'a Node,
    hidden: bool,
}
struct Workbook<'a> {
    definitions: definitions::Definitions,
    has_view: bool,
    names: BTreeSet<String>,
    tables: Vec<Table<'a>>,
    date1904: bool,
    profile: Profile,
}

// §18.2.19 The localSheetId and activeTab are zero-based positions, never sheetId.
fn workbook<'a>(doc: &'a Input, stop: &mut Stop) -> Checked<Workbook<'a>> {
    let book = doc.root(&doc.main)?;
    book.check("x:workbook", &["conformance"])?;
    if let Some(class) = book.attr("conformance") {
        require(matches!(
            (doc.profile, class),
            (Profile::Strict, "strict") | (Profile::Transitional, "transitional")
        ))?;
    }
    sequence(
        book,
        &[
            "x:fileVersion",
            "x:workbookPr",
            "x:bookViews",
            "x:sheets",
            "x:definedNames",
            "x:calcPr",
        ],
    )?;
    if let Some(v) = book.child("x:fileVersion") {
        v.leaf(
            "x:fileVersion",
            &["appName", "lastEdited", "lowestEdited", "rupBuild"],
        )?;
    }
    let mut epoch = false;
    if let Some(n) = book.child("x:workbookPr") {
        n.leaf("x:workbookPr", &["defaultThemeVersion", "date1904"])?;
        if let Some(raw) = n.attr("defaultThemeVersion") {
            uint(raw)?;
        }
        epoch = flag(n, "date1904", false)?;
    }
    let mut active = 0;
    if let Some(views) = book.child("x:bookViews") {
        views.check("x:bookViews", &[])?;
        if views.children.len() != 1 {
            return Err(UNSUPPORTED);
        }
        let view = views.one("x:workbookView")?;
        view.leaf(
            "x:workbookView",
            &[
                "xWindow",
                "yWindow",
                "windowWidth",
                "windowHeight",
                "activeTab",
            ],
        )?;
        for k in ["xWindow", "yWindow"] {
            if let Some(s) = view.attr(k) {
                s.parse::<i32>().map_err(|_| INVALID)?;
            }
        }
        for k in ["windowWidth", "windowHeight"] {
            if let Some(s) = view.attr(k) {
                uint(s)?;
            }
        }
        active = uint(view.attr("activeTab").unwrap_or("0"))? as usize;
    }
    let list = book.one("x:sheets")?;
    list.check("x:sheets", &[])?;
    require(!list.children.is_empty() && active < list.children.len())?;
    let mut ids = BTreeSet::new();
    let mut names = BTreeSet::new();
    let mut links: BTreeMap<_, _> = doc.related(&doc.main, "worksheet").into_iter().collect();
    let mut tables = Vec::new();
    let mut paths = BTreeSet::new();
    for entry in &list.children {
        entry.leaf("x:sheet", &["name", "sheetId", "r:id", "state"])?;
        let name = plain(entry.get("name")?)?;
        require(!name.is_empty() && names.insert(name.to_lowercase()))?;
        // ISO §18.2.19: ST_Xstring has no Office length restriction. See diagnostics.
        if name.contains(['!', '\'', '[', ']', ':', '*', '?', '/', '\\']) {
            return Err(UNSUPPORTED);
        }
        let id = uint(entry.get("sheetId")?)?;
        require(id > 0 && ids.insert(id))?;
        let path = links.remove(entry.get("r:id")?).ok_or(INVALID)?;
        require(paths.insert(path))?;
        let hidden = match entry.attr("state").unwrap_or("visible") {
            "visible" => false,
            "hidden" | "veryHidden" => true,
            _ => return Err(INVALID),
        };
        tables.push(Table {
            position: tables.len(),
            root: doc.root(path)?,
            entry,
            hidden,
        });
    }
    require(links.is_empty())?;
    let mut definitions = definitions::Definitions::default();
    if let Some(d) = book.child("x:definedNames") {
        d.check("x:definedNames", &[])?;
        let mut scopes = BTreeSet::new();
        for n in &d.children {
            require(n.name == "x:definedName")?;
            let label = text(n, &["name", "localSheetId"])?;
            let name = n.get("name")?;
            if !matches!(name, "_xlnm.Print_Area" | "_xlnm.Print_Titles") {
                definitions.add(n, label, &tables).map_err(|error| {
                    if error.kind == Fault::Unsupported {
                        stop.set("U16", "defined-name", &doc.main, book.part, None);
                    }
                    n.err(error.kind)
                })?;
                continue;
            }
            let position = index(n, "localSheetId")?;
            require(scopes.insert((position, name)))?;
            let sheet = tables.get(position).ok_or(INVALID)?.entry.get("name")?;
            let (owner, range) = label.split_once('!').ok_or(UNSUPPORTED)?;
            require(owner == sheet || owner == format!("'{sheet}'"))?;
            if name == "_xlnm.Print_Area" {
                area(range)?;
            } else {
                // §18.2.5: only local, absolute repeated rows. No formula evaluation.
                let row = |token: &str| -> Checked<u32> {
                    let digits = token.strip_prefix('$').ok_or(UNSUPPORTED)?;
                    if !digits.bytes().all(|b| b.is_ascii_digit()) || digits.is_empty() {
                        return Err(UNSUPPORTED);
                    }
                    let n = uint(digits)?;
                    require((1..=MAX_ROW).contains(&n))?;
                    Ok(n)
                };
                let (first, last) = range.split_once(':').ok_or(UNSUPPORTED)?;
                if row(first)? > row(last)? {
                    return Err(UNSUPPORTED);
                }
            }
        }
    }
    if let Some(calc) = book.child("x:calcPr") {
        calc.leaf("x:calcPr", &["calcId", "fullCalcOnLoad"])?;
        if let Some(s) = calc.attr("calcId") {
            uint(s)?;
        }
        flag(calc, "fullCalcOnLoad", false)?;
    }
    Ok(Workbook {
        definitions,
        has_view: book.child("x:bookViews").is_some(),
        names,
        tables,
        date1904: epoch,
        profile: doc.profile,
    })
}

fn shared(sst: Option<&Node>) -> Checked<Vec<(&str, Origin)>> {
    let mut entries = Vec::new();
    if let Some(root) = sst {
        root.check("x:sst", &["count", "uniqueCount"])?;
        // §18.4.9 Both counts are optional together. No character-level formatting in X2.
        require(root.attr("count").is_some() == root.attr("uniqueCount").is_some())?;
        if root.attr("uniqueCount").is_some() {
            require(index(root, "uniqueCount")? == root.children.len())?;
        }
        let mut seen = BTreeSet::new();
        for n in &root.children {
            require(n.name == "x:si")?;
            let value = string(n)?;
            require(seen.insert(value))?;
            entries.push((value, explicit(n)));
        }
    }
    Ok(entries)
}
#[cfg(test)]
fn read(doc: &Input) -> Checked<Projection> {
    read_record(doc, &mut Stop::default(), &mut placements::Layers::new())
}
pub(super) fn read_record(
    doc: &Input,
    stop: &mut Stop,
    layers: &mut placements::Layers,
) -> Checked<Projection> {
    let book = workbook(doc, stop)?;
    let styles = style::parse(doc, stop)?;
    let dxfs = related(doc, "styles")?.and_then(|s| s.child("x:dxfs"));
    let sst = related(doc, "sharedStrings")?;
    let strings = shared(sst)?;
    let mut totals = grid::Totals::default();
    let mut sheets = Vec::new();
    for table in &book.tables {
        if let Some(rules) = table.root.child("x:dataValidations") {
            validation::check(rules).map_err(|error| {
                if error.kind == Fault::Unsupported {
                    let path = doc
                        .roots
                        .iter()
                        .find(|(_, n)| n.part == rules.part)
                        .map_or("", |(p, _)| p);
                    stop.set("U17", "sheet-data-validations", path, rules.part, None);
                }
                rules.err(error.kind)
            })?;
        }
        let rules = conditional::parse(table.root, dxfs)?;
        sheets.push((
            grid::parse(table, &book, &styles, &strings, &mut totals).inspect_err(|e| {
                if e.kind == Fault::Unsupported
                    && table
                        .root
                        .child("x:pageSetup")
                        .is_some_and(|n| e.part_id == n.part && e.byte == n.byte)
                {
                    let path = doc
                        .roots
                        .iter()
                        .find(|(_, v)| v.part == e.part_id)
                        .map_or("", |(p, _)| p);
                    stop.set("U17", "page-setup", path, e.part_id, None);
                }
            })?,
            rules,
        ));
    }
    grid::check_references(&sheets)?;
    // Workbook text count includes cached strings and inline values, never an index bound.
    if let Some(s) = sst.filter(|s| s.attr("count").is_some()) {
        require(index(s, "count")? == totals.strings)?;
    }
    if book.tables.iter().all(|t| t.hidden) {
        return Err(UNSUPPORTED);
    }
    Ok(sheets
        .into_iter()
        .map(|(s, rules)| {
            s.place_charts(layers)?;
            let mut page = grid::place(s, doc.root(&doc.main)?.part, &styles)?;
            rules.apply(&mut page)?;
            Ok(page)
        })
        .collect())
}
