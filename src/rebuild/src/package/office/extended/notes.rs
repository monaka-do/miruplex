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

// Part 1 §§18.4, 18.7. CT_Rst admits runs. Keep their properties private;
// mixed and phonetic content are outside this projection.
fn comment_text(text: &Node) -> Checked<()> {
    text.check("x:text", &[])?;
    if text.child("x:t").is_some() {
        order(text, "x:t")?;
        return private_text(text.one("x:t")?, "x:t");
    }
    order(text, "x:r+")?;
    for run in &text.children {
        run.check("x:r", &[])?;
        order(run, "x:rPr? !x:t")?;
        private_text(run.one("x:t")?, "x:t")?;
        if let Some(props) = run.child("x:rPr") {
            props.check("x:rPr", &[])?;
            let mut seen = BTreeSet::new();
            for p in &props.children {
                if !seen.insert(p.name.as_str()) {
                    return Err(p.err(Fault::Unsupported));
                }
                match p.name.as_str() {
                    "x:sz" => {
                        p.leaf("x:sz", &["val"])?;
                        let size = p.get("val")?.parse::<f64>().map_err(|_| INVALID)?;
                        require(size.is_finite() && size > 0.)?;
                    }
                    "x:color" => {
                        p.leaf("x:color", &["indexed"])?;
                        sheets::uint(p.get("indexed")?)?;
                    }
                    "x:rFont" => {
                        p.leaf("x:rFont", &["val"])?;
                        require(!p.get("val")?.trim().is_empty())?;
                    }
                    "x:family" => {
                        p.leaf("x:family", &["val"])?;
                        p.get("val")?.parse::<i32>().map_err(|_| INVALID)?;
                    }
                    _ => return Err(p.err(Fault::Unsupported)),
                }
            }
        }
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
        comment_text(c.one("x:text")?)?;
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

const O: &str = "urn:schemas-microsoft-com:office:office";
type Property<'a> = (Option<&'a str>, &'a str, &'a str);

fn exact(e: &Element<'_, '_>, ns: Option<&str>, name: &str, attrs: &[Property<'_>]) -> Checked<()> {
    tag(e, ns, name, attrs.len())?;
    require(e.text.trim_matches([' ', '\t', '\r', '\n']).is_empty())?;
    for (uri, key, value) in attrs {
        if !e
            .start
            .attributes
            .iter()
            .any(|a| a.name.uri.as_deref() == *uri && a.name.local == *key && a.value == *value)
        {
            return Err(UNSUPPORTED);
        }
    }
    Ok(())
}

fn empty(e: &Element<'_, '_>, ns: Option<&str>, name: &str, attrs: &[Property<'_>]) -> Checked<()> {
    exact(e, ns, name, attrs)?;
    require(e.children.is_empty())
}

// Only the static note template. Never interpret VML paths, HTML, CSS or URLs.
fn template(layout: &Element<'_, '_>, kind: &Element<'_, '_>) -> Checked<()> {
    let ext = (Some(V), "ext", "edit");
    exact(layout, Some(O), "shapelayout", &[ext])?;
    let [map] = layout.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    let data = get(map.start, "data")?;
    sheets::uint(data)?;
    empty(map, Some(O), "idmap", &[ext, (None, "data", data)])?;
    exact(
        kind,
        Some(V),
        "shapetype",
        &[
            (None, "id", "_x0000_t202"),
            (None, "coordsize", "21600,21600"),
            (Some(O), "spt", "202"),
            (None, "path", "m,l,21600r21600,l21600,xe"),
        ],
    )?;
    let [stroke, path] = kind.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    empty(stroke, Some(V), "stroke", &[(None, "joinstyle", "miter")])?;
    empty(
        path,
        Some(V),
        "path",
        &[
            (None, "gradientshapeok", "t"),
            (Some(O), "connecttype", "rect"),
        ],
    )
}

fn hidden_style(style: &str) -> Checked<()> {
    let mut keys = BTreeSet::new();
    for token in style.strip_suffix(';').unwrap_or(style).split(';') {
        let (key, value) = token.split_once(':').ok_or(UNSUPPORTED)?;
        if !keys.insert(key) {
            return Err(UNSUPPORTED);
        }
        match (key, value) {
            ("position", "absolute") | ("visibility", "hidden") => (),
            ("z-index", n) => {
                sheets::uint(n)?;
            }
            ("width" | "height" | "margin-left" | "margin-top", s) => {
                let d = s.strip_suffix("pt").ok_or(UNSUPPORTED)?;
                if !d.bytes().all(|c| c.is_ascii_digit() || c == b'.') {
                    return Err(UNSUPPORTED);
                }
                let n = d.parse::<f64>().map_err(|_| UNSUPPORTED)?;
                require(n.is_finite() && (n > 0. || key.starts_with("margin-")))?;
            }
            _ => return Err(UNSUPPORTED),
        }
    }
    if keys.len() != 7 {
        return Err(UNSUPPORTED);
    }
    Ok(())
}

fn anchor(e: &Element<'_, '_>) -> Checked<()> {
    tag(e, Some(X), "Anchor", 0)?;
    require(e.children.is_empty())?;
    let mut values = e.text.split(',');
    let mut coords = [0; 8];
    for (n, maximum) in coords
        .iter_mut()
        .zip([16384, 1024, 1048576, 256].into_iter().cycle())
    {
        *n = sheets::uint(values.next().ok_or(INVALID)?)?;
        require(*n < maximum)?;
    }
    let [col, dx, row, dy, end_col, end_dx, end_row, end_dy] = coords;
    require(
        values.next().is_none() && (col, dx) < (end_col, end_dx) && (row, dy) < (end_row, end_dy),
    )
}

fn detailed_note(shape: &Element<'_, '_>, id: &str) -> Checked<(u32, u32)> {
    let style = get(shape.start, "style")?;
    hidden_style(style)?;
    exact(
        shape,
        Some(V),
        "shape",
        &[
            (None, "id", id),
            (None, "type", "#_x0000_t202"),
            (None, "style", style),
            (None, "fillcolor", "#ffffe1"),
            (Some(O), "insetmode", "auto"),
        ],
    )?;
    let [fill, shadow, path, textbox, client] = shape.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    empty(fill, Some(V), "fill", &[(None, "color2", "#ffffe1")])?;
    empty(
        shadow,
        Some(V),
        "shadow",
        &[
            (None, "on", "t"),
            (None, "color", "black"),
            (None, "obscured", "t"),
        ],
    )?;
    empty(path, Some(V), "path", &[(Some(O), "connecttype", "none")])?;
    exact(
        textbox,
        Some(V),
        "textbox",
        &[(None, "style", "mso-direction-alt:auto")],
    )?;
    let [div] = textbox.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    empty(div, None, "div", &[(None, "style", "text-align:left")])?;
    exact(
        client,
        Some(X),
        "ClientData",
        &[(None, "ObjectType", "Note")],
    )?;
    let [move_cells, size_cells, position, auto, row, col] = client.children.as_slice() else {
        return Err(UNSUPPORTED);
    };
    empty(move_cells, Some(X), "MoveWithCells", &[])?;
    empty(size_cells, Some(X), "SizeWithCells", &[])?;
    anchor(position)?;
    tag(auto, Some(X), "AutoFill", 0)?;
    require(auto.children.is_empty() && auto.text == "False")?;
    Ok((index(row, "Row")?, index(col, "Column")?))
}

// ISO/IEC 29500-4:2026 §§19.5.2.12, 15, 50, 65. This is a closed profile, not a CSS or VML renderer.
// Require explicit hidden visibility, no x:Visible, no controls or actions.
fn shapes(root: Element<'_, '_>, mut cells: Cells) -> Checked<()> {
    tag(&root, None, "xml", 0)?;
    let mut ids = BTreeSet::new();
    require(root.text.trim_matches([' ', '\t', '\r', '\n']).is_empty())?;
    let (shapes, detailed) = match root.children.as_slice() {
        [layout, kind, rest @ ..] if layout.start.name.uri.as_deref() == Some(O) => {
            template(layout, kind)?;
            (rest, true)
        }
        rest => (rest, false),
    };
    for shape in shapes {
        let id = get(shape.start, "id")?;
        require(!id.trim().is_empty() && ids.insert(id))?;
        if detailed {
            require(id != "_x0000_t202")?;
            require(cells.remove(&detailed_note(shape, id)?))?;
            continue;
        }
        tag(shape, Some(V), "shape", 2)?;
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
            if s.attributes.iter().any(|a| match a.name.uri.as_deref() {
                None => false,
                Some(V | O) => !vml,
                _ => true,
            }) || if vml {
                !matches!(ns, None | Some(V | X | O))
            } else {
                ns != Some(uri(Profile::Transitional, "x"))
            } {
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
        let position = sheet.before_extensions().ok_or_else(|| fail(INVALID))?;
        let drawing = sheet.one("x:legacyDrawing").map_err(&fail)?;
        drawing.leaf("x:legacyDrawing", &["r:id"]).map_err(&fail)?;
        require(
            sheet.name == "x:worksheet"
                && sheet.child("x:sheetData").is_some()
                && sheet
                    .children
                    .get(position)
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
            .remove(position);
    }
    Ok(())
}
