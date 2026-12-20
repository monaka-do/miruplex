//! Check a bounded raster container before handing it to the Worker decoder.
//! The browser still has to decode the pixels and verify the decoded dimensions.
use super::super::{slides::check_png, Document, Error, Part, Result, Target};
use serde_json::{json, Value};

const PNG: &str = "image/png";
const JPEG: &str = "image/jpeg";
const BYTES: usize = 1 << 20;
const PIXELS: u32 = 8_000_000;

#[derive(Default)]
pub(in crate::ooxml) struct Media {
    pub(in crate::ooxml) items: Vec<Value>,
    parts: Vec<Part>,
    bytes: usize,
    pixels: u32,
}

impl Media {
    pub(super) fn add(&mut self, doc: &mut Document, source: &Part, id: &str) -> Result<usize> {
        // Always resolve at the referring part before deduplicating. Relationship
        // IDs can be reused by the main document and each header or footer.
        let (target, mime) = match doc.resolve(source, id, "image", PNG) {
            Err(Error::Broken) => (doc.resolve(source, id, "image", JPEG)?, JPEG),
            result => (result?, PNG),
        };
        let Target::Internal(part) = target else {
            return Err(Error::Unsupported);
        };
        self.add_part(doc, &part, mime)
    }

    // Call only after resolving the internal image and its content type at the
    // referring part. Word and slide images share the same decoding limits.
    pub(in crate::ooxml) fn add_part(
        &mut self,
        doc: &mut Document,
        part: &Part,
        mime: &str,
    ) -> Result<usize> {
        if !matches!(mime, PNG | JPEG) {
            return Err(Error::Unsupported);
        }
        if let Some(index) = self.parts.iter().position(|p| p == part) {
            return Ok(index);
        }
        let index = self.parts.len();
        if index >= 32 {
            return Err(Error::Limit);
        }
        let data = doc.bytes(part, BYTES - self.bytes)?;
        let (width, height) = if mime == PNG {
            png(&data)?
        } else {
            jpeg(&data)?
        };
        if width == 0 || height == 0 {
            return Err(Error::Broken);
        }
        if width > 4096 || height > 4096 || width * height > PIXELS - self.pixels {
            return Err(Error::Limit);
        }
        self.items
            .push(json!({"mime":mime, "width":width, "height":height, "data":base64(&data)}));
        self.parts.push(part.clone());
        self.bytes += data.len();
        self.pixels += width * height;
        Ok(index)
    }
}

fn png(data: &[u8]) -> Result<(u32, u32)> {
    check_png(data)?; // validates IHDR size, every chunk boundary, CRC and end
    let width = u32::from_be_bytes(data[16..20].try_into().unwrap());
    let height = u32::from_be_bytes(data[20..24].try_into().unwrap());
    if !matches!(
        (data[24], data[25]),
        (1 | 2 | 4 | 8 | 16, 0) | (8 | 16, 2 | 4 | 6) | (1 | 2 | 4 | 8, 3)
    ) || data[26..28] != [0, 0]
        || data[28] > 1
    {
        return Err(Error::Broken);
    }
    // Permit opaque caBX provenance without interpreting it. Exclude animation,
    // text, EXIF and compressed colour profiles.
    let mut rest = &data[33..];
    let mut palette = false;
    let mut started = false;
    while !rest.is_empty() {
        let size = u32::from_be_bytes(rest[..4].try_into().unwrap()) as usize;
        match &rest[4..8] {
            b"PLTE" if !palette && !started && (3..=768).contains(&size) && size % 3 == 0 => {
                palette = true
            }
            b"IDAT" if palette || data[25] != 3 => started = true,
            b"IEND" => break,
            b"tRNS" | b"sRGB" | b"cHRM" | b"gAMA" | b"pHYs" | b"bKGD" | b"sBIT" | b"caBX"
                if !started => {}
            _ => return Err(Error::Unsupported),
        }
        rest = &rest[size + 12..];
    }
    Ok((width, height))
}

fn be16(bytes: &[u8]) -> u32 {
    u16::from_be_bytes([bytes[0], bytes[1]]).into()
}

