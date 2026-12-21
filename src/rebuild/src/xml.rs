//! L1a (docs/rebuild/layers.md 1.2)。XML 1.0、Namespaces 1.0、UTF-8。
//! 文書全体を確認するまでイベントを外に渡さない。位置は BOM 込みの原文バイト。
//! 固定入力枠内の一時解析用。全体予約・取消・割当失敗の回復は後続段階で扱う。

use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;
use xmlparser::{Stream, XmlByteExt, XmlCharExt};

const XML: &str = "http://www.w3.org/XML/1998/namespace";
const XMLNS: &str = "http://www.w3.org/2000/xmlns/";

#[derive(Debug, Clone, Copy)]
pub struct Limits {
    pub input_bytes: usize,
    pub depth: usize,
    pub elements: usize,
    pub attributes_per_element: usize,
    pub value_bytes: usize,
}

/// 合成試験用。製品の制限値とは独立。
impl Default for Limits {
    fn default() -> Self {
        Self {
            input_bytes: 1 << 20,
            depth: 128,
            elements: 16384,
            attributes_per_element: 256,
            value_bytes: 1 << 20,
        }
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Usage {
    pub input_bytes: usize,
    pub depth: usize,
    pub elements: usize,
    pub max_attributes: usize,
    pub value_bytes: usize,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Invalid,
    Forbidden,
    Unsupported,
    Limit,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Limit {
    InputBytes,
    Depth,
    Elements,
    Attributes,
    ValueBytes,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reason {
    Utf8,
    IllegalCharacter,
    Syntax,
    Reference,
    Namespace,
    UnboundPrefix,
    DuplicateAttribute,
    MismatchedTag,
    Dtd,
    Encoding,
    Version,
    Limit(Limit),
}

/// L1 の恒久失敗。対象は呼出側が付けた不透明 ID だけで識別する。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct XmlError {
    pub part_id: u64,
    pub byte: usize,
    pub reason: Reason,
}

impl XmlError {
    pub fn kind(self) -> Kind {
        match self.reason {
            Reason::Limit(_) => Kind::Limit,
            Reason::Dtd => Kind::Forbidden,
            Reason::Encoding | Reason::Version => Kind::Unsupported,
            _ => Kind::Invalid,
        }
    }

    pub fn retryable(self) -> bool {
        false
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Name<'a> {
    pub uri: Option<Rc<str>>,
    pub local: &'a str,
}

#[derive(Debug)]
pub struct Attribute<'a> {
    pub byte: usize,
    pub name: Name<'a>,
    pub value: String,
}

#[derive(Debug)]
pub struct Declaration<'a> {
    pub byte: usize,
    /// 既定は空文字。uri が None なら既定を解除する。
    pub prefix: &'a str,
    pub uri: Option<Rc<str>>,
}

#[derive(Debug)]
pub struct Start<'a> {
    pub byte: usize,
    pub name: Name<'a>,
    pub attributes: Vec<Attribute<'a>>,
    pub declarations: Vec<Declaration<'a>>,
    parent: Option<usize>,
}

#[derive(Debug)]
pub enum Event<'a> {
    Start(Start<'a>),
    End { byte: usize, name: Name<'a> },
    Text { byte: usize, value: String },
}

#[derive(Debug)]
pub struct Part<'a> {
    pub part_id: u64,
    pub usage: Usage,
    events: Vec<Event<'a>>,
}

impl<'a> Part<'a> {
    pub(crate) fn remove_attributes(&mut self, removed: &std::collections::BTreeSet<usize>) {
        for event in &mut self.events {
            if let Event::Start(start) = event {
                start.attributes.retain(|a| !removed.contains(&a.byte));
            }
        }
    }
    pub fn events(&self) -> &[Event<'a>] {
        &self.events
    }

