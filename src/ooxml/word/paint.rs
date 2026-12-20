//! Bounded visual hints, applied only to text already accepted by Visibility.
//! Theme-dependent properties use their stored fallback and remain partial.
use super::super::{Attr, Conformance, Error, Format, Result};

fn get<'a>(attrs: &[Attr<'a>], ns: &str, key: &str) -> Option<&'a str> {
    attrs
        .iter()
        .find(|a| a.name.uri == ns && a.name.local == key)
        .map(|a| a.value)
}

/// Direct body pPr only (§17.3.1.12, .13, .33). Values stay in document units.
/// The bounds are preview limits, not limits imposed by the schema.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(in crate::ooxml) struct Paragraph {
    pub(in crate::ooxml) align: Option<&'static str>,
    pub(in crate::ooxml) before: Option<u16>,
    pub(in crate::ooxml) after: Option<u16>,
    pub(in crate::ooxml) line: Option<u16>,
    pub(in crate::ooxml) first: Option<u16>,
}

fn bounded(raw: &str, low: u16, high: u16) -> Result<u16> {
    if raw.is_empty() || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err(Error::Unsupported);
    }
    raw.parse()
        .ok()
        .filter(|x| (low..=high).contains(x))
        .ok_or(Error::Limit)
}

impl Paragraph {
    pub(super) fn read(&mut self, class: Conformance, local: &str, attrs: &[Attr]) -> Result<()> {
        let ns = Format::Word.namespace(class);
        if attrs.is_empty() || attrs.iter().any(|a| a.name.uri != ns) {
            return Err(Error::Unsupported);
        }
        match local {
            "jc" if self.align.is_none() && attrs.len() == 1 => {
                self.align = Some(match get(attrs, ns, "val") {
                    Some("start") => "start",
                    Some("end") => "end",
                    Some("center") => "center",
                    Some("both") => "justify",
                    Some("left") if class == Conformance::Transitional => "left",
                    Some("right") if class == Conformance::Transitional => "right",
                    _ => return Err(Error::Unsupported),
                });
            }
            "ind" if self.first.is_none() && attrs.len() == 1 => {
                self.first = Some(bounded(
                    get(attrs, ns, "firstLine").ok_or(Error::Unsupported)?,
                    0,
                    1440,
                )?);
            }
            "spacing" if self.before.is_none() && self.after.is_none() && self.line.is_none() => {
                // Only automatic line spacing uses 240ths of a line.
                for a in attrs {
                    match a.name.local {
                        "before" => self.before = Some(bounded(a.value, 0, 1440)?),
                        "after" => self.after = Some(bounded(a.value, 0, 1440)?),
                        "line" => self.line = Some(bounded(a.value, 240, 720)?),
                        "lineRule" if a.value == "auto" && get(attrs, ns, "line").is_some() => {}
                        _ => return Err(Error::Unsupported),
                    }
                }
            }
            _ => return Err(Error::Unsupported),
        }
        Ok(())
    }
}

fn rgb(value: &str) -> Result<u32> {
    if value.len() != 6 || !value.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(Error::Broken);
    }
    u32::from_str_radix(value, 16).map_err(|_| Error::Broken)
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(in crate::ooxml) struct Paint {
    // An explicit auto must suppress an inherited RGB.
    color: Option<(Option<u32>, bool)>,
    size: Option<u16>,
    noto: Option<bool>,
}

impl Paint {
    pub(in crate::ooxml) fn read(&mut self, ns: &str, local: &str, attrs: &[Attr]) -> Result<()> {
        let val = get(attrs, ns, "val");
        match local {
            "color" => {
                if attrs.iter().any(|a| {
                    a.name.uri != ns
                        || !matches!(
                            a.name.local,
                            "val" | "themeColor" | "themeTint" | "themeShade"
                        )
                }) {
                    return Err(Error::Unsupported);
                }
                let color = match val.ok_or(Error::Broken)? {
                    "auto" => None,
                    value => Some(rgb(value)?),
                };
                if self.color.replace((color, attrs.len() > 1)).is_some() {
                    return Err(Error::Broken);
                }
            }
            "sz" => {
                let size = val
                    .ok_or(Error::Broken)?
                    .parse::<u16>()
                    .map_err(|_| Error::Broken)?;
                if attrs.len() != 1
                    || !(2..=1638).contains(&size)
                    || self.size.replace(size).is_some()
                {
                    return Err(Error::Broken);
                }
            }
            "rFonts" => {
                // Never forward arbitrary font names to the browser.
                self.noto = Some(
                    ["eastAsia", "ascii", "hAnsi"]
                        .iter()
                        .all(|k| get(attrs, ns, k) == Some("Noto Sans CJK JP"))
                        && !attrs.iter().any(|a| a.name.local.ends_with("Theme")),
                );
            }
            _ => return Err(Error::Unsupported),
        }
        Ok(())
    }

