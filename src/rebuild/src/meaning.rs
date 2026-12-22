//! L3 部品試作 (layers.md 1.2)。L2 が選択・検査した木だけを参照する。
//! 単一の表、疎な数値シート、単一の表題と対応レイアウトに限定。
//! 関係の探索・多重度の検査は呼出側。追加の画像・フォント部品は扱わない。
//! L1a の合成入力枠を前提とし、全体予約、取消、製品接続は対象外。

use crate::structure::{Node, TypedPart};
use crate::{Error, Fault, Role};
use std::collections::BTreeSet;

#[derive(Debug, PartialEq)]
pub enum Resolved {
    Word(Table),
    Excel(Vec<ExcelCell>),
    PowerPoint(Box<Title>),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stop {
    InvalidReference(Error),
    Suppressed,
    Failure(Error),
}

type Result<T> = std::result::Result<T, Stop>;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rule {
    Explicit,
    Default,
    Next,
    Inherited,
}

/// 明示属性は属性名、文字は t/v、既定値・省略はその利用要素の開始位置。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Source {
    pub part_id: u64,
    pub byte: usize,
    pub rule: Rule,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Value<T> {
    pub value: T,
    pub source: Source,
    /// 省略時の直前座標、連結時の後続文字、継承時の対応キー。
    pub depends_on: Vec<Source>,
}

#[derive(Debug, PartialEq)]
pub struct Table {
    pub widths: Vec<Value<u32>>, // twips
    pub rows: Vec<Vec<WordCell>>,
}

#[derive(Debug, PartialEq)]
pub struct WordCell {
    pub span: Value<u32>,
    pub text: Value<String>,
}

#[derive(Debug, PartialEq)]
pub struct ExcelCell {
    pub row: Value<u32>,
    pub column: Value<u32>,
    pub hidden: Value<bool>,
    pub numeric_type: Source,
    pub number: Option<Value<f64>>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Fill {
    None,
    Rgb(u32),
}

#[derive(Debug, PartialEq)]
pub struct Title {
    pub show: Value<bool>,
    pub index: Value<u32>,
    pub layout_index: Value<u32>,
    pub geometry: Source,
    pub geometry_dependencies: Vec<Source>,
    pub text: Value<String>,
    pub fill: Value<Fill>,
    pub x: Value<i64>,
    pub y: Value<i64>,
    pub cx: Value<i64>,
    pub cy: Value<i64>,
}

pub fn resolve(content: &TypedPart, layout: Option<&TypedPart>) -> Result<Resolved> {
    resolve_chain(content, layout, None, None)
}

/// H2・H3。OPC で関係先と照合済みの部品を受ける。部品試験では S・L のみでも可。
pub fn resolve_chain(
    content: &TypedPart,
    layout: Option<&TypedPart>,
    master: Option<&TypedPart>,
    theme: Option<&TypedPart>,
) -> Result<Resolved> {
    resolve_selected(content, layout, master, theme, None)
}

/// R3 の文書経路では全件の双方向照合に成功したマスターの選択キーを受ける。
pub(crate) fn resolve_selected(
    content: &TypedPart,
    layout: Option<&TypedPart>,
    master: Option<&TypedPart>,
    theme: Option<&TypedPart>,
    layout_key: Option<&str>,
) -> Result<Resolved> {
    let mut ids = BTreeSet::from([content.part_id]);
    for (part, role) in [
        (layout, Role::Layout),
        (master, Role::Master),
        (theme, Role::Theme),
    ] {
        if let Some(part) = part {
            if content.role != Role::Slide
                || part.role != role
                || part.profile != content.profile
                || !ids.insert(part.part_id)
                || role == Role::Master && layout.is_none()
                || role == Role::Theme && master.is_none()
            {
                return Err(invalid(part.part_id, &part.root));
            }
        }
    }
    match (content.role, layout) {
        (Role::Document, None) => word(content).map(Resolved::Word),
        (Role::Worksheet, None) => excel(content).map(Resolved::Excel),
        (Role::Slide, parent) => slide(content, parent, master, theme, layout_key)
            .map(|s| Resolved::PowerPoint(Box::new(s))),
        _ => Err(invalid(content.part_id, &content.root)),
    }
}

fn failure(part_id: u64, byte: usize, kind: Fault) -> Stop {
    Stop::Failure(Error {
        part_id,
        byte,
        kind,
    })
}

fn invalid(id: u64, n: &Node) -> Stop {
    failure(id, n.start.byte, Fault::Invalid)
}

fn unsupported(id: u64, n: &Node) -> Stop {
    failure(id, n.start.byte, Fault::Unsupported)
}

fn allowed(id: u64, n: &Node, names: &[&str]) -> Result<()> {
    if let Some(a) = n
        .attributes
        .iter()
        .find(|a| !names.contains(&a.source.name.local))
    {
        return Err(failure(id, a.source.byte, Fault::Unsupported));
    }
    Ok(())
}

fn required<'n, 'p, 'a>(id: u64, n: &'n Node<'p, 'a>, name: &str) -> Result<&'n Node<'p, 'a>> {
    n.child(name).ok_or_else(|| unsupported(id, n))
}