    /// 開始イベントの添字と接頭辞から、そこで有効な束縛を引く。
    /// 各要素には親への添字とその要素の明示宣言だけを記録する。
    pub fn namespace(&self, mut index: usize, prefix: &str) -> Option<&str> {
        while let Some(Event::Start(start)) = self.events.get(index) {
            if prefix == "xml" {
                return Some(XML);
            }
            if let Some(d) = start.declarations.iter().find(|d| d.prefix == prefix) {
                return d.uri.as_deref();
            }
            index = start.parent?;
        }
        None
    }
}

type Checked<T> = Result<T, (Reason, usize)>;

fn syntax(s: &Stream<'_>) -> (Reason, usize) {
    (Reason::Syntax, s.pos())
}

fn increase(n: usize, by: usize, max: usize, limit: Limit, at: usize) -> Checked<usize> {
    n.checked_add(by)
        .filter(|&next| next <= max)
        .ok_or((Reason::Limit(limit), at))
}

pub fn parse(part_id: u64, input: &[u8], limits: Limits) -> Result<Part<'_>, XmlError> {
    parse_part(part_id, input, limits).map_err(|(reason, byte)| XmlError {
        part_id,
        byte,
        reason,
    })
}

fn parse_part(part_id: u64, input: &[u8], limits: Limits) -> Checked<Part<'_>> {
    if input.len() > limits.input_bytes {
        return Err((Reason::Limit(Limit::InputBytes), limits.input_bytes));
    }
    if input.starts_with(&[0xff, 0xfe]) || input.starts_with(&[0xfe, 0xff]) {
        return Err((Reason::Encoding, 0));
    }
    // 宣言済みの別符号化は、本文が UTF-8 でない場合も未対応とする。
    let source = std::str::from_utf8(input);
    let valid = match source {
        Ok(text) => text,
        Err(e) => std::str::from_utf8(&input[..e.valid_up_to()])
            .map_err(|err| (Reason::Utf8, err.valid_up_to()))?,
    };
    let mut s = Stream::from(valid);
    if s.starts_with(&[0xef, 0xbb, 0xbf]) {
        s.advance(3);
    }
    if s.starts_with(b"<?xml")
        && valid
            .as_bytes()
            .get(s.pos() + 5)
            .is_some_and(XmlByteExt::is_xml_space)
    {
        declaration(&mut s)?;
    }
    source.map_err(|e| (Reason::Utf8, e.valid_up_to()))?;
    if let Some((pos, _)) = valid.char_indices().find(|(_, ch)| !ch.is_xml_char()) {
        return Err((Reason::IllegalCharacter, pos));
    }

    let mut parser = Parser {
        limits,
        part: Part {
            part_id,
            events: vec![],
            usage: Usage {
                input_bytes: input.len(),
                ..Usage::default()
            },
        },
        open: vec![],
        namespaces: Namespaces::default(),
    };
    parser.namespaces.bind("xml", XML);
    parser.document(&mut s)?;
    Ok(parser.part)
}

fn quoted<'a>(s: &mut Stream<'a>) -> Checked<(usize, &'a str)> {
    s.consume_eq().map_err(|_| syntax(s))?;
    let quote = s.consume_quote().map_err(|_| syntax(s))?;
    let pos = s.pos();
    let value = s.consume_bytes(|_, b| b != quote && b != b'<').as_str();
    if !s.try_consume_byte(quote) {
        return Err(syntax(s));
    }
    Ok((pos, value))
}

// XML §§2.8, 2.9, 4.3.3。疑似属性の順序、区切り、値を確認する。
fn declaration(s: &mut Stream<'_>) -> Checked<()> {
    s.advance(5);
    s.skip_spaces();
    s.skip_string(b"version").map_err(|_| syntax(s))?;
    let (at, version) = quoted(s)?;
    let digits = |v: &str| !v.is_empty() && v.bytes().all(|b| b.is_ascii_digit());
    if !version
        .split_once('.')
        .is_some_and(|(a, b)| digits(a) && digits(b))
    {
        return Err((Reason::Syntax, at));
    }
    if version != "1.0" {
        return Err((Reason::Version, at));
    }
    if s.starts_with_space() {
        s.skip_spaces();
        if s.starts_with(b"encoding") {
            s.advance(8);
            let (at, enc) = quoted(s)?;
            if !enc.starts_with(|ch: char| ch.is_ascii_alphabetic())
                || !enc
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
            {
                return Err((Reason::Syntax, at));
            }
            if !enc.eq_ignore_ascii_case("UTF-8") {
                return Err((Reason::Encoding, at));
            }
            if !s.starts_with_space() {
                return s.skip_string(b"?>").map_err(|_| syntax(s));
            }
            s.skip_spaces();
        }
        if s.starts_with(b"standalone") {
            s.advance(10);
            let (at, value) = quoted(s)?;
            if !matches!(value, "yes" | "no") {
                return Err((Reason::Syntax, at));
            }
            s.skip_spaces();
        }
    }
    s.skip_string(b"?>").map_err(|_| syntax(s))
}

