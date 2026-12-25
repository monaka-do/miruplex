use super::*;
use flate2::{write::ZlibEncoder, Compression};
use std::io::Write;

fn envelope(z: &[u8]) -> Vec<u8> {
    fn append(dest: &mut Vec<u8>, kind: &[u8; 4], payload: &[u8]) {
        dest.extend_from_slice(&(payload.len() as u32).to_be_bytes());
        let start = dest.len();
        dest.extend_from_slice(kind);
        dest.extend_from_slice(payload);
        dest.extend_from_slice(&crc32fast::hash(&dest[start..]).to_be_bytes());
    }
    let mut out = SIGNATURE.to_vec();
    append(
        &mut out,
        b"IHDR",
        &[0, 0, 7, 128, 0, 0, 4, 56, 8, 2, 0, 0, 0],
    );
    append(&mut out, b"IDAT", &z[..1]);
    append(&mut out, b"IDAT", &z[1..]);
    append(&mut out, b"IEND", &[]);
    out
}

// The third column is hidden. Sub predictors carry its value into column four.
// A decoder that censors before unfiltering would corrupt the visible pixels.
fn stripe(hidden: u8, final_filter: u8, extra: &[u8]) -> Vec<u8> {
    let mut encoder = ZlibEncoder::new(Vec::new(), Compression::fast());
    let mut row = [0u8; ROW];
    row[0] = 1;
    row[7..10].fill(hidden);
    row[10..13].fill(90u8.wrapping_sub(hidden));
    for i in 0..H {
        if i + 1 == H {
            row[0] = final_filter
        }
        encoder.write_all(&row).unwrap();
    }
    encoder.write_all(extra).unwrap();
    encoder.finish().unwrap()
}

#[test]
fn ct365_exclude_before_average_after_prediction() {
    let mut mask = vec![15; PIXELS];
    for row in mask.chunks_exact_mut(W / 2) {
        row[0] = 0;
        row[1] = 0b1010;
    }
    let mut total = (0, 0, 0);
    let a = decode(&envelope(&stripe(0, 1, &[])), &mask, |p, b, d| {
        total.0 += p;
        total.1 += b;
        total.2 += d;
        Ok(())
    })
    .unwrap();
    assert_eq!(total, (2073600, 6221880, 518400));
    let changed = envelope(&stripe(255, 1, &[]));
    let b = decode(&changed, &mask, |_, _, _| Ok(())).unwrap();
    assert_eq!(a, b);
    for row in b.chunks_exact(W * 2) {
        assert_eq!(&row[..8], &[0, 0, 0, 0, 90, 90, 90, 255]);
        assert!(row[8..]
            .chunks_exact(4)
            .all(|pixel| pixel == [90, 90, 90, 255]));
    }
    mask.fill(15);
    let unmasked = decode(&changed, &mask, |_, _, _| Ok(())).unwrap();
    assert_eq!(&unmasked[4..8], &[173, 173, 173, 255]);
}

#[test]
fn all_visibility_patterns() {
    let top = [1, 2, 3, 11, 12, 13];
    let bottom = [21, 22, 23, 31, 32, 33];
    for bits in 0..16u8 {
        let mut out = Vec::new();
        pixel(&top, &bottom, bits, &mut out);
        if bits == 0 {
            assert_eq!(out, [0; 4]);
            continue;
        }
        let count = bits.count_ones();
        for c in 0..3 {
            let sum: u32 = (0..4)
                .filter(|i| bits & (1 << i) != 0)
                .map(|i| i * 10 + c + 1)
                .sum();
            assert_eq!(out[c as usize] as u32, (sum + count / 2) / count);
        }
        assert_eq!(out[3], 255);
    }
}

#[test]
fn closed_profile_and_cancellation() {
    let data = envelope(&stripe(0, 1, &[]));
    assert_eq!(super::super::png(&data), Err(LIMIT));
    let mut mask = vec![15; PIXELS];
    let never = |_, _, _| panic!("invalid header or coverage reached decoder");
    assert!(decode(&data, &mask[1..], never).is_err());
    mask[0] = 16;
    assert!(decode(&data, &mask, never).is_err());
    mask[0] = 0;
    assert_eq!(decode(&vec![0; BYTES + 1], &mask, never), Err(LIMIT));
    let mut broken = data.clone();
    *broken.last_mut().unwrap() ^= 1;
    assert_eq!(decode(&broken, &mask, never), Err(INVALID));
    let mut remaining = 540;
    let result = decode(&data, &mask, |_, _, _| {
        if remaining == 0 {
            return Err(LIMIT);
        }
        remaining -= 1;
        Ok(())
    });
    assert_eq!(result, Err(LIMIT));
    assert_eq!(remaining, 0);
}

#[test]
fn no_partial_frame_on_late_error() {
    let mask = vec![15; PIXELS];
    let mut trailer = stripe(0, 1, &[]);
    trailer.push(0);
    for z in [stripe(0, 5, &[]), stripe(0, 1, &[0]), trailer] {
        assert_eq!(decode(&envelope(&z), &mask, |_, _, _| Ok(())), Err(INVALID));
    }
}

#[test]
fn png_predictors() {
    for (tag, expected) in [
        (0, [2, 3, 4, 5, 6, 7]),
        (1, [2, 3, 4, 7, 9, 11]),
        (2, [6, 8, 10, 12, 14, 16]),
        (3, [4, 5, 7, 10, 12, 15]),
        (4, [6, 8, 10, 12, 14, 17]),
    ] {
        let mut row = [tag, 2, 3, 4, 5, 6, 7];
        unfilter(&mut row, &[0, 4, 5, 6, 7, 8, 9]).unwrap();
        assert_eq!(row[1..], expected);
    }
}

#[test]
fn opaque_round_trip_and_output_cap() {
    let reduced = reduce(&envelope(&stripe(255, 1, &[]))).unwrap();
    assert_eq!(super::super::png(&reduced), Ok((960, 540)));
    let mut reader = png::Decoder::new(reduced.as_slice()).read_info().unwrap();
    let mut rgb = vec![0; reader.output_buffer_size()];
    reader.next_frame(&mut rgb).unwrap();
    assert_eq!(&rgb[..9], &[0, 0, 0, 173, 173, 173, 90, 90, 90]);
    let mut noise = vec![255; PIXELS * 4];
    let mut x = 17u32;
    for pixel in noise.chunks_exact_mut(4) {
        for channel in &mut pixel[..3] {
            x ^= x << 13;
            x ^= x >> 17;
            x ^= x << 5;
            *channel = x as u8;
        }
    }
    assert_eq!(encode_rgb(&noise), Err(LIMIT));
    noise[3] = 0;
    assert_eq!(encode_rgb(&noise), Err(INVALID));
}
