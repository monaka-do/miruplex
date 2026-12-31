//! 試作版1.2の合成入力専用。ZIP32 と有限個の OPC 関係に限定し、
//! ファイルシステムも外部 URI も参照しない。描画に使う部品の構造検査は後段。
mod archive;
mod document;
mod ledger;
use ledger::Ledger;
mod stop;
use stop::Stop;
pub mod office;
mod relationships;
use crate::xml::{self, Event, Start};
use crate::{Error, Fault, Profile, Role};
pub use archive::{load, Document, LoadError, Stage};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug)]
pub struct Package {
    pub profile: Profile,
    pub role: Role,
    pub content: Vec<u8>,
    pub layout: Option<Vec<u8>>,
    pub master: Option<Vec<u8>>,
    pub theme: Option<Vec<u8>>,
}

impl Package {
    fn single(profile: Profile, role: Role, content: Vec<u8>) -> Self {
        Self {
            profile,
            role,
            content,
            layout: None,
            master: None,
            theme: None,
        }
    }
}

type Checked<T> = Result<T, Error>;
const INVALID: Error = Error {
    part_id: 0,
    byte: 0,
    kind: Fault::Invalid,
};
const UNSUPPORTED: Error = Error {
    kind: Fault::Unsupported,
    ..INVALID
};
const LIMIT: Error = Error {
    kind: Fault::Limit,
    ..INVALID
};
struct Entry {
    id: u64,
    bytes: Vec<u8>,
}
type Files = BTreeMap<String, Entry>;

const TYPES: &str = "http://schemas.openxmlformats.org/package/2006/content-types";
const RELS: &str = "http://schemas.openxmlformats.org/package/2006/relationships";
const STRICT: &str = "http://purl.oclc.org/ooxml/officeDocument/relationships";
const TRANS: &str = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const MIME: &str = "application/vnd.openxmlformats-officedocument.";
const MANIFEST: &str = "[Content_Types].xml";

fn require(ok: bool) -> Checked<()> {
    if ok {
        Ok(())
    } else {
        Err(INVALID)
    }
}

// URI エスケープ、別名、クエリー等を使わない ASCII の部分集合。
fn segment(s: &str) -> bool {
    !s.is_empty()
        && !s.ends_with('.')
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
}

fn target(source: &str, path: &str) -> Checked<String> {
    let mut segments = Vec::new();
    let path = if let Some(absolute) = path.strip_prefix('/') {
        absolute
    } else {
        if let Some((dir, _)) = source.rsplit_once('/') {
            segments.extend(dir.split('/'));
        }
        path
    };
    for part in path.split('/') {
        if part == ".." {
            segments.pop().ok_or(INVALID)?;
        } else if segment(part) {
            segments.push(part);
        } else {
            return Err(UNSUPPORTED);
        }
    }
    let result = segments.join("/");
    require(
        path.ends_with(".xml") || binary(path) || extended_binary(path) || vml_candidate(&result),
    )?;
    Ok(result)
}

fn metadata(entry: &Entry) -> Checked<xml::Part<'_>> {
    xml::parse(
        entry.id,
        &entry.bytes,
        xml::Limits {
            input_bytes: 64 << 10,
            depth: 12,
            elements: 128,
            attributes_per_element: 24,
            value_bytes: 64 << 10,
        },
    )
    .map_err(|err| Error {
        part_id: err.part_id,
        byte: err.byte,
        kind: match err.kind() {
            xml::Kind::Limit => Fault::Limit,
            xml::Kind::Unsupported => Fault::Unsupported,
            xml::Kind::Forbidden => Fault::Forbidden,
            xml::Kind::Invalid => Fault::Invalid,
        },
    })
}

// L1 で確認済みの終了タグと展開名を使って、メタデータの既知の並びだけを読む。
struct Tags<'p, 'a> {
    ns: &'static str,
    events: &'p [Event<'a>],
}

impl<'p, 'a> Tags<'p, 'a> {
    fn root(part: &'p xml::Part<'a>, ns: &'static str, name: &str) -> Checked<Self> {
        let mut tags = Tags {
            ns,
            events: part.events(),
        };
        tags.begin(name)?;
        Ok(tags)
    }