fn until<'a>(s: &mut Stream<'a>, end: &str) -> Checked<&'a str> {
    let tail = s.slice_tail().as_str();
    let n = tail.find(end).ok_or_else(|| syntax(s))?;
    s.advance(n + end.len());
    Ok(&tail[..n])
}

// xmlparser の数値参照解決は非スカラー値を U+FFFD に変換するため、
// XML §4.1 の文字範囲と構文をここで検査し、置換せずに拒否する。
fn reference(raw: &str) -> Option<char> {
    let (digits, radix) = match raw {
        "lt" => return Some('<'),
        "gt" => return Some('>'),
        "amp" => return Some('&'),
        "apos" => return Some('\''),
        "quot" => return Some('"'),
        _ => match raw.strip_prefix("#x") {
            Some(hex) => (hex, 16),
            None => (raw.strip_prefix('#')?, 10),
        },
    };
    if digits.starts_with('+') {
        return None;
    }
    char::from_u32(u32::from_str_radix(digits, radix).ok()?).filter(XmlCharExt::is_xml_char)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Data {
    Attribute,
    Text,
    Cdata,
}

// XML §§2.11, 3.3.3。実改行の正規化後に参照を解決し、参照由来の空白を保つ。
fn normalize(mut raw: &str, at: usize, mode: Data) -> Checked<String> {
    let len = raw.len();
    let mut out = String::new();
    while let Some(i) = raw.find(['\r', '\n', '\t', '&']) {
        out.push_str(&raw[..i]);
        raw = &raw[i..];
        let first = raw.as_bytes()[0];
        let pos = at + (len - raw.len());
        raw = &raw[1..];
        if first == b'&' && mode != Data::Cdata {
            let error = (Reason::Reference, pos);
            let (name, tail) = raw.split_once(';').ok_or(error)?;
            out.push(reference(name).ok_or(error)?);
            raw = tail;
        } else if first == b'&' {
            out.push('&');
        } else {
            if first == b'\r' {
                raw = raw.strip_prefix('\n').unwrap_or(raw);
            }
            out.push(match (mode, first) {
                (Data::Attribute, _) => ' ',
                (_, b'\t') => '\t',
                _ => '\n',
            });
        }
    }
    out.push_str(raw);
    Ok(out)
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct QName<'a> {
    prefix: &'a str,
    local: &'a str,
}

fn qname<'a>(s: &mut Stream<'a>) -> Checked<QName<'a>> {
    if s.starts_with(b":") {
        return Err(syntax(s));
    }
    let (prefix, local) = s.consume_qname().map_err(|_| syntax(s))?;
    Ok(QName {
        prefix: prefix.as_str(),
        local: local.as_str(),
    })
}

// URI 本文を参照ごとに複製・比較せず、宣言時に採番した ID で属性の重複を判定する。
type Binding = (usize, Option<Rc<str>>);

#[derive(Default)]
struct Namespaces<'a> {
    intern: BTreeMap<Rc<str>, usize>,
    active: BTreeMap<&'a str, Vec<Binding>>,
}

impl<'a> Namespaces<'a> {
    fn bind(&mut self, prefix: &'a str, uri: &str) -> Option<Rc<str>> {
        let binding = if uri.is_empty() {
            (0, None)
        } else if let Some((shared, &id)) = self.intern.get_key_value(uri) {
            (id, Some(shared.clone()))
        } else {
            let id = self.intern.len() + 1;
            let shared = Rc::<str>::from(uri);
            self.intern.insert(shared.clone(), id);
            (id, Some(shared))
        };
        self.active.entry(prefix).or_default().push(binding.clone());
        binding.1
    }

