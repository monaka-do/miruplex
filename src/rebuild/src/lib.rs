//! 5層試作版 1.2。合成部品だけを扱い、製品ランタイムには接続しない。
#![forbid(unsafe_code)]

pub mod xml;

pub mod mce;
pub mod schema;
pub mod structure;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Profile {
    Strict,
    Transitional,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Role {
    Document,
    Worksheet,
    Slide,
    Layout,
    Master,
    Theme,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fault {
    Forbidden,
    Invalid,
    Unsupported,
    UnsupportedCmykJpeg,
    UnsupportedPng16,
    Limit,
}
impl Fault {
    pub fn code(self) -> &'static str {
        match self {
            Self::Invalid => "invalid",
            Self::Limit => "limit",
            Self::Unsupported => "unsupported",
            Self::UnsupportedCmykJpeg => "unsupported-cmyk-jpeg",
            Self::UnsupportedPng16 => "unsupported-png16",
            Self::Forbidden => "forbidden",
        }
    }
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Error {
    pub part_id: u64,
    pub byte: usize,
    pub kind: Fault,
}

#[derive(Debug)]
pub struct Element<'p, 'a> {
    pub start: &'p xml::Start<'a>,
    pub children: Vec<Element<'p, 'a>>,
    pub text: String,
}
pub mod bridge;
pub mod drawing;
pub mod layout;
pub mod meaning;
pub mod package;