    fn peek(&mut self) -> Checked<Option<&'a str>> {
        loop {
            match self.events.first() {
                Some(Event::Text { value, .. }) if value.trim().is_empty() && value.is_ascii() => {
                    self.events = &self.events[1..]
                }
                Some(Event::Start(s)) if s.name.uri.as_deref() == Some(self.ns) => {
                    return Ok(Some(s.name.local))
                }
                Some(Event::End { .. }) => return Ok(None),
                Some(Event::Start(_)) => return Err(UNSUPPORTED),
                _ => return Err(INVALID),
            }
        }
    }

    fn start(
        &mut self,
        name: &str,
        attrs: &[&str],
        rid_ns: Option<&str>,
    ) -> Checked<&'p Start<'a>> {
        require(self.peek()? == Some(name))?;
        let Some((Event::Start(start), rest)) = self.events.split_first() else {
            return Err(INVALID);
        };
        self.events = rest;
        for a in &start.attributes {
            match a.name.uri.as_deref() {
                None if attrs.contains(&a.name.local) => (),
                Some(ns) if Some(ns) == rid_ns && a.name.local == "id" => (),
                _ => return Err(UNSUPPORTED),
            }
        }
        Ok(start)
    }

    fn begin(&mut self, name: &str) -> Checked<()> {
        self.start(name, &[], None).map(|_| ())
    }

    fn end(&mut self) -> Checked<()> {
        if self.peek()?.is_some() {
            return Err(UNSUPPORTED);
        }
        self.events = &self.events[1..];
        Ok(())
    }

    // H1: L1 確認済みの部分木を丸ごと飛ばす。内部の同名タグを関係の根拠にしない。
    fn skip_subtree(&mut self, name: &str) -> Checked<()> {
        if self.peek()? != Some(name) {
            return Ok(());
        }
        let mut depth = 0;
        while let Some((event, rest)) = self.events.split_first() {
            self.events = rest;
            match event {
                Event::Start(_) => depth += 1,
                Event::End { .. } => {
                    depth -= 1;
                    if depth == 0 {
                        return Ok(());
                    }
                }
                Event::Text { .. } => (),
            }
        }
        Err(INVALID)
    }

    fn empty(&mut self, name: &str, attrs: &[&str]) -> Checked<&'p Start<'a>> {
        let s = self.start(name, attrs, None)?;
        self.end()?;
        Ok(s)
    }
}

fn attr<'p>(s: &'p Start<'_>, key: &str) -> Option<&'p str> {
    s.attributes
        .iter()
        .find(|a| a.name.uri.is_none() && a.name.local == key)
        .map(|a| a.value.as_str())
}
fn get<'p>(s: &'p Start<'_>, key: &str) -> Checked<&'p str> {
    attr(s, key).ok_or(INVALID)
}

fn manifest(bytes: &Entry) -> Checked<BTreeMap<String, String>> {
    let part = metadata(bytes)?;
    let mut tags = Tags::root(&part, TYPES, "Types")?;
    let mut overrides = BTreeMap::new();
    let mut defaults = BTreeSet::new();
    while let Some(name) = tags.peek()? {
        match name {
            "Default" => {
                let default = tags.empty(name, &["Extension", "ContentType"])?;
                let ext = get(default, "Extension")?;
                let expected = match ext {
                    "xml" => "application/xml",
                    "rels" => "application/vnd.openxmlformats-package.relationships+xml",
                    _ => return Err(UNSUPPORTED),
                };
                require(defaults.insert(ext) && get(default, "ContentType")? == expected)?;
            }
            "Override" => {
                let entry = tags.empty(name, &["PartName", "ContentType"])?;
                let key = get(entry, "PartName")?.strip_prefix('/').ok_or(INVALID)?;
                let value = get(entry, "ContentType")?
                    .strip_prefix(MIME)
                    .ok_or(UNSUPPORTED)?;
                require(overrides.insert(key.to_owned(), value.to_owned()).is_none())?;
            }
            _ => return Err(UNSUPPORTED),
        }
    }
    tags.end()?;
    require(defaults.contains("rels"))?;
    Ok(overrides)
}

struct Link {
    kind: String,
    path: String,
}

fn read_links(
    source: &str,
    bytes: &Entry,
    stop: &mut Stop,
    edges: &mut Ledger,
) -> Checked<BTreeMap<String, Link>> {
    read_links_with_policy(source, bytes, stop, edges, false)
}