    fn declare(&mut self, prefix: &'a str, uri: &str, byte: usize) -> Checked<Declaration<'a>> {
        // Namespaces §§3, 6。URI は正規化済みの文字列で比較し、解決や取得をしない。
        if prefix == "xmlns"
            || uri == XMLNS
            || (prefix == "xml") != (uri == XML)
            || (!prefix.is_empty() && uri.is_empty())
        {
            return Err((Reason::Namespace, byte));
        }
        Ok(Declaration {
            byte,
            prefix,
            uri: self.bind(prefix, uri),
        })
    }

    fn expand(&self, raw: QName<'a>, attr: bool, byte: usize) -> Checked<(usize, Name<'a>)> {
        let (id, uri) = if attr && raw.prefix.is_empty() {
            (0, None)
        } else if let Some(binding) = self.active.get(raw.prefix).and_then(|v| v.last()) {
            binding.clone()
        } else if raw.prefix.is_empty() {
            (0, None)
        } else {
            return Err((Reason::UnboundPrefix, byte));
        };
        Ok((
            id,
            Name {
                uri,
                local: raw.local,
            },
        ))
    }
}

struct Parser<'a> {
    limits: Limits,
    part: Part<'a>,
    // 開始タグの字句名とイベント添字。再帰せずに処理する。
    open: Vec<(QName<'a>, usize)>,
    namespaces: Namespaces<'a>,
}

impl<'a> Parser<'a> {
    fn document(&mut self, s: &mut Stream<'a>) -> Checked<()> {
        while !s.at_end() {
            let byte = s.pos();
            if s.starts_with(b"<!--") {
                s.advance(4);
                until(s, "--")?;
                if !s.try_consume_byte(b'>') {
                    return Err(syntax(s));
                }
            } else if s.starts_with(b"<?") {
                s.advance(2);
                let target = s.consume_name().map_err(|_| syntax(s))?.as_str();
                if target.eq_ignore_ascii_case("xml")
                    || target.contains(':')
                    || !(s.starts_with_space() || s.starts_with(b"?>"))
                {
                    return Err((Reason::Syntax, byte));
                }
                until(s, "?>")?;
            } else if s.starts_with(b"<!DOCTYPE") {
                return Err((Reason::Dtd, byte));
            } else if !self.open.is_empty() && s.starts_with(b"<![CDATA[") {
                s.advance(9);
                let pos = s.pos();
                let raw = until(s, "]]>")?;
                self.text(raw, pos, Data::Cdata)?;
            } else if s.starts_with(b"</") {
                s.advance(2);
                let raw = qname(s)?;
                s.skip_spaces();
                if !s.try_consume_byte(b'>') {
                    return Err(syntax(s));
                }
                self.close(raw, byte)?;
            } else if s.try_consume_byte(b'<') {
                if self.open.is_empty() && self.part.usage.elements != 0 {
                    return Err((Reason::Syntax, byte));
                }
                self.start(s, byte)?;
            } else if self.open.is_empty() {
                s.consume_spaces().map_err(|_| syntax(s))?;
            } else {
                let raw = s.consume_bytes(|_, b| b != b'<').as_str();
                if let Some(i) = raw.find("]]>") {
                    return Err((Reason::Syntax, byte + i));
                }
                self.text(raw, byte, Data::Text)?;
            }
        }
        if self.part.usage.elements == 0 || !self.open.is_empty() {
            return Err(syntax(s));
        }
        Ok(())
    }

    fn value(&mut self, raw: &str, byte: usize, mode: Data) -> Checked<String> {
        let value = normalize(raw, byte, mode)?;
        let used = &mut self.part.usage.value_bytes;
        *used = increase(
            *used,
            value.len(),
            self.limits.value_bytes,
            Limit::ValueBytes,
            byte,
        )?;
        Ok(value)
    }

    fn text(&mut self, raw: &str, byte: usize, mode: Data) -> Checked<()> {
        if !raw.is_empty() {
            let value = self.value(raw, byte, mode)?;
            self.part.events.push(Event::Text { byte, value });
        }
        Ok(())
    }

