//! ISO 29500-1 §§20.1.7.6, 20.1.10.3. Clockwise in downward-positive
//! slide coordinates. Keep the signed ST_Angle for provenance and defer
//! rounding until rasterization. turn is the legacy exact quarter-turn view.
use super::*;

const QUARTER: i32 = 5_400_000;
pub(super) const FULL: i64 = 21_600_000;

pub(super) fn resolve(item: &mut Item, transform: &Node) -> Checked<()> {
    let angle = i32::try_from(num(transform, "rot")?).map_err(|_| transform.err(Fault::Invalid))?;
    item.angle = Some(angle);
    if angle % QUARTER == 0 {
        item.turn = (angle / QUARTER).rem_euclid(4) as u8;
    }
    source(item, "rot", transform.origin("rot"));
    Ok(())
}

impl Item {
    pub(in super::super) fn rotation_geometry(&self) -> ([f64; 8], [f64; 4]) {
        let [x, y, w, h] = self.rect;
        let (cx, cy) = (x + w / 2., y + h / 2.);
        let angle = i64::from(self.angle.unwrap_or(0)).rem_euclid(FULL);
        let (c, s) = effects::offset(1., angle);
        let mut points = [0.; 8];
        for (pair, (u, v)) in points
            .chunks_exact_mut(2)
            .zip([(-w, -h), (w, -h), (w, h), (-w, h)])
        {
            pair[0] = cx + (u * c - v * s) / 2.;
            pair[1] = cy + (u * s + v * c) / 2.;
        }
        let bw = w * c.abs() + h * s.abs();
        let bh = w * s.abs() + h * c.abs();
        (points, [cx - bw / 2., cy - bh / 2., bw, bh])
    }

    pub(in super::super) fn slide_bounds(&self) -> [f64; 4] {
        if self.angle.unwrap_or(0) == 0 {
            self.rect
        } else {
            self.rotation_geometry().1
        }
    }

    // Match the CSS reference-pixel placement without changing the source offset.
    pub(super) fn shadow_offset(&self, value: f64, radius: f64) -> f64 {
        if self.preset.is_some() && radius > 0. && self.angle.unwrap_or_default() == 0 {
            value.round()
        } else {
            value
        }
    }

    // SVG applies a drop-shadow in local coordinates before rotating the
    // element. Bound both that allocation and its footprint on the slide.
    pub(in super::super) fn shadow_area(&self, dx: f64, dy: f64, radius: f64) -> Checked<f64> {
        let area = |w: f64, h: f64, a: f64, b: f64| {
            (w + 4. * radius + a.abs()) * (h + 4. * radius + b.abs())
        };
        let [_, _, w, h] = self.rect;
        let (margin, tip) = preset::paint_padding(self);
        let (w, h) = (w + 2. * margin, h + 2. * margin + tip);
        let [_, _, bw, bh] = preset::paint_bounds(self);
        let angle = i64::from(self.angle.unwrap_or(0)).rem_euclid(FULL);
        let (c, s) = effects::offset(1., angle);
        let (a, b) = (dx * c + dy * s, dy * c - dx * s);
        if a.abs() > 256. || b.abs() > 256. {
            return Err(LIMIT);
        }
        let bound = |v: f64| v.abs().max(self.shadow_offset(v, radius).abs());
        Ok(area(w, h, bound(a), bound(b)).max(area(bw, bh, bound(dx), bound(dy))))
    }
}
