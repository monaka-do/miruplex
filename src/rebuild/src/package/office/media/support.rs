//! A6. Only a complete validation may yield an unavailable display format.
//! Neither that decision nor a decoded pixel plane authorizes placement.
use super::*;
use crate::Fault;
use serde_json::{json, Value};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(in crate::package::office) enum Variant {
    Rgb,
    Baseline,
    Progressive,
    Palette,
    Gray,
    Alpha,
    Adam7,
    Cmyk,
    Deep,
    Webp,
    Unknown,
}

struct Row {
    variant: Variant,
    test: &'static str,
    validation: &'static str,
    unavailable: Option<Fault>,
}

const fn row(
    variant: Variant,
    test: &'static str,
    validation: &'static str,
    unavailable: Option<Fault>,
) -> Row {
    Row {
        variant,
        test,
        validation,
        unavailable,
    }
}

use Variant::*;
const TABLE: &[Row] = &[
    row(Rgb, "rgb", "PNG RGB8, CRC, zlib, rows", None),
    row(
        Baseline,
        "baseline",
        "JPEG SOF0, entropy, EOI, pixels",
        None,
    ),
    row(
        Progressive,
        "progressive",
        "JPEG SOF2, scans, EOI, pixels",
        None,
    ),
    row(Palette, "palette", "PNG PLTE, indices, tRNS, rows", None),
    row(Gray, "gray", "PNG grayscale, packed rows", None),
    row(Alpha, "alpha", "PNG GA/RGBA8, rows", None),
    row(Adam7, "adam7", "PNG Adam7, passes and rows", None),
    row(
        Cmyk,
        "CMYK",
        "JPEG four components, entropy, EOI, samples",
        Some(Fault::UnsupportedCmykJpeg),
    ),
    row(
        Deep,
        "I;16",
        "PNG 16-bit, CRC, zlib, rows, samples",
        Some(Fault::UnsupportedPng16),
    ),
    row(
        Webp,
        "webp",
        "ZIP extension rejected; no decoder",
        Some(Fault::Unsupported),
    ),
    row(
        Unknown,
        "unknown",
        "ZIP extension rejected; unverified",
        Some(Fault::Unsupported),
    ),
];

impl Row {
    fn report(&self) -> Value {
        let stopped = self.unavailable == Some(Fault::Unsupported);
        json!({"variant":self.test,"validation":self.validation,
            "decode":self.unavailable.is_none(),
            "decision":if stopped {"stop"} else if self.unavailable.is_some() {"verified-unsupported"} else {"drawable"},
            "reason":self.unavailable.map_or("ok",Fault::code),
            "placement":{"word":if stopped {"unsupported"} else {"inline"},"excel":"unsupported","pptx":"unsupported"}})
    }
}

pub(in crate::package::office) fn table() -> Value {
    Value::Array(TABLE.iter().map(Row::report).collect())
}