    pub(in crate::ooxml) fn over(self, fallback: Self) -> Self {
        Self {
            color: self.color.or(fallback.color),
            size: self.size.or(fallback.size),
            noto: self.noto.or(fallback.noto),
        }
    }

    pub(super) fn partial(self) -> bool {
        self.color.is_some_and(|(_, theme)| theme)
            || self.size.is_some_and(|s| !(12..=144).contains(&s))
    }

    pub(in crate::ooxml) fn values(self) -> (Option<u32>, Option<u16>, bool) {
        (
            self.color.and_then(|c| c.0),
            self.size.filter(|s| (12..=144).contains(s)),
            self.noto == Some(true),
        )
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(in crate::ooxml) struct TablePaint {
    ink: Option<u32>,
    fill: Option<u32>,
    rule: Option<u32>,
    band: Option<u16>,
    pub(in crate::ooxml) look: u16,
}

impl TablePaint {
    // §17.7.6.6: only the whole-table ink, top rule and first horizontal
    // band are projected. Other conditional formatting remains omitted.
    pub(in crate::ooxml) fn read(&mut self, path: &[String], ns: &str, attrs: &[Attr]) {
        let value = |key| get(attrs, ns, key);
        match path {
            [a, b] if a == "rPr" && b == "color" => {
                self.ink = value("val").and_then(|v| rgb(v).ok())
            }
            [a, b] if a == "tblPr" && b == "tblStyleRowBandSize" => {
                self.band = value("val").and_then(|v| v.parse().ok())
            }
            [a, b, c]
                if a == "tblPr"
                    && b == "tblBorders"
                    && c == "top"
                    && value("val") == Some("single") =>
            {
                self.rule = value("color").and_then(|v| rgb(v).ok())
            }
            [a, b, c]
                if a == "band1Horz"
                    && b == "tcPr"
                    && c == "shd"
                    && value("val") == Some("clear") =>
            {
                self.fill = value("fill").and_then(|v| rgb(v).ok())
            }
            _ => {}
        }
    }

    pub(in crate::ooxml) fn over(self, fallback: Self) -> Self {
        Self {
            ink: self.ink.or(fallback.ink),
            fill: self.fill.or(fallback.fill),
            rule: self.rule.or(fallback.rule),
            band: self.band.or(fallback.band),
            look: 0,
        }
    }

    pub(super) fn enabled(self) -> bool {
        self.ink.is_some() || self.rule.is_some() || self.fill.is_some()
    }

    pub(in crate::ooxml) fn values(self) -> (Option<u32>, Option<u32>, Option<u32>, u16, u16) {
        (
            self.ink,
            self.fill,
            self.rule,
            self.band.unwrap_or(1),
            self.look,
        )
    }
}

// §17.4.55. Explicit attributes take precedence over the legacy bitmask.
pub(super) fn look(ns: &str, attrs: &[Attr]) -> Result<u16> {
    let mut bits = match get(attrs, ns, "val") {
        None => 0,
        Some(s) => u16::from_str_radix(s, 16).map_err(|_| Error::Broken)?,
    };
    for (name, mask) in [
        ("firstRow", 32),
        ("lastRow", 64),
        ("firstColumn", 128),
        ("lastColumn", 256),
        ("noHBand", 512),
        ("noVBand", 1024),
    ] {
        match get(attrs, ns, name) {
            Some("1" | "true" | "on") => bits |= mask,
            Some("0" | "false" | "off") => bits &= !mask,
            None => {}
            _ => return Err(Error::Broken),
        }
    }
    Ok(bits & 0x7e0)
}