// Only inert HTTP(S) targets on Transitional slide hyperlink edges. Never
// persist a target or hand it to a URL parser, navigator, or network API.
fn inert_web(s: &str) -> bool {
    let Some(rest) = s
        .strip_prefix("https://")
        .or_else(|| s.strip_prefix("http://"))
    else {
        return false;
    };
    let host = rest.split(['/', '?', '#']).next().unwrap_or("");
    host.len() <= 253
        && host.contains('.')
        && host.split('.').all(|label| {
            !label.is_empty()
                && label.len() <= 63
                && !label.starts_with('-')
                && !label.ends_with('-')
                && label
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || c == b'-')
        })
        && rest.bytes().all(|c| c.is_ascii_graphic() && c != b'\\')
}

fn read_links_with_policy(
    source: &str,
    bytes: &Entry,
    stop: &mut Stop,
    edges: &mut Ledger,
    allow_web: bool,
) -> Checked<BTreeMap<String, Link>> {
    let part = metadata(bytes)?;
    let mut tags = Tags::root(&part, RELS, "Relationships")?;
    let mut links = BTreeMap::new();
    while tags.peek()?.is_some() {
        let row = tags.empty("Relationship", &["Id", "Type", "Target", "TargetMode"])?;
        let path = get(row, "Target")?;
        let mode = attr(row, "TargetMode").unwrap_or("Internal");
        let disabled = allow_web
            && mode == "External"
            && inert_web(path)
            && get(row, "Type")?.rsplit_once('/') == Some((TRANS, "hyperlink"));
        if !disabled
            && (mode == "External"
                || path.contains(':')
                || path.starts_with("//")
                || path.contains('\\'))
        {
            stop.set("S04", "external-target", "", bytes.id, attr(row, "Type"));
            return Err(Error {
                part_id: part.part_id,
                byte: row.byte,
                kind: Fault::Forbidden,
            });
        }
        if mode != "Internal" && !disabled {
            return Err(UNSUPPORTED);
        }
        let id = get(row, "Id")?;
        if !segment(id) || !id.starts_with(|c: char| c.is_ascii_alphabetic() || c == '_') {
            return Err(UNSUPPORTED);
        }
        if !edges.charge(1, 0, 0, 0) {
            stop.set("S01", "relationship-edges", "", bytes.id, None);
            return Err(LIMIT);
        }
        let link = Link {
            kind: get(row, "Type")?.to_owned(),
            path: if disabled {
                String::new()
            } else {
                target(source, path)?
            },
        };
        require(links.insert(id.to_owned(), link).is_none())?;
    }
    tags.end()?;
    Ok(links)
}

struct Opc {
    files: Files,
    types: BTreeMap<String, String>,
}

impl Opc {
    fn relationships(&mut self, source: &str) -> Checked<BTreeMap<String, Link>> {
        let path = match source.rsplit_once('/') {
            Some((dir, base)) => format!("{dir}/_rels/{base}.rels"),
            None => format!("_rels/{source}.rels"),
        };
        let bytes = self.files.remove(&path).ok_or(INVALID)?;
        let links = read_links(source, &bytes, &mut Stop::default(), &mut Ledger::new(127))?;
        require(links.values().all(|link| link.path.ends_with(".xml")))?;
        Ok(links)
    }

    // slide → layout → master → layout は有界の往復。再帰探索しない。
    fn only_link(&mut self, source: &str) -> Checked<Link> {
        let links = self.relationships(source)?;
        require(links.len() == 1)?;
        links.into_values().next().ok_or(INVALID)
    }

    fn take(&mut self, path: &str, expected: &str) -> Checked<Entry> {
        require(self.types.remove(path).as_deref() == Some(expected))?;
        self.files.remove(path).ok_or(INVALID)
    }
}

fn resolve(
    links: &mut BTreeMap<String, Link>,
    tag: &Start<'_>,
    ns: &str,
    kind: &str,
) -> Checked<String> {
    let id = tag
        .attributes
        .iter()
        .find(|a| a.name.uri.as_deref() == Some(ns) && a.name.local == "id")
        .ok_or(INVALID)?;
    links
        .remove(&id.value)
        .ok_or(INVALID)?
        .expect_kind(ns, kind)
}

