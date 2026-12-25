//! ISO/IEC 29500-1 §15.2.14. Embedded JPEG (T.81) and PNG (ISO/IEC 15948).
use super::{consume, require, Checked, INVALID, LIMIT, UNSUPPORTED};
use flate2::{Decompress, FlushDecompress, Status};

mod entropy;
pub(super) mod stream_bg;
pub(super) mod support;
use support::Variant;
const SIGNATURE: &[u8] = b"\x89PNG\r\n\x1a\n";

fn number(input: &mut &[u8]) -> Checked<u32> {
    Ok(u32::from_be_bytes(
        consume(input, 4)?.try_into().map_err(|_| INVALID)?,
    ))
}

fn chunk<'a>(input: &mut &'a [u8]) -> Checked<(&'a [u8], &'a [u8])> {
    let size = number(input)?;
    require(size <= i32::MAX as u32)?;
    let body = consume(input, 4 + size as usize)?;
    require(crc32fast::hash(body) == number(input)?)?;
    let (kind, payload) = body.split_at(4);
    require(kind.iter().all(u8::is_ascii_alphabetic) && kind[2].is_ascii_uppercase())?;
    Ok((kind, payload))
}

pub(super) fn rgb_stream(data: &[u8]) -> Checked<(u32, u32, Vec<u8>)> {
    if data.len() > 512 << 10 {
        return Err(LIMIT);
    }
    let mut rest = data.strip_prefix(SIGNATURE).ok_or(INVALID)?;
    let (first, mut header) = chunk(&mut rest)?;
    require(first == b"IHDR" && header.len() == 13)?;
    let (width, height) = (number(&mut header)?, number(&mut header)?);
    for n in [width, height] {
        require(n != 0 && n <= i32::MAX as u32)?;
    }
    if width > 4096 || height > 4096 || width * height > 1 << 20 {
        return Err(LIMIT);
    }
    // ビット深度、色形式、圧縮、フィルタ、インターレース。
    if header != [8, 2, 0, 0, 0] {
        return Err(UNSUPPORTED);
    }

    // IDAT の境界は Deflate のブロックや行とは独立。全体で1つの zlib。
    let mut stream = Vec::with_capacity(rest.len());
    loop {
        let (kind, body) = chunk(&mut rest)?;
        match kind {
            b"IDAT" => stream.extend_from_slice(body),
            b"IEND" => {
                require(body.is_empty() && rest.is_empty() && !stream.is_empty())?;
                break;
            }
            b"IHDR" => return Err(INVALID),
            _ => return Err(UNSUPPORTED),
        }
    }
    Ok((width, height, stream))
}

pub(super) fn png(data: &[u8]) -> Checked<(u32, u32)> {
    let (width, height, stream) = rgb_stream(data)?;
    // 最大 3 MiB + 行先頭バイト。1バイト余分に確保し、展開超過や
    // 後続の別ストリームを検出する。フィルタ値は各行 0–4 のみ。
    let stride = 1 + 3 * width as usize;
    let expected = stride * height as usize;
    let mut rows = vec![0; expected + 1];
    let mut zlib = Decompress::new(true);
    let status = zlib
        .decompress(&stream, &mut rows, FlushDecompress::Finish)
        .map_err(|_| INVALID)?;
    require(
        status == Status::StreamEnd
            && zlib.total_in() == stream.len() as u64
            && zlib.total_out() == expected as u64,
    )?;
    require(rows[..expected].chunks_exact(stride).all(|r| r[0] <= 4))?;
    Ok((width, height))
}