    fn start(&mut self, s: &mut Stream<'a>, byte: usize) -> Checked<()> {
        let usage = &mut self.part.usage;
        let depth = increase(self.open.len(), 1, self.limits.depth, Limit::Depth, byte)?;
        usage.depth = usage.depth.max(depth);
        usage.elements = increase(
            usage.elements,
            1,
            self.limits.elements,
            Limit::Elements,
            byte,
        )?;
        let raw = qname(s)?;
        let mut count = 0;
        let mut declared = BTreeSet::new();
        let mut declarations = Vec::new();
        let mut pending = Vec::new();
        let empty = loop {
            let spaced = s.starts_with_space();
            s.skip_spaces();
            if s.try_consume_byte(b'>') {
                break false;
            }
            if s.starts_with(b"/>") {
                s.advance(2);
                break true;
            }
            if !spaced {
                return Err(syntax(s));
            }
            let at = s.pos();
            count = increase(
                count,
                1,
                self.limits.attributes_per_element,
                Limit::Attributes,
                at,
            )?;
            let attr = qname(s)?;
            let (pos, raw_value) = quoted(s)?;
            let value = self.value(raw_value, pos, Data::Attribute)?;
            let prefix = match (attr.prefix, attr.local) {
                ("", "xmlns") => "",
                ("xmlns", local) => local,
                _ => {
                    pending.push((at, attr, value));
                    continue;
                }
            };
            if !declared.insert(prefix) {
                return Err((Reason::DuplicateAttribute, at));
            }
            declarations.push(self.namespaces.declare(prefix, &value, at)?);
        };
        self.part.usage.max_attributes = self.part.usage.max_attributes.max(count);

        // 開始タグ末尾で宣言した接頭辞も要素自身とそれ以前の属性で有効。
        let (_, name) = self.namespaces.expand(raw, false, byte)?;
        let mut seen = BTreeSet::new();
        let mut attributes = Vec::with_capacity(pending.len());
        for (byte, attr, value) in pending {
            let (uri_id, name) = self.namespaces.expand(attr, true, byte)?;
            if !seen.insert((uri_id, name.local)) {
                return Err((Reason::DuplicateAttribute, byte));
            }
            attributes.push(Attribute { byte, name, value });
        }
        let parent = self.open.last().map(|&(_, index)| index);
        self.open.push((raw, self.part.events.len()));
        self.part.events.push(Event::Start(Start {
            byte,
            name,
            attributes,
            declarations,
            parent,
        }));
        if empty {
            self.close(raw, s.pos() - 2)?;
        }
        Ok(())
    }

    fn close(&mut self, raw: QName<'a>, byte: usize) -> Checked<()> {
        let mismatch = (Reason::MismatchedTag, byte);
        let (opened, index) = self.open.pop().ok_or(mismatch)?;
        if opened != raw {
            return Err(mismatch);
        }
        let Event::Start(start) = &self.part.events[index] else {
            unreachable!()
        };
        for decl in &start.declarations {
            if let Some(stack) = self.namespaces.active.get_mut(decl.prefix) {
                stack.pop();
            }
        }
        self.part.events.push(Event::End {
            byte,
            name: start.name.clone(),
        });
        Ok(())
    }
}

// Only the constrained Word profile may elide this directive. It has no
// semantic effect when none of its extension namespaces occur in the part.
impl Part<'_> {
    pub(crate) fn unused_word_ignorable(&mut self) -> Result<(), crate::Error> {
        const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
        const W14: &str = "http://schemas.microsoft.com/office/word/2010/wordml";
        const WP14: &str = "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing";
        let Some((i, attr)) = self.events.iter().enumerate().find_map(|(i, e)| {
            if let Event::Start(s) = e {
                Some((
                    i,
                    s.attributes
                        .iter()
                        .find(|a| a.name.uri.as_deref() == Some(MC) && a.name.local == "Ignorable"),
                ))
            } else {
                None
            }
        }) else {
            return Ok(());
        };
        let Some(attr) = attr else { return Ok(()) };
        let err = crate::Error {
            part_id: self.part_id,
            byte: attr.byte,
            kind: crate::Fault::Unsupported,
        };
        if attr.value.split_ascii_whitespace().next().is_none() {
            return Err(err);
        }
        for prefix in attr.value.split_ascii_whitespace() {
            match self.namespace(i, prefix) {
                None => {
                    return Err(crate::Error {
                        kind: crate::Fault::Invalid,
                        ..err
                    })
                }
                Some(W14 | WP14) => (),
                _ => return Err(err),
            }
        }
        if self.events.iter().any(|e|matches!(e, Event::Start(s) if matches!(s.name.uri.as_deref(),Some(W14|WP14)) || s.attributes.iter().any(|a|matches!(a.name.uri.as_deref(),Some(W14|WP14))))){return Err(err)}
        if let Event::Start(s) = &mut self.events[i] {
            s.attributes.retain(|a| a.byte != err.byte)
        }
        Ok(())
    }
}
