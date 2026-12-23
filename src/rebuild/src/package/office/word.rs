//! D1: closed subset of WML. XML/MCE and OPC ownership are checked by office.
//! Build the story first, then resolve visibility and fields, then place visible text.
use super::*;
use std::collections::{BTreeMap, BTreeSet};

fn flag(profile: Profile, value: &str) -> Checked<bool> {
    // ST_OnOff1 is a string enumeration, unlike the xsd:boolean union member.
    match value.trim_matches([' ', '\t', '\r', '\n']) {
        "true" | "1" => Ok(true),
        "false" | "0" => Ok(false),
        _ if profile == Profile::Transitional && value == "on" => Ok(true),
        _ if profile == Profile::Transitional && value == "off" => Ok(false),
        _ => Err(INVALID),
    }
}

fn decimal(n: &Node) -> Checked<i64> {
    let value = n.get("w:id")?.trim_matches([' ', '\t', '\r', '\n']);
    let digits = value.strip_prefix(['+', '-']).unwrap_or(value);
    require(!digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit()))?;
    value.parse().map_err(|_| LIMIT)
}

fn change(n: &Node) -> Checked<i64> {
    let attrs: &[_] = if n.name == "w:comment" {
        &["w:id", "w:author", "w:initials"]
    } else {
        &["w:id", "w:author"]
    };
    n.check(&n.name, attrs)?;
    n.get("w:author")?;
    decimal(n)
}

// XSD sequences with optional singletons. Unknown features stop the document.
fn sequence(n: &Node, names: &[&str]) -> Checked<()> {
    let mut next = 0;
    for child in &n.children {
        let i = names
            .iter()
            .position(|&s| child.name == s)
            .ok_or(UNSUPPORTED)?;
        require(i >= next)?;
        next = i + 1;
    }
    Ok(())
}

fn value(n: &Node) -> Checked<&str> {
    n.leaf(&n.name, &["w:val"])?;
    n.get("w:val")
}

fn style_ref<'a>(n: &'a Node, name: &str) -> Checked<Option<&'a str>> {
    n.check(&n.name, &[])?;
    sequence(n, &[name])?;
    n.child(name).map(value).transpose()
}

type At = (u64, usize, bool);
type Origins = BTreeMap<String, At>;

#[derive(Clone, Copy)]
struct Vanish {
    value: bool,
    at: At,
}

#[derive(Clone, Copy)]
struct Effective {
    declaration: At,
    vanish: Option<Vanish>,
}

// The selected style and the rule it inherits can be in different elements.
// No user-supplied names or text are used in diagnostic keys.
fn record(
    origins: &mut Origins,
    style: Option<Effective>,
    level: &str,
    run: Option<usize>,
) -> bool {
    let Some(style) = style else { return false };
    let index = run.map(|n| n.to_string()).unwrap_or_default();
    origins.insert(format!("{level}Style{index}"), style.declaration);
    if let Some(setting) = style.vanish {
        origins.insert(format!("{level}Vanish{index}"), setting.at);
        setting.value
    } else {
        false
    }
}

#[derive(Default)]
struct Props<'a> {
    style: Option<&'a str>,
    vanish: Option<Vanish>,
}

fn properties(profile: Profile, n: &Node) -> Checked<Props<'_>> {
    n.check("w:rPr", &[])?;
    let mut props = Props::default();
    // EG_RPrBase repeats a choice. Ambiguous duplicates are a product stop.
    for child in &n.children {
        match child.name.as_str() {
            "w:rStyle" if props.style.is_none() => props.style = Some(value(child)?),
            "w:vanish" if props.vanish.is_none() => {
                child.leaf("w:vanish", &["w:val"])?;
                props.vanish = Some(Vanish {
                    value: flag(profile, child.attr("w:val").unwrap_or("true"))?,
                    at: child.origin("w:val"),
                });
            }
            _ => return Err(UNSUPPORTED),
        }
    }
    Ok(props)
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Level {
    Table,
    Paragraph,
    Character,
}

struct Style<'a> {
    declaration: At,
    level: Level,
    parent: Option<&'a str>,
    vanish: Option<Vanish>,
}