// RFC 4648 §4。検査済みの部品を出力する際にも URI は組み立てない。
pub(super) fn encode(data: &[u8]) -> String {
    const ABC: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut output = String::with_capacity(data.len().div_ceil(3) * 4);
    for triple in data.chunks(3) {
        let a = triple[0];
        let b = triple.get(1).copied().unwrap_or_default();
        let c = triple.get(2).copied().unwrap_or_default();
        output.push(ABC[(a >> 2) as usize] as char);
        output.push(ABC[(((a & 3) << 4) | (b >> 4)) as usize] as char);
        output.push(if triple.len() >= 2 {
            ABC[(((b & 15) << 2) | (c >> 6)) as usize] as char
        } else {
            '='
        });
        output.push(if triple.len() == 3 {
            ABC[(c & 63) as usize] as char
        } else {
            '='
        });
    }
    output
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::{write::ZlibEncoder, Compression};
    use std::io::Write;

    fn deflate(raw: &[u8]) -> Vec<u8> {
        let mut z = ZlibEncoder::new(Vec::new(), Compression::fast());
        z.write_all(raw).unwrap();
        z.finish().unwrap()
    }

    fn part(name: &[u8; 4], bytes: &[u8]) -> Vec<u8> {
        let mut out = ((bytes.len() as u32).to_be_bytes()).to_vec();
        out.extend_from_slice(name);
        out.extend_from_slice(bytes);
        out.extend_from_slice(&crc32fast::hash(&out[4..]).to_be_bytes());
        out
    }

    fn header(w: u32, h: u32) -> Vec<u8> {
        [
            w.to_be_bytes().as_slice(),
            &h.to_be_bytes(),
            &[8, 2, 0, 0, 0],
        ]
        .concat()
    }

    fn file(header: &[u8], body: &[u8]) -> Vec<u8> {
        [SIGNATURE, &part(b"IHDR", header), body, &part(b"IEND", b"")].concat()
    }

    #[test]
    fn validate_every_chunk_and_the_entire_file() {
        let hdr = header(1, 1);
        let z = deflate(&[0, 30, 60, 90]);
        let data = part(b"IDAT", &z);
        let png1 = file(&hdr, &data);
        assert_eq!(png(&png1), Ok((1, 1)));
        for index in 0..png1.len() {
            assert_eq!(png(&png1[..index]), Err(INVALID));
            let mut bad = png1.clone();
            bad[index] ^= 1;
            assert_eq!(png(&bad), Err(INVALID));
        }
        assert_eq!(png(&[png1, vec![0]].concat()), Err(INVALID));
        for i in 0..=z.len() {
            let split = [part(b"IDAT", &z[..i]), part(b"IDAT", &z[i..])].concat();
            assert_eq!(png(&file(&hdr, &split)), Ok((1, 1)));
        }
        for (kind, error) in [
            (b"IHDR", INVALID),
            (b"IEND", INVALID),
            (b"iTXt", UNSUPPORTED),
            (b"acTL", UNSUPPORTED),
        ] {
            let extra = [part(kind, &hdr), data.clone()].concat();
            assert_eq!(png(&file(&hdr, &extra)), Err(error));
        }
        assert_eq!(png(&file(&hdr, &[])), Err(INVALID));
        let mut alpha = hdr;
        alpha[9] = 6;
        assert_eq!(png(&file(&alpha, &data)), Err(UNSUPPORTED));
    }

    #[test]
    fn deflate_and_row_boundaries_even_when_crc_matches() {
        let raw = [0, 0, 1, 2, 4, 3, 4, 5];
        let z = deflate(&raw);
        let check = |compressed: &[u8]| png(&file(&header(1, 2), &part(b"IDAT", compressed)));
        assert_eq!(check(&z), Ok((1, 2)));
        for n in 0..z.len() {
            assert_eq!(check(&z[..n]), Err(INVALID));
        }
        let mut bad = z.clone();
        *bad.last_mut().unwrap() ^= 1;
        assert_eq!(check(&bad), Err(INVALID));
        assert_eq!(check(&[z.as_slice(), &z].concat()), Err(INVALID));
        assert_eq!(check(&deflate(&raw[..7])), Err(INVALID));
        assert_eq!(check(&deflate(&[0; 9])), Err(INVALID));
        assert_eq!(check(&deflate(&[0, 0, 0, 0, 5, 0, 0, 0])), Err(INVALID));
        assert_eq!(check(&deflate(&vec![0; 1 << 20])), Err(INVALID));
    }

    #[test]
    fn a28_tiles_do_not_reset_the_screen_budget() {
        // Two source parts per deck. No raster is allocated for this check.
        for (w, h, bytes) in [(1600, 1200, 66194), (1920, 1080, 93536)] {
            let mut doc = DocumentPixels::default();
            doc.add(w, h).unwrap();
            doc.add(w, h).unwrap();
            assert_eq!(Screen::default().add(bytes, w, h), Err(LIMIT));
            let mut tiles = Screen::default();
            tiles.add(bytes / 2, w, h / 2).unwrap();
            assert_eq!(tiles.add(bytes / 2, w, h / 2), Err(LIMIT));
        }
        let mut exact = Screen::default();
        exact.add(1, 1024, 512).unwrap();
        exact.add(1, 1024, 512).unwrap();
        assert_eq!(exact.add(1, 1, 1), Err(LIMIT));
    }

    #[test]
    fn enforce_budgets_before_inflating() {
        let data = part(b"IDAT", &deflate(&vec![0; 256 * (4096 * 3 + 1)]));
        assert_eq!(png(&file(&header(4096, 256), &data)), Ok((4096, 256)));
        for (w, h) in [(4096, 257), (4097, 1), (1, 4097)] {
            assert_eq!(png(&file(&header(w, h), &data)), Err(LIMIT));
        }
        assert_eq!(png(&file(&header(0, 1), &data)), Err(INVALID));
        assert_eq!(png(&vec![0; (512 << 10) + 1]), Err(LIMIT));
    }

    #[test]
    fn palette_and_critical_chunks_are_checked_before_expansion() {
        let header = [0, 0, 0, 1, 0, 0, 0, 1, 1, 3, 0, 0, 0];
        let image = |extra: Vec<u8>, index| {
            let stream = [
                part(b"PLTE", &[0, 0, 0]),
                extra,
                part(b"IDAT", &deflate(&[0, index])),
            ]
            .concat();
            normalize("image/png", &file(&header, &stream))
        };
        assert!(image(vec![], 0).is_ok());
        assert_eq!(image(vec![], 128), Err(INVALID));
        assert_eq!(image(part(b"tRNS", &[1, 2]), 0), Err(INVALID));
        assert_eq!(image(part(b"TEST", &[0]), 0), Err(UNSUPPORTED));
    }

    #[test]
    fn standard_base64() {
        for (data, expected) in [
            ("", ""),
            ("f", "Zg=="),
            ("fo", "Zm8="),
            ("foo", "Zm9v"),
            ("foobar", "Zm9vYmFy"),
        ] {
            assert_eq!(encode(data.as_bytes()), expected);
        }
        assert_eq!(encode(&[251, 255, 254]), "+//+");
    }
}

