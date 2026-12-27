//! A28. Fixed 2:1 background reduction (ISO/IEC 15948, filters §9).
//! Separate from the normal PNG admission path. No placement or publication here.
use super::{chunk, require, Checked, BYTES, INVALID, LIMIT, SIGNATURE, UNSUPPORTED};
use flate2::{Decompress, FlushDecompress, Status};

const W: usize = 1920;
const H: usize = 1080;
const ROW: usize = 1 + 3 * W;
const PIXELS: usize = W * H / 4;

fn payload(data: &[u8]) -> Checked<Vec<u8>> {
    if data.len() > BYTES {
        return Err(LIMIT);
    }
    let mut rest = data.strip_prefix(SIGNATURE).ok_or(INVALID)?;
    let (kind, header) = chunk(&mut rest)?;
    require(kind == b"IHDR" && header.len() == 13)?;
    if header != [0, 0, 7, 128, 0, 0, 4, 56, 8, 2, 0, 0, 0] {
        return Err(UNSUPPORTED);
    }
    let mut z = Vec::with_capacity(rest.len());
    // Restrict to the two contiguous IDAT chunks of the reviewed profile.
    for _ in 0..2 {
        let (kind, body) = chunk(&mut rest)?;
        if kind != b"IDAT" {
            return Err(UNSUPPORTED);
        }
        require(!body.is_empty())?;
        z.extend_from_slice(body);
    }
    let (kind, body) = chunk(&mut rest)?;
    require(kind == b"IEND" && body.is_empty() && rest.is_empty())?;
    Ok(z)
}

fn unfilter(row: &mut [u8], prev: &[u8]) -> Checked<()> {
    let tag = row[0];
    if tag == 0 {
        return Ok(());
    }
    for i in 1..row.len() {
        let (a, c) = if i > 3 {
            (row[i - 3], prev[i - 3])
        } else {
            (0, 0)
        };
        let b = prev[i];
        let delta = match tag {
            1 => a,
            2 => b,
            3 => ((u16::from(a) + u16::from(b)) / 2) as u8,
            4 => {
                let p = i16::from(a) + i16::from(b) - i16::from(c);
                let pa = p.abs_diff(i16::from(a));
                let pb = p.abs_diff(i16::from(b));
                let pc = p.abs_diff(i16::from(c));
                if pa <= pb && pa <= pc {
                    a
                } else if pb <= pc {
                    b
                } else {
                    c
                }
            }
            _ => return Err(INVALID),
        };
        row[i] = row[i].wrapping_add(delta);
    }
    Ok(())
}

// RGB of visible samples only. Coverage/alpha belongs to the foreground compositor.
fn pixel(top: &[u8], bottom: &[u8], visible: u8, out: &mut Vec<u8>) {
    if visible == 0 {
        out.extend_from_slice(&[0; 4]);
        return;
    }
    let mut sums = [0u16; 3];
    for (bit, sample) in [
        (1, &top[..3]),
        (2, &top[3..]),
        (4, &bottom[..3]),
        (8, &bottom[3..]),
    ] {
        if visible & bit != 0 {
            for (sum, &channel) in sums.iter_mut().zip(sample) {
                *sum += u16::from(channel);
            }
        }
    }
    let n = visible.count_ones() as u16;
    for sum in sums {
        out.push(((sum + n / 2) / n) as u8)
    }
    out.push(255);
}