#[derive(Default)]
struct Styles<'a> {
    source: Option<u64>,
    base: Option<Vanish>,
    defaults: BTreeMap<Level, &'a str>,
    effective: BTreeMap<&'a str, (Level, Effective)>,
}

fn style_vanish(profile: Profile, n: &Node) -> Checked<Option<Vanish>> {
    let Some(rpr) = n.child("w:rPr") else {
        return Ok(None);
    };
    let props = properties(profile, rpr)?;
    if props.style.is_some() {
        return Err(UNSUPPORTED);
    }
    Ok(props.vanish)
}

impl<'a> Styles<'a> {
    fn parse(profile: Profile, n: &'a Node) -> Checked<Self> {
        n.check("w:styles", &[])?;
        let mut styles = Self {
            source: Some(n.part),
            ..Self::default()
        };
        let mut definitions = BTreeMap::new();
        for (i, child) in n.children.iter().enumerate() {
            if child.name == "w:docDefaults" {
                require(i == 0)?;
                child.check("w:docDefaults", &[])?;
                sequence(child, &["w:rPrDefault"])?;
                if let Some(defaults) = child.child("w:rPrDefault") {
                    defaults.check("w:rPrDefault", &[])?;
                    sequence(defaults, &["w:rPr"])?;
                    styles.base = style_vanish(profile, defaults)?;
                }
                continue;
            }
            child.check(
                "w:style",
                &["w:type", "w:styleId", "w:default", "w:customStyle"],
            )?;
            sequence(child, &["w:name", "w:basedOn", "w:rPr"])?;
            child.child("w:name").map(value).transpose()?;
            let level = match child.attr("w:type").unwrap_or("paragraph") {
                "paragraph" => Level::Paragraph,
                "character" => Level::Character,
                "table" => Level::Table,
                "numbering" => return Err(UNSUPPORTED),
                _ => return Err(INVALID),
            };
            let id = child.attr("w:styleId").ok_or(UNSUPPORTED)?;
            if let Some(custom) = child.attr("w:customStyle") {
                flag(profile, custom)?;
            }
            if flag(profile, child.attr("w:default").unwrap_or("false"))?
                && styles.defaults.insert(level, id).is_some()
            {
                return Err(UNSUPPORTED);
            }
            // §17.7.3 follows non-empty references only, even if an empty ID exists.
            let parent = child
                .child("w:basedOn")
                .map(value)
                .transpose()?
                .filter(|id| !id.is_empty());
            let style = Style {
                declaration: child.origin("w:styleId"),
                level,
                parent,
                vanish: style_vanish(profile, child)?,
            };
            if definitions.insert(id, style).is_some() {
                return Err(UNSUPPORTED);
            }
        }
        // §17.7: use the nearest explicit value in a chain. Resolve even unused
        // definitions, including edges above explicit values, without recursion.
        for &start in definitions.keys() {
            let mut path = Vec::new();
            let mut seen = BTreeSet::new();
            let mut current = Some(start);
            let mut inherited = None;
            while let Some(id) = current {
                let Some(style) = definitions.get(id) else {
                    break;
                }; // missing basedOn
                if style.level != definitions[start].level {
                    break; // §17.7.4.3: ignore a parent of another style type.
                }
                if let Some((_, v)) = styles.effective.get(id) {
                    inherited = v.vanish;
                    break;
                }
                if !seen.insert(id) {
                    return Err(UNSUPPORTED);
                }
                path.push((id, style));
                current = style.parent;
            }
            for (id, style) in path.into_iter().rev() {
                inherited = style.vanish.or(inherited);
                styles.effective.insert(
                    id,
                    (
                        style.level,
                        Effective {
                            declaration: style.declaration,
                            vanish: inherited,
                        },
                    ),
                );
            }
        }
        Ok(styles)
    }

    fn select(&self, level: Level, style: Option<&str>) -> Checked<Option<Effective>> {
        let Some(id) = style.or_else(|| self.defaults.get(&level).copied()) else {
            return Ok(None);
        };
        match self.effective.get(id) {
            Some(&(kind, v)) if kind == level => Ok(Some(v)),
            _ => Err(UNSUPPORTED),
        }
    }
}