#[cfg(test)]
mod a3 {
    use super::super::*;
    fn alpha_part() -> (Input, Files) {
        let path = "word/media/alpha.png".to_owned();
        let bytes = vec![
            137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 1, 0, 0, 0, 1,
            8, 6, 0, 0, 0, 31, 21, 196, 137, 0, 0, 0, 13, 73, 68, 65, 84, 120, 156, 99, 248, 207,
            192, 208, 0, 0, 4, 129, 1, 128, 44, 85, 206, 176, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66,
            96, 130,
        ];
        let doc = Input {
            trial_safe: false,
            profile: Profile::Transitional,
            main: "word/document.xml".into(),
            roots: BTreeMap::new(),
            links: BTreeMap::new(),
            types: BTreeMap::from([(path.clone(), "image/png".into())]),
        };
        let files = Files::from([(path, Entry { id: 1, bytes })]);
        (doc, files)
    }

    #[test]
    fn ct_246_layout_stop_still_checks_iend() {
        let (doc, mut files) = alpha_part();
        let stopped = Err(UNSUPPORTED);
        assert!(
            prepare_pictures(&stopped, &files, &doc, &mut Default::default())
                .unwrap()
                .contains_key(&1)
        );
        let bytes = &mut files.values_mut().next().unwrap().bytes;
        bytes.truncate(bytes.len() - 12); // remove IEND, preserve the header
        assert_eq!(
            prepare_pictures(&stopped, &files, &doc, &mut Default::default()).unwrap_err(),
            Error {
                part_id: 1,
                ..INVALID
            }
        );
    }

