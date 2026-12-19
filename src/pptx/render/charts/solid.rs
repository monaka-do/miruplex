// Static projections for classic DrawingML 3D charts.
use super::*;

pub(super) struct Pie<'a> {
    pub values: &'a [f64],
    pub labels: &'a [&'a str],
    pub colors: &'a [String],
    pub show: bool,
    pub percent: bool,
    pub legend: bool,
    pub ink: &'a str,
}

use std::f64::consts::{FRAC_PI_2, PI, TAU};

fn setting(node: Option<N>, key: &str, fallback: f64, min: f64, max: f64) -> Result<f64> {
    let Some(n) = node.and_then(|n| child(n, key)) else {
        return Ok(fallback);
    };
    let raw = attr(n, "val");
    let raw = if matches!(key, "depthPercent" | "gapDepth" | "gapWidth") {
        raw.strip_suffix('%').unwrap_or(raw)
    } else {
        raw
    };
    raw.parse::<i32>()
        .ok()
        .map(f64::from)
        .filter(|v| *v >= min && *v <= max)
        .ok_or(BROKEN)
}

#[derive(Clone, Copy)]
pub(super) struct View {
    pitch: f64,
    yaw: f64,
    depth: f64,
    perspective: f64,
    right: bool,
    explode: f64,
}

impl View {
    pub fn read(root: N, chart: N) -> Result<Self> {
        let pie = chart.has_tag_name("pie3DChart");
        let view = child(root, "view3D");
        let pitch = setting(view, "rotX", if pie { 35. } else { 20. }, -90., 90.)?;
        let yaw = setting(view, "rotY", if pie { 0. } else { 20. }, 0., 360.)?;
        let depth = setting(view, "depthPercent", 100., 20., 2000.)? / 100.;
        let perspective = setting(view, "perspective", 30., 0., 240.)? / 240.;
        let right = view
            .and_then(|n| child(n, "rAngAx"))
            .map(|n| matches!(attr(n, "val"), "1" | "true"))
            .unwrap_or(true);
        let mut explode = 0.;
        if pie {
            if pitch <= 0.
                || chart.descendants().any(|n| {
                    n.has_tag_name("explosion")
                        && !n.parent().is_some_and(|p| p.has_tag_name("ser"))
                })
            {
                return Err(BAD);
            }
            explode = setting(child(chart, "ser"), "explosion", 0., 0., 100.)? / 100.;
        } else {
            if (90. ..=270.).contains(&yaw) || pitch.abs() >= 90. {
                return Err(BAD);
            }
            if chart.has_tag_name("bar3DChart") {
                if child(chart, "ser").is_none()
                    || chart
                        .children()
                        .filter(|s| s.has_tag_name("ser"))
                        .any(|s| child(s, "val").is_none())
                {
                    return Err(BAD);
                }
                if !child(chart, "barDir").is_some_and(|n| matches!(attr(n, "val"), "bar" | "col"))
                    || chart.descendants().any(|n| {
                        n.has_tag_name("shape")
                            && (!matches!(attr(n, "val"), "box" | "cone" | "cylinder")
                                || n.parent() != Some(chart))
                    })
                    || child(chart, "grouping").is_some_and(|n| {
                        !matches!(attr(n, "val"), "clustered" | "standard" | "stacked")
                    })
                {
                    return Err(BAD);
                }
            }
        }
        Ok(Self {
            explode,
            pitch: pitch.to_radians(),
            yaw: yaw.to_radians(),
            depth,
            right,
            perspective: if right { 0. } else { perspective },
        })
    }

    pub fn bars(
        self,
        scene: &mut Scene,
        plot: Box2,
        horizontal: bool,
        mut boxes: Vec<(Box2, String)>,
    ) -> Result<()> {
        let Box2(l, t, w, h) = plot;
        let mut depth = w.min(h) * 0.14;
        for (b, _) in &boxes {
            depth = depth.min(if horizontal { b.3 } else { b.2 });
        }
        depth = (depth * self.depth).min(w.min(h) * 0.2);
        let dx = depth * self.yaw.sin();
        let dy = -depth * self.pitch.sin();
        // The rear plane shrinks towards the plot center in perspective mode.
        let scale = 1. / (1. + self.perspective * depth / w.max(h));
        let project = |x: f64, y: f64| {
            let cx = l + w / 2.;
            let cy = t + h / 2.;
            (cx + (x - cx + dx) * scale, cy + (y - cy + dy) * scale)
        };
        boxes.sort_by(|(a, _), (b, _)| {
            let along = |p: Box2| if horizontal { p.1 * dy } else { p.0 * dx };
            along(*b).total_cmp(&along(*a))
        });
        for (b, color) in boxes {
            let Box2(x, y, bw, bh) = b;
            if bw == 0. || bh == 0. {
                continue;
            }
            let edges = [
                ((x, y), (x + bw, y), 0., -1., 0.29),
                ((x + bw, y), (x + bw, y + bh), 1., 0., -0.26),
                ((x + bw, y + bh), (x, y + bh), 0., 1., -0.38),
                ((x, y + bh), (x, y), -1., 0., -0.2),
            ];
            for ((x1, y1), (x2, y2), nx, ny, light) in edges {
                let (u, v) = project(x1, y1);
                if (u - x1) * nx + (v - y1) * ny <= 1e-8 {
                    continue;
                }
                let (a, d) = project(x2, y2);
                scene.push(Item::Path(
                    format!("M {x1} {y1} L {x2} {y2} L {a} {d} L {u} {v} Z"),
                    shade(&color, light)?,
                ))?;
            }
            scene.push(Item::Rect(b, color, "none".into(), 0.))?;
        }
        Ok(())
    }