enum Token<'a> {
    Text(&'a str),
    Instruction,
    Begin,
    Separator,
    End,
    Comment(i64),
    DeletedText,
}
struct Run<'a> {
    props: Props<'a>,
    tokens: Vec<Token<'a>>,
    deleted: bool,
}
struct Paragraph<'a> {
    at: At,
    cell: Option<At>,
    style: Option<&'a str>,
    runs: Vec<Run<'a>>,
}
struct Row<'a> {
    deleted: bool,
    cells: Vec<Paragraph<'a>>,
}
enum Block<'a> {
    Paragraph(Paragraph<'a>),
    Table {
        style: Option<&'a str>,
        widths: Vec<u64>,
        rows: Vec<Row<'a>>,
    },
}

fn text(n: &Node) -> Checked<&str> {
    require(n.children.is_empty())?;
    if n.attrs.keys().any(|a| a != "xml:space") {
        return Err(UNSUPPORTED);
    }
    match n.attr("xml:space") {
        Some("preserve") => Ok(&n.text),
        Some("default") | None => Ok(n.text.trim_matches([' ', '\t', '\r', '\n'])),
        _ => Err(INVALID),
    }
}

fn token(n: &Node) -> Checked<Token<'_>> {
    Ok(match n.name.as_str() {
        "w:t" => Token::Text(text(n)?),
        "w:delText" => {
            text(n)?;
            Token::DeletedText
        }
        "w:instrText" => {
            text(n)?;
            Token::Instruction
        }
        "w:br" => {
            n.leaf("w:br", &["w:type"])?;
            match n.attr("w:type") {
                None | Some("textWrapping") => Token::Text("\n"),
                Some("page" | "column") => return Err(UNSUPPORTED),
                _ => return Err(INVALID),
            }
        }
        "w:commentReference" => {
            n.leaf("w:commentReference", &["w:id"])?;
            Token::Comment(decimal(n)?)
        }
        "w:fldChar" => {
            n.leaf("w:fldChar", &["w:fldCharType"])?;
            match n.get("w:fldCharType")? {
                "begin" => Token::Begin,
                "separate" => Token::Separator,
                "end" => Token::End,
                _ => return Err(INVALID),
            }
        }
        "w:rPr" | "w:p" | "w:r" | "w:tc" => return Err(INVALID),
        _ => return Err(UNSUPPORTED),
    })
}

fn leading<'a>(n: &'a Node, name: &str) -> (Option<&'a Node>, &'a [Node]) {
    match n.children.split_first() {
        Some((first, rest)) if first.name == name => (Some(first), rest),
        _ => (None, &n.children),
    }
}

fn sdt(n: &Node) -> Checked<&[Node]> {
    n.check("w:sdt", &[])?;
    sequence(n, &["w:sdtPr", "w:sdtEndPr", "w:sdtContent"])?;
    for name in ["w:sdtPr", "w:sdtEndPr"] {
        if let Some(p) = n.child(name) {
            p.leaf(name, &[])?;
        }
    }
    let content = n.child("w:sdtContent").ok_or(UNSUPPORTED)?;
    content.check("w:sdtContent", &[])?;
    Ok(&content.children)
}

fn inlines<'a>(
    profile: Profile,
    nodes: &'a [Node],
    revision: Option<bool>,
    out: &mut Vec<Run<'a>>,
) -> Checked<()> {
    for n in nodes {
        match n.name.as_str() {
            "w:r" => {
                n.check("w:r", &[])?;
                let (rpr, rest) = leading(n, "w:rPr");
                let props = rpr
                    .map(|r| properties(profile, r))
                    .transpose()?
                    .unwrap_or_default();
                // §17.3.3.7 applies to inline deletions, not row revisions.
                if revision == Some(true) {
                    require(!rest.iter().any(|n| n.name == "w:t"))?;
                }
                let tokens = rest.iter().map(token).collect::<Checked<_>>()?;
                out.push(Run {
                    props,
                    tokens,
                    deleted: revision == Some(true),
                });
            }
            "w:sdt" => inlines(profile, sdt(n)?, revision, out)?,
            "w:del" | "w:ins" if revision.is_none() => {
                change(n)?;
                inlines(profile, &n.children, Some(n.name == "w:del"), out)?;
            }
            "w:pPr" | "w:p" | "w:tbl" | "w:tc" | "w:tr" | "w:t" => return Err(INVALID),
            _ => return Err(UNSUPPORTED),
        }
    }
    Ok(())
}