    #[test]
    fn ct_247_trial_keeps_original_diagnostic_on_picture_failure() {
        let (doc, mut files) = alpha_part();
        let pages = Ok(Vec::new());
        let original = Error {
            part_id: 15,
            byte: 1453,
            ..INVALID
        };
        let trial = compat::Trial {
            original,
            details: Value::Null,
        };
        assert!(
            checked_pictures(&pages, &files, &doc, Some(&trial), &mut Default::default()).is_ok()
        );
        let entry = files.values_mut().next().unwrap();
        entry.id = 18;
        entry.bytes.truncate(entry.bytes.len() - 12);
        let image =
            checked_pictures(&pages, &files, &doc, None, &mut Default::default()).unwrap_err();
        assert_eq!(image.stage, Stage::Structure);
        assert_eq!(
            image.error,
            Error {
                part_id: 18,
                ..INVALID
            }
        );
        let rejected =
            checked_pictures(&pages, &files, &doc, Some(&trial), &mut Default::default())
                .unwrap_err();
        assert_eq!(rejected.stage, Stage::Structure);
        assert_eq!(rejected.error, original);
    }

    #[test]
    fn translucent_image_part_is_accepted() {
        let (mut doc, mut files) = alpha_part();
        extended::parse(&mut doc, &files).unwrap();
        let mut bytes = files.pop_first().unwrap().1.bytes;
        let (_, out) = media::normalize("image/png", &bytes).unwrap();
        let mut reader = png::Decoder::new(&out[..]).read_info().unwrap();
        let mut pixel = [0; 4];
        reader.next_frame(&mut pixel).unwrap();
        assert_eq!(pixel, [255, 0, 0, 128]);
        for len in 0..bytes.len() {
            assert!(media::normalize("image/png", &bytes[..len]).is_err());
        }
        bytes[19] = 2;
        let crc = crc32fast::hash(&bytes[12..29]);
        bytes[29..33].copy_from_slice(&crc.to_be_bytes());
        assert_eq!(media::normalize("image/png", &bytes), Err(INVALID));
        bytes[24] = 16;
        let crc = crc32fast::hash(&bytes[12..29]);
        bytes[29..33].copy_from_slice(&crc.to_be_bytes());
        assert_eq!(
            media::normalize("image/png", &bytes)
                .unwrap_err()
                .kind
                .code(),
            "unsupported-png16"
        );
    }

    #[test]
    fn screen_totals_count_every_placement_before_expansion() {
        for n in [31, 32, 33] {
            let mut screen = media::Screen::default();
            let result = (0..n).try_for_each(|_| screen.add(1, 1, 1));
            assert_eq!(result, if n <= 32 { Ok(()) } else { Err(LIMIT) });
        }
        for extra in [0, 1, 2] {
            let expected = if extra <= 1 { Ok(()) } else { Err(LIMIT) };
            let mut size = media::Screen::default();
            size.add(media::BYTES - 2, 1, 1).unwrap();
            assert_eq!(size.add(1 + extra, 1, 1), expected);
            let mut pixels = media::Screen::default();
            pixels.add(1, 1024, 1023).unwrap();
            assert_eq!(pixels.add(1, 1023 + extra as u32, 1), expected);
        }
    }