fn single<'n, 'p, 'a>(id: u64, n: &'n Node<'p, 'a>, name: &str) -> Result<&'n Node<'p, 'a>> {
    let mut candidates = n.children.iter().filter(|c| c.start.name.local == name);
    let child = candidates.next().ok_or_else(|| unsupported(id, n))?;
    if let Some(extra) = candidates.next() {
        return Err(unsupported(id, extra));
    }
    Ok(child)
}

fn attr_source(id: u64, n: &Node, name: &str) -> Source {
    match n.attributes.iter().find(|a| a.source.name.local == name) {
        Some(a) => Source {
            part_id: id,
            byte: a.source.byte,
            rule: Rule::Explicit,
        },
        None => Source {
            part_id: id,
            byte: n.start.byte,
            rule: Rule::Default,
        },
    }
}

impl<T> Value<T> {
    fn at(value: T, source: Source) -> Self {
        Self {
            value,
            source,
            depends_on: Vec::new(),
        }
    }

    fn explicit(value: T, part_id: u64, n: &Node) -> Self {
        Self::at(
            value,
            Source {
                part_id,
                byte: n.start.byte,
                rule: Rule::Explicit,
            },
        )
    }
}

fn effective<'p>(id: u64, n: &Node<'p, '_>, name: &str) -> Result<&'p str> {
    n.attr(name)
        .or_else(|| n.default_value(name))
        .ok_or_else(|| unsupported(id, n))
}

fn flag(id: u64, n: &Node, name: &str) -> Result<Value<bool>> {
    let value = match effective(id, n, name)? {
        "1" | "true" => true,
        "0" | "false" => false,
        _ => return Err(invalid(id, n)),
    };
    Ok(Value::at(value, attr_source(id, n, name)))
}

// L2 の限定語彙では一段落に r、その下に t のみ。空白・重複を保持する。
fn paragraph(id: u64, p: &Node) -> Value<String> {
    let mut strings = p.children.iter().flat_map(|r| &r.children);
    let Some(first) = strings.next() else {
        return Value::explicit(String::new(), id, p);
    };
    let mut text = Value::explicit(first.text.clone(), id, first);
    for t in strings {
        text.value.push_str(&t.text);
        text.depends_on.push(Source {
            part_id: id,
            byte: t.start.byte,
            rule: Rule::Explicit,
        });
    }
    text
}

// §17.4.17。グリッド拡張・単位付き寸法・自動幅・入れ子の表は対象外。
fn word(part: &TypedPart) -> Result<Table> {
    let id = part.part_id;
    let body = required(id, &part.root, "body")?;
    let table = single(id, body, "tbl")?;
    if body.children.len() != 1 {
        return Err(unsupported(id, body));
    }
    let grid = required(id, table, "tblGrid")?;
    let mut widths = Vec::new();
    let mut total = 0u32;
    for col in &grid.children {
        let w: u32 = effective(id, col, "w")?
            .parse()
            .map_err(|_| unsupported(id, col))?;
        if w == 0 {
            return Err(unsupported(id, col));
        }
        total = total.checked_add(w).ok_or_else(|| unsupported(id, col))?;
        widths.push(Value::at(w, attr_source(id, col, "w")));
    }
    let mut rows = Vec::new();
    for tr in table.children.iter().filter(|n| n.start.name.local == "tr") {
        let mut cells = Vec::new();
        let mut used = 0u32;
        for tc in &tr.children {
            if let Some(nested) = tc.child("tbl") {
                return Err(unsupported(id, nested));
            }
            let span = match tc.child("tcPr").and_then(|p| p.child("gridSpan")) {
                Some(g) => {
                    let raw = effective(id, g, "val")?;
                    // L2 has already validated the signed integer lexical form.
                    if raw.starts_with('-') {
                        return Err(invalid(id, g));
                    }
                    let width: u32 = raw.parse().map_err(|_| unsupported(id, g))?;
                    if width == 0 {
                        return Err(invalid(id, g));
                    }
                    Value::at(width, attr_source(id, g, "val"))
                }
                None => Value::at(
                    1,
                    Source {
                        part_id: id,
                        byte: tc.start.byte,
                        rule: Rule::Default,
                    },
                ),
            };
            used = used
                .checked_add(span.value)
                .ok_or_else(|| unsupported(id, tc))?;
            if used as usize > widths.len() {
                return Err(unsupported(id, tc));
            }
            cells.push(WordCell {
                span,
                text: paragraph(id, single(id, tc, "p")?),
            });
        }
        if cells.is_empty() {
            return Err(unsupported(id, tr));
        }
        rows.push(cells);
    }
    if rows.is_empty() {
        return Err(unsupported(id, table));
    }
    Ok(Table { widths, rows })
}