fn paragraph(profile: Profile, n: &Node) -> Checked<Paragraph<'_>> {
    n.check("w:p", &[])?;
    let (ppr, rest) = leading(n, "w:pPr");
    let style = ppr.map(|p| style_ref(p, "w:pStyle")).transpose()?.flatten();
    let mut runs = Vec::new();
    inlines(profile, rest, None, &mut runs)?;
    Ok(Paragraph {
        at: n.origin(""),
        cell: None,
        style,
        runs,
    })
}

fn cells<'a>(profile: Profile, nodes: &'a [Node], out: &mut Vec<Paragraph<'a>>) -> Checked<()> {
    for n in nodes {
        match n.name.as_str() {
            "w:sdt" => {
                let before = out.len();
                cells(profile, sdt(n)?, out)?;
                if out.len() - before != 1 {
                    return Err(UNSUPPORTED);
                } // §17.5.2.33
            }
            "w:tc" => {
                n.check("w:tc", &[])?;
                let (pr, content) = leading(n, "w:tcPr");
                if let Some(pr) = pr {
                    pr.leaf("w:tcPr", &[])?;
                }
                require(!content.is_empty())?;
                let [p] = content else {
                    return Err(UNSUPPORTED);
                };
                if p.name != "w:p" {
                    return Err(UNSUPPORTED);
                }
                let mut paragraph = paragraph(profile, p)?;
                paragraph.cell = Some(n.origin(""));
                out.push(paragraph);
            }
            "w:p" | "w:tr" | "w:trPr" | "w:r" => return Err(INVALID),
            _ => return Err(UNSUPPORTED),
        }
    }
    Ok(())
}

fn table(profile: Profile, n: &Node) -> Checked<Block<'_>> {
    n.check("w:tbl", &[])?;
    let [pr, grid, content @ ..] = &n.children[..] else {
        return Err(INVALID);
    };
    require(pr.name == "w:tblPr")?;
    let style = style_ref(pr, "w:tblStyle")?;
    grid.check("w:tblGrid", &[])?;
    let mut widths = Vec::new();
    for col in &grid.children {
        col.leaf("w:gridCol", &["w:w"])?;
        let value = col
            .attr("w:w")
            .ok_or(UNSUPPORTED)?
            .trim_matches([' ', '\t', '\r', '\n']);
        // ST_TwipsMeasure also permits positive universal measures. D1
        // only lays out integer twips, so distinguish valid units from typos.
        for unit in ["mm", "cm", "in", "pt", "pc", "pi"] {
            if let Some(number) = value.strip_suffix(unit) {
                let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
                require(match number.split_once('.') {
                    Some((whole, fraction)) => digits(whole) && digits(fraction),
                    None => digits(number),
                })?;
                return Err(UNSUPPORTED);
            }
        }
        let width = value.parse::<u64>().map_err(|_| INVALID)?;
        if width == 0 {
            return Err(UNSUPPORTED);
        }
        widths.push(width);
    }
    let mut rows = Vec::new();
    for row in content {
        if row.name == "w:sdt" {
            return Err(UNSUPPORTED);
        }
        row.check("w:tr", &[])?;
        let (pr, rest) = leading(row, "w:trPr");
        let mut deleted = false;
        if let Some(pr) = pr {
            pr.check("w:trPr", &[])?;
            sequence(pr, &["w:ins", "w:del"])?;
            if pr.children.len() > 1 {
                return Err(UNSUPPORTED);
            }
            for rev in &pr.children {
                change(rev)?;
                require(rev.children.is_empty())?;
                deleted = rev.name == "w:del";
            }
        }
        let mut columns = Vec::new();
        cells(profile, rest, &mut columns)?;
        if columns.is_empty() || columns.len() != widths.len() {
            return Err(UNSUPPORTED);
        }
        rows.push(Row {
            deleted,
            cells: columns,
        });
    }
    Ok(Block::Table {
        style,
        widths,
        rows,
    })
}