    // One grey block, one-bit DC=0 and AC EOB Huffman codes (T.81 F.1).
    fn grey() -> Vec<u8> {
        let mut data = vec![255, 216, 255, 219, 0, 67, 0];
        data.extend([1; 64]);
        data.extend([255, 192, 0, 11, 8, 0, 8, 0, 8, 1, 1, 17, 0, 255, 196, 0, 38]);
        for table in [0, 16] {
            data.extend([table, 1]);
            data.extend([0; 16]);
        }
        data.extend([255, 218, 0, 8, 1, 1, 0, 0, 63, 0, 63, 255, 217]);
        data
    }

    #[test]
    fn image_requires_exact_jpeg_scan() {
        let data = grey();
        assert!(media::normalize("image/jpeg", &data).is_ok());
        for len in 0..data.len() {
            assert!(media::normalize("image/jpeg", &data[..len]).is_err());
        }
        let mut forged = data.clone();
        forged[79] = 16;
        assert_eq!(media::normalize("image/jpeg", &forged), Err(INVALID));
        let mut extra = data.clone();
        extra.insert(extra.len() - 2, 0);
        assert_eq!(media::normalize("image/jpeg", &extra), Err(INVALID));
        let mut cmyk = data[..71].to_vec();
        cmyk.extend([
            255, 192, 0, 20, 8, 0, 8, 0, 8, 4, 1, 17, 0, 2, 17, 0, 3, 17, 0, 4, 17, 0,
        ]);
        assert_eq!(
            media::dimensions("image/jpeg", &cmyk)
                .unwrap_err()
                .kind
                .code(),
            "unsupported-cmyk-jpeg"
        );
    }
}

#[derive(Default)]
pub(super) struct DocumentPixels(u64);
impl DocumentPixels {
    pub(super) fn add(&mut self, w: u32, h: u32) -> Checked<()> {
        self.0 = self
            .0
            .checked_add(u64::from(w) * u64::from(h))
            .ok_or(LIMIT)?;
        if self.0 > 4 << 20 {
            return Err(LIMIT);
        }
        Ok(())
    }
    pub(super) fn is_empty(&self) -> bool {
        self.0 == 0
    }
}

pub(super) const BYTES: usize = 512 << 10;
const PIXELS: u64 = 1 << 20;
#[derive(Default)]
pub(super) struct Screen {
    count: usize,
    compressed: usize,
    pixels: u64,
}

impl Screen {
    pub(super) fn add(&mut self, bytes: usize, w: u32, h: u32) -> Checked<()> {
        self.count += 1;
        self.compressed += bytes;
        self.pixels += u64::from(w) * u64::from(h);
        // Every expanded surface uses at most four bytes per pixel (4 MiB).
        if self.count > 32 || self.compressed > BYTES || self.pixels > PIXELS {
            return Err(LIMIT);
        }
        Ok(())
    }
}

// Header information is only a budget input, never a validation result.
fn header(mime: &str, data: &[u8]) -> Checked<(u32, u32, Option<crate::Fault>)> {
    let mut unavailable = None;
    use crate::Fault;
    if data.len() > BYTES {
        return Err(LIMIT);
    }
    let (w, h) = match mime {
        "image/png" => {
            let mut rest = data.strip_prefix(SIGNATURE).ok_or(INVALID)?;
            let (kind, mut hdr) = chunk(&mut rest)?;
            require(kind == b"IHDR" && hdr.len() == 13)?;
            let size = (number(&mut hdr)?, number(&mut hdr)?);
            if hdr[0] == 16 {
                unavailable = Some(Fault::UnsupportedPng16);
            }
            require(
                matches!(
                    (hdr[0], hdr[1]),
                    (1 | 2 | 4 | 8, 0 | 3) | (8, 2 | 4 | 6) | (16, 0 | 2 | 4 | 6)
                ) && hdr[2..4] == [0, 0]
                    && hdr[4] <= 1,
            )?;
            size
        }
        "image/jpeg" => {
            let mut decoder = jpeg_decoder::Decoder::new(data);
            decoder.read_info().map_err(|_| INVALID)?;
            let info = decoder.info().ok_or(INVALID)?;
            if info.pixel_format == jpeg_decoder::PixelFormat::CMYK32 {
                unavailable = Some(Fault::UnsupportedCmykJpeg);
            }
            (u32::from(info.width), u32::from(info.height))
        }
        _ => return Err(INVALID),
    };
    require(w != 0 && h != 0)?;
    if w > 4096 || h > 4096 || u64::from(w) * u64::from(h) > PIXELS {
        return Err(LIMIT);
    }
    Ok((w, h, unavailable))
}