impl Link {
    fn expect_kind(self, ns: &str, kind: &str) -> Checked<String> {
        require(self.kind == format!("{ns}/{kind}"))?;
        Ok(self.path)
    }
}

fn number(s: &Start<'_>, key: &str) -> Checked<u32> {
    let raw = get(s, key)?;
    require(raw.bytes().all(|b| b.is_ascii_digit()))?;
    raw.parse().map_err(|_| INVALID)
}

fn workbook(opc: &mut Opc, main: &str, rel: &str) -> Checked<Vec<u8>> {
    let ns = if rel == STRICT {
        "http://purl.oclc.org/ooxml/spreadsheetml/main"
    } else {
        "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    };
    let bytes = opc.take(main, "spreadsheetml.sheet.main+xml")?;
    let part = metadata(&bytes)?;
    let mut tags = Tags::root(&part, ns, "workbook")?;
    tags.begin("sheets")?;
    let sheet = tags.start("sheet", &["name", "sheetId", "state"], Some(rel))?;
    require(!get(sheet, "name")?.is_empty() && number(sheet, "sheetId")? > 0)?;
    if attr(sheet, "state").unwrap_or("visible") != "visible" {
        return Err(UNSUPPORTED);
    }
    tags.end()?;
    tags.end()?;
    tags.end()?;
    let mut links = opc.relationships(main)?;
    let path = resolve(&mut links, sheet, rel, "worksheet")?;
    require(links.is_empty())?;
    Ok(opc.take(&path, "spreadsheetml.worksheet+xml")?.bytes)
}

fn reference<'p, 'a>(
    tags: &mut Tags<'p, 'a>,
    list: &str,
    name: &str,
    rel: &str,
) -> Checked<&'p Start<'a>> {
    tags.begin(list)?;
    let tag = tags.start(name, &["id"], Some(rel))?;
    // pml.xsd: r:id は resolve で必須。数値 id は Master・Layout だけ省略可。
    if let Some(raw) = attr(tag, "id") {
        // xsd:unsignedInt の前後の XML 空白、先頭の + と 0 を許す。
        let id = raw
            .trim_matches([' ', '\r', '\n', '\t'])
            .parse::<u32>()
            .map_err(|_| INVALID)?;
        require(if name == "sldId" {
            (256..0x80000000).contains(&id)
        } else {
            id >= 0x80000000
        })?;
    } else {
        require(name != "sldId")?;
    }
    tags.end()?;
    tags.end()?;
    Ok(tag)
}

// H1 §§13.3.9–10、14.2.8。Master の制御参照だけを確認し、図形と色表は L2 に渡す。
fn master(
    opc: &mut Opc,
    path: &str,
    layout_path: &str,
    ns: &'static str,
    rel: &str,
) -> Checked<(Vec<u8>, Option<Vec<u8>>)> {
    let bytes = opc.take(path, "presentationml.slideMaster+xml")?;
    let part = metadata(&bytes)?;
    let mut tags = Tags::root(&part, ns, "sldMaster")?;
    tags.skip_subtree("cSld")?;
    tags.skip_subtree("clrMap")?;
    let layout = reference(&mut tags, "sldLayoutIdLst", "sldLayoutId", rel)?;
    tags.end()?;

    let mut links = opc.relationships(path)?;
    require(resolve(&mut links, layout, rel, "slideLayout")? == layout_path)?;
    // M→L を除いた残りは暗黙の M→T 一つまで。使用色によらず部品の実在と型を検査。
    require(links.len() <= 1)?;
    let theme = if let Some(link) = links.into_values().next() {
        let target = link.expect_kind(rel, "theme")?;
        Some(opc.take(&target, "theme+xml")?.bytes)
    } else {
        None
    };
    Ok((bytes.bytes, theme))
}

fn presentation(opc: &mut Opc, main: &str, profile: Profile, rel: &str) -> Checked<Package> {
    let ns = if rel == STRICT {
        "http://purl.oclc.org/ooxml/presentationml/main"
    } else {
        "http://schemas.openxmlformats.org/presentationml/2006/main"
    };
    let bytes = opc.take(main, "presentationml.presentation.main+xml")?;
    let part = metadata(&bytes)?;
    let mut tags = Tags::root(&part, ns, "presentation")?;
    let master_id = reference(&mut tags, "sldMasterIdLst", "sldMasterId", rel)?;
    let slide_id = reference(&mut tags, "sldIdLst", "sldId", rel)?;
    for (name, cx, cy) in [("sldSz", 9144000, 6858000), ("notesSz", 6858000, 9144000)] {
        let size = tags.empty(name, &["cx", "cy"])?;
        if number(size, "cx")? != cx || number(size, "cy")? != cy {
            return Err(UNSUPPORTED);
        }
    }
    tags.end()?;

    let mut links = opc.relationships(main)?;
    let master_path = resolve(&mut links, master_id, rel, "slideMaster")?;
    let slide = resolve(&mut links, slide_id, rel, "slide")?;
    if !links.is_empty() {
        // Presentation 自身の Theme 等は対象外。Master の Theme と混同しない。
        return Err(UNSUPPORTED);
    }
    let layout = opc.only_link(&slide)?.expect_kind(rel, "slideLayout")?;
    require(opc.only_link(&layout)?.expect_kind(rel, "slideMaster")? == master_path)?;
    let (master, theme) = master(opc, &master_path, &layout, ns, rel)?;
    Ok(Package {
        profile,
        role: Role::Slide,
        content: opc.take(&slide, "presentationml.slide+xml")?.bytes,
        layout: Some(opc.take(&layout, "presentationml.slideLayout+xml")?.bytes),
        master: Some(master),
        theme,
    })
}

pub fn open(bytes: &[u8]) -> Result<Package, Fault> {
    open_detailed(bytes).map_err(|e| e.kind)
}

/// 制御 XML の構文失敗には 1 始まりの ZIP 内の順番と原文バイトを返す。
/// 部品を特定できない場合の ID は 0。
pub fn open_detailed(bytes: &[u8]) -> Result<Package, Error> {
    let mut files = unpack(bytes)?;
    let types = manifest(&files.remove(MANIFEST).ok_or(INVALID)?)?;
    let mut opc = Opc { files, types };
    let main = opc.only_link("")?;
    let (profile, rel) = match main.kind.strip_suffix("/officeDocument") {
        Some(STRICT) => (Profile::Strict, STRICT),
        Some(TRANS) => (Profile::Transitional, TRANS),
        _ => return Err(UNSUPPORTED),
    };
    let main = main.path;
    let package = match opc.types.get(&main).ok_or(INVALID)?.as_str() {
        "wordprocessingml.document.main+xml" => Package::single(
            profile,
            Role::Document,
            opc.take(&main, "wordprocessingml.document.main+xml")?.bytes,
        ),
        "spreadsheetml.sheet.main+xml" => {
            Package::single(profile, Role::Worksheet, workbook(&mut opc, &main, rel)?)
        }
        "presentationml.presentation.main+xml" => presentation(&mut opc, &main, profile, rel)?,
        _ => return Err(UNSUPPORTED),
    };
    if !opc.files.is_empty() || !opc.types.is_empty() {
        return Err(UNSUPPORTED);
    }
    Ok(package)
}

// ZIP32 試験枠。中央順と局所順が同じで隙間のないものに限る。
// 件数と総量は EOCD/各ヘッダーを読む都度、展開先確保より先に検査。
const INPUT: usize = 1 << 20;
const ENTRIES: usize = 12;
const PER_FILE: usize = 256 << 10;
const TOTAL: usize = 768 << 10;

fn consume<'a>(bytes: &mut &'a [u8], len: usize) -> Checked<&'a [u8]> {
    let (head, tail) = bytes.split_at_checked(len).ok_or(INVALID)?;
    *bytes = tail;
    Ok(head)
}