// §§18.3.1.4・73、18.17.2.3.1。実際の行数を確保せず、座標を順に解決。
const MAX_ROW: u32 = 1_048_576;
const MAX_COLUMN: u32 = 16_384;

fn reference(id: u64, n: &Node) -> Stop {
    Stop::InvalidReference(Error {
        part_id: id,
        byte: attr_source(id, n, "r").byte,
        kind: Fault::Invalid,
    })
}

fn column(address: &str, expected_row: u32) -> Option<u32> {
    // §18.17.2.3.1。絶対・混合参照の $ は軸の先頭だけに許す。
    let address = address.strip_prefix('$').unwrap_or(address);
    let count = address.bytes().take_while(u8::is_ascii_alphabetic).count();
    let (letters, digits) = address.split_at(count);
    let digits = digits.strip_prefix('$').unwrap_or(digits);
    if !(1..=3).contains(&count)
        || !digits.bytes().all(|b| b.is_ascii_digit())
        || digits.parse::<u32>().ok()? != expected_row
    {
        return None;
    }
    Some(letters.bytes().fold(0u32, |col, b| {
        col * 26 + u32::from(b.to_ascii_uppercase() - b'A' + 1)
    }))
}

fn coordinate(
    id: u64,
    n: &Node,
    previous: Option<&Value<u32>>,
    row: Option<u32>,
) -> Result<Value<u32>> {
    let mut source = attr_source(id, n, "r");
    let mut depends_on = Vec::new();
    let value = match (n.attr("r"), previous) {
        (Some(r), _) => match row {
            Some(expected) => column(r, expected),
            None => r.parse().ok(),
        }
        .ok_or_else(|| reference(id, n))?,
        (None, Some(prev)) => {
            source.rule = Rule::Next;
            depends_on.push(prev.source);
            prev.value.checked_add(1).ok_or_else(|| reference(id, n))?
        }
        (None, None) => 1,
    };
    let max = if row.is_some() { MAX_COLUMN } else { MAX_ROW };
    if value > max || value == 0 {
        return Err(reference(id, n));
    }
    Ok(Value {
        value,
        source,
        depends_on,
    })
}

fn number(id: u64, v: &Node) -> Result<Value<f64>> {
    // NaN・無限大・桁あふれ・非正規化数・ゼロへのアンダーフローを通さない。
    if !v.text.bytes().all(|b| b"0123456789+-.Ee".contains(&b)) {
        return Err(invalid(id, v));
    }
    let n: f64 = v.text.parse().map_err(|_| invalid(id, v))?;
    let nonzero = v
        .text
        .bytes()
        .take_while(|b| !matches!(b, b'e' | b'E'))
        .any(|b| matches!(b, b'1'..=b'9'));
    if !(n.is_normal() || n == 0.0 && !nonzero) {
        return Err(unsupported(id, v));
    }
    Ok(Value::explicit(n, id, v))
}