pub(super) fn bounds(mime: &str, data: &[u8]) -> Checked<(u32, u32)> {
    header(mime, data).map(|(w, h, _)| (w, h))
}

fn dimensions(mime: &str, data: &[u8]) -> Checked<(u32, u32)> {
    let (w, h, unavailable) = header(mime, data)?;
    if let Some(kind) = unavailable {
        return Err(crate::Error { kind, ..INVALID });
    }
    Ok((w, h))
}

// T.81 Annex B. Restrict the frame type, scan count, and require a final
// EOI at the exact end. The decoder itself accepts trailing data.
fn jpeg(data: &[u8], cmyk: bool) -> Checked<(usize, Vec<u8>, bool)> {
    let mut progressive = false;
    let mut adobe = false;
    let mut input = data.strip_prefix(&[255, 216]).ok_or(INVALID)?;
    let mut frame = entropy::Frame::default();
    let mut scans = 0;
    let mut channels = 0;
    loop {
        require(consume(&mut input, 1)? == [255])?;
        while input.first() == Some(&255) {
            input = &input[1..];
        }
        let kind = consume(&mut input, 1)?[0];
        if kind == 217 {
            require(scans > 0 && input.is_empty() && frame.complete())?;
            break;
        }
        let size = u16::from_be_bytes(consume(&mut input, 2)?.try_into().map_err(|_| INVALID)?);
        let segment = consume(&mut input, usize::from(size.checked_sub(2).ok_or(INVALID)?))?;
        match kind {
            0xc0 | 0xc2 => {
                require(channels == 0 && segment.len() >= 6 && segment[0] == 8)?;
                channels = usize::from(segment[5]);
                progressive = kind == 0xc2;
                require(if cmyk {
                    channels == 4
                } else {
                    matches!(channels, 1 | 3)
                })?;
                require(segment.len() == 6 + channels * 3)?;
                frame.start(segment, kind == 0xc2)?;
            }
            0xda => {
                require(channels > 0)?;
                scans += 1;
                if scans > 64 {
                    return Err(LIMIT);
                }
                let start = input;
                while !input.is_empty() {
                    if input[0] != 255 {
                        input = &input[1..];
                    } else if matches!(input.get(1), Some(0 | 0xd0..=0xd7)) {
                        input = &input[2..];
                    } else {
                        break;
                    }
                }
                frame.scan(segment, &start[..start.len() - input.len()])?;
            }
            0xc4 => frame.tables(segment)?,
            0xdd => frame.restart(segment)?,
            0xdb => (),
            0xee if cmyk => {
                require(!adobe && channels == 0 && segment == b"Adobe\x00d\0\0\0\0\0")?;
                adobe = true;
            }
            0xe0..=0xef | 0xfe if !cmyk => (),
            _ => return Err(UNSUPPORTED),
        }
    }
    let mut decoder = jpeg_decoder::Decoder::new(data);
    decoder.set_max_decoding_buffer_size(if cmyk { 4 << 20 } else { 3 << 20 });
    Ok((
        channels,
        decoder.decode().map_err(|_| INVALID)?,
        progressive,
    ))
}