    pub fn pie(
        self,
        scene: &mut Scene,
        plot: Box2,
        Pie {
            values,
            labels,
            colors,
            show,
            percent,
            legend,
            ink,
        }: Pie<'_>,
        size: f64,
    ) -> Result<()> {
        let Box2(l, t, w, h) = plot;
        let sum: f64 = values.iter().sum();
        let rows = legend || show || percent;
        if labels.len() != values.len()
            || colors.len() != values.len()
            || sum <= 0.
            || values.iter().any(|v| *v < 0.)
        {
            return Err(BAD);
        }
        let font = size.min(h / (values.len() as f64 * 1.8));
        if rows && font < 6. {
            return Err(BAD);
        }
        let ratio = self.pitch.sin();
        let thick = (0.28 * self.depth).min(0.7) * self.pitch.cos();
        let simple = !rows || (!show && !percent && w > font * 4.);
        let key_width = if simple {
            labels
                .iter()
                .map(|s| label_width(s, font))
                .fold(0., f64::max)
                .clamp(w * 0.05, w * 0.32)
        } else {
            w * 0.32
        };
        let key = if rows {
            l + w - key_width - font
        } else {
            l + w
        };
        let center = if simple {
            (l + key) * 0.5
        } else {
            l + w * 0.285
        };
        let width = if simple { (key - l) * 0.46 / w } else { 0.265 };
        let rx = (w * width / (1. + self.explode))
            .min(h * 0.94 / (2. * ratio * (1. + self.explode) + thick));
        let ry = rx * ratio;
        let dz = rx * thick;
        let cx = center;
        let cy = t + (h - dz) / 2. - if simple { h * 0.025 } else { 0. };

        let start = self.yaw - FRAC_PI_2;
        let mut angle = start;
        let mut tops = Vec::new();
        let mut wedges = Vec::new();
        let mut cumulative = 0.;
        for (i, &value) in values.iter().enumerate() {
            let color = &colors[i];
            if rows {
                let part = pie_value(value, sum, show, percent);
                let row = if simple {
                    labels[i].to_owned()
                } else {
                    format!("{}   {}", labels[i], part)
                };
                let row_font = font.min(key_width / label_width(&row, 1.).max(1.));
                if row_font < 5. {
                    return Err(BAD);
                }
                let key = if simple { key } else { l + w * 0.62 };
                let y = t + h / 2. + (i as f64 - (values.len() - 1) as f64 / 2.) * font * 1.8;
                scene.push(Item::Rect(
                    Box2(key, y - font * 0.6, font * 0.55, font * 0.55),
                    color.clone(),
                    "none".into(),
                    2.,
                ))?;
                scene.push(Item::Label(
                    key + font * 0.8,
                    y,
                    row_font,
                    ink.into(),
                    row,
                    true,
                ))?;
            }
            if value == 0. {
                continue;
            }
            cumulative += value;
            let end = start + TAU * (cumulative / sum);
            if end <= angle {
                return Err(BAD);
            }
            let mid = (angle + end) * 0.5;
            let shift = if value == sum { 0. } else { self.explode };
            if self.perspective > 0. {
                wedges.push((angle, end, shift, color.as_str()));
                angle = end;
                continue;
            }
            let cx = cx + rx * shift * mid.cos();
            let cy = cy + ry * shift * mid.sin();
            let point = |a: f64| (cx + rx * a.cos(), cy + ry * a.sin());
            if shift > 0. {
                for theta in [angle, end] {
                    let (a, b) = point(theta);
                    scene.push(Item::Path(
                        format!(
                            "M {cx} {cy} L {a} {b} L {a} {} L {cx} {} Z",
                            b + dz,
                            cy + dz
                        ),
                        shade(color, -0.35)?,
                    ))?;
                }
            }
            // Intersect the wedge with each visible half-turn. This also
            // covers slices that cross the 0/360 degree boundary.
            for turn in -1..=2 {
                let front = turn as f64 * TAU;
                let from = angle.max(front);
                let to = end.min(front + PI);
                if to - from <= 1e-10 || dz < 1e-8 {
                    continue;
                }
                let (a, b) = point(from);
                let (c, d) = point(to);
                scene.push(Item::Path(
                    format!(
                        "M {a} {b} A {rx} {ry} 0 0 1 {c} {d} L {c} {} A {rx} {ry} 0 0 0 {a} {} Z",
                        d + dz,
                        b + dz
                    ),
                    shade(color, -0.28)?,
                ))?;
            }
            if value == sum {
                tops.push(Item::Oval(
                    Box2(cx - rx, cy - ry, rx * 2., ry * 2.),
                    color.clone(),
                    "none".into(),
                ));
            } else {
                let (a, b) = point(angle);
                let (c, d) = point(end);
                let large = u8::from(end - angle > PI);
                tops.push(Item::Path(
                    format!("M {cx} {cy} L {a} {b} A {rx} {ry} 0 {large} 1 {c} {d} Z"),
                    color.clone(),
                ));
            }
            angle = end;
        }
        if !wedges.is_empty() {
            let width = if simple { key - l } else { w * 0.56 };
            let thickness = (0.24 * self.depth).min(0.7);
            return PieCamera {
                tilt: self.pitch,
                perspective: (self.perspective * 1.8).min(0.8 / (1. + self.explode + thickness)),
                thickness,
                bounds: Box2(l, t + h * 0.015, width, h * 0.90),
            }
            .draw(scene, &wedges);
        }
        for top in tops {
            scene.push(top)?
        }
        Ok(())
    }
}

