//! ISO/IEC 29500-1 §15.2.14 の画像部品。PNG のうち、ISO/IEC 15948
//! §§5, 9–11 の RGB8・非インターレース、付加チャンクなしに限定する。
use super::{consume, require, Checked, INVALID, LIMIT, UNSUPPORTED};
use flate2::{Decompress, FlushDecompress, Status};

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

pub(super) fn png(data: &[u8]) -> Checked<(u32, u32)> {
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
