// Diagnostic module for two pinned fixtures only. Never an input API for Reader.
#[allow(dead_code)]
#[path = "a28_raster_probe.rs"]
mod host;
use host::DATA;
use std::cell::RefCell;

const PIXELS: u32 = 1 << 20;
const BYTES: u32 = 512 << 10;

#[derive(Default)]
struct Trial {
    rgb: Vec<u8>,
    decodes: u32,
    encoded: usize,
}

thread_local! {
    static STATE: RefCell<Trial> = RefCell::new(Trial::default());
}

// SAFETY: standalone cdylib with unique scalar exports and no host pointers as input.
// A policy model, not an alternate implementation of the production admission gate.
#[unsafe(no_mangle)]
pub extern "C" fn budget(
    w: u32,
    h: u32,
    parts: u32,
    copies: u32,
    bytes: u32,
    stage: u32,
    out: u32,
    trial: u32,
) -> u32 {
    if w == 0
        || h == 0
        || w > 4096
        || h > 4096
        || parts == 0
        || copies == 0
        || copies > 32
        || bytes == 0
        || bytes.checked_mul(copies).is_none_or(|b| b > BYTES)
    {
        return 0;
    }
    let raw = w * h;
    if raw.checked_mul(parts).is_none_or(|v| v > 4 * PIXELS) {
        return 0;
    }
    let charge = match trial {
        0 if raw <= PIXELS => raw,
        1 if stage > 0 => match stage.checked_add(out) {
            Some(v) => v,
            None => return 0,
        },
        _ => return 0,
    };
    u32::from(charge.checked_mul(copies).is_some_and(|v| v <= PIXELS))
}

// Equivalent RGBA8 encoding to measure the existing normalized PNG transport.
fn encoded_len(pixels: &[u8], w: u32, h: u32) -> usize {
    let mut rgba = Vec::with_capacity(pixels.len() / 3 * 4);
    for rgb in pixels.chunks_exact(3) {
        rgba.extend_from_slice(rgb);
        rgba.push(255);
    }
    let mut data = Vec::new();
    let mut enc = png::Encoder::new(&mut data, w, h);
    enc.set_color(png::ColorType::Rgba);
    enc.set_depth(png::BitDepth::Eight);
    let mut writer = enc.write_header().unwrap();
    writer.write_image_data(&rgba).unwrap();
    writer.finish().unwrap();
    data.len()
}

// SAFETY: fixed cases only. Failure revokes the previous output before returning.
// Stop codes 1 = input mismatch, 2 = budget, 3 = unsupported case, 0 = diagnostic RGB.
#[unsafe(no_mangle)]
pub extern "C" fn run(case: u32, mutation: u32) -> u32 {
    STATE.with_borrow_mut(|s| {
        s.rgb.fill(0);
        *s = Trial::default();
        let mut candidate = DATA.to_vec();
        match mutation {
            0 => (),
            1 => {
                candidate.pop();
            }
            2 => candidate.push(0),
            3 => candidate[1000] ^= 1,
            4 => candidate[if DATA[0] == 137 { 28 } else { 159 }] ^= 2,
            _ => return 3,
        }
        // Deliberately stricter than format validation. No altered byte may
        // reach the prototype decoder, even when the codec would accept it.
        if candidate != DATA {
            return 1;
        }
        let png = DATA[0] == 137;
        let (w, h) = if png { (1920, 1080) } else { (1600, 1200) };
        let (sw, sh, n, target) = match (case, png) {
            (0, true) | (1, true) => (960, 540, 1, None),
            (0, false) | (2, false) => (800, 600, 1, Some((794, 596))),
            (3, false) => (400, 300, 4, Some((327, 327))),
            (4, false) => (800, 600, 4, None),
            _ => return 3,
        };
        let out = target.map_or(0, |(a, b)| a * b);
        if budget(
            w,
            h,
            2,
            n,
            DATA.len() as u32,
            sw * sh,
            out,
            u32::from(case != 0),
        ) == 0
        {
            return 2;
        }
        let mut held = Vec::new();
        for _ in 0..n {
            s.decodes += 1;
            let plane = if png {
                host::png_half()
            } else {
                host::jpeg_scaled(sw as u16, sh as u16)
            };
            let rgb = match target {
                None => plane,
                Some((a, b)) => host::fit(&plane, sw as usize, sh as usize, a as usize, b as usize),
            };
            let (a, b) = target.unwrap_or((sw, sh));
            assert_eq!(rgb.len(), (a * b * 3) as usize);
            s.encoded += encoded_len(&rgb, a, b);
            held.push(rgb);
        }
        assert!(held.iter().all(|v| v == &held[0]));
        s.rgb = held.pop().unwrap();
        0
    })
}

// SAFETY: read-only scalar metadata. Pointer valid until the next run only.
#[unsafe(no_mangle)]
pub extern "C" fn result(field: u32) -> usize {
    STATE.with_borrow(|s| match field {
        0 if !s.rgb.is_empty() => s.rgb.as_ptr() as usize,
        1 => s.rgb.len(),
        2 => s.decodes as usize,
        3 => s.encoded,
        _ => 0,
    })
}