fn shade(color: &str, amount: f64) -> Result<String> {
    let rgb = u32::from_str_radix(color.strip_prefix('#').ok_or(BAD)?, 16).map_err(|_| BAD)?;
    let channel = |shift: u32| {
        let c = ((rgb >> shift) & 255) as f64;
        (c + amount * if amount >= 0. { 255. - c } else { c }).round() as u8
    };
    Ok(format!(
        "#{:02x}{:02x}{:02x}",
        channel(16),
        channel(8),
        channel(0)
    ))
}

// Project the two faces of each wedge separately. The front rim is closer
// than the rear rim, so its apparent radius and extrusion are larger.
struct PieCamera {
    tilt: f64,
    perspective: f64,
    thickness: f64,
    bounds: Box2,
}
impl PieCamera {
    fn project(&self, x: f64, y: f64, z: f64) -> Point {
        let (s, c) = self.tilt.sin_cos();
        let depth = y * c - z * s;
        let k = 1. / (1. - self.perspective * depth);
        (x * k, (y * s + z * c) * k)
    }
    fn draw(&self, scene: &mut Scene, wedges: &[(f64, f64, f64, &str)]) -> Result<()> {
        let Box2(x, y, w, h) = self.bounds;
        let (mut l, mut r, mut t, mut b) = (0_f64, 0_f64, 0_f64, 0_f64);
        let mut surfaces = Vec::new();
        for &(a, end, shift, color) in wedges {
            let mid = (a + end) * 0.5;
            let (u, v) = (shift * mid.cos(), shift * mid.sin());
            let steps = ((end - a) * 28.).ceil().max(2.) as usize;
            let mut rim = Vec::with_capacity(steps + 2);
            for i in 0..=steps {
                let theta = a + (end - a) * i as f64 / steps as f64;
                rim.push((u + theta.cos(), v + theta.sin()));
            }
            if end - a < TAU - 1e-9 {
                rim.push((u, v));
            }
            let mut top = Vec::new();
            let mut bottom = Vec::new();
            for &(px, py) in &rim {
                let first = self.project(px, py, -self.thickness / 2.);
                let last = self.project(px, py, self.thickness / 2.);
                for (x, y) in [first, last] {
                    l = l.min(x);
                    r = r.max(x);
                    t = t.min(y);
                    b = b.max(y);
                }
                top.push(first);
                bottom.push(last);
            }
            surfaces.push((mid.sin(), color, top, bottom, steps));
        }
        if r <= l || b <= t || w <= 0. || h <= 0. {
            return Err(BAD);
        }
        let scale = (w / (r - l)).min(h / (b - t));
        let place = |(u, v): Point| {
            (
                x + w / 2. + scale * (u - (l + r) * 0.5),
                y + h / 2. + scale * (v - (t + b) * 0.5),
            )
        };
        surfaces.sort_by(|a, b| a.0.total_cmp(&b.0));
        // CT-142. Adjacent, unexploded wedges share their radial walls.
        // Projecting these internal faces on top of a neighbour leaves a seam.
        let exploded = wedges.iter().any(|w| w.2 != 0.);
        for (_, color, top, bottom, steps) in surfaces {
            let faces = if exploded { top.len() } else { steps };
            for i in 0..faces {
                let next = (i + 1) % top.len();
                let a = place(top[i]);
                let b = place(top[next]);
                let c = place(bottom[next]);
                let d = place(bottom[i]);
                if (b.0 - a.0) * (d.1 - a.1) - (b.1 - a.1) * (d.0 - a.0) >= 0. {
                    continue;
                }
                let tint = if i >= steps {
                    -0.58
                } else {
                    // A continuous left-to-right light across the common rim.
                    -0.43 - 0.21 * ((a.0 + b.0) / 2. - (x + w / 2.)) / scale
                };
                tile(scene, &[a, b, c, d], shade(color, tint)?, 1.3)?;
            }
            let points = top.into_iter().map(place).collect::<Vec<_>>();
            face(scene, &points, color.into())?;
        }
        Ok(())
    }
}

