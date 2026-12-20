use roxmltree::{Document, ParsingOptions};
use std::{
    collections::BTreeSet,
    io::{Cursor, Read},
};
use xmlparser::{ElementEnd, Token, Tokenizer};
use zip::ZipArchive;

use crate::error::PreviewError;
use PreviewError::InvalidPackage as INVALID;
pub(crate) use PreviewError::{BrokenRequiredPart as BROKEN, LimitExceeded as LIMIT};
pub type Result<T> = std::result::Result<T, PreviewError>;
pub const INPUT: usize = 64 << 20;
const PART: u64 = 64 << 20;
const TOTAL: u64 = 512 << 20;

pub struct Package {
    zip: ZipArchive<Cursor<Vec<u8>>>,
    pub names: BTreeSet<String>,
    pub read_bytes: u64,
}
fn check_name(s: &str) -> Result<()> {
    if s.len() > 1024 {
        return Err(LIMIT);
    }
    if s.contains(['\\', ':', '?', '#', '\0'])
        || s.split('/').any(|p| matches!(p, "" | "." | ".."))
        || s.to_ascii_lowercase().contains("%2f")
        || s.to_ascii_lowercase().contains("%5c")
        || s.to_ascii_lowercase().contains("%2e")
    {
        return Err(INVALID);
    }
    Ok(())
}
pub fn resolve(source: &str, target: &str) -> Result<String> {
    if target.is_empty() || target.starts_with("//") || target.ends_with('/') {
        return Err(BROKEN);
    }
    let mut parts = Vec::new();
    if !target.starts_with('/') {
        if let Some((dir, _)) = source.rsplit_once('/') {
            parts.extend(dir.split('/'))
        }
    }
    for item in target.trim_start_matches('/').split('/') {
        match item {
            "." => (),
            ".." => {
                parts.pop().ok_or(BROKEN)?;
            }
            "" => return Err(BROKEN),
            _ => parts.push(item),
        }
    }
    let name = parts.join("/");
    check_name(&name)?;
    Ok(name)
}

impl Package {
    #[cfg(test)]
    pub fn open(data: Vec<u8>) -> Result<Self> {
        Self::resume(data, 0)
    }
    pub fn resume(data: Vec<u8>, prior: u32) -> Result<Self> {
        if u64::from(prior) >= TOTAL {
            return Err(LIMIT);
        }
        if data.len() > INPUT {
            return Err(LIMIT);
        }
        let mut zip = ZipArchive::new(Cursor::new(data)).map_err(|_| INVALID)?;
        if zip.len() > 32768 {
            return Err(LIMIT);
        }
        let mut names = BTreeSet::new();
        let mut total = 0u64;
        for i in 0..zip.len() {
            let file = zip.by_index_raw(i).map_err(|_| INVALID)?;
            total = total.checked_add(file.size()).ok_or(LIMIT)?;
            if file.size() > PART || total > TOTAL {
                return Err(LIMIT);
            }
            let name = std::str::from_utf8(file.name_raw()).map_err(|_| INVALID)?;
            check_name(name.strip_suffix('/').unwrap_or(name))?;
            if !file.is_dir() && !names.insert(name.to_owned()) {
                return Err(INVALID);
            }
        }
        Ok(Self {
            zip,
            names,
            read_bytes: u64::from(prior),
        })
    }
    // Zip 0.6 exposes raw streams by index only. Verify the selected member
    // via by_name first (including encryption checks) before borrowing it raw.
    #[cfg(any(test, feature = "ooxml-prototype"))]
    pub(crate) fn raw_member(
        &mut self,
        name: &str,
    ) -> Result<(zip::read::ZipFile<'_>, &mut u64, u64)> {
        let header = self.zip.by_name(name).map_err(|_| BROKEN)?.header_start();
        let index = (0..self.zip.len())
            .find(|&i| {
                self.zip
                    .by_index_raw(i)
                    .is_ok_and(|f| f.header_start() == header && f.name_raw() == name.as_bytes())
            })
            .ok_or(BROKEN)?;
        let file = self.zip.by_index_raw(index).map_err(|_| BROKEN)?;
        if file.size() > PART || self.read_bytes.checked_add(file.size()).ok_or(LIMIT)? > TOTAL {
            return Err(LIMIT);
        }
        Ok((file, &mut self.read_bytes, TOTAL))
    }
    pub fn bounded_bytes(&mut self, name: &str, limit: usize) -> Result<Vec<u8>> {
        if self.zip.by_name(name).map_err(|_| BROKEN)?.size() > limit as u64 {
            return Err(LIMIT);
        }
        self.bytes(name)
    }
    pub fn small_xml(&mut self, name: &str, limit: u64) -> Result<String> {
        if self.zip.by_name(name).map_err(|_| BROKEN)?.size() > limit {
            return Err(LIMIT);
        }
        self.xml(name)
    }
    pub fn xml(&mut self, name: &str) -> Result<String> {
        String::from_utf8(self.bytes(name)?).map_err(|_| BROKEN)
    }
    pub fn bytes(&mut self, name: &str) -> Result<Vec<u8>> {
        profile_scope!(zip_read);
        if !self.names.contains(name) {
            return Err(BROKEN);
        }
        let mut f = self.zip.by_name(name).map_err(|_| BROKEN)?;
        let mut out = Vec::new();
        let mut buf = [0u8; 16384];
        loop {
            let n = f.read(&mut buf).map_err(|_| BROKEN)?;
            if n == 0 {
                break;
            }
            self.read_bytes = self.read_bytes.checked_add(n as u64).ok_or(LIMIT)?;
            if self.read_bytes > TOTAL || (out.len() + n) as u64 > PART {
                return Err(LIMIT);
            }
            if (out.len() + n) as u64 > f.size() {
                return Err(BROKEN);
            }
            out.try_reserve(n).map_err(|_| LIMIT)?;
            out.extend_from_slice(&buf[..n]);
        }
        if out.len() as u64 != f.size() {
            return Err(BROKEN);
        }
        Ok(out)
    }
}

