//! Fixed-profile diagnostic only. Never accepts an Office document.
#![forbid(unsafe_code)]
use flate2::{Decompress, FlushDecompress, Status};
use std::io::{self, Read, Write};

const ROW: usize = 5761;
const HEIGHT: usize = 1080;
const MAX: usize = 93536;
type Trial<T> = Result<T, &'static str>;

fn chunks(mut b: &[u8]) -> Trial<Vec<u8>> {
    if !b.starts_with(b"\x89PNG\r\n\x1a\n") {
        return Err("chunk");
    }
    b = &b[8..];
    let mut stream = Vec::with_capacity(b.len());
    for kind in [b"IHDR", b"IDAT", b"IDAT", b"IEND"] {
        if b.len() < 12 || &b[4..8] != kind {
            return Err("chunk");
        }
        let n = u32::from_be_bytes(b[..4].try_into().unwrap()) as usize;
        if n > b.len() - 12 {
            return Err("chunk");
        }
        if crc32fast::hash(&b[4..8 + n]).to_be_bytes() != b[8 + n..12 + n] {
            return Err("crc");
        }
        let bytes = &b[8..8 + n];
        match kind {
            b"IHDR" if bytes == [0, 0, 7, 128, 0, 0, 4, 56, 8, 2, 0, 0, 0] => {}
            b"IDAT" if n > 0 => stream.extend_from_slice(bytes),
            b"IEND" if n == 0 => {}
            _ => return Err("chunk"),
        }
        b = &b[12 + n..];
    }
    if !b.is_empty() {
        return Err("chunk");
    }
    Ok(stream)
}

fn unfilter(row: &mut [u8], above: &[u8]) -> Trial<()> {
    for i in 1..ROW {
        let (l, c) = if i > 3 {
            (row[i - 3], above[i - 3])
        } else {
            (0, 0)
        };
        let u = above[i];
        let predictor = match row[0] {
            0 => 0,
            1 => l,
            2 => u,
            3 => ((l as u16 + u as u16) / 2) as u8,
            4 => {
                let p = l as i16 + u as i16 - c as i16;
                [l, u, c]
                    .into_iter()
                    .min_by_key(|&x| (p - x as i16).abs())
                    .unwrap()
            }
            _ => return Err("filter"),
        };
        row[i] = row[i].wrapping_add(predictor);
    }
    Ok(())
}

fn trial(mode: &str) -> Trial<Vec<u8>> {
    if !matches!(
        mode,
        "fixed"
            | "scan"
            | "inflate"
            | "source"
            | "screen"
            | "cancel"
            | "partial"
            | "aligned"
            | "reserve"
    ) {
        return Err("mode");
    }
    let mut data = Vec::with_capacity(MAX + 1);
    io::stdin()
        .take((MAX + 1) as u64)
        .read_to_end(&mut data)
        .map_err(|_| "scan")?;
    if data.len() > MAX - usize::from(mode == "scan") {
        return Err("scan");
    }
    let stream = chunks(&data)?;
    let mut budget = [
        ROW * HEIGHT - usize::from(mode == "inflate"),
        1920 * HEIGHT - usize::from(mode == "source"),
        960 * 540 - usize::from(mode == "screen"),
    ];
    let hidden = match mode {
        "partial" => 3,
        "aligned" => 2,
        _ => 0,
    };
    if hidden % 2 != 0 {
        return Err("mask");
    }
    // Fixed output capacity must be reserved before the first inflate.
    // Keep the per-row work counters independent from this byte limit.
    let bytes = 960 * 540 * 4;
    let available = bytes - usize::from(mode == "reserve");
    if bytes > available {
        return Err("reserve");
    }
    let mut z = Decompress::new(true);
    let mut ended = false;
    let mut dest = Vec::new();
    dest.try_reserve_exact(bytes).map_err(|_| "reserve")?;
    let mut row = [0; ROW];
    let mut prev = [0; ROW];
    for y in 0..HEIGHT {
        if y == 540 && mode == "cancel" {
            return Err("cancel");
        }
        for (i, charge) in [ROW, 1920, 960 * (y % 2)].into_iter().enumerate() {
            budget[i] = budget[i]
                .checked_sub(charge)
                .ok_or(["inflate", "source", "screen"][i])?;
        }
        let mut pos = 0;
        while pos < ROW {
            if ended {
                return Err("end");
            }
            let (a, b) = (z.total_in(), z.total_out());
            ended = z
                .decompress(
                    &stream[a as usize..],
                    &mut row[pos..],
                    FlushDecompress::None,
                )
                .map_err(|_| "zlib")?
                == Status::StreamEnd;
            if (a, b) == (z.total_in(), z.total_out()) {
                return Err("end");
            }
            pos += (z.total_out() - b) as usize;
        }
        unfilter(&mut row, &prev)?;
        if y % 2 == 1 {
            for x in 0..960 {
                if x * 2 < hidden {
                    dest.extend_from_slice(&[0; 4]);
                    continue;
                }
                for c in 1..=3 {
                    let i = x * 6 + c;
                    let sum: u16 = [prev[i], prev[i + 3], row[i], row[i + 3]]
                        .into_iter()
                        .map(u16::from)
                        .sum();
                    dest.push(((sum + 2) / 4) as u8);
                }
                dest.push(255);
            }
        }
        std::mem::swap(&mut prev, &mut row);
    }
    if !ended {
        ended = z
            .decompress(
                &stream[z.total_in() as usize..],
                &mut [0],
                FlushDecompress::None,
            )
            .map_err(|_| "zlib")?
            == Status::StreamEnd;
    }
    if !ended
        || z.total_in() != stream.len() as u64
        || z.total_out() != (ROW * HEIGHT) as u64
        || budget != [0; 3]
    {
        return Err("end");
    }
    Ok(dest)
}
fn main() {
    match trial(&std::env::args().nth(1).unwrap()) {
        Ok(dest) => io::stdout().write_all(&dest).unwrap(),
        Err(reason) => {
            eprintln!("{reason}");
            std::process::exit(3);
        }
    }
}