/// Caller must reserve input, decoder workspace, row buffers, mask and RGBA
/// before calling, including the inflater's read-ahead and a one-byte end probe.
/// One mask per destination pixel. Bits TL=1 TR=2 BL=4 BR=8 certify visibility.
/// Unknown coverage must be rejected by the caller. Each callback charges
/// source pixels, filtered bytes and destination pixels before consuming a row.
pub(in crate::package::office) fn decode(
    data: &[u8],
    visible: &[u8],
    mut charge: impl FnMut(usize, usize, usize) -> Checked<()>,
) -> Checked<Vec<u8>> {
    require(visible.len() == PIXELS && visible.iter().all(|&bits| bits < 16))?;
    let z = payload(data)?;
    let mut decoder = Decompress::new(true);
    let mut ended = false;
    let mut out = Vec::with_capacity(PIXELS * 4);
    let mut row = [0; ROW];
    let mut prev = [0; ROW];
    for y in 0..H {
        charge(W, ROW, if y % 2 == 0 { 0 } else { W / 2 })?;
        let mut pos = 0;
        while pos < ROW {
            require(!ended)?;
            let (a, b) = (decoder.total_in(), decoder.total_out());
            ended = decoder
                .decompress(&z[a as usize..], &mut row[pos..], FlushDecompress::None)
                .map_err(|_| INVALID)?
                == Status::StreamEnd;
            require(decoder.total_in() != a || decoder.total_out() != b)?;
            pos += (decoder.total_out() - b) as usize;
        }
        unfilter(&mut row, &prev)?;
        if y % 2 == 1 {
            let start = y / 2 * (W / 2);
            for (x, &bits) in visible[start..start + W / 2].iter().enumerate() {
                let i = 1 + 6 * x;
                pixel(&prev[i..i + 6], &row[i..i + 6], bits, &mut out);
            }
        }
        std::mem::swap(&mut row, &mut prev);
    }
    if !ended {
        ended = decoder
            .decompress(
                &z[decoder.total_in() as usize..],
                &mut [0],
                FlushDecompress::None,
            )
            .map_err(|_| INVALID)?
            == Status::StreamEnd;
    }
    require(
        ended && decoder.total_in() == z.len() as u64 && decoder.total_out() == (ROW * H) as u64,
    )?;
    Ok(out)
}

/// Only for a caller that certified an entirely visible background and reserved
/// the full source costs before entry. Input bytes do not prove slide visibility.
pub(in crate::package::office) fn reduce(data: &[u8]) -> Checked<Vec<u8>> {
    average_all(data)
}

/// Trial caller verified an independent background plane, placement and budgets.
/// All samples contribute to this plane; final visibility is not certified.
pub(in crate::package::office) fn reduce_layer(data: &[u8]) -> Checked<Vec<u8>> {
    average_all(data)
}

fn average_all(data: &[u8]) -> Checked<Vec<u8>> {
    let mut left = [W * H, ROW * H, PIXELS];
    let rgba = decode(data, &vec![15; PIXELS], |source, bytes, pixels| {
        for (budget, spent) in left.iter_mut().zip([source, bytes, pixels]) {
            *budget = budget.checked_sub(spent).ok_or(LIMIT)?;
        }
        Ok(())
    })?;
    require(left == [0; 3])?;
    encode_rgb(&rgba)
}

fn encode_rgb(rgba: &[u8]) -> Checked<Vec<u8>> {
    use flate2::{write::ZlibEncoder, Compression};
    use std::io::Write;
    // 33 bytes of signature/IHDR, 12 of IDAT framing and 12 of IEND.
    // A slice writer cannot grow if the compressed stream does not fit.
    const START: usize = 41;
    const MAX_Z: usize = BYTES - START - 16;
    require(rgba.len() == PIXELS * 4)?;
    let mut out = vec![0; BYTES];
    let mut encoder = ZlibEncoder::new(&mut out[START..START + MAX_Z], Compression::fast());
    let mut row = [0u8; 1 + 3 * W / 2];
    for line in rgba.chunks_exact(4 * W / 2) {
        for (dest, pixel) in row[1..].chunks_exact_mut(3).zip(line.chunks_exact(4)) {
            require(pixel[3] == 255)?;
            dest.copy_from_slice(&pixel[..3]);
        }
        encoder.write_all(&row).map_err(|_| LIMIT)?;
    }
    let len = MAX_Z - encoder.finish().map_err(|_| LIMIT)?.len();
    out[..8].copy_from_slice(SIGNATURE);
    out[8..12].copy_from_slice(&13u32.to_be_bytes());
    out[12..16].copy_from_slice(b"IHDR");
    out[16..20].copy_from_slice(&((W / 2) as u32).to_be_bytes());
    out[20..24].copy_from_slice(&((H / 2) as u32).to_be_bytes());
    out[24..29].copy_from_slice(&[8, 2, 0, 0, 0]);
    let crc = crc32fast::hash(&out[12..29]);
    out[29..33].copy_from_slice(&crc.to_be_bytes());
    out[33..37].copy_from_slice(&(len as u32).to_be_bytes());
    out[37..START].copy_from_slice(b"IDAT");
    let end = START + len;
    let crc = crc32fast::hash(&out[37..end]);
    out[end..end + 4].copy_from_slice(&crc.to_be_bytes());
    out[end + 4..end + 16].copy_from_slice(b"\0\0\0\0IEND\xae\x42\x60\x82");
    out.truncate(end + 16);
    Ok(out)
}

#[cfg(test)]
mod tests;