// consume で固定長を確認したヘッダー内の定数位置だけで使用。
fn word(h: &[u8], i: usize) -> u16 {
    u16::from_le_bytes([h[i], h[i + 1]])
}
fn dword(h: &[u8], i: usize) -> u32 {
    u32::from_le_bytes([h[i], h[i + 1], h[i + 2], h[i + 3]])
}

fn decode(method: u16, data: &[u8], size: usize) -> Checked<Vec<u8>> {
    use flate2::{Decompress, FlushDecompress, Status};
    match method {
        0 => {
            require(data.len() == size)?;
            Ok(data.to_vec())
        }
        8 => {
            let mut decoder = Decompress::new(false);
            let mut out = vec![0; size + 1];
            let status = decoder
                .decompress(data, &mut out, FlushDecompress::Finish)
                .map_err(|_| INVALID)?;
            require(
                status == Status::StreamEnd
                    && decoder.total_in() == data.len() as u64
                    && decoder.total_out() == size as u64,
            )?;
            out.truncate(size);
            Ok(out)
        }
        _ => Err(UNSUPPORTED),
    }
}

// Candidate only. The office reader requires an exact content type,
// worksheet ownership, and private Note validation before projection.
fn vml_candidate(path: &str) -> bool {
    path.strip_prefix("xl/drawings/")
        .and_then(|file| file.strip_suffix(".vml"))
        .is_some_and(|stem| !stem.is_empty() && !stem.contains('/'))
}