fn expanded_png(data: &[u8], w: u32, h: u32) -> Checked<(usize, Vec<u8>)> {
    let mut rest = &data[SIGNATURE.len()..];
    let (_, hdr) = chunk(&mut rest)?;
    let mut stream = Vec::new();
    let mut ended = false;
    let mut started = false;
    let mut after_data = false;
    let mut palette = None;
    let mut alpha = None;
    while !rest.is_empty() {
        let (name, body) = chunk(&mut rest)?;
        match name {
            b"PLTE" => {
                require(
                    !started
                        && palette.is_none()
                        && alpha.is_none()
                        && matches!(hdr[9], 2 | 3 | 6)
                        && !body.is_empty()
                        && body.len() % 3 == 0
                        && body.len() <= 3 * (1usize << hdr[8].min(8)),
                )?;
                palette = Some(body);
            }
            b"tRNS" => {
                require(
                    !started
                        && alpha.is_none()
                        && match hdr[9] {
                            0 => {
                                body.len() == 2
                                    && u32::from(u16::from_be_bytes([body[0], body[1]]))
                                        < (1 << hdr[8])
                            }
                            2 => {
                                body.len() == 6
                                    && (hdr[8] == 16 || body.iter().step_by(2).all(|&b| b == 0))
                            }
                            3 => {
                                !body.is_empty()
                                    && palette.is_some_and(|p| body.len() <= p.len() / 3)
                            }
                            _ => false,
                        },
                )?;
                alpha = Some(body);
            }
            b"IDAT" => {
                require(!after_data && (hdr[9] != 3 || palette.is_some()))?;
                started = true;
                stream.extend_from_slice(body);
            }
            b"IHDR" => return Err(INVALID),
            b"acTL" | b"fcTL" | b"fdAT" => return Err(UNSUPPORTED),
            b"IEND" => {
                require(body.is_empty() && rest.is_empty())?;
                ended = true;
            }
            _ if name[0].is_ascii_uppercase() => return Err(UNSUPPORTED),
            _ if hdr[8] == 16 => return Err(UNSUPPORTED),
            _ => after_data = started,
        }
    }
    require(ended && !stream.is_empty())?;
    // ISO/IEC 15948 §8.2. The entire zlib stream must produce exactly the
    // expected rows, including the filter byte for every non-empty Adam7 row.
    let passes: &[(usize, usize, usize, usize)] = if hdr[12] == 0 {
        &[(0, 0, 1, 1)]
    } else {
        &[
            (0, 0, 8, 8),
            (4, 0, 8, 8),
            (0, 4, 4, 8),
            (2, 0, 4, 4),
            (0, 2, 2, 4),
            (1, 0, 2, 2),
            (0, 1, 1, 2),
        ]
    };
    let bits = usize::from(hdr[8])
        * match hdr[9] {
            0 | 3 => 1,
            2 => 3,
            4 => 2,
            6 => 4,
            _ => return Err(INVALID),
        };
    let mut expected = 0;
    for &(x, y, dx, dy) in passes {
        let columns = (w as usize).saturating_sub(x).div_ceil(dx);
        if columns > 0 {
            expected +=
                (1 + (columns * bits).div_ceil(8)) * (h as usize).saturating_sub(y).div_ceil(dy);
        }
    }
    if expected > (4 << 20) + 8192 {
        return Err(LIMIT);
    }
    let mut zlib = Decompress::new(true);
    let status = zlib
        .decompress(&stream, &mut vec![0; expected + 1], FlushDecompress::Finish)
        .map_err(|_| INVALID)?;
    require(
        status == Status::StreamEnd
            && zlib.total_in() == stream.len() as u64
            && zlib.total_out() == expected as u64,
    )?;
    let mut decoder = png::Decoder::new(data);
    decoder.set_limits(png::Limits { bytes: 8 << 20 });
    decoder.set_ignore_text_chunk(true);
    decoder.set_ignore_iccp_chunk(true);
    // Keep packed palette indices until every reference has been checked.
    if hdr[9] != 3 {
        decoder.set_transformations(png::Transformations::EXPAND);
    }
    let mut reader = decoder.read_info().map_err(|_| INVALID)?;
    if reader.output_buffer_size() > 4 << 20 {
        return Err(LIMIT);
    }
    let mut raw = vec![0; reader.output_buffer_size()];
    let out = reader.next_frame(&mut raw).map_err(|_| INVALID)?;
    reader.finish().map_err(|_| INVALID)?;
    require(out.width == w && out.height == h)?;
    if hdr[9] == 3 {
        let colors = palette.ok_or(INVALID)?;
        let opacity = alpha.unwrap_or(&[]);
        let mut rgba = Vec::with_capacity((4 * w * h) as usize);
        for row in raw.chunks_exact(out.line_size) {
            for x in 0..w as usize {
                let shift = 8 - bits - (x * bits) % 8;
                let index = usize::from(row[x * bits / 8] >> shift) & ((1 << bits) - 1);
                rgba.extend_from_slice(colors.get(index * 3..index * 3 + 3).ok_or(INVALID)?);
                rgba.push(opacity.get(index).copied().unwrap_or(255));
            }
        }
        return Ok((4, rgba));
    }
    if hdr[8] == 16 {
        require(
            out.bit_depth == png::BitDepth::Sixteen
                && raw.len() == w as usize * h as usize * out.color_type.samples() * 2,
        )?;
    } else {
        require(out.bit_depth == png::BitDepth::Eight)?;
    }
    Ok((out.color_type.samples(), raw))
}

