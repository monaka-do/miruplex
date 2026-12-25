// Fixed, isolated diagnostic. The decoder's source plane never leaves this child.
#![forbid(unsafe_code)]
#[allow(dead_code)]
#[path = "a28_raster_probe.rs"]
mod host;
use std::io::{self, Write};
const W: usize = 400;
const H: usize = 300;
const N: usize = 327;

#[derive(Clone, Copy, PartialEq)]
enum Shape {
    Crop,
    Ellipse,
    Rect,
}

fn inside(shape: Shape, u: f64, v: f64) -> bool {
    match shape {
        Shape::Crop => u >= 0.14706 && v >= 0.08824 && u < 1. && v < 1.,
        Shape::Ellipse => (2. * u - 1.).powi(2) + (2. * v - 1.).powi(2) <= 1.,
        Shape::Rect => true,
    }
}
fn visible(shape: Shape, x: usize, y: usize) -> bool {
    inside(
        shape,
        (x as f64 + 0.5) / W as f64,
        (y as f64 + 0.5) / H as f64,
    )
}

// Fixed srcRect has l+r=t+b=0. Outside the bitmap is transparent.
fn render(src: &[u8], shape: Shape, protect: bool) -> Vec<u8> {
    let mut rgba = vec![0; N * N * 4];
    let (dx, dy) = if shape == Shape::Crop {
        (0.14706, 0.08824)
    } else {
        (0., 0.)
    };
    let axis = |p: f64, size: usize| {
        let f = p * size as f64 - 0.5;
        let a = f.floor() as isize;
        let t = f - f.floor();
        [(a, 1. - t), (a + 1, t)]
    };
    for (i, out) in rgba.chunks_exact_mut(4).enumerate() {
        let u = ((i % N) as f64 + 0.5) / N as f64 + dx;
        let v = ((i / N) as f64 + 0.5) / N as f64 + dy;
        if !inside(shape, u, v) {
            continue;
        }
        let mut sum = [0.; 3];
        let mut total = 0.;
        for (y, wy) in axis(v, H) {
            for (x, wx) in axis(u, W) {
                let (x, y) = (x as usize, y as usize);
                if x >= W || y >= H || (protect && !visible(shape, x, y)) {
                    continue;
                }
                let weight = wx * wy;
                for k in 0..3 {
                    sum[k] += weight * f64::from(src[(y * W + x) * 3 + k]);
                }
                total += weight;
            }
        }
        if total > 0. {
            for k in 0..3 {
                out[k] = (sum[k] / total).round() as u8;
            }
            out[3] = 255;
        }
    }
    rgba
}

// Synthetic coordinate ramp. Expected values derived independently in pixel units.
fn anchors(shape: Shape) {
    let mut ramp = vec![0; W * H * 3];
    for (i, p) in ramp.chunks_exact_mut(3).enumerate() {
        p.copy_from_slice(&[(i % W) as u8, (i / W) as u8, 42]);
    }
    let image = render(&ramp, shape, true);
    let at = |x: usize, y: usize| {
        let start = (y * N + x) * 4;
        &image[start..start + 4]
    };
    if shape == Shape::Crop {
        // 156.794948, 118.173835; leftmost tap 58 is outside the crop.
        assert_eq!(at(80, 100), [157, 118, 42, 255]);
        assert_eq!(at(0, 0), [59, 26, 42, 255]);
        assert_eq!(at(278, 297), [143, 43, 42, 255]);
        assert_eq!(at(279, 297), [0; 4]);
        assert_eq!(at(278, 298), [0; 4]);
    } else {
        assert_eq!(at(80, 100), [98, 92, 42, 255]);
        assert_eq!(
            at(0, 0),
            if shape == Shape::Ellipse {
                [0; 4]
            } else {
                [0, 0, 42, 255]
            }
        );
    }
}

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let png = host::DATA[0] == 137;
    let mut out = io::stdout().lock();
    if png {
        assert_eq!(mode, "background");
        assert!(host::DATA.len() <= 524288);
        // Both CT_LuminanceEffect defaults are zero.
        for p in host::png_half().chunks_exact(3) {
            out.write_all(&[p[0], p[1], p[2], 255]).unwrap();
        }
        return;
    }
    assert!(host::DATA.len() * 4 <= 524288);
    const {
        assert!((W * H + N * N) * 4 <= 1048576);
    }
    let shape = match mode.as_str() {
        "crop" => Shape::Crop,
        "ellipse" => Shape::Ellipse,
        "rect" | "rotated" => Shape::Rect,
        _ => panic!(),
    };
    anchors(shape);
    let mut src = host::jpeg_scaled(W as u16, H as u16);
    let safe = render(&src, shape, true);
    if shape != Shape::Rect {
        let mut exposed = render(&src, shape, false);
        let mut hidden = 0;
        for (i, p) in src.chunks_exact_mut(3).enumerate() {
            if !visible(shape, i % W, i / W) {
                hidden += 1;
                for c in p {
                    *c ^= 128;
                }
            }
        }
        let changed = exposed
            .chunks_exact(4)
            .zip(render(&src, shape, false).chunks_exact(4))
            .filter(|(a, b)| a != b)
            .count();
        assert!(changed > 0);
        exposed.fill(0);
        assert!(safe == render(&src, shape, true));
        eprintln!("{hidden} {changed}");
    }
    out.write_all(&safe).unwrap();
}