// Bound nesting and tokens before building the part-local XML tree.
pub fn parse(text: &str) -> Result<Document<'_>> {
    profile_scope!(xml_parse);
    let mut depth = 0usize;
    let mut nodes = 0usize;
    for token in Tokenizer::from(text) {
        match token.map_err(|_| BROKEN)? {
            Token::DtdStart { .. } | Token::EmptyDtd { .. } | Token::EntityDeclaration { .. } => {
                return Err(BROKEN)
            }
            Token::ElementStart { .. } => {
                depth += 1;
                nodes += 1;
                if depth > 128 {
                    return Err(LIMIT);
                }
            }
            Token::ElementEnd {
                end: ElementEnd::Empty | ElementEnd::Close(..),
                ..
            } => depth = depth.checked_sub(1).ok_or(BROKEN)?,
            Token::Attribute { .. }
            | Token::Text { .. }
            | Token::Cdata { .. }
            | Token::Comment { .. }
            | Token::ProcessingInstruction { .. } => nodes += 1,
            _ => (),
        }
        if nodes > 200_000 {
            return Err(LIMIT);
        }
    }
    Document::parse_with_options(
        text,
        ParsingOptions {
            allow_dtd: false,
            nodes_limit: 200_001,
        },
    )
    .map_err(|_| BROKEN)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn paths() {
        assert_eq!(
            resolve("ppt/slides/s.xml", "../media/a.png").unwrap(),
            "ppt/media/a.png"
        );
        for target in ["../../x", "//host/x", "https://host/x", "%2e%2e/x", "..\\x"] {
            assert!(resolve("ppt/p.xml", target).is_err())
        }
    }
    #[test]
    fn xml_limits() {
        let nested = |n| "<a>".repeat(n) + &"</a>".repeat(n);
        assert!(parse(&nested(128)).is_ok());
        assert_eq!(parse(&nested(129)).unwrap_err(), LIMIT);
        assert_eq!(
            parse(&("<a>".to_owned() + &"<b/>".repeat(200_000) + "</a>")).unwrap_err(),
            LIMIT
        );
        assert!(parse("<!DOCTYPE a><a/>").is_err());
    }
}

#[cfg(test)]
mod zip_limits {
    use super::*;
    use std::io::Write;
    use zip::{write::FileOptions, ZipWriter};
    fn archive(names: &[&str]) -> Vec<u8> {
        let mut w = ZipWriter::new(Cursor::new(Vec::new()));
        for name in names {
            w.start_file(*name, FileOptions::default()).unwrap();
            w.write_all(b"<test/>").unwrap();
        }
        w.finish().unwrap().into_inner()
    }
    #[test]
    fn duplicate_rejected() {
        assert_eq!(Package::open(archive(&["a", "a"])).err(), Some(INVALID));
    }
    #[test]
    fn cumulative_keeps_repeated_reads() {
        let mut p = Package::open(archive(&["a"])).unwrap();
        p.read_bytes = TOTAL - 7;
        assert!(p.xml("a").is_ok());
        assert_eq!(p.read_bytes, TOTAL);
        assert_eq!(p.xml("a").unwrap_err(), LIMIT);
    }
    #[test]
    fn reopen_keeps_expansion_limit() {
        let bytes = archive(&["a"]);
        let mut p = Package::resume(bytes.clone(), TOTAL as u32 - 7).unwrap();
        assert!(p.xml("a").is_ok());
        assert_eq!(
            Package::resume(bytes.clone(), TOTAL as u32).err(),
            Some(LIMIT)
        );
        let mut p = Package::resume(bytes, TOTAL as u32 - 6).unwrap();
        assert_eq!(p.xml("a").unwrap_err(), LIMIT);
    }
    #[test]
    fn declared_size_bounds() {
        for (count, bytes) in [(1, PART + 1), (9, PART)] {
            let names: Vec<_> = (0..count).map(|i| i.to_string()).collect();
            let mut data = archive(&names.iter().map(String::as_str).collect::<Vec<_>>());
            let offsets: Vec<_> = data
                .windows(4)
                .enumerate()
                .filter(|(_, s)| *s == b"PK\x01\x02")
                .map(|(i, _)| i + 24)
                .collect();
            for pos in offsets {
                data[pos..pos + 4].copy_from_slice(&(bytes as u32).to_le_bytes());
            }
            assert_eq!(Package::open(data).err(), Some(LIMIT));
        }
    }
}