fn normalize(mime: &str, data: &[u8]) -> Checked<(Variant, Vec<u8>)> {
    let (w, h) = dimensions(mime, data)?;
    let (variant, channels, raw) = if mime == "image/jpeg" {
        let (channels, raw, progressive) = jpeg(data, false)?;
        (
            if progressive {
                Variant::Progressive
            } else {
                Variant::Baseline
            },
            channels,
            raw,
        )
    } else {
        match png(data) {
            Ok(_) => return Ok((Variant::Rgb, data.to_vec())),
            Err(UNSUPPORTED) => {
                let (channels, raw) = expanded_png(data, w, h)?;
                // IHDR has already passed CRC, depth, colour and size checks.
                let variant = match (data[28], data[25]) {
                    (1, _) => Variant::Adam7,
                    (_, 3) => Variant::Palette,
                    (_, 0) => Variant::Gray,
                    (_, 4 | 6) => Variant::Alpha,
                    _ => Variant::Rgb,
                };
                (variant, channels, raw)
            }
            Err(e) => return Err(e),
        }
    };
    let pixels = (w * h) as usize;
    require(raw.len() == pixels * channels && (1..=4).contains(&channels))?;
    let mut rgba = Vec::with_capacity(pixels * 4);
    for sample in raw.chunks_exact(channels) {
        match *sample {
            [gray] => rgba.extend([gray, gray, gray, 255]),
            [gray, a] => rgba.extend([gray, gray, gray, a]),
            [r, g, b] => rgba.extend([r, g, b, 255]),
            _ => rgba.extend_from_slice(sample),
        }
    }
    let mut out = Vec::new();
    let mut encoder = png::Encoder::new(&mut out, w, h);
    encoder.set_color(png::ColorType::Rgba);
    encoder.set_depth(png::BitDepth::Eight);
    let mut writer = encoder.write_header().map_err(|_| INVALID)?;
    writer.write_image_data(&rgba).map_err(|_| INVALID)?;
    writer.finish().map_err(|_| INVALID)?;
    if out.len() > BYTES {
        return Err(LIMIT);
    }
    Ok((variant, out))
}