fn excel(part: &TypedPart) -> Result<Vec<ExcelCell>> {
    let id = part.part_id;
    let data = required(id, &part.root, "sheetData")?;
    let mut result = Vec::new();
    let mut rows = BTreeSet::new();
    let mut previous_row = None;
    let mut has_hidden = false;
    for r in &data.children {
        // 外部の書式や高さに依存する場合は可視と仮定しない。
        allowed(id, r, &["r", "hidden"])?;
        let row = coordinate(id, r, previous_row.as_ref(), None)?;
        if !rows.insert(row.value) {
            return Err(reference(id, r));
        }
        let hidden = flag(id, r, "hidden")?;
        has_hidden |= hidden.value;
        let mut columns = BTreeSet::new();
        let mut previous_column = None;
        for c in &r.children {
            allowed(id, c, &["r", "t"])?;
            let column = coordinate(id, c, previous_column.as_ref(), Some(row.value))?;
            if !columns.insert(column.value) {
                return Err(reference(id, c));
            }
            if effective(id, c, "t")? != "n" {
                return Err(unsupported(id, c));
            }
            let number = c.child("v").map(|v| number(id, v)).transpose()?;
            previous_column = Some(column.clone());
            if !hidden.value {
                result.push(ExcelCell {
                    row: row.clone(),
                    column,
                    hidden: hidden.clone(),
                    numeric_type: attr_source(id, c, "t"),
                    number,
                });
            }
        }
        previous_row = Some(row);
    }
    if has_hidden && result.is_empty() {
        return Err(Stop::Suppressed);
    }
    Ok(result)
}

// H2 §§19.3.1.36・38・44、19.7.10。親の案内文は採用しない。
// H3 の色表・Theme の参照は塗りの選択後に限定する。
enum Paint<'p> {
    Fixed(Fill),
    Scheme(&'p str),
}

struct Placeholder<'p> {
    centered: bool,
    index: Value<u32>,
    geometry: Option<Value<()>>,
    offset: Option<[Value<i64>; 2]>,
    extent: Option<[Value<i64>; 2]>,
    fill: Option<Value<Paint<'p>>>,
    text: Option<Value<String>>,
}

fn pair(id: u64, n: &Node, names: [&str; 2]) -> Result<[Value<i64>; 2]> {
    let emu = |name| {
        let value = effective(id, n, name)?
            .parse()
            .map_err(|_| unsupported(id, n))?;
        Ok(Value::at(value, attr_source(id, n, name)))
    };
    Ok([emu(names[0])?, emu(names[1])?])
}

fn drawing_id(part: &TypedPart, nv: &Node) -> Result<u32> {
    let id = part.part_id;
    let props = required(id, nv, "cNvPr")?;
    // §19.3.1.12: validate every object's flag. A matching placeholder
    // (§19.3.1.36) supplies properties, not visibility of the slide shape.
    if flag(id, props, "hidden")?.value && part.role == Role::Slide {
        return Err(Stop::Suppressed);
    }
    effective(id, props, "id")?
        .parse()
        .map_err(|_| invalid(id, props))
}

