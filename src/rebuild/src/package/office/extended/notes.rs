//! Transitional SpreadsheetML hidden notes. Never project the author, text or shape.
use super::*;
use crate::Element;

type Cells = BTreeSet<(u32, u32)>;

fn private_text(n: &Node, name: &str) -> Checked<()> {
    if n.name != name || !n.attrs.is_empty() || !n.children.is_empty() {
        return Err(n.err(Fault::Unsupported));
    }
    Ok(())
}

// Part 1 §§18.7.3, 18.7.6. Author indices are zero-based, cell references are A1.
fn comments(root: Node) -> Checked<Cells> {
    root.check("x:comments", &[])?;
    order(&root, "!x:authors !x:commentList")?;
    let authors = root.one("x:authors")?;
    authors.check("x:authors", &[])?;
    for a in &authors.children {
        private_text(a, "x:author")?;
    }
    let list = root.one("x:commentList")?;
    list.check("x:commentList", &[])?;
    let mut cells = Cells::new();
    for c in &list.children {
        c.check("x:comment", &["ref", "authorId"])?;
        require((sheets::uint(c.get("authorId")?)? as usize) < authors.children.len())?;
        order(c, "!x:text")?;
        let text = c.one("x:text")?;
        text.check("x:text", &[])?;
        order(text, "!x:t")?;
        private_text(text.one("x:t")?, "x:t")?;
        let address = c.get("ref")?;
        let digit = address.find(|c: char| c.is_ascii_digit()).ok_or(INVALID)?;
        let row = sheets::uint(&address[digit..])?;
        require((1..=1_048_576).contains(&row))?;
        let col = sheets::column(address, row)?;
        require(cells.insert((row - 1, col - 1)))?;
    }
    require(!cells.is_empty())?;
    Ok(cells)
}

const V: &str = "urn:schemas-microsoft-com:vml";
const X: &str = "urn:schemas-microsoft-com:office:excel";
fn tag(e: &Element<'_, '_>, ns: Option<&str>, name: &str, attrs: usize) -> Checked<()> {
    if e.start.name.uri.as_deref() != ns
        || e.start.name.local != name
        || e.start.attributes.len() != attrs
    {
        return Err(UNSUPPORTED);
    }
    Ok(())
}

fn index(e: &Element<'_, '_>, name: &str) -> Checked<u32> {
    tag(e, Some(X), name, 0)?;
    require(e.children.is_empty())?;
    sheets::uint(&e.text)
}

// ISO/IEC 29500-4:2026 §§19.5.2.12, 15, 50, 65. This is a closed profile, not a CSS or VML renderer.
// Require explicit hidden visibility, no x:Visible, no controls or actions.
fn shapes(root: Element<'_, '_>, mut cells: Cells) -> Checked<()> {
    tag(&root, None, "xml", 0)?;
    let mut ids = BTreeSet::new();
    require(root.text.trim_matches([' ', '\t', '\r', '\n']).is_empty())?;
    for shape in &root.children {
        tag(shape, Some(V), "shape", 2)?;
        let id = get(shape.start, "id")?;
        require(!id.trim().is_empty() && ids.insert(id))?;
        if !matches!(
            get(shape.start, "style")?,
            "visibility:hidden" | "visibility:hidden;"
        ) {
            return Err(UNSUPPORTED);
        }
        let [client] = shape.children.as_slice() else {
            return Err(UNSUPPORTED);
        };
        tag(client, Some(X), "ClientData", 1)?;
        if get(client.start, "ObjectType")? != "Note" {
            return Err(UNSUPPORTED);
        }
        for e in [shape, client] {
            require(e.text.trim_matches([' ', '\t', '\r', '\n']).is_empty())?;
        }
        let [row, col] = client.children.as_slice() else {
            return Err(UNSUPPORTED);
        };
        require(cells.remove(&(index(row, "Row")?, index(col, "Column")?)))?;
    }
    require(cells.is_empty())
}

fn private_part<'a>(
    entry: &'a Entry,
    vml: bool,
    left: &mut usize,
) -> Result<xml::Part<'a>, LoadError> {
    let part = document::parse_limited(entry, 4096).map_err(at_part(entry.id, Stage::Xml))?;
    let fail = at_part(entry.id, Stage::Structure);
    for event in part.events() {
        if let Event::Start(s) = event {
            // Do not discard unknown branches or attributes via MCE.
            let ns = s.name.uri.as_deref();
            if s.attributes.iter().any(|a| a.name.uri.is_some())
                || if vml {
                    !matches!(ns, None | Some(V | X))
                } else {
                    ns != Some(uri(Profile::Transitional, "x"))
                }
            {
                return Err(fail(UNSUPPORTED));
            }
            if vml {
                *left = left
                    .checked_sub(1 + s.attributes.len())
                    .ok_or_else(|| fail(LIMIT))?;
            }
        }
    }
    Ok(part)
}

pub(super) fn validate(doc: &mut Input, files: &Files, left: &mut usize) -> Result<(), LoadError> {
    for owner in doc.links.keys() {
        let links = doc.related(owner, "vmlDrawing");
        if links.is_empty() {
            continue;
        }
        let sheet = doc.root(owner).map_err(at(Stage::Structure))?;
        let fail = at_part(sheet.part, Stage::Structure);
        let [(id, vml)] = links.as_slice() else {
            return Err(fail(INVALID));
        };
        let path = doc.single(owner, "comments").map_err(&fail)?;
        let drawing = sheet.one("x:legacyDrawing").map_err(&fail)?;
        drawing.leaf("x:legacyDrawing", &["r:id"]).map_err(&fail)?;
        require(
            sheet.name == "x:worksheet"
                && sheet.child("x:sheetData").is_some()
                && sheet
                    .children
                    .last()
                    .is_some_and(|n| n.name == "x:legacyDrawing")
                && drawing.get("r:id").map_err(&fail)? == *id,
        )
        .map_err(&fail)?;
        let entry = &files[path];
        let part = private_part(entry, false, left)?;
        let fail_part = at_part(entry.id, Stage::Structure);
        let e = crate::mce::select(&part, &[]).map_err(&fail_part)?;
        let cells = node(doc.profile, entry.id, e, left)
            .and_then(comments)
            .map_err(fail_part)?;
        let entry = &files[*vml];
        let part = private_part(entry, true, left)?;
        crate::mce::select(&part, &[])
            .and_then(|root| shapes(root, cells))
            .map_err(at_part(entry.id, Stage::Structure))?;
        // Only the checked final reference is absent from the visible projection.
        // Original bytes and relationships are still retained by the package.
        doc.roots
            .get_mut(owner)
            .ok_or_else(|| fail(INVALID))?
            .children
            .pop();
    }
    Ok(())
}