// Rotate in chart coordinates first, then fit the projected plot cube once.
// The camera stays outside its bounding sphere even for extreme depthPercent.
impl View {
    fn camera(self, b: Box2, depth: f64, height: f64) -> impl Fn(f64, f64, f64) -> (f64, f64) {
        let (sy, cy) = self.yaw.sin_cos();
        let (sp, cp) = self.pitch.sin_cos();
        let strength =
            (self.perspective * 4.).min(1.6 / (1. + height * height + depth * depth).sqrt());
        let raw = move |u: f64, v: f64, z: f64| {
            let (x, y, z) = (u - 0.5, (v - 0.5) * height, (z - 0.5) * depth);
            if self.right {
                return (x + z * sy, -y - z * sp);
            }
            let near = x * sy - z * cy;
            let k = 1. / (1. - strength * (near * cp + y * sp));
            ((x * cy + z * sy) * k, (near * sp - y * cp) * k)
        };
        let (mut l, mut r, mut t, mut bottom) = (0_f64, 0_f64, 0_f64, 0_f64);
        for i in 0..8 {
            let (x, y) = raw((i & 1) as f64, ((i >> 1) & 1) as f64, ((i >> 2) & 1) as f64);
            l = l.min(x);
            r = r.max(x);
            t = t.min(y);
            bottom = bottom.max(y);
        }
        let sx = b.2 / (r - l);
        let sy = b.3 / (bottom - t);
        let sx = if self.right {
            sx
        } else {
            sx.min(sy * (1. + depth * 0.5).min(1.4))
        };
        let left = b.0 + (b.2 - (r - l) * sx) / 2.;
        move |u, v, z| {
            let (x, y) = raw(u, v, z);
            (left + (x - l) * sx, b.1 + (y - t) * sy)
        }
    }
}

type Point = (f64, f64);
fn face(scene: &mut Scene, points: &[Point], color: String) -> Result<()> {
    scene.push(Item::Path(polygon(points)?, color))
}
// Close antialiasing seams between adjacent triangles and curved facets.
fn tile(scene: &mut Scene, points: &[Point], color: String, pen: f64) -> Result<()> {
    scene.extra(scene.items.len(), " stroke-linejoin='round'".into());
    scene.push(Item::Drawing(polygon(points)?, color.clone(), color, pen))
}
fn polygon(points: &[Point]) -> Result<String> {
    let mut path = String::new();
    for &(x, y) in points {
        write!(
            path,
            "{} {x:.4} {y:.4}",
            if path.is_empty() { "M" } else { "L" }
        )
        .map_err(|_| LIMIT)?;
    }
    Ok(path + " Z")
}