// Restricted to a single baseline scan. Reject additional frames, EXIF
// rotation, profiles, comments and any bytes following EOI.
fn jpeg(data: &[u8]) -> Result<(u32, u32)> {
    let mut rest = data.strip_prefix(&[0xff, 0xd8]).ok_or(Error::Broken)?;
    let mut frame = None;
    let (mut quant, mut huffman) = (false, false);
    while rest.len() >= 4 && rest[0] == 0xff {
        let len = be16(&rest[2..]) as usize;
        let payload = rest.get(4..2 + len).ok_or(Error::Broken)?;
        let marker = rest[1];
        rest = &rest[2 + len..];
        match marker {
            0xe0 if payload.len() == 14
                && payload.starts_with(b"JFIF\0")
                && payload[12..] == [0, 0] => {}
            0xdb if payload.len() >= 65 => quant = true,
            0xc4 if payload.len() >= 18 => huffman = true,
            0xdd if payload.len() == 2 => {}
            0xc0 if frame.is_none() && payload.len() >= 6 => {
                let count = payload[5] as usize;
                if payload[0] != 8 || !matches!(count, 1 | 3) || payload.len() != 6 + count * 3 {
                    return Err(Error::Unsupported);
                }
                frame = Some((be16(&payload[3..]), be16(&payload[1..]), count));
            }
            0xda if quant && huffman => {
                let (width, height, count) = frame.ok_or(Error::Broken)?;
                if payload.len() != 4 + count * 2
                    || payload[0] as usize != count
                    || !payload.ends_with(&[0, 63, 0])
                {
                    return Err(Error::Broken);
                }
                let mut scan = rest
                    .strip_suffix(&[0xff, 0xd9])
                    .filter(|s| !s.is_empty())
                    .ok_or(Error::Broken)?;
                while let Some(i) = scan.iter().position(|b| *b == 0xff) {
                    if !matches!(scan.get(i + 1), Some(0 | 0xd0..=0xd7)) {
                        return Err(Error::Broken);
                    }
                    scan = &scan[i + 2..];
                }
                return Ok((width, height));
            }
            _ => return Err(Error::Unsupported),
        }
    }
    Err(Error::Broken)
}