fn blocks<'a>(profile: Profile, nodes: &'a [Node], out: &mut Vec<Block<'a>>) -> Checked<()> {
    for n in nodes {
        match n.name.as_str() {
            "w:p" => out.push(Block::Paragraph(paragraph(profile, n)?)),
            "w:tbl" => out.push(table(profile, n)?),
            "w:sdt" => blocks(profile, sdt(n)?, out)?,
            "w:tc" | "w:tr" | "w:r" | "w:t" => return Err(INVALID),
            _ => return Err(UNSUPPORTED),
        }
    }
    Ok(())
}

// §§17.16.18, 17.16.23. Carry state across paragraphs. At story end an
// unclosed field leaves plain text in place. Never retain or evaluate instructions.
#[derive(Default)]
enum Field {
    #[default]
    Outside,
    Code,
    Result,
}

impl Field {
    fn consume(&mut self, token: &Token, visible: bool, text: &mut String) -> Checked<()> {
        *self = match (&*self, token) {
            (Self::Outside, Token::Begin) => Self::Code,
            (Self::Code, Token::Separator) => Self::Result,
            (Self::Code | Self::Result, Token::End) => Self::Outside,
            (Self::Code, Token::Instruction) => return Ok(()),
            (Self::Outside | Self::Result, Token::Text(s)) => {
                if visible {
                    text.push_str(s);
                }
                return Ok(());
            }
            _ => return Err(UNSUPPORTED),
        };
        Ok(())
    }
}

struct Story<'a> {
    styles: Styles<'a>,
    comments: BTreeSet<i64>,
    field: Field,
    part: u64,
}

struct Visible {
    origin: Origins,
    text: String,
    sources: Vec<u64>,
}
enum Line {
    Paragraph(Visible),
    Cells(u32, Vec<(Visible, u64)>),
}

impl Story<'_> {
    fn paragraph(
        &mut self,
        p: &Paragraph,
        table: Option<Effective>,
        deleted: bool,
    ) -> Checked<Visible> {
        let paragraph = self.styles.select(Level::Paragraph, p.style)?;
        let mut origin = Origins::from([("paragraph".into(), p.at)]);
        if let Some(cell) = p.cell {
            origin.insert("cell".into(), cell);
        }
        let mut text = String::new();
        let mut sources = vec![self.part];
        let mut styled = paragraph.is_some() || self.styles.base.is_some() || table.is_some();
        let table = record(&mut origin, table, "table", None);
        let paragraph = record(&mut origin, paragraph, "paragraph", None);
        let base = self.styles.base.is_some_and(|setting| {
            origin.insert("defaultVanish".into(), setting.at);
            setting.value
        });
        for (i, run) in p.runs.iter().enumerate() {
            let character = self.styles.select(Level::Character, run.props.style)?;
            styled |= character.is_some();
            let character = record(&mut origin, character, "character", Some(i + 1));
            // §§17.3.2.41, 17.7.1–3. Direct false overrides even document defaults.
            let hidden = if let Some(direct) = run.props.vanish {
                origin.insert(format!("directVanish{}", i + 1), direct.at);
                direct.value
            } else {
                base || (table ^ paragraph ^ character)
            };
            for token in &run.tokens {
                if let Token::Comment(id) = token {
                    require(self.comments.contains(id))?;
                } else if deleted || run.deleted {
                    // Don't let a partially deleted field change the story's state.
                    if !matches!(token, Token::Text(_) | Token::DeletedText) {
                        return Err(UNSUPPORTED);
                    }
                } else {
                    self.field.consume(token, !hidden, &mut text)?;
                }
            }
        }
        if styled {
            sources.extend(self.styles.source);
        }
        Ok(Visible {
            text,
            sources,
            origin,
        })
    }

    fn resolve(&mut self, blocks: &[Block]) -> Checked<Vec<Line>> {
        let mut lines = Vec::new();
        for block in blocks {
            match block {
                Block::Paragraph(p) => lines.push(Line::Paragraph(self.paragraph(p, None, false)?)),
                Block::Table {
                    style,
                    widths,
                    rows,
                } => {
                    let table = self.styles.select(Level::Table, *style)?;
                    let mut index = 0;
                    for row in rows {
                        let mut cells = Vec::new();
                        for (p, &width) in row.cells.iter().zip(widths) {
                            let visible = self.paragraph(p, table, row.deleted)?;
                            if !row.deleted {
                                cells.push((visible, width));
                            }
                        }
                        if !row.deleted {
                            index += 1;
                            lines.push(Line::Cells(index, cells));
                        }
                    }
                }
            }
        }
        Ok(lines)
    }
}