fn placeholder<'p>(part: &TypedPart<'p, '_>) -> Result<Option<Placeholder<'p>>> {
    let id = part.part_id;
    let tree = required(id, required(id, &part.root, "cSld")?, "spTree")?;
    let group = required(id, tree, "nvGrpSpPr")?;
    let group_props = required(id, tree, "grpSpPr")?;
    allowed(id, group_props, &[])?;
    if !group_props.children.is_empty() || required(id, group, "nvPr")?.child("ph").is_some() {
        return Err(unsupported(id, tree));
    }
    let group_id = drawing_id(part, group)?;
    if part.role == Role::Master && tree.child("sp").is_none() {
        return Ok(None);
    }
    let sp = single(id, tree, "sp")?;
    let nv = required(id, sp, "nvSpPr")?;
    if group_id == drawing_id(part, nv)? {
        return Err(invalid(id, nv));
    }
    allowed(id, sp, &[])?;
    allowed(id, required(id, nv, "cNvSpPr")?, &[])?;
    let ph = required(id, required(id, nv, "nvPr")?, "ph")?;
    allowed(id, ph, &["type", "idx"])?;
    let centered = match effective(id, ph, "type")? {
        "title" => false,
        "ctrTitle" | "obj" if part.role == Role::Master => return Err(invalid(id, ph)),
        "ctrTitle" => true,
        _ => return Err(unsupported(id, ph)),
    };
    let index = Value::at(
        // XSD unsignedInt の -0 も明示した 0。
        effective(id, ph, "idx")?
            .parse::<i64>()
            .ok()
            .and_then(|v| u32::try_from(v).ok())
            .ok_or_else(|| invalid(id, ph))?,
        attr_source(id, ph, "idx"),
    );
    let props = required(id, sp, "spPr")?;
    allowed(id, props, &[])?;
    let geometry = match props.child("prstGeom") {
        Some(g) if g.attr("prst") == Some("rect") => {
            Some(Value::at((), attr_source(id, g, "prst")))
        }
        Some(g) => return Err(unsupported(id, g)),
        None => None,
    };
    let (offset, extent) = if let Some(transform) = props.child("xfrm") {
        allowed(id, transform, &[])?;
        let offset = transform
            .child("off")
            .map(|n| pair(id, n, ["x", "y"]))
            .transpose()?;
        let extent = transform
            .child("ext")
            .map(|n| pair(id, n, ["cx", "cy"]))
            .transpose()?;
        if extent
            .as_ref()
            .is_some_and(|e| e.iter().any(|v| v.value <= 0))
        {
            return Err(unsupported(id, transform));
        }
        (offset, extent)
    } else {
        (None, None)
    };
    let fill = if let Some(no_fill) = props.child("noFill") {
        Some(Value::explicit(Paint::Fixed(Fill::None), id, no_fill))
    } else if let Some(solid) = props.child("solidFill") {
        if let Some(color) = solid.child("schemeClr") {
            let name = effective(id, color, "val")?;
            if name == "phClr" {
                return Err(unsupported(id, color));
            }
            Some(Value::at(
                Paint::Scheme(name),
                attr_source(id, color, "val"),
            ))
        } else {
            let color = required(id, solid, "srgbClr")?;
            Some(Value::at(
                Paint::Fixed(rgb(id, color)?),
                attr_source(id, color, "val"),
            ))
        }
    } else {
        None
    };

    let text = if part.role == Role::Slide {
        let body = required(id, sp, "txBody")?;
        allowed(id, required(id, body, "bodyPr")?, &[])?;
        Some(paragraph(id, single(id, body, "p")?))
    } else {
        None
    };
    Ok(Some(Placeholder {
        centered,
        index,
        geometry,
        offset,
        extent,
        fill,
        text,
    }))
}

fn rgb(id: u64, color: &Node) -> Result<Fill> {
    u32::from_str_radix(effective(id, color, "val")?, 16)
        .map(Fill::Rgb)
        .map_err(|_| invalid(id, color))
}

fn element_source(id: u64, n: &Node, rule: Rule) -> Source {
    Source {
        part_id: id,
        byte: n.start.byte,
        rule,
    }
}

// H3 §§19.3.1.6–7、20.1.6.1・6・8。S の省略時だけ L を参照する試作仮説。
// ここで得たスロット名を再び表のキーとして使わない。
fn mapped_slot<'p>(
    slide: &TypedPart<'p, '_>,
    layout: &TypedPart<'p, '_>,
    master: &TypedPart<'p, '_>,
    name: &str,
    deps: &mut Vec<Source>,
) -> Result<&'p str> {
    let mut id = master.part_id;
    let mut map = required(id, &master.root, "clrMap")?;
    for part in [slide, layout] {
        let Some(ovr) = part.root.child("clrMapOvr") else {
            deps.push(element_source(part.part_id, &part.root, Rule::Default));
            continue;
        };
        if let Some(choice) = ovr.child("overrideClrMapping") {
            id = part.part_id;
            map = choice;
            deps.push(element_source(id, choice, Rule::Explicit));
        } else {
            let choice = required(part.part_id, ovr, "masterClrMapping")?;
            deps.push(element_source(part.part_id, choice, Rule::Explicit));
        }
        break;
    }
    deps.push(attr_source(id, map, name));
    effective(id, map, name)
}

fn resolve_fill(
    paint: Value<Paint>,
    slide: &TypedPart,
    layout: &TypedPart,
    master: Option<&TypedPart>,
    theme: Option<&TypedPart>,
) -> Result<Value<Fill>> {
    let Value {
        value,
        source,
        mut depends_on,
    } = paint;
    let value = match value {
        Paint::Fixed(fill) => fill,
        Paint::Scheme(name) => {
            let missing = || failure(source.part_id, source.byte, Fault::Unsupported);
            let theme = theme.ok_or_else(missing)?;
            let slot = match name {
                "dk1" | "dk2" | "lt1" | "lt2" => name,
                _ => mapped_slot(
                    slide,
                    layout,
                    master.ok_or_else(missing)?,
                    name,
                    &mut depends_on,
                )?,
            };
            let id = theme.part_id;
            let elements = required(id, &theme.root, "themeElements")?;
            let scheme = required(id, elements, "clrScheme")?;
            let entry = required(id, scheme, slot)?;
            let color = required(id, entry, "srgbClr")?;
            depends_on.push(element_source(id, entry, Rule::Explicit));
            depends_on.push(attr_source(id, color, "val"));
            rgb(id, color)?
        }
    };
    Ok(Value {
        value,
        source,
        depends_on,
    })
}

