// Host-only A28 experiment. No arbitrary input path or stdin. The driver embeds
// one hash-checked synthetic part per build, never a document in the Reader.
#![forbid(unsafe_code)]
use std::io::{self, Write};

pub(crate) const DATA: &[u8] = include_bytes!(env!("A28_PINNED_PART"));
const SCREEN: usize = 1 << 20;

pub(crate) fn png_half() -> Vec<u8> {
    let decoder = png::Decoder::new_with_limits(DATA, png::Limits { bytes: 1 << 20 });
    let mut r = decoder.read_info().unwrap();
    let info = r.info();
    assert_eq!((info.width, info.height), (1920, 1080));
    assert!(!info.interlaced && info.animation_control.is_none());
    assert_eq!(info.bit_depth, png::BitDepth::Eight);
    assert_eq!(info.color_type, png::ColorType::Rgb);
    let mut dest = vec![0; 960 * 540 * 3];
    let mut first = [0; 1920 * 3];
    for row in dest.chunks_exact_mut(960 * 3) {
        first.copy_from_slice(r.next_row().unwrap().unwrap().data());
        let second = r.next_row().unwrap().unwrap();
        let second = second.data();
        assert_eq!(first.len(), second.len());
        for (i, value) in row.iter_mut().enumerate() {
            let a = (i / 3) * 6 + i % 3;
            let sum: u16 = [first[a], first[a + 3], second[a], second[a + 3]]
                .into_iter()
                .map(u16::from)
                .sum();
            *value = ((sum + 2) / 4) as u8;
        }
    }
    assert!(r.next_row().unwrap().is_none());
    r.finish().unwrap();
    dest
}

pub(crate) fn jpeg_scaled(w: u16, h: u16) -> Vec<u8> {
    let mut d = jpeg_decoder::Decoder::new(DATA);
    d.set_max_decoding_buffer_size(w as usize * h as usize * 3);
    d.read_info().unwrap();
    let info = d.info().unwrap();
    assert_eq!((info.width, info.height), (1600, 1200));
    assert_eq!(
        info.coding_process,
        jpeg_decoder::CodingProcess::DctSequential
    );
    assert_eq!(info.pixel_format, jpeg_decoder::PixelFormat::RGB24);
    // The library picks a level when *either* requested dimension fits.
    assert_eq!(d.scale(w, h).unwrap(), (w, h));
    d.decode().unwrap()
}

// Fixed display boxes of the two JPEG slides. No OOXML cropping, overlays,
// or color effects are applied here. Sample the centers with bilinear weights.
pub(crate) fn fit(src: &[u8], w: usize, h: usize, width: usize, height: usize) -> Vec<u8> {
    let axis = |i: usize, input: usize, out: usize| {
        let pos =
            ((i as f64 + 0.5) * input as f64 / out as f64 - 0.5).clamp(0., (input - 1) as f64);
        let a = pos.floor() as usize;
        (a, (a + 1).min(input - 1), pos - a as f64)
    };
    let mut rgb = vec![0; width * height * 3];
    for y in 0..height {
        let (a, b, t) = axis(y, h, height);
        for x in 0..width {
            let (c, d, u) = axis(x, w, width);
            for k in 0..3 {
                let sample = |i: usize, j: usize| f64::from(src[(i * w + j) * 3 + k]);
                let row = |i| sample(i, c) * (1. - u) + sample(i, d) * u;
                rgb[(y * width + x) * 3 + k] = (row(a) * (1. - t) + row(b) * t).round() as u8;
            }
        }
    }
    rgb
}

fn main() {
    let (width, height, copies, target) = match std::env::args().nth(1).as_deref() {
        Some("background") => (960, 540, 1, None),
        Some("large") => (800, 600, 1, None),
        Some("four") => (400, 300, 4, None),
        Some("over") => (800, 600, 4, None),
        Some("photo") => (800, 600, 1, Some((794, 596))),
        Some("squares") => (400, 300, 4, Some((327, 327))),
        _ => std::process::exit(2),
    };
    let output = target.map_or(0, |(x, y)| x * y);
    // Charge every repeated decode and all retained output surfaces together.
    if (width * height + output) * copies > SCREEN {
        std::process::exit(3);
    }
    let mut held = Vec::new();
    for _ in 0..copies {
        let pixels = if width == 960 {
            png_half()
        } else {
            jpeg_scaled(width as u16, height as u16)
        };
        assert_eq!(pixels.len(), width * height * 3);
        held.push(match target {
            Some((w, h)) => fit(&pixels, width, height, w, h),
            None => pixels,
        });
    }
    assert!(held.iter().all(|b| b == &held[0]));
    let status = std::fs::read_to_string("/proc/self/status").unwrap();
    let peak = status.lines().find(|s| s.starts_with("VmHWM:")).unwrap();
    eprintln!("{}", peak.split_whitespace().nth(1).unwrap());
    io::stdout().write_all(&held[0]).unwrap();
}