#[derive(Default)]
pub(in crate::package::office) struct Trace {
    pub(in crate::package::office) display: bool,
    pub(in crate::package::office) gaps: std::collections::BTreeMap<u64, Fault>,
    rows: Vec<(u64, &'static Row)>,
    pub(in crate::package::office) placement: Option<&'static str>,
}
impl Trace {
    pub(in crate::package::office) fn report(&self, status: &str) -> Value {
        let decision = match status {
            "strict" => "drawable",
            "unsupported" if self.placement == Some("unsupported") => "drawable",
            "unsupported-png16" | "unsupported-cmyk-jpeg" => "verified-unsupported",
            _ => "stop",
        };
        let rows: Vec<_> = self
            .rows
            .iter()
            .map(|(id, row)| {
                let mut result = row.report();
                result["part"] = (*id).into();
                result
            })
            .collect();
        json!({"images":rows,"status":status,"decision":if rows.is_empty(){"stop"}else{decision},"placement":self.placement})
    }
}

pub(in crate::package::office) enum Decision {
    Drawable(Vec<u8>),
    VerifiedUnsupported(Fault),
}

struct Assessment {
    format: Variant,
    pixels: Option<Vec<u8>>,
}

pub(in crate::package::office) fn classify(
    mime: &str,
    data: &[u8],
    id: u64,
    trace: &mut Trace,
) -> Checked<Decision> {
    let assessment = assess(mime, data)?;
    let row = TABLE
        .iter()
        .find(|r| r.variant == assessment.format)
        .ok_or(INVALID)?;
    let decision = match (assessment.pixels, row.unavailable) {
        (Some(bytes), None) => Decision::Drawable(bytes),
        (None, Some(kind @ (Fault::UnsupportedCmykJpeg | Fault::UnsupportedPng16))) => {
            Decision::VerifiedUnsupported(kind)
        }
        _ => return Err(INVALID),
    };
    trace.rows.push((id, row));
    Ok(decision)
}

fn assess(mime: &str, data: &[u8]) -> Checked<Assessment> {
    let (w, h, unavailable) = header(mime, data)?;
    let format = match unavailable {
        Some(Fault::UnsupportedPng16) => {
            // No conversion to the 8-bit display format. Still verify every row.
            expanded_png(data, w, h)?;
            Deep
        }
        Some(Fault::UnsupportedCmykJpeg) => {
            let (_, samples, _) = jpeg(data, true)?;
            require(samples.len() == w as usize * h as usize * 4)?;
            Cmyk
        }
        None => {
            let (format, bytes) = normalize(mime, data)?;
            return Ok(Assessment {
                format,
                pixels: Some(bytes),
            });
        }
        _ => return Err(INVALID),
    };
    Ok(Assessment {
        format,
        pixels: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn deep(width: u32) -> Vec<u8> {
        let mut bytes = Vec::new();
        let mut encoder = png::Encoder::new(&mut bytes, width, 1);
        encoder.set_depth(png::BitDepth::Sixteen);
        encoder.set_color(png::ColorType::Grayscale);
        let mut writer = encoder.write_header().unwrap();
        writer
            .write_image_data(&vec![0; width as usize * 2])
            .unwrap();
        writer.finish().unwrap();
        bytes
    }

    #[test]
    fn ct_252_require_whole_stream() {
        let original = deep(32);
        assert!(matches!(
            classify("image/png", &original, 1, &mut Trace::default()),
            Ok(Decision::VerifiedUnsupported(Fault::UnsupportedPng16))
        ));
        for end in 0..original.len() {
            let mut trace = Trace::default();
            assert!(classify("image/png", &original[..end], 1, &mut trace).is_err());
            assert!(trace.rows.is_empty());
        }
        let mut forged = original.clone();
        forged[19] = 33;
        let crc = crc32fast::hash(&forged[12..29]);
        forged[29..33].copy_from_slice(&crc.to_be_bytes());
        assert!(matches!(assess("image/png", &forged), Err(INVALID)));
        assert!(matches!(assess("image/jpeg", &original), Err(INVALID)));
    }

    #[test]
    fn ct_253_unchecked_chunks_stop() {
        let mut bytes = deep(1);
        let mut chunk = b"\0\0\0\0gAMA".to_vec();
        chunk.extend(crc32fast::hash(b"gAMA").to_be_bytes());
        bytes.splice(33..33, chunk);
        assert!(matches!(assess("image/png", &bytes), Err(UNSUPPORTED)));
    }

    #[test]
    fn budgets_are_inclusive() {
        for w in [4095, 4096, 4097] {
            let result = assess("image/png", &deep(w));
            assert_eq!(result.is_ok(), w <= 4096);
            if w > 4096 {
                assert!(matches!(result, Err(LIMIT)))
            }
        }
        for extra in [0, 1, 2] {
            let mut doc = DocumentPixels::default();
            for _ in 0..3 {
                doc.add(1024, 1024).unwrap()
            }
            doc.add(1024, 1023).unwrap();
            assert_eq!(doc.add(1023 + extra, 1).is_ok(), extra <= 1);
        }
    }
}