fn extended_binary(path: &str) -> bool {
    path.ends_with(".png") || path.ends_with(".jpg") || path.ends_with(".xlsx")
}

fn binary(path: &str) -> bool {
    path.ends_with(".jpeg") || path.ends_with(".bin")
}

struct Budget {
    input: usize,
    entries: usize,
    part: usize,
    total: usize,
    allow_binary: bool,
    extended: bool,
}

fn unpack(bytes: &[u8]) -> Checked<Files> {
    unpack_with(
        bytes,
        Budget {
            input: INPUT,
            entries: ENTRIES,
            part: PER_FILE,
            total: TOTAL,
            allow_binary: false,
            extended: false,
        },
    )
}

fn unpack_with(bytes: &[u8], budget: Budget) -> Checked<Files> {
    unpack_record(bytes, budget, &mut Stop::default(), ZipScope::Legacy)
}

enum ZipScope {
    Legacy,
    Detail,
    Embedded,
}

// Enabled only in the U01 test copy. The embedded reader also sets extended.
const U01_OUTER_TRIAL: bool = false;

fn unpack_record(
    bytes: &[u8],
    mut budget: Budget,
    stop: &mut Stop,
    scope: ZipScope,
) -> Checked<Files> {
    unpack_charged(bytes, &mut budget, stop, &mut Ledger::new(25 << 20), scope)
}

// APPNOTE 6.3.10 §4.6.10. Accept exactly one local Growth Hint.
// PadVal is the initial padding, never a cursor, allocation size or actual length.
fn growth_hint(extra: &[u8]) -> Checked<()> {
    require(extra.len() >= 8)?;
    let size = usize::from(word(extra, 2));
    require(
        word(extra, 0) == 0xa220
            && size >= 4
            && size + 4 == extra.len()
            && word(extra, 4) == 0xa028
            && extra[8..].iter().all(|&byte| byte == 0),
    )
}

