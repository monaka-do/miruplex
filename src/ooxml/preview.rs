//! Independent, single-use Worker preview. No raw XML, formulas or part names.
use super::{
    excel::Rect, scene::SceneItem, slides::Draw, values, word, Document, Error, Format, Result,
};
use serde_json::{json, Value};
use std::cell::RefCell;

const ZIP: usize = 16 << 20;
const OUTPUT: usize = 2 << 20;
const RANGE: usize = 32;
const CELLS: usize = 10_000;

fn limit(ok: bool) -> Result<()> {
    if ok {
        Ok(())
    } else {
        Err(Error::Limit)
    }
}

fn blocks(flow: &[word::Block]) -> Result<Value> {
    limit(flow.len() <= 5000)?;
    let mut blocks = Vec::new();
    let mut area = 0;
    for block in flow {
        match block {
            word::Block::Paragraph(text) => blocks.push(json!({"text":text})),
            word::Block::Table(rows) => {
                limit(rows.len() <= 1000)?;
                // Work upwards so each validated continuation extends its origin once.
                let mut spans = [1usize; 100];
                let mut grid = Vec::new();
                for (index, row) in rows.iter().enumerate().rev() {
                    let mut line = Vec::new();
                    for cell in row {
                        area += cell.span;
                        limit(area <= CELLS && cell.column + cell.span <= spans.len())?;
                        let span = &mut spans[cell.column];
                        if cell.merge_start.is_some_and(|start| start < index) {
                            *span += 1;
                            continue;
                        }
                        line.push(json!({"text":cell.paragraphs.join("\n"),"colspan":cell.span,"rowspan":*span}));
                        *span = 1;
                    }
                    grid.push(Value::Array(line));
                }
                grid.reverse();
                blocks.push(json!({"rows":grid}));
            }
        }
    }
    Ok(json!({"kind":1,"blocks":blocks}))
}

// Only emit positions in the final visible text. JavaScript offsets are UTF-16 units.
// Scan once, even when alternating formatting occurs on every character.
fn annotate(
    value: &mut Value,
    paragraphs: &[String],
    styles: &mut std::slice::Iter<'_, word::ParagraphStyle>,
    remaining: &mut usize,
    in_table: bool,
) -> Result<()> {
    let mut marks = Vec::new();
    let mut pictures = Vec::new();
    let mut paints = Vec::new();
    let mut offset = 0;
    for (i, text) in paragraphs.iter().enumerate() {
        let style = styles.next().ok_or(Error::Broken)?;
        if let Some(p) = style.paragraph {
            if in_table {
                return Err(Error::Broken);
            }
            *remaining = remaining.checked_sub(1).ok_or(Error::Limit)?;
            value["paragraph"] = json!({
                "align":p.align, "before":p.before, "after":p.after, "line":p.line, "first":p.first
            });
        }
        if let Some(level) = style.outline {
            if !in_table && !text.trim().is_empty() {
                value["outline"] = json!(level);
            }
        }
        if i > 0 {
            offset += 1; // The cell separator inserted by join.
        }
        let mut last = 0;
        let mut position = offset;
        for &(at, id, cx, cy) in &style.pictures {
            position += text
                .get(last..at)
                .ok_or(Error::Broken)?
                .encode_utf16()
                .count();
            pictures.push(json!([position, id, cx, cy]));
            last = at;
        }
        last = 0;
        position = offset;
        for &(start, end, paint) in &style.colors {
            *remaining = remaining.checked_sub(1).ok_or(Error::Limit)?;
            position += text
                .get(last..start)
                .ok_or(Error::Broken)?
                .encode_utf16()
                .count();
            let left = position;
            position += text
                .get(start..end)
                .ok_or(Error::Broken)?
                .encode_utf16()
                .count();
            let (ink, size, noto) = paint.values();
            paints.push(json!([left, position, ink, size, noto]));
            last = end;
        }
        let mut cursor = 0;
        for &(start, end, flags) in &style.marks {
            *remaining = remaining.checked_sub(1).ok_or(Error::Limit)?;
            if start >= end || !(1..=3).contains(&flags) {
                return Err(Error::Broken);
            }
            offset += text
                .get(cursor..start)
                .ok_or(Error::Broken)?
                .encode_utf16()
                .count();
            let left = offset;
            offset += text
                .get(start..end)
                .ok_or(Error::Broken)?
                .encode_utf16()
                .count();
            marks.push([left, offset, usize::from(flags)]);
            cursor = end;
        }
        offset += text[cursor..].encode_utf16().count();
    }
    if !pictures.is_empty() {
        value["pictures"] = Value::Array(pictures);
    }
    if !paints.is_empty() {
        value["paint"] = Value::Array(paints);
    }
    if !marks.is_empty() {
        value["marks"] = json!(marks);
    }
    Ok(())
}