// Clip each triangle in data space before projection. Interpolate the exact
// crossing of a value boundary instead of assigning the whole cell its mean.
type Sample = (f64, f64, f64);
fn clip(points: &[Sample], level: f64, above: bool) -> Vec<Sample> {
    let mut out = Vec::with_capacity(5);
    let Some(&last) = points.last() else {
        return out;
    };
    let mut prev = last;
    let inside = |v| if above { v >= level } else { v <= level };
    for &next in points {
        if inside(prev.1) != inside(next.1) {
            let k = (level - prev.1) / (next.1 - prev.1);
            out.push((
                prev.0 + (next.0 - prev.0) * k,
                level,
                prev.2 + (next.2 - prev.2) * k,
            ));
        }
        if inside(next.1) {
            out.push(next);
        }
        prev = next;
    }
    out
}
impl View {
    pub(super) fn layers(
        self,
        scene: &mut Scene,
        chart: N,
        Box2(x, y, w, h): Box2,
        scale: axes::Scale,
        rows: &[Series<'_>],
        labels: &[&str],
    ) -> Result<()> {
        let surface = chart.has_tag_name("surface3DChart");
        let bar = chart.has_tag_name("bar3DChart");
        let area = chart.has_tag_name("area3DChart");
        let shape = child(chart, "shape")
            .map(|v| attr(v, "val"))
            .unwrap_or("box");
        let horiz = child(chart, "barDir").is_some_and(|v| attr(v, "val") == "bar");
        let clustered = child(chart, "grouping").is_some_and(|n| attr(n, "val") == "clustered");
        let stacked = rows[0].stack.is_some();
        let n = rows[0].values.len();
        let m = rows.len();
        if (n < 2 && !bar)
            || (surface && m < 2)
            || (!bar && (stacked || horiz))
            || rows.iter().any(|s| s.values.len() != n)
            || (horiz && shape != "cylinder")
            || (!horiz && shape == "cylinder")
            || enabled(chart, "wireframe")
        {
            return Err(BAD);
        }
        let font = (44. / 3_f64)
            .min(w * 0.037)
            .min(h * 0.078)
            .min(h * 0.75 / m as f64);
        if font < 3. {
            return Err(BAD);
        }
        let grouped = clustered || stacked;
        let gap = setting(Some(chart), "gapWidth", 150., 0., 500.)? / 100.;
        let gap_depth = setting(Some(chart), "gapDepth", 150., 0., 500.)? / 100.;
        let slots = if clustered { m as f64 } else { 1. };
        let depth = if grouped {
            (1. + gap_depth) / (n as f64 * (slots + gap)) * if horiz { h / w } else { 1. }
        } else {
            m as f64 / n as f64
        };
        let plot = if self.right {
            Box2(
                x + w * if horiz { 0.1 } else { 0.093 },
                y + h * 0.025,
                w * if horiz { 0.73 } else { 0.745 },
                h * if horiz { 0.8 } else { 0.79 },
            )
        } else if surface {
            Box2(x + w * 0.14, y + h * 0.055, w * 0.62, h * 0.86)
        } else {
            Box2(
                x + w * if grouped { 0.087 } else { 0.12 },
                y + h * 0.025,
                w * if grouped { 0.69 } else { 0.64 },
                h * if grouped { 0.775 } else { 0.795 },
            )
        };
        let pw = plot.2;

        let project = self.camera(
            plot,
            depth * self.depth,
            (h / w * if grouped && !self.right { 1.15 } else { 0.92 }).clamp(0.2, 1.),
        );
        let ink = "#252525";
        let grid = "#666666";
        let line = |s: &mut Scene, (a, b): (f64, f64), (c, d): (f64, f64), col: &str| {
            s.push(Item::Line(a, b, c, d, col.into()))
        };
        for (fraction, label) in scale.ticks()? {
            let (a, b) = if horiz {
                (fraction, 0.)
            } else {
                (0., fraction)
            };
            let p = project(a, b, 0.);
            let q = project(a, b, 1.);
            line(scene, p, q, grid)?;
            line(
                scene,
                q,
                project(if horiz { a } else { 1. }, if horiz { 1. } else { b }, 1.),
                grid,
            )?;
            centered(
                scene,
                label,
                p.0 - if horiz { 0. } else { font * 1.4 },
                p.1 + font * if horiz { 1.25 } else { 0.3 },
                font,
                font * 2.7,
                ink,
            )?;
        }
        for end in [(1., 0., 0.), (0., 1., 0.)] {
            line(
                scene,
                project(0., 0., 0.),
                project(end.0, end.1, end.2),
                grid,
            )?;
        }
        line(scene, project(1., 0., 0.), project(1., 0., 1.), grid)?;
        let between = bar || chart.has_tag_name("line3DChart");
        let category = |i: usize| {
            if between {
                (i as f64 + 0.5) / n as f64
            } else {
                i as f64 / (n - 1) as f64
            }
        };
        let crossing = scale.fraction(0.);
        if crossing > 0. && crossing < 1. {
            if horiz {
                line(
                    scene,
                    project(crossing, 0., 0.),
                    project(crossing, 1., 0.),
                    ink,
                )?;
            } else {
                line(
                    scene,
                    project(0., crossing, 0.),
                    project(1., crossing, 0.),
                    ink,
                )?;
            }
        }
        let cuts = scale.boundaries()?;
        if surface && cuts.len() < 2 {
            return Err(BAD);
        }
        let entries = if surface { cuts.len() - 1 } else { m };
        let palette = (0..entries).map(|j| accent(scene, j)).collect::<Vec<_>>();
        let longest = rows
            .iter()
            .map(|r| label_width(r.title, font))
            .fold(0., f64::max);
        let key_x = if surface {
            x + w * 0.85
        } else {
            x + w - (longest + font * 1.8).clamp(w * 0.095, w * 0.18)
        };
        let font = font.min(h * 0.75 / entries as f64);
        if font < 3. {
            return Err(BAD);
        }
        let serial = chart
            .parent()
            .and_then(|p| child(p, "serAx"))
            .is_some_and(|a| !enabled(a, "delete"));
        for (j, _) in palette.iter().enumerate() {
            let cy = y + h * 0.46 + (j as f64 - (entries - 1) as f64 / 2.) * font * 1.75;
            let (text, color) = if surface {
                let k = entries - 1 - j;
                (
                    format!("{}–{}", tick(cuts[k]), tick(cuts[k + 1])),
                    palette[k].as_str(),
                )
            } else {
                (rows[j].title.to_owned(), rows[j].color.as_str())
            };
            scene.push(Item::Rect(
                Box2(key_x, cy - font * 0.3, font * 0.54, font * 0.54),
                color.into(),
                "none".into(),
                0.,
            ))?;
            let size = font.min((x + w - key_x - font) / label_width(&text, 1.).max(1.));
            if size < 3. {
                return Err(BAD);
            }
            scene.push(Item::Label(
                key_x + font * 0.8,
                cy + size * 0.33,
                size,
                ink.into(),
                text,
                false,
            ))?;
        }
        let layer = |j: usize| {
            if grouped {
                0.5
            } else if surface {
                j as f64 / (m - 1) as f64
            } else {
                (j as f64 + 0.5) / m as f64
            }
        };
        for order in 0..m {
            let j = if grouped && (horiz || self.yaw.sin() < 0.) {
                order
            } else {
                m - 1 - order
            };
            let values = &rows[j].values;
            let color = rows[j].color.as_str();
            if surface {
                if j == 0 {
                    continue;
                }
                let sample = |j: usize, i: usize| (category(i), rows[j].values[i], layer(j));
                for k in 1..n {
                    let i = if self.yaw.sin() < 0. { n - k } else { k };
                    let [a, b, c, d] = [
                        sample(j, i - 1),
                        sample(j, i),
                        sample(j - 1, i),
                        sample(j - 1, i - 1),
                    ];
                    for tri in [[a, b, c], [a, c, d]] {
                        let lo = tri.iter().map(|p| p.1).fold(f64::INFINITY, f64::min);
                        let hi = tri.iter().map(|p| p.1).fold(f64::NEG_INFINITY, f64::max);
                        for (band, cut) in cuts.windows(2).enumerate() {
                            if hi < cut[0] || lo > cut[1] || (lo == cut[1] && band + 1 < entries) {
                                continue;
                            }
                            let poly = clip(&clip(&tri, cut[0], true), cut[1], false);
                            if poly.len() < 3 {
                                continue;
                            }
                            let points = poly
                                .iter()
                                .map(|&(u, v, z)| project(u, scale.fraction(v), z))
                                .collect::<Vec<_>>();
                            tile(scene, &points, palette[band].clone(), 0.55)?;
                        }
                    }
                }
            } else if bar {
                let z = layer(j);
                let half = 0.5 / (n as f64 * (slots + gap));
                let dz = 0.5 / ((if grouped { 1. } else { m as f64 }) * (1. + gap_depth));
                for k in 0..n {
                    let i = if self.yaw.sin() > 0. { n - 1 - k } else { k };
                    let value = values[i];
                    let base = rows[j].base(i);
                    if value == base {
                        continue;
                    }
                    let offset = if clustered {
                        j as f64 - (slots - 1.) / 2.
                    } else {
                        0.
                    };
                    let u = category(i) + 2. * half * offset;
                    let (low, high) = (scale.fraction(base), scale.fraction(value));
                    if horiz {
                        let (a, b) = project(low, u, z);
                        let (c, _) = project(high, u, z);
                        let radius = (project(low, u - half, z).1 - b).abs();
                        let cap = (radius * 0.34).min((c - a).abs() * 0.4);
                        scene.push(Item::Oval(
                            Box2(a - cap, b - radius, 2. * cap, 2. * radius),
                            color.into(),
                            "none".into(),
                        ))?;
                        for k in 0..12 {
                            let f = k as f64 / 12.;
                            let light = 0.23 * (PI * (f - 0.24)).cos() - 0.14;
                            scene.push(Item::Rect(
                                Box2(
                                    a.min(c),
                                    b - radius + 2. * radius * f,
                                    (a - c).abs(),
                                    radius / 6. + if k == 11 { 0. } else { 0.3 },
                                ),
                                shade(color, light)?,
                                "none".into(),
                                0.,
                            ))?;
                        }
                        scene.push(Item::Oval(
                            Box2(c - cap, b - radius, 2. * cap, 2. * radius),
                            shade(color, -0.18)?,
                            "none".into(),
                        ))?;
                    } else if shape == "cone" {
                        let tip = project(u, high, z);
                        let edge = |a: f64| project(u + half * a.cos(), low, z + dz * a.sin());
                        let mut facets = Vec::new();
                        for k in 0..16 {
                            let a = TAU * k as f64 / 16.;
                            let b = TAU * (k + 1) as f64 / 16.;
                            let normal = (a + b) * 0.5;
                            facets.push(((normal - self.yaw).sin(), edge(a), edge(b), normal));
                        }
                        facets.sort_by(|a, b| b.0.total_cmp(&a.0));
                        for (_, a, b, normal) in facets {
                            tile(
                                scene,
                                &[tip, a, b],
                                shade(color, -0.13 - 0.24 * normal.cos())?,
                                0.55,
                            )?;
                        }
                    } else {
                        let (front, back) = (z - dz, z + dz);
                        let point = |side: f64, v: f64, t: f64| project(u + side * half, v, t);
                        let side = if self.yaw.sin() >= 0. { 1. } else { -1. };
                        let cap = if self.pitch >= 0. {
                            low.max(high)
                        } else {
                            low.min(high)
                        };
                        face(
                            scene,
                            &[
                                point(side, low, front),
                                point(side, high, front),
                                point(side, high, back),
                                point(side, low, back),
                            ],
                            shade(color, -0.36)?,
                        )?;
                        face(
                            scene,
                            &[
                                point(-1., cap, front),
                                point(1., cap, front),
                                point(1., cap, back),
                                point(-1., cap, back),
                            ],
                            shade(color, -0.22)?,
                        )?;
                        face(
                            scene,
                            &[
                                point(-1., low, front),
                                point(1., low, front),
                                point(1., high, front),
                                point(-1., high, front),
                            ],
                            color.into(),
                        )?;
                    }
                }
            } else {
                let z = layer(j);
                let half = 0.5 / (m as f64 * (1. + gap_depth));
                let edge =
                    |i: usize, d: f64| project(category(i), scale.fraction(values[i]), z + d);
                if area {
                    let mut points = vec![project(0., scale.fraction(0.), z - half)];
                    points.extend((0..n).map(|i| edge(i, -half)));
                    points.push(project(1., scale.fraction(0.), z - half));
                    face(scene, &points, color.into())?;
                    let i = if self.yaw.sin() >= 0. { n - 1 } else { 0 };
                    face(
                        scene,
                        &[
                            edge(i, -half),
                            edge(i, half),
                            project(category(i), scale.fraction(0.), z + half),
                            project(category(i), scale.fraction(0.), z - half),
                        ],
                        shade(color, -0.35)?,
                    )?;
                }
                for i in 1..n {
                    face(
                        scene,
                        &[
                            edge(i - 1, -half),
                            edge(i, -half),
                            edge(i, half),
                            edge(i - 1, half),
                        ],
                        shade(color, if area { -0.2 } else { -0.08 })?,
                    )?;
                    if !area {
                        line(scene, edge(i - 1, -half), edge(i, -half), color)?;
                    }
                }
            }
        }
        // Emit axis text last so neither ribbons nor surface facets can cover it.
        for i in 0..n {
            let t = category(i);
            let p = if horiz {
                project(crossing, t, 0.)
            } else {
                project(t, crossing, 0.)
            };
            centered(
                scene,
                labels
                    .get(i)
                    .map(|s| (*s).to_owned())
                    .unwrap_or_else(|| (i + 1).to_string()),
                p.0 - if horiz { font * 1.4 } else { 0. },
                p.1 + font * if horiz { 0.3 } else { 1.25 },
                font,
                pw / n as f64,
                ink,
            )?;
        }
        if serial && !grouped {
            for (j, row) in rows.iter().enumerate() {
                if row.title.is_empty() {
                    continue;
                }
                let (a, b) = project(1., crossing, layer(j));
                let size = font.min((key_x - a - font * 0.5) / label_width(row.title, 1.).max(1.));
                if size >= 3. {
                    scene.push(Item::Label(
                        a + font * 0.45,
                        b + size * 0.3,
                        size,
                        ink.into(),
                        row.title.to_string(),
                        false,
                    ))?;
                }
            }
        }

        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn view(yaw: f64) -> View {
        View {
            pitch: 35f64.to_radians(),
            yaw: yaw.to_radians(),
            depth: 1.,
            right: true,
            perspective: 0.,
            explode: 0.,
        }
    }

    #[test]
    fn ct91_projection_respects_view_and_fits_extreme_depth() {
        let mut camera = view(20.);
        let ortho = camera.camera(Box2(0., 0., 400., 210.), 0.75, 0.35);
        assert_eq!(ortho(0., 0., 0.).1, ortho(1., 0., 0.).1);
        camera.right = false;
        camera.perspective = 0.125;
        let skew = camera.camera(Box2(0., 0., 400., 210.), 0.75, 0.35);
        assert!(skew(1., 0., 0.).1 > skew(0., 0., 0.).1);
        assert!(skew(1., 0., 0.).0 - skew(0., 0., 0.).0 > skew(1., 0., 1.).0 - skew(0., 0., 1.).0);
        camera.perspective = 1.;
        let extreme = camera.camera(Box2(0., 0., 400., 210.), 20., 0.35);
        for i in 0..8 {
            let (x, y) = extreme((i & 1) as f64, ((i >> 1) & 1) as f64, ((i >> 2) & 1) as f64);
            assert!((-0.001..400.001).contains(&x) && (-0.001..210.001).contains(&y));
        }
    }
    #[test]
    fn ct92_interpolate_both_band_edges() {
        let triangle = [(0., -10., 0.), (1., 30., 0.), (0., -10., 1.)];
        let band = clip(&clip(&triangle, 0., true), 20., false);
        assert_eq!(band.len(), 4);
        for (u, value, _) in band {
            assert!((value == 0. && u == 0.25) || (value == 20. && u == 0.75));
        }
    }
    #[test]
    fn ct142_radial_faces_only_on_exploded_wedges() {
        let camera = PieCamera {
            tilt: 0.5,
            perspective: 0.2,
            thickness: 0.24,
            bounds: Box2(0., 0., 480., 220.),
        };
        for shift in [0., 0.1] {
            let mut scene = Scene::default();
            let start = PI / 4.;
            camera
                .draw(
                    &mut scene,
                    &[
                        (start, start + PI, shift, "#335588"),
                        (start + PI, start + TAU, shift, "#BB5500"),
                    ],
                )
                .unwrap();
            // A radial face spans from the centre to the rim. Outer
            // facets cover only a short arc of the circumference.
            let mut walls = 0;
            let mut radial = 0;
            for item in &scene.items {
                if let Item::Drawing(d, ..) = item {
                    walls += 1;
                    let points = d
                        .trim_start_matches('M')
                        .split('L')
                        .take(2)
                        .map(|p| p.split_whitespace().next().unwrap().parse::<f64>().unwrap())
                        .collect::<Vec<_>>();
                    if (points[1] - points[0]).abs() > 50. {
                        radial += 1;
                    }
                }
            }
            assert!(walls > 20);
            assert_eq!(radial > 0, shift > 0.);
        }
    }
    #[test]
    fn ct93_perspective_pie_keeps_category_labels() {
        let mut scene = Scene::default();
        let mut camera = view(0.);
        camera.right = false;
        camera.perspective = 0.125;
        camera.explode = 0.25;
        camera
            .pie(
                &mut scene,
                Box2(0., 0., 500., 250.),
                Pie {
                    values: &[40., 60.],
                    labels: &["A", "B"],
                    colors: &["#447799".into(), "#334466".into()],
                    show: false,
                    percent: false,
                    legend: true,
                    ink: "#142343",
                },
                14.,
            )
            .unwrap();
        let keys = scene
            .items
            .iter()
            .filter_map(|v| {
                if let Item::Label(_, _, _, _, s, _) = v {
                    Some(s.as_str())
                } else {
                    None
                }
            })
            .collect::<Vec<_>>();
        assert_eq!(keys, ["A", "B"]);
        assert!(scene.items.iter().any(|v| matches!(v, Item::Drawing(..))));
    }
    #[test]
    fn ct42_both_amount_and_share() {
        assert_eq!(pie_value(86., 200., true, true), "86（43%）");
        assert_eq!(pie_value(86., 200., false, true), "43%");
        assert_eq!(pie_value(86., 200., true, false), "86");
    }

    #[test]
    fn wrapped_front_half_and_single_slice() {
        let mut scene = Scene::default();
        let plot = Box2(0., 0., 800., 420.);
        // Start at 45 degrees. A full pie crosses the front boundary twice.
        view(135.)
            .pie(
                &mut scene,
                plot,
                Pie {
                    values: &[5., 0.],
                    labels: &["one", "two"],
                    colors: &["#ff0000".into(), "#0000ff".into()],
                    show: true,
                    percent: true,
                    legend: true,
                    ink: "#142343",
                },
                18.,
            )
            .unwrap();
        assert_eq!(
            scene
                .items
                .iter()
                .filter(|i| matches!(i, Item::Path(..)))
                .count(),
            2
        );
        assert_eq!(
            scene
                .items
                .iter()
                .filter(|i| matches!(i, Item::Oval(..)))
                .count(),
            1
        );
        assert!(matches!(scene.items.last(), Some(Item::Oval(..))));
    }

    #[test]
    fn sort_faces_and_preserve_the_front_measurement() {
        let plot = Box2(0., 0., 800., 420.);
        for yaw in [20., 340.] {
            let mut scene = Scene::default();
            let mut camera = view(yaw);
            camera.perspective = 0.5;
            camera
                .bars(
                    &mut scene,
                    plot,
                    false,
                    vec![
                        (Box2(200., 50., 100., 300.), "#ff0000".into()),
                        (Box2(300., 100., 100., 250.), "#0033ee".into()),
                    ],
                )
                .unwrap();
            assert_eq!(scene.items.len(), 6);
            let expected = if yaw == 20. { 200. } else { 300. };
            assert!(
                matches!(scene.items.last(),Some(Item::Rect(Box2(x,y,_,h),..)) if *x==expected && y+h==350.)
            );
        }
    }

    #[test]
    fn incomplete_depth_series_and_missing_values_fail() {
        for body in [
            "<ser/><ser/>",
            "<ser><val/></ser><shape val='pyramid'/>",
            "<ser><val/></ser><grouping val='percentStacked'/>",
            "<shape val='cylinder'/>",
            "<grouping val='stacked'/>",
        ] {
            let xml = format!("<chart><bar3DChart><barDir val='col'/>{body}</bar3DChart></chart>");
            let doc = parse(&xml).unwrap();
            let root = doc.root_element();
            assert!(matches!(
                View::read(root, child(root, "bar3DChart").unwrap()),
                Err(BAD)
            ));
        }
    }
}