// Only the embedded worksheet reader can opt in to empty folder records.
// It supplies the remaining ZIP allowance, shared across all sibling books.
fn unpack_charged(
    bytes: &[u8],
    budget: &mut Budget,
    stop: &mut Stop,
    cost: &mut Ledger,
    scope: ZipScope,
) -> Checked<Files> {
    let embedded = matches!(scope, ZipScope::Embedded);
    let trial = U01_OUTER_TRIAL && matches!(scope, ZipScope::Detail);
    if bytes.len() > budget.input {
        return Err(LIMIT);
    }
    let (body, end) = bytes.split_at(bytes.len().checked_sub(22).ok_or(INVALID)?);
    require(&end[..4] == b"PK\x05\x06" && word(end, 20) == 0)?;
    if dword(end, 4) != 0 {
        return Err(UNSUPPORTED);
    }
    let count = usize::from(word(end, 10));
    if count > budget.entries {
        stop.set("S01", "entry-count", "ZIP", 0, None);
        return Err(LIMIT);
    }
    require(count == usize::from(word(end, 8)))?;
    let (mut local, mut central) = body
        .split_at_checked(dword(end, 16) as usize)
        .ok_or(INVALID)?;
    require(central.len() == dword(end, 12) as usize)?;
    let local_size = local.len();
    // A11: keep the independent 24 MiB payload ceiling. The extra
    // 1 MiB covers admission costs (including the inflater sentinel).
    budget.entries -= count;
    let mut files = Files::new();
    let mut names = BTreeSet::new();
    for index in 0..count {
        let c = consume(&mut central, 46)?;
        require(&c[..4] == b"PK\x01\x02" && dword(c, 42) as usize == local_size - local.len())?;
        // 中央extra・注釈・分割・暗号化・descriptor・非通常ファイルを対象外とする。
        let directory = embedded && dword(c, 38) == 0x10;
        let mode = word(c, 40) & 0xf000;
        let flags = if trial && word(c, 10) == 8 {
            0x0806 // Deflate compression options and UTF-8 only.
        } else {
            0x0800
        };
        if c[30..36] != [0; 6]
            || word(c, 8) & !flags != 0
            || !matches!(mode, 0 | 0x8000)
            || !directory && c[38] & 0x10 != 0
        {
            return Err(UNSUPPORTED);
        }
        let name_len = usize::from(word(c, 28));
        if name_len > 192 {
            return Err(LIMIT);
        }
        let raw = consume(&mut central, name_len)?;
        let name = std::str::from_utf8(raw).map_err(|_| INVALID)?;
        if directory {
            require(
                matches!(
                    name,
                    "_rels/"
                        | "docProps/"
                        | "xl/"
                        | "xl/_rels/"
                        | "xl/tables/"
                        | "xl/theme/"
                        | "xl/worksheets/"
                        | "xl/worksheets/_rels/"
                ) && word(c, 10) == 0
                    && c[16..28] == [0; 12],
            )?;
        } else if name != MANIFEST
            && (!name.split('/').all(segment)
                || !(name.ends_with(".xml")
                    || name.ends_with(".rels")
                    || budget.allow_binary && binary(name)
                    || !embedded
                        && budget.extended
                        && (extended_binary(name) || vml_candidate(name))))
        {
            if name.ends_with(".vml") && name.split('/').all(segment) {
                stop.set("U02", "vml-part", name, index as u64 + 1, None);
            }
            return Err(UNSUPPORTED);
        }
        // Charge before either name is copied or an output buffer allocated.
        // Local header consistency and exact decoder output are checked below.
        let size = dword(c, 24) as usize;
        if budget.extended && !cost.charge(2048, name_len as u64, 8, size as u64) {
            stop.set("S01", "archive-cost", "ZIP", index as u64 + 1, None);
            return Err(LIMIT);
        }
        require(names.insert(name.to_ascii_lowercase()))?;

        let h = consume(&mut local, 30)?;
        require(
            &h[..4] == b"PK\x03\x04"
                && h[4..28] == c[6..30]
                && (trial || word(h, 28) == 0)
                && consume(&mut local, name_len)? == raw,
        )?;
        if trial && word(h, 28) != 0 {
            growth_hint(consume(&mut local, usize::from(word(h, 28)))?)?;
        }
        // Keep large opaque resources out of XML parsing and bound every allocation.
        let limit = if budget.extended && (binary(name) || name.ends_with(".xlsx")) {
            office::MAX_INPUT
        } else {
            budget.part
        };
        if size > limit {
            return Err(LIMIT);
        }
        budget.total = budget.total.checked_sub(size).ok_or(LIMIT)?;
        let data = consume(&mut local, dword(c, 20) as usize)?;
        let out = decode(word(c, 10), data, size)?;
        require(crc32fast::hash(&out) == dword(c, 16))?;
        if directory {
            continue;
        }
        files.insert(
            name.to_owned(),
            Entry {
                id: index as u64 + 1,
                bytes: out,
            },
        );
    }
    require(local.is_empty() && central.is_empty())?;
    // OPC part names may not be derived from another part name. Check the
    // entire case-folded set, including parents appearing later in the ZIP.
    for name in &names {
        for (index, _) in name.match_indices('/') {
            require(!names.contains(&name[..index]))?;
        }
    }
    Ok(files)
}

// 型の照合のみ。サムネイルを画面に渡したり、プリンタ設定を解釈したりしない。
fn binary_part(mime: &str, bytes: &[u8]) -> Checked<()> {
    require(!bytes.is_empty())?;
    match mime {
        "image/jpeg" => {
            let data = bytes.strip_suffix(&[0]).unwrap_or(bytes);
            require(
                data.len() >= 12
                    && data.starts_with(&[0xff, 0xd8, 0xff])
                    && data.ends_with(&[0xff, 0xd9])
                    && data.windows(2).any(|w| w == [0xff, 0xda]),
            )
        }
        "application/vnd.openxmlformats-officedocument.presentationml.printerSettings" => Ok(()),
        _ => Err(UNSUPPORTED),
    }
}