// D1 does not wrap or shrink. Include the SVG left inset and a right guard.
// At 16 px the pinned Noto Sans CJK JP hmtx advances for ASCII, kana and
// Han are at most 1 em. The font-wide maximum is 3 em, emoji 2550/2048 em.
// Charge each scalar separately, even if shaping would combine them.
fn fits_lines(text: &str, width: f64) -> bool {
    text.split('\n').all(|line| {
        let mut advance = 4.;
        for c in line.chars() {
            advance += match c {
                ' '..='~' | '\u{3000}'..='\u{30ff}' | '\u{3400}'..='\u{9fff}' => 16.,
                '\u{1f600}'..='\u{1f64f}' => 20.,
                c if c.is_control() => return false,
                _ => 48.,
            };
            if advance + 1. > width {
                return false;
            }
        }
        true
    })
}

fn item(visible: Visible, rect: [f64; 4]) -> Checked<Item> {
    if !fits_lines(&visible.text, rect[2]) {
        return Err(UNSUPPORTED);
    }
    if rect[0] + rect[2] > 960.0 + 1e-9 || rect[1] + rect[3] > 720.0 {
        return Err(LIMIT);
    }
    Ok(Item {
        text: visible.text,
        sources: visible.sources,
        origin: visible.origin,
        rect,
        px: 16.,
        ink: "000000".into(),
        ..Item::default()
    })
}

// D1 geometry contract. CSS dimensions are provisional, not Word pagination.
fn place(lines: Vec<Line>) -> Checked<Vec<Item>> {
    let mut y = 0.;
    let mut items = Vec::new();
    let height = |v: &Visible| v.text.split('\n').count() as f64 * 24.;
    for line in lines {
        match line {
            Line::Paragraph(v) => {
                let h = height(&v);
                items.push(item(v, [0., y, 960., h])?);
                y += h;
            }
            Line::Cells(row, cells) => {
                let h = cells.iter().map(|(v, _)| height(v)).fold(32., f64::max);
                let mut x = 0.;
                for (column, (v, twips)) in cells.into_iter().enumerate() {
                    let w = twips as f64 / 15.;
                    items.push(Item {
                        row,
                        col: column as u32 + 1,
                        span: 1,
                        ..item(v, [x, y, w, h])?
                    });
                    x += w;
                }
                y += h;
            }
        }
    }
    if items.is_empty() {
        return Err(UNSUPPORTED);
    }
    Ok(items)
}

fn optional<'a>(doc: &'a Input, name: &str) -> Checked<Option<&'a Node>> {
    match doc.related(&doc.main, name).as_slice() {
        [] => Ok(None),
        [(_, path)] => doc.root(path).map(Some),
        _ => Err(INVALID),
    }
}