fn base64(data: &[u8]) -> String {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(data.len().div_ceil(3) * 4);
    for chunk in data.chunks(3) {
        let mut buf = [0; 4];
        buf[1..1 + chunk.len()].copy_from_slice(chunk);
        let n = u32::from_be_bytes(buf);
        for i in 0..4 {
            out.push(if i > chunk.len() {
                '='
            } else {
                ALPHABET[((n >> (18 - 6 * i)) & 63) as usize] as char
            });
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::{
        slides::SAMPLE_PNG,
        Conformance::{self, Strict, Transitional},
        Format,
    };
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    // Synthetic grayscale 2 x 1 baseline image.
    const SAMPLE_JPEG: &[u8] = &[
        255, 216, 255, 224, 0, 16, 74, 70, 73, 70, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 255, 219, 0, 67,
        0, 8, 6, 6, 7, 6, 5, 8, 7, 7, 7, 9, 9, 8, 10, 12, 20, 13, 12, 11, 11, 12, 25, 18, 19, 15,
        20, 29, 26, 31, 30, 29, 26, 28, 28, 32, 36, 46, 39, 32, 34, 44, 35, 28, 28, 40, 55, 41, 44,
        48, 49, 52, 52, 52, 31, 39, 57, 61, 56, 50, 60, 46, 51, 52, 50, 255, 192, 0, 11, 8, 0, 1,
        0, 2, 1, 1, 17, 0, 255, 196, 0, 20, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8,
        255, 196, 0, 20, 16, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 255, 218, 0, 8, 1,
        1, 0, 0, 63, 0, 63, 191, 255, 217,
    ];
    const HEADER: &str =
        "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml";

    fn fixture(class: Conformance, image: &[u8], extra: &str) -> Document {
        let r = class.relationships();
        let ns = Format::Word.namespace(class);
        let rel = crate::opc::REL;
        let mut z = ZipWriter::new(Cursor::new(Vec::new()));
        for (name,xml) in [
            ("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>
             <Override PartName='/main.xml' ContentType='{}'/><Override PartName='/parts/h.xml' ContentType='{HEADER}'/>
             <Default Extension='png' ContentType='{PNG}'/><Default Extension='jpg' ContentType='{JPEG}'/>
             <Default Extension='svg' ContentType='image/svg+xml'/></Types>",Format::Word.mime())),
            ("_rels/.rels",format!("<Relationships xmlns='{rel}'><Relationship Id='r' Type='{r}/officeDocument' Target='main.xml'/></Relationships>")),
            ("main.xml",format!("<document xmlns='{ns}'><body/></document>")),
            ("parts/h.xml",format!("<hdr xmlns='{ns}'/>")),
            ("_rels/main.xml.rels",format!("<Relationships xmlns='{rel}'>
             <Relationship Id='h' Type='{r}/header' Target='parts/h.xml'/>
             <Relationship Id='i' Type='{r}/image' Target='pic.png'/></Relationships>")),
            ("parts/_rels/h.xml.rels",format!("<Relationships xmlns='{rel}'>
             <Relationship Id='i' Type='{r}/image' Target='pic.jpg'/>
             <Relationship Id='alias' Type='{r}/image' Target='../pic.png'/>
             <Relationship Id='web' Type='{r}/image' TargetMode='External' Target='https://invalid.example/x'/>
             <Relationship Id='bad' Type='{r}/image' Target='missing.png'/>
             <Relationship Id='vector' Type='{r}/image' Target='pic.svg'/>
             <Relationship Id='other' Type='{r}/styles' Target='pic.jpg'/>{extra}</Relationships>")),
        ] {
            z.start_file(name,FileOptions::default()).unwrap();
            z.write_all(xml.as_bytes()).unwrap();
        }
        for (name, data) in [
            ("pic.png", image),
            ("parts/pic.jpg", SAMPLE_JPEG),
            ("parts/pic.svg", b"<svg/>".as_slice()),
        ] {
            z.start_file(name, FileOptions::default()).unwrap();
            z.write_all(data).unwrap();
        }
        Document::open(z.finish().unwrap().into_inner()).unwrap()
    }

    #[test]
    fn hf_media_scoped_sources_and_dedup() {
        for c in [Strict, Transitional] {
            let mut doc = fixture(c, SAMPLE_PNG, "");
            let main = doc.main().clone();
            let header = doc.unique_part(&main, "header", HEADER).unwrap();
            let mut media = Media::default();
            assert_eq!(media.add(&mut doc, &main, "i"), Ok(0));
            assert_eq!(media.add(&mut doc, &header, "i"), Ok(1));
            let expanded = doc.expanded_bytes();
            assert_eq!(media.add(&mut doc, &header, "alias"), Ok(0));
            assert_eq!(doc.expanded_bytes(), expanded);
            assert_eq!(media.items.len(), 2);
            assert_eq!(
                media.items[0],
                json!({"mime":PNG,"width":1,"height":1,"data":"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg=="})
            );
            assert_eq!(
                media.items[1],
                json!({"mime":JPEG,"width":2,"height":1,"data":"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAIBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACP/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AP7//2Q=="})
            );
            for id in ["web", "bad", "vector", "other", "absent"] {
                assert!(media.add(&mut doc, &header, id).is_err());
            }
            assert_eq!(media.items.len(), 2);
            let duplicate = format!(
                "<Relationship Id='i' Type='{}/image' Target='pic.jpg'/>",
                c.relationships()
            );
            let mut bad = fixture(c, SAMPLE_PNG, &duplicate);
            let main = bad.main().clone();
            let h = bad.unique_part(&main, "header", HEADER).unwrap();
            assert!(media.add(&mut bad, &h, "i").is_err());
        }
    }

    #[test]
    fn hf_media_brand_png() {
        // The packaged logo carries an ancillary provenance chunk.
        let data = include_bytes!("../../../assets/brand/miruplex-full.png");
        let mut doc = fixture(Strict, data, "");
        let main = doc.main().clone();
        let mut media = Media::default();
        assert_eq!(media.add(&mut doc, &main, "i"), Ok(0));
        assert_eq!(media.items[0]["data"], base64(data));
    }

    #[test]
    fn hf_media_declared_dimensions_and_extensions() {
        // These declarations must stop before pixel decoding, even with valid chunk CRC.
        for (w, h) in [
            (4097u32, 1u32),
            (1, 4097),
            (4000, 2001),
            (u32::MAX, u32::MAX),
        ] {
            let mut png = SAMPLE_PNG.to_vec();
            png[16..20].copy_from_slice(&w.to_be_bytes());
            png[20..24].copy_from_slice(&h.to_be_bytes());
            let mut crc = flate2::Crc::new();
            crc.update(&png[12..29]);
            png[29..33].copy_from_slice(&crc.sum().to_be_bytes());
            let mut doc = fixture(Strict, &png, "");
            let main = doc.main().clone();
            assert_eq!(
                Media::default().add(&mut doc, &main, "i"),
                Err(Error::Limit)
            );
        }
        for marker in [0xe1, 0xe2, 0xfe] {
            let mut altered = SAMPLE_JPEG.to_vec();
            altered[3] = marker;
            assert_eq!(jpeg(&altered), Err(Error::Unsupported));
        }
    }

    #[test]
    fn hf_media_bad_framing_and_limits() {
        assert_eq!(base64(b"a"), "YQ==");
        assert_eq!(base64(b"ab"), "YWI=");
        for i in 0..SAMPLE_JPEG.len() {
            assert!(jpeg(&SAMPLE_JPEG[..i]).is_err());
        }
        assert!(jpeg(&[SAMPLE_JPEG, b"trailing"].concat()).is_err());
        let mut png = SAMPLE_PNG.to_vec();
        png[24] ^= 1;
        for c in [Strict, Transitional] {
            for data in [png.as_slice(), SAMPLE_JPEG, b"<svg/>".as_slice()] {
                let mut doc = fixture(c, data, "");
                let main = doc.main().clone();
                assert!(Media::default().add(&mut doc, &main, "i").is_err());
            }
            let mut doc = fixture(c, SAMPLE_PNG, "");
            let main = doc.main().clone();
            for mut media in [
                Media {
                    bytes: BYTES - SAMPLE_PNG.len() + 1,
                    ..Default::default()
                },
                Media {
                    pixels: PIXELS,
                    ..Default::default()
                },
                Media {
                    parts: vec![main.clone(); 32],
                    ..Default::default()
                },
            ] {
                assert_eq!(media.add(&mut doc, &main, "i"), Err(Error::Limit));
                assert!(media.items.is_empty());
            }
            let mut media = Media {
                bytes: BYTES - SAMPLE_PNG.len(),
                pixels: PIXELS - 1,
                ..Default::default()
            };
            assert_eq!(media.add(&mut doc, &main, "i"), Ok(0));
            assert_eq!(media.add(&mut doc, &main, "i"), Ok(0));
        }
    }
}