fn styled_blocks(flow: Vec<word::Block>, formatting: Vec<word::ParagraphStyle>) -> Result<Value> {
    let mut reply = blocks(&flow)?;
    let mut styles = formatting.iter();
    let mut remaining = 10_000;
    for (i, block) in flow.iter().enumerate() {
        let target = &mut reply["blocks"][i];
        match block {
            word::Block::Paragraph(text) => {
                annotate(
                    target,
                    std::slice::from_ref(text),
                    &mut styles,
                    &mut remaining,
                    false,
                )?;
            }
            word::Block::Table(rows) => {
                if let Some(table) = styles.as_slice().first().and_then(|s| s.table) {
                    target["palette"] = json!(table.values());
                }
                for (y, row) in rows.iter().enumerate() {
                    let mut col = 0;
                    for cell in row {
                        if cell.merge_start.is_some_and(|from| from < y) {
                            for _ in &cell.paragraphs {
                                styles.next().ok_or(Error::Broken)?;
                            }
                            continue;
                        }
                        annotate(
                            &mut target["rows"][y][col],
                            &cell.paragraphs,
                            &mut styles,
                            &mut remaining,
                            true,
                        )?;
                        col += 1;
                    }
                }
            }
        }
    }
    if styles.next().is_some() {
        return Err(Error::Broken);
    }
    Ok(reply)
}

fn coords(Rect((x, y), (u, v)): Rect) -> [u32; 4] {
    [x, y, u, v]
}

fn bounds(range: &str) -> Result<[u32; 4]> {
    let b = coords(Rect::parse(range)?);
    limit(b[2] - b[0] <= 50 && b[3] - b[1] <= 200)?;
    Ok(b)
}

fn cells(view: Vec<values::VisibleCell>, bounds: [u32; 4]) -> Result<Value> {
    limit(view.len() <= CELLS)?;
    let mut cells = Vec::new();
    let mut left = OUTPUT;
    for cell in view {
        let text = cell.value.as_ref().map_or("", |v| &*v.display);
        // A single shared string can be referenced by every visible cell.
        left = left.checked_sub(text.len()).ok_or(Error::Limit)?;
        cells.push(json!({"rect":coords(cell.visible),"text":text}));
    }
    Ok(json!({"kind":2,"bounds":bounds,"cells":cells}))
}

pub(super) fn scene(doc: &mut Document, draws: Vec<SceneItem>, size: [f64; 2]) -> Result<Value> {
    limit(draws.len() <= 2000)?;
    let mut media = word::media::Media::default();
    let mut items = Vec::new();
    let mut samples = 0;
    for draw in draws {
        items.push(match draw {
            SceneItem::Rect(r) => {
                let mut item=json!({"type":"rect","points":r.points,"color":r.color.trim_start_matches('#').to_ascii_uppercase()});
                if r.color=="none" { item["color"]=Value::Null; }
                if !r.text.is_empty(){item["text"]=Value::String(r.text);}
                if let Some(ink) = r.ink { item["ink"] = ink; }
                item
            },
            SceneItem::Media{points,draw:Draw::Image{part},image,..} => {
                let mut item = json!({"type":"image","points":points});
                if image {
                    item["image"] = json!(media.add_part(doc, &part, "image/png")?);
                }
                item
            }
            SceneItem::Media{points,draw:Draw::Chart{series,..},plot,..} => {
                samples += series.len()+series.iter().map(Vec::len).sum::<usize>();
                limit(samples <= 16384)?;
                let mut item = json!({"type":"chart","points":points,"series":series});
                if let Some(plot) = plot { item["plot"] = plot; }
                item
            }
        });
    }
    let mut page = json!({"kind":3,"items":items,"size":size});
    if !media.items.is_empty() {
        page["media"] = Value::Array(media.items);
    }
    Ok(page)
}