// 部品単体では単一の参照が必須。文書経路では選択したレイアウトの r:id が一意。
fn check_layout_reference(master: &TypedPart, layout_key: Option<&str>) -> Result<()> {
    let id = master.part_id;
    let list =
        required(id, &master.root, "sldLayoutIdLst").map_err(|_| invalid(id, &master.root))?;
    if layout_key.is_none() && list.children.len() != 1 {
        return Err(invalid(id, list));
    }
    let ns = crate::schema::uri(master.profile, "r");
    let mut matches = 0;
    for entry in &list.children {
        let key = entry
            .attr_ns(Some(ns), "id")
            .filter(|key| !key.trim().is_empty())
            .ok_or_else(|| invalid(id, entry))?;
        if layout_key.is_none_or(|selected| key == selected) {
            matches += 1;
        }
    }
    if matches != 1 {
        return Err(invalid(id, list));
    }
    Ok(())
}

fn inherited<T>(mut value: Value<T>, keys: &[Source]) -> Value<T> {
    value.source.rule = Rule::Inherited;
    value.depends_on.extend_from_slice(keys);
    value
}

fn slide(
    part: &TypedPart,
    parent: Option<&TypedPart>,
    master: Option<&TypedPart>,
    theme: Option<&TypedPart>,
    layout_key: Option<&str>,
) -> Result<Title> {
    let id = part.part_id;
    let show = flag(id, &part.root, "show")?;
    if !show.value {
        return Err(Stop::Suppressed);
    }
    let parent = parent.ok_or_else(|| invalid(id, &part.root))?;
    allowed(id, &part.root, &["show"])?;
    allowed(
        parent.part_id,
        &parent.root,
        &["type", "matchingName", "preserve", "userDrawn"],
    )?;
    let missing = || unsupported(id, &part.root);
    let mut child = placeholder(part)?.ok_or_else(missing)?;
    let layout = placeholder(parent)?.ok_or_else(missing)?;
    if child.centered != layout.centered || child.index.value != layout.index.value {
        return Err(unsupported(parent.part_id, &parent.root));
    }
    let layout_index = layout.index.clone();
    let ancestor = if let Some(m) = master {
        check_layout_reference(m, layout_key)?;
        let ancestor = placeholder(m)?;
        if ancestor
            .as_ref()
            .is_some_and(|a| a.index.value != child.index.value)
        {
            return Err(unsupported(m.part_id, &m.root));
        }
        ancestor
    } else {
        None
    };
    // H2。全枠を照合後、各項目を独立に最初の指定で確定する。
    let mut keys = vec![child.index.source];
    for p in [Some(layout), ancestor].into_iter().flatten() {
        keys.push(p.index.source);
        let pair = |values: [Value<i64>; 2]| values.map(|v| inherited(v, &keys));
        child.offset = child.offset.or_else(|| p.offset.map(pair));
        child.extent = child.extent.or_else(|| p.extent.map(pair));
        child.geometry = child
            .geometry
            .or_else(|| p.geometry.map(|v| inherited(v, &keys)));
        child.fill = child.fill.or_else(|| p.fill.map(|v| inherited(v, &keys)));
    }
    let [x, y] = child.offset.ok_or_else(missing)?;
    let [cx, cy] = child.extent.ok_or_else(missing)?;
    let geometry = child.geometry.ok_or_else(missing)?;
    let fill = resolve_fill(child.fill.ok_or_else(missing)?, part, parent, master, theme)?;
    Ok(Title {
        show,
        index: child.index,
        layout_index,
        geometry: geometry.source,
        geometry_dependencies: geometry.depends_on,
        text: child.text.ok_or_else(missing)?,
        fill,
        x,
        y,
        cx,
        cy,
    })
}
