// A28 diagnostic specialization for the fixed RGB8 decoder only.
// ISO/IEC 15948 §9. Paeth(a,b,c) = b whenever a == c:
// p = a+b-c = b, so b has zero distance (a tie has the same value).
// For each of the 3 channels this equality propagates through zero residuals.
fn unfilter(row: &mut [u8], prev: &[u8]) -> Checked<()> {
    if row.len() != ROW || prev.len() != ROW || row[0] != 4 {
        return scalar(row, prev);
    }
    const _: () = assert!((ROW - 1) % 8 == 0);
    let mut same = true; // left of the first pixel, a = c = 0
    for start in (1..ROW).step_by(8) {
        let end = start + 8;
        if same && row[start..end] == [0; 8] {
            row[start..end].copy_from_slice(&prev[start..end]);
            continue;
        }
        for i in start..end {
            let (a, c) = if i > 3 {
                (row[i - 3], prev[i - 3])
            } else {
                (0, 0)
            };
            let b = prev[i];
            let p = i16::from(a) + i16::from(b) - i16::from(c);
            let pa = p.abs_diff(i16::from(a));
            let pb = p.abs_diff(i16::from(b));
            let pc = p.abs_diff(i16::from(c));
            let delta = if pa <= pb && pa <= pc {
                a
            } else if pb <= pc {
                b
            } else {
                c
            };
            row[i] = row[i].wrapping_add(delta);
        }
        // Blocks need not start at a pixel boundary.
        same = row[end - 3..end] == prev[end - 3..end];
    }
    Ok(())
}

#[cfg(test)]
mod equivalence {
    use super::*;
    fn compare(mut row: [u8; ROW], prev: &[u8; ROW]) {
        let mut expected = row;
        assert_eq!(scalar(&mut expected, prev), unfilter(&mut row, prev));
        assert_eq!(row, expected);
    }
    #[test]
    fn boundaries() {
        let prev = std::array::from_fn(|i| i.wrapping_mul(253) as u8);
        let mut row = [0; ROW];
        for tag in 0..=255 {
            row[0] = tag;
            compare(row, &prev);
        }
        row[0] = 4;
        for i in 1..ROW {
            row[i] = 255;
            compare(row, &prev);
            row[i] = 0;
        }
    }
    #[test]
    fn sparse_and_dense() {
        let mut seed = 71u32;
        let mut byte = || {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            (seed >> 24) as u8
        };
        for n in 0..1024 {
            let prev = std::array::from_fn(|_| byte());
            let mut row =
                std::array::from_fn(|_| if byte() < (n % 256) as u8 { byte() } else { 0 });
            row[0] = 4;
            compare(row, &prev);
        }
    }
}