fn word_blocks(
    ((flow, omissions, formatting), headers): (word::Report, word::Headers),
) -> Result<Value> {
    for &(index, count) in &headers {
        let word::Block::Table(rows) = &flow[index] else {
            return Err(Error::Broken);
        };
        // HTML rowspans cannot cross the thead/tbody group boundary.
        if rows.get(count).is_some_and(|row| {
            row.iter()
                .any(|cell| cell.merge_start.is_some_and(|start| start < count))
        }) {
            return Err(Error::Unsupported);
        }
    }
    let mut response = styled_blocks(flow, formatting)?;
    for (index, count) in headers {
        response["blocks"][index]["headerRows"] = json!(count);
    }
    if !omissions.is_empty() {
        response["omissions"] = Value::Array(
            omissions
                .into_iter()
                .map(|(block, kind)| json!({"block":block, "kind":kind}))
                .collect(),
        );
    }
    Ok(response)
}

fn read(mut input: Vec<u8>, kind: u32, index: usize, n: usize) -> Result<Value> {
    limit(n <= RANGE)?;
    if n >= input.len() || (kind != 2 && n != 0) || (kind == 1 && index != 0) {
        return Err(Error::Broken);
    }
    limit(input.len() - n <= ZIP)?;
    let range = std::str::from_utf8(&input[..n])
        .map_err(|_| Error::Broken)?
        .to_owned();
    input.drain(..n);
    let mut doc = Document::open(input)?;
    match (kind, doc.format()) {
        (1, Format::Word) => {
            let layout = word::page_flow(&mut doc)?;
            let mut response = word_blocks(layout.body)?;
            if !layout.pages.is_empty() {
                let mut stories = Vec::new();
                for (kind, report, headers) in layout.stories {
                    let mut story = word_blocks((report, headers))?;
                    story["kind"] = json!(kind);
                    stories.push(story);
                }
                response["pages"]=Value::Array(layout.pages.into_iter().map(|(start,[header,footer])|
                    json!({"start":start,"header":header,"footer":footer})).collect());
                response["stories"] = Value::Array(stories);
                response["media"] = Value::Array(layout.media);
            }
            Ok(response)
        }
        (2, Format::Excel) => {
            let b = bounds(&range)?;
            let (view, layout) = values::preview_grid(&mut doc, index, &range)?;
            let mut response = cells(view, b)?;
            if let Some(layout) = layout {
                response["layout"] = layout;
            }
            Ok(response)
        }
        (3, Format::PowerPoint) => {
            let (draws, size) = doc.scene_page(index)?;
            scene(&mut doc, draws, size)
        }
        _ => Err(Error::Unsupported),
    }
}

fn encode(value: Value) -> Result<Vec<u8>> {
    let mut bytes = vec![0; OUTPUT];
    let mut dst = bytes.as_mut_slice();
    serde_json::to_writer(&mut dst, &value).map_err(|_| Error::Limit)?;
    let used = OUTPUT - dst.len();
    bytes.truncate(used);
    Ok(bytes)
}

#[derive(Default)]
struct State {
    input: Vec<u8>,
    output: Vec<u8>,
}
thread_local! { static STATE:RefCell<State> = RefCell::new(State::default()); }