pub(super) fn read(doc: &Input) -> Checked<Projection> {
    let root = doc.root(&doc.main)?;
    root.check("w:document", &["w:conformance"])?;
    if let Some(class) = root.attr("w:conformance") {
        require(matches!(
            (doc.profile, class),
            (Profile::Strict, "strict") | (Profile::Transitional, "transitional")
        ))?;
    }
    sequence(root, &["w:body"])?;
    let body = root.child("w:body").ok_or(UNSUPPORTED)?;
    body.check("w:body", &[])?;
    let mut content = Vec::new();
    blocks(doc.profile, &body.children, &mut content)?;
    let styles = optional(doc, "styles")?
        .map(|n| Styles::parse(doc.profile, n))
        .transpose()?
        .unwrap_or_default();
    let mut comments = BTreeSet::new();
    let mut notes = Vec::new();
    if let Some(root) = optional(doc, "comments")? {
        root.check("w:comments", &[])?;
        for comment in &root.children {
            require(comment.name == "w:comment")?;
            require(comments.insert(change(comment)?))?;
            let mut note = Vec::new();
            blocks(doc.profile, &comment.children, &mut note)?;
            notes.push(note);
        }
    }
    let mut story = Story {
        styles,
        comments,
        part: root.part,
        field: Field::Outside,
    };
    // Each comment is a separate non-displayed story. Validate its references too.
    for note in notes {
        story.resolve(&note)?;
        story.field = Field::Outside;
    }
    let lines = story.resolve(&content)?;
    Ok(place(lines).map(|items| {
        vec![Page {
            background: None,
            size: None,
            part: root.part,
            hidden: false,
            items,
        }]
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fragment(profile: Profile, xml: &str) -> Node {
        let entry = Entry {
            id: 1,
            bytes: format!(r#"<w:root xmlns:w="{}">{xml}</w:root>"#, uri(profile, "w"))
                .into_bytes(),
        };
        let part = document::parse(&entry).unwrap();
        let selected = crate::mce::select(&part, &[]).unwrap();
        node(profile, 1, selected, &mut 4096)
            .unwrap()
            .children
            .remove(0)
    }

    #[test]
    fn empty_or_wrong_kind_parent_cannot_toggle_hidden_paragraph_visible() {
        for profile in [Profile::Strict, Profile::Transitional] {
            for (id, kind) in [("", "character"), ("Other", "paragraph")] {
                let root = fragment(
                    profile,
                    &format!(
                        r#"<w:styles>
                    <w:style w:type="{kind}" w:styleId="{id}"><w:rPr><w:vanish/></w:rPr></w:style>
                    <w:style w:type="character" w:styleId="Child"><w:basedOn w:val="{id}"/></w:style>
                    </w:styles>"#
                    ),
                );
                let styles = Styles::parse(profile, &root).unwrap();
                assert!(styles
                    .select(Level::Character, Some("Child"))
                    .unwrap()
                    .unwrap()
                    .vanish
                    .is_none());
            }
        }
    }

    #[test]
    fn inline_deletion_requires_deleted_text_and_cell_control_is_singular() {
        for profile in [Profile::Strict, Profile::Transitional] {
            let p = fragment(
                profile,
                r#"<w:p><w:del w:id="1" w:author="a"><w:r><w:t>old</w:t></w:r></w:del></w:p>"#,
            );
            assert!(matches!(paragraph(profile, &p), Err(INVALID)));
            let row=fragment(profile,"<w:tr><w:sdt><w:sdtContent><w:tc><w:p/></w:tc><w:tc><w:p/></w:tc></w:sdtContent></w:sdt></w:tr>");
            assert_eq!(
                cells(profile, &row.children, &mut Vec::new()),
                Err(UNSUPPORTED)
            );
        }
    }

    #[test]
    fn reject_clipped_paragraph_and_cell_without_returning_prefix() {
        let content = |text: String| Visible {
            text,
            sources: vec![7],
            origin: Origins::new(),
        };
        assert!(matches!(
            place(vec![Line::Paragraph(content("文".repeat(60)))]),
            Err(UNSUPPORTED)
        ));
        assert!(matches!(
            place(vec![Line::Cells(
                1,
                vec![(content("品".into()), 1000), (content("名".into()), 240)]
            )]),
            Err(UNSUPPORTED)
        ));
        let text = format!("{}\n{}", "文".repeat(59), "文".repeat(59));
        assert_eq!(
            place(vec![Line::Paragraph(content(text))]).unwrap()[0].rect,
            [0., 0., 960., 48.]
        );
    }

    #[test]
    fn field_checks_hidden_codes_and_suppresses_hidden_results() {
        let mut field = Field::Outside;
        let mut out = String::new();
        field.consume(&Token::Begin, false, &mut out).unwrap();
        assert_eq!(
            field.consume(&Token::Text("unsafe"), false, &mut out),
            Err(UNSUPPORTED)
        );
        field.consume(&Token::Instruction, true, &mut out).unwrap();
        field.consume(&Token::Separator, true, &mut out).unwrap();
        field
            .consume(&Token::Text("hidden"), false, &mut out)
            .unwrap();
        field
            .consume(&Token::Text("shown"), true, &mut out)
            .unwrap();
        field.consume(&Token::End, true, &mut out).unwrap();
        assert_eq!(out, "shown");
    }

    #[test]
    fn lexical_boolean_depends_on_vocabulary() {
        assert_eq!(flag(Profile::Strict, "off"), Err(INVALID));
        assert_eq!(flag(Profile::Transitional, "off"), Ok(false));
        assert_eq!(flag(Profile::Transitional, " off "), Err(INVALID));
        assert_eq!(flag(Profile::Transitional, " 0 "), Ok(false));
        assert_eq!(flag(Profile::Strict, " 1 "), Ok(true));
        assert_eq!(flag(Profile::Transitional, " 2 "), Err(INVALID));
    }

    #[test]
    fn three_toggles_and_explicit_false_preserve_origins() {
        for profile in [Profile::Strict, Profile::Transitional] {
            let styles_xml = format!(
                r#"<w:styles xmlns:w="{}">
                <w:style w:type="table" w:styleId="T"><w:rPr><w:vanish/></w:rPr></w:style>
                <w:style w:type="paragraph" w:styleId="H"><w:rPr><w:vanish/></w:rPr></w:style>
                <w:style w:type="character" w:styleId="Base"><w:rPr><w:vanish w:val="1"/></w:rPr></w:style>
                <w:style w:type="character" w:styleId="C"><w:basedOn w:val="Base"/></w:style>
                </w:styles>"#,
                uri(profile, "w")
            );
            let xml = format!(
                r#"<w:tbl xmlns:w="{}"><w:tblPr><w:tblStyle w:val="T"/></w:tblPr>
                <w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid>
                <w:tr><w:tc><w:p><w:pPr><w:pStyle w:val="H"/></w:pPr>
                <w:r><w:rPr><w:rStyle w:val="C"/></w:rPr><w:t>非表示</w:t></w:r>
                <w:r><w:rPr><w:rStyle w:val="C"/><w:vanish w:val="false"/></w:rPr><w:t>shown</w:t></w:r>
                </w:p></w:tc></w:tr></w:tbl>"#,
                uri(profile, "w")
            );
            let parse = |id, xml: &str| {
                let entry = Entry {
                    id,
                    bytes: xml.as_bytes().to_vec(),
                };
                let part = document::parse(&entry).unwrap();
                let selected = crate::mce::select(&part, &[]).unwrap();
                node(profile, id, selected, &mut 4096).unwrap()
            };
            let styles = parse(77, &styles_xml);
            let root = parse(7, &xml);
            let mut story = Story {
                styles: Styles::parse(profile, &styles).unwrap(),
                comments: BTreeSet::new(),
                field: Field::Outside,
                part: 7,
            };
            let lines = story.resolve(&[table(profile, &root).unwrap()]).unwrap();
            let visible = place(lines).unwrap().remove(0);
            assert_eq!(visible.text, "shown");
            assert_eq!(visible.sources, [7, 77]);
            let at = visible.origin;
            assert_eq!(at["paragraph"], (7, xml.find("<w:p>").unwrap(), false));
            assert_eq!(at["cell"], (7, xml.find("<w:tc>").unwrap(), false));
            assert_eq!(
                at["tableVanish"],
                (77, styles_xml.find("<w:vanish/>").unwrap(), false)
            );
            assert_eq!(
                at["paragraphVanish"],
                (77, styles_xml.rfind("<w:vanish/>").unwrap(), false)
            );
            assert_eq!(
                at["characterStyle1"],
                (77, styles_xml.find(r#"w:styleId="C""#).unwrap(), true)
            );
            assert_eq!(
                at["characterVanish2"],
                (77, styles_xml.find(r#"w:val="1""#).unwrap(), true)
            );
            assert_eq!(
                at["directVanish2"],
                (7, xml.find(r#"w:val="false""#).unwrap(), true)
            );
        }
    }
}