// Only the export names require an unsafe-code lint exception. The trusted
// Worker writes exactly len bytes before read, then copies the result before
// another call. No foreign pointer is passed to or dereferenced by Rust.
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn oo_input(len: usize) -> *mut u8 {
    STATE.with_borrow_mut(|s| {
        *s = State::default();
        if len == 0 || len > ZIP + RANGE || s.input.try_reserve_exact(len).is_err() {
            return std::ptr::null_mut();
        }
        s.input.resize(len, 0);
        s.input.as_mut_ptr()
    })
}

#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn oo_read(kind: u32, index: usize, range_len: usize) -> usize {
    STATE.with_borrow_mut(|s| {
        s.output = read(std::mem::take(&mut s.input), kind, index, range_len)
            .and_then(encode)
            .unwrap_or_else(|e| {
                let error = match e {
                    Error::Broken | Error::Cycle => "broken",
                    Error::Unsupported => "unsupported",
                    Error::Limit => "limit",
                };
                json!({"error":error}).to_string().into_bytes()
            });
        s.output.len()
    })
}

#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn oo_result() -> *const u8 {
    STATE.with_borrow(|s| {
        if s.output.is_empty() {
            std::ptr::null()
        } else {
            s.output.as_ptr()
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    fn word_bytes() -> Vec<u8> {
        word_document("<p><r><rPr><vanish/></rPr><t>SECRET</t></r><r><t>公開</t></r></p>")
    }

    fn word_document(body: &str) -> Vec<u8> {
        word_document_for(super::super::Conformance::Strict, body)
    }

    fn word_document_for(class: super::super::Conformance, body: &str) -> Vec<u8> {
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let ns = Format::Word.namespace(class);
        for (name,data) in [
            ("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/main.xml' ContentType='{}'/></Types>",Format::Word.mime())),
            ("_rels/.rels",format!("<Relationships xmlns='{}'><Relationship Id='r' Type='{}/officeDocument' Target='main.xml'/></Relationships>",crate::opc::REL,class.relationships())),
            ("main.xml",format!("<document xmlns='{ns}' xmlns:w='{ns}'><body>{body}</body></document>"))
        ] {
            zip.start_file(name,FileOptions::default()).unwrap();
            zip.write_all(data.as_bytes()).unwrap();
        }
        zip.finish().unwrap().into_inner()
    }

    #[test]
    fn refresh_word_projection_units_and_reset() {
        use super::super::Conformance::{Strict, Transitional};
        let body = "<p><pPr><spacing w:before='0' w:after='240' w:line='276'/><ind w:firstLine='360'/><jc w:val='both'/></pPr>
            <r><rPr><vanish/></rPr><br w:type='page'/><t>SECRET</t></r><r><t>記事</t></r></p>
            <p><pPr><jc w:val='center'/></pPr><r><t>見出し</t></r></p><p/>";
        for class in [Strict, Transitional] {
            let result = read(word_document_for(class, body), 1, 0, 0).unwrap();
            assert_eq!(
                result["blocks"],
                json!([
                    {"text":"記事","paragraph":{"align":"justify","after":240,"before":0,"line":276,"first":360}},
                    {"text":"見出し","paragraph":{"align":"center","after":null,"before":null,"line":null,"first":null}},
                    {"text":""}
                ])
            );
            assert!(result.get("pages").is_none());
        }
    }

    #[test]
    fn preview_header_rows_final_contiguous_prefix() {
        use super::super::Conformance::{Strict, Transitional};
        let row = |properties: &str| format!("<tr><trPr>{properties}</trPr><tc><p/></tc></tr>");
        let yes = row("<tblHeader/>");
        let deleted = "<del w:id='1' w:author='A'/>";
        let deleted_header = row(&format!("<tblHeader/>{deleted}"));
        let gap = row("");
        for class in [Strict, Transitional] {
            let preview = |rows: &str| {
                read(
                    word_document_for(class, &format!("<p/><tbl>{rows}</tbl><tbl>{gap}</tbl>")),
                    1,
                    0,
                    0,
                )
            };
            for (rows, expected) in [
                (format!("{gap}{yes}"), None),
                (format!("{yes}{gap}{yes}"), Some(1)),
                (format!("{}{yes}", row("<tblHeader w:val='false'/>")), None),
                (
                    format!("{yes}{}{yes}", row("<tblHeader w:val='0'/>")),
                    Some(1),
                ),
                (
                    format!(
                        "{yes}{}{}",
                        row("<tblHeader w:val='1'/>"),
                        row("<tblHeader w:val='true'/>")
                    ),
                    Some(3),
                ),
                (format!("{deleted_header}{gap}"), None),
                (format!("{}{yes}", row(deleted)), Some(1)),
                (format!("{yes}{}{yes}", row(deleted)), Some(2)),
            ] {
                let reply = preview(&rows).unwrap();
                let blocks = &reply["blocks"];
                assert_eq!(
                    blocks[1].get("headerRows").cloned(),
                    expected.map(|n| json!(n))
                );
                assert!(
                    blocks[0].get("headerRows").is_none() && blocks[2].get("headerRows").is_none()
                );
            }
            for bad in [
                "<tblHeader w:val='bad'/>",
                "<tblHeader val='0'/>",
                "<tblHeader/><tblHeader/>",
                "<tblHeader><b/></tblHeader>",
            ] {
                assert!(preview(&row(bad)).is_err());
            }
            let legacy = preview(&format!(
                "{}{}",
                row("<tblHeader w:val='on'/>"),
                row("<tblHeader w:val='off'/>")
            ));
            if class == Strict {
                assert!(legacy.is_err());
            } else {
                assert_eq!(legacy.unwrap()["blocks"][1]["headerRows"], 1);
            }
        }
    }

    #[test]
    fn preview_header_rows_merged_cells() {
        use super::super::Conformance::{Strict, Transitional};
        let body="<tbl><tblGrid><gridCol/><gridCol/></tblGrid>
            <tr><trPr><tblHeader/></trPr><tc><tcPr><gridSpan w:val='2'/><vMerge w:val='restart'/></tcPr><p><r><t>H</t></r></p></tc></tr>
            <tr><trPr><tblHeader w:val='1'/></trPr><tc><tcPr><gridSpan w:val='2'/><vMerge/></tcPr><p/></tc></tr>
            <tr><tc><p/></tc><tc><p/></tc></tr></tbl>";
        for class in [Strict, Transitional] {
            let preview = |s: &str| read(word_document_for(class, s), 1, 0, 0);
            let result = preview(body).unwrap();
            let table = &result["blocks"][0];
            assert_eq!(table["headerRows"], 2);
            assert_eq!(
                table["rows"][0],
                json!([{"text":"H","rowspan":2,"colspan":2}])
            );
            assert_eq!(table["rows"][1], json!([]));
            assert_eq!(
                preview(&body.replace("<tblHeader w:val='1'/>", "")),
                Err(Error::Unsupported)
            );
        }
    }

    #[test]
    fn preview_worker_consumes_input_and_clears_previous_result() {
        let data = word_bytes();
        assert_eq!(read(data.clone(), 3, 0, 0), Err(Error::Unsupported));
        assert_eq!(read(data.clone(), 1, 1, 0), Err(Error::Broken));
        assert_eq!(read(data.clone(), 1, 0, 1), Err(Error::Broken));
        assert_eq!(read(data.clone(), 2, 0, 33), Err(Error::Limit));
        assert!(!oo_input(data.len()).is_null());
        STATE.with_borrow_mut(|s| s.input.copy_from_slice(&data));
        let output = || {
            let n = oo_read(1, 0, 0);
            assert!(!oo_result().is_null());
            STATE.with_borrow(|s| {
                assert_eq!(n, s.output.len());
                serde_json::from_slice::<Value>(&s.output).unwrap()
            })
        };
        assert_eq!(output(), json!({"kind":1,"blocks":[{"text":"公開"}]}));
        assert_eq!(output(), json!({"error":"broken"}));
        assert!(oo_input(0).is_null());
        assert!(oo_result().is_null());
        assert!(oo_input(ZIP + RANGE + 1).is_null());
        assert_eq!(read(vec![0; ZIP + 1], 2, 0, 0), Err(Error::Limit));
    }

    #[test]
    fn preview_bounds_and_display_only() {
        assert_eq!(bounds("A1:AX200").unwrap(), [0, 0, 50, 200]);
        assert_eq!(
            bounds("XFD1048576").unwrap(),
            [16383, 1048575, 16384, 1048576]
        );
        for bad in ["", "A1:AY200", "A1:AX201", "B2:A1", "A0", "A1🚫"] {
            assert!(bounds(bad).is_err());
        }
        let cell = |display| values::VisibleCell {
            visible: Rect((0, 0), (1, 1)),
            origin: (0, 0),
            address: "A1".into(),
            value: Some(values::Value {
                saved: values::Saved::Shared(0),
                formula: Some("SECRET".into()),
                display,
            }),
        };
        let b = bounds("A1").unwrap();
        assert_eq!(
            cells(vec![cell("公開".into())], b).unwrap(),
            json!({"kind":2,"cells":[{"text":"公開","rect":b}],"bounds":b})
        );
        let text: std::rc::Rc<str> = "x".repeat(OUTPUT / 2 + 1).into();
        assert_eq!(
            cells(vec![cell(text.clone()), cell(text)], b),
            Err(Error::Limit)
        );
        assert_eq!(encode(json!("x".repeat(OUTPUT - 2))).unwrap().len(), OUTPUT);
        assert_eq!(encode(json!("x".repeat(OUTPUT - 1))), Err(Error::Limit));
        assert_eq!(encode(json!("\n".repeat(OUTPUT / 2))), Err(Error::Limit));
    }

    #[test]
    fn preview_paragraph_limit() {
        let input = |n| word_document(&"<p><r><t>公開</t></r></p>".repeat(n));
        for n in [4800, 5000] {
            let result = read(input(n), 1, 0, 0).unwrap();
            assert_eq!(result["blocks"].as_array().unwrap().len(), n);
        }
        assert_eq!(read(input(5001), 1, 0, 0), Err(Error::Limit));
    }

    #[test]
    fn preview_utf16_marks_after_hidden_and_merged_cell() {
        let doc = word_document(
            r#"<p><pPr><outlineLvl w:val="1"/></pPr>
            <r><t>📚</t></r><r><rPr><vanish/></rPr><t>SECRET</t></r>
            <r><rPr><b/><i/></rPr><t>春</t></r></p>
            <tbl><tblGrid><gridCol/><gridCol/></tblGrid>
            <tr><tc><tcPr><vMerge w:val="restart"/></tcPr><p/></tc><tc><p/></tc></tr>
            <tr><tc><tcPr><vMerge/></tcPr><p/></tc>
            <tc><p><r><t>ABC</t></r></p><p><r><rPr><i/></rPr><t>次</t></r></p></tc></tr></tbl>"#,
        );
        let reply = read(doc, 1, 0, 0).unwrap();
        assert_eq!(
            reply["blocks"][0],
            json!({"text":"📚春","outline":1,"marks":[[2,3,3]]})
        );
        assert_eq!(
            reply["blocks"][1]["rows"][1][0]["marks"],
            json!([[4, 5, 2]])
        );
        assert!(!reply.to_string().contains("SECRET"));
    }

    #[test]
    fn preview_merged_grid() {
        let cell = |span, paragraphs| word::Cell {
            column: 0,
            span,
            merge_start: Some(0),
            paragraphs,
        };
        let table = word::Block::Table(vec![
            vec![cell(2, vec!["上".into(), "下".into()])],
            vec![cell(2, vec![String::new()])],
        ]);
        assert_eq!(
            blocks(&[table]).unwrap()["blocks"][0]["rows"],
            json!([[{"text":"上\n下","colspan":2,"rowspan":2}],[]])
        );
        assert_eq!(
            blocks(&[word::Block::Table(vec![vec![cell(
                101,
                vec![String::new()]
            )]])]),
            Err(Error::Limit)
        );
    }
}
