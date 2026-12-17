// Static projections for classic DrawingML 3D charts.
use super::*;
use std::f64::consts::{FRAC_PI_2, PI, TAU};

fn setting(node: Option<N>, key: &str, fallback: f64, min: f64, max: f64) -> Result<f64> {
    let Some(n) = node.and_then(|n| child(n, key)) else {
        return Ok(fallback);
    };
    let raw = attr(n, "val");
    let raw = if key == "depthPercent" {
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
            if yaw >= 90. && yaw <= 270. || pitch.abs() >= 90. {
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
        values: &[f64],
        labels: &[String],
        colors: &[String],
        size: f64,
        (show, percent): (bool, bool),
    ) -> Result<()> {
        let Box2(l, t, w, h) = plot;
        let sum: f64 = values.iter().sum();
        if labels.len() != values.len()
            || colors.len() != values.len()
            || sum <= 0.
            || values.iter().any(|v| *v < 0.)
        {
            return Err(BAD);
        }
        let font = size.min(h / (values.len() as f64 * 1.8));
        if font < 6. {
            return Err(BAD);
        }
        let ratio = self.pitch.sin();
        let thick = (0.24 * self.depth).min(0.7) * self.pitch.cos();
        let rx = (w * 0.265).min(h * 0.96 / (2. * ratio + thick)) / (1. + self.explode);
        let ry = rx * ratio;
        let dz = rx * thick;
        let cx = l + w * 0.285;
        let cy = t + (h - dz) / 2.;

        let start = self.yaw - FRAC_PI_2;
        let mut angle = start;
        let mut tops = Vec::new();
        let mut cumulative = 0.;
        for (i, &value) in values.iter().enumerate() {
            let color = &colors[i];
            let part = pie_value(value, sum, show, percent);
            let row = format!("{}   {}", labels[i], part);
            let row_font = font.min(w * 0.32 / label_width(&row, 1.).max(1.));
            if row_font < 5. {
                return Err(BAD);
            }
            let y = t + h / 2. + (i as f64 - (values.len() - 1) as f64 / 2.) * font * 1.8;
            scene.push(Item::Rect(
                Box2(l + w * 0.62, y - font * 0.72, font * 0.78, font * 0.78),
                color.clone(),
                "none".into(),
                2.,
            ))?;
            scene.push(Item::Label(
                l + w * 0.62 + font * 1.3,
                y,
                row_font,
                "#142343".into(),
                row,
                true,
            ))?;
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

#[cfg(test)]
mod tests {
    use super::*;

    fn view(yaw: f64) -> View {
        View {
            pitch: 35f64.to_radians(),
            yaw: yaw.to_radians(),
            depth: 1.,
            perspective: 0.,
            explode: 0.,
        }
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
                &[5., 0.],
                &["one".into(), "two".into()],
                &["#ff0000".into(), "#0000ff".into()],
                18.,
                (true, true),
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

impl View {
    pub(super) fn layers(
        self,
        scene: &mut Scene,
        chart: N,
        Box2(x, y, w, h): Box2,
        scale: axes::Scale,
        rows: &[(&[f64], &str, &str)],
        labels: &[String],
        bases: &[Vec<f64>],
    ) -> Result<()> {
        let surface = chart.has_tag_name("surface3DChart");
        let bar = chart.has_tag_name("bar3DChart");
        let area = chart.has_tag_name("area3DChart");
        let shape = child(chart, "shape")
            .map(|v| attr(v, "val"))
            .unwrap_or("box");
        let horiz = child(chart, "barDir").is_some_and(|v| attr(v, "val") == "bar");
        let clustered = child(chart, "grouping").is_some_and(|n| attr(n, "val") == "clustered");
        let n = rows[0].0.len();
        let m = rows.len();
        if n < 2
            || (surface && m < 2)
            || (!bar && (!bases.is_empty() || horiz))
            || rows.iter().any(|s| s.0.len() != n)
            || (horiz && shape != "cylinder")
            || (!horiz && shape == "cylinder")
            || enabled(chart, "wireframe")
        {
            return Err(BAD);
        }
        let font = (w * 0.037).min(h * 0.078).min(h * 0.75 / m as f64);
        if font < 3. {
            return Err(BAD);
        }
        let left = x + w * 0.11;
        let bottom = y + h * 0.84;
        let spread = if clustered || !bases.is_empty() {
            0.24
        } else {
            self.depth.min(1.4)
        };
        let dx = w * 0.38 * self.yaw.sin() * spread;
        let dy = h * 0.78 * self.pitch.sin() * spread;
        let pw = w * 0.66 - dx.abs();
        let ph = h * 0.75 - dy.abs();
        if pw <= 0. || ph <= 0. {
            return Err(BAD);
        }
        let project = |u: f64, v: f64, z: f64| {
            let shrink = 1. / (1. + self.perspective * 0.55 * z);
            (
                left + (-dx).max(0.) + dx * z + pw * (0.5 + (u - 0.5) * shrink),
                bottom + dy.min(0.) - dy * z - ph * (0.5 + (v - 0.5) * shrink),
            )
        };
        let ink = "#34455b";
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
            line(scene, p, q, "#ccd6e2")?;
            line(
                scene,
                q,
                project(if horiz { a } else { 1. }, if horiz { 1. } else { b }, 1.),
                "#ccd6e2",
            )?;
            centered(
                scene,
                label,
                p.0 - if horiz { 0. } else { font * 1.4 },
                p.1 + font * if horiz { 1.25 } else { 0.3 },
                font * 0.8,
                font * 2.7,
                ink,
            )?;
        }
        for i in 0..n {
            let t = if bar {
                (i as f64 + 0.5) / n as f64
            } else {
                i as f64 / (n - 1) as f64
            };
            let p = if horiz {
                project(0., t, 0.)
            } else {
                project(t, 0., 0.)
            };
            centered(
                scene,
                labels
                    .get(i)
                    .cloned()
                    .unwrap_or_else(|| (i + 1).to_string()),
                p.0 - if horiz { font * 1.4 } else { 0. },
                p.1 + font * if horiz { 0.3 } else { 1.25 },
                font * 0.85,
                pw / n as f64,
                ink,
            )?;
        }
        let palette = ["#416ab0", "#c34446", "#88b449", "#7754a0"];
        let min = rows
            .iter()
            .flat_map(|r| r.0.iter().copied())
            .fold(f64::INFINITY, f64::min);
        let max = rows
            .iter()
            .flat_map(|r| r.0.iter().copied())
            .fold(f64::NEG_INFINITY, f64::max);
        let cut = |k: usize| min + (max - min) * k as f64 / 4.;
        if surface && max <= min {
            return Err(BAD);
        }
        for j in 0..if surface { 4 } else { m } {
            let cy = y + h * 0.16 + j as f64 * font * 1.35;
            let (text, color) = if surface {
                (format!("{}–{}", tick(cut(j)), tick(cut(j + 1))), palette[j])
            } else {
                (rows[j].1.to_string(), rows[j].2)
            };
            scene.push(Item::Rect(
                Box2(x + w * 0.8, cy, font * 0.65, font * 0.65),
                color.into(),
                "none".into(),
                0.,
            ))?;
            let size = font.min(w * 0.16 / label_width(&text, 1.).max(1.));
            if size < 3. {
                return Err(BAD);
            }
            scene.push(Item::Label(
                x + w * 0.8 + font,
                cy + font * 0.65,
                size,
                ink.into(),
                text,
                false,
            ))?;
        }
        let vertex = |j: usize, i: usize| {
            project(
                i as f64 / (n - 1) as f64,
                scale.fraction(rows[j].0[i]),
                j as f64 / (m - 1).max(1) as f64,
            )
        };
        for j in (0..m).rev() {
            let (values, _, color) = rows[j];
            if surface {
                if j == 0 {
                    continue;
                }
                for i in 1..n {
                    let corners = [(j, i - 1), (j, i), (j - 1, i), (j - 1, i - 1)];
                    let mut path = String::new();
                    let mut mean = 0.;
                    for (row, col) in corners {
                        let (a, b) = vertex(row, col);
                        write!(path, "{} {a} {b} ", if path.is_empty() { "M" } else { "L" })
                            .map_err(|_| LIMIT)?;
                        mean += rows[row].0[col] * 0.25;
                    }
                    path.push('Z');
                    let band = (1..4).filter(|&k| mean >= cut(k)).count();
                    scene.push(Item::Drawing(
                        path,
                        palette[band].into(),
                        "#dddde6".into(),
                        0.7,
                    ))?;
                }
            } else if bar {
                let z = if clustered || !bases.is_empty() {
                    0.
                } else {
                    j as f64 / m as f64
                };
                let mut boxes = Vec::new();
                for (i, &value) in values.iter().enumerate() {
                    let base = if bases.is_empty() { 0. } else { bases[j][i] };
                    let slot = if clustered {
                        (j as f64 + 0.5) / m as f64
                    } else {
                        0.5
                    };
                    let u = (i as f64 + 0.12 + slot * 0.76) / n as f64;
                    let radius = 0.31 * (if horiz { ph } else { pw })
                        / n as f64
                        / if clustered { m as f64 } else { 1. };
                    if value == base {
                        continue;
                    }
                    if horiz {
                        let (a, b) = project(scale.fraction(base), u, z);
                        let (c, _) = project(scale.fraction(value), u, z);
                        let cap = (radius * 0.34).min((c - a).abs() * 0.4);
                        scene.push(Item::Rect(
                            Box2(a.min(c), b - radius, (a - c).abs(), radius * 2.),
                            color.into(),
                            "none".into(),
                            0.,
                        ))?;
                        scene.push(Item::Oval(
                            Box2(c - cap, b - radius, 2. * cap, radius * 2.),
                            shade(color, -0.24)?,
                            "none".into(),
                        ))?;
                        line(
                            scene,
                            (a, b - radius * 0.55),
                            (c, b - radius * 0.55),
                            &shade(color, 0.36)?,
                        )?;
                    } else {
                        let (a, b) = project(u, scale.fraction(base), z);
                        let (_, tip) = project(u, scale.fraction(value), z);
                        if shape == "cone" {
                            let ry = radius * 0.35;
                            scene.push(Item::Oval(
                                Box2(a - radius, b - ry, radius * 2., ry * 2.),
                                shade(color, -0.2)?,
                                "none".into(),
                            ))?;
                            scene.push(Item::Path(
                                format!(
                                    "M {} {b} L {a} {tip} L {} {b} A {radius} {ry} 0 0 1 {} {b} Z",
                                    a - radius,
                                    a + radius,
                                    a - radius
                                ),
                                color.into(),
                            ))?;
                            scene.push(Item::Path(
                                format!(
                                    "M {a} {tip} L {} {b} L {} {} Z",
                                    a + radius,
                                    a + radius * 0.35,
                                    b + ry
                                ),
                                shade(color, -0.24)?,
                            ))?;
                        } else {
                            boxes.push((
                                Box2(a - radius, b.min(tip), radius * 2., (b - tip).abs()),
                                color.to_owned(),
                            ));
                        }
                    }
                }
                if !boxes.is_empty() {
                    self.bars(scene, Box2(left, bottom - ph, pw, ph), false, boxes)?
                }
            } else {
                let z = j as f64 / (m - 1).max(1) as f64;
                let (x0, y0) = project(0., scale.fraction(0.), z);
                let mut path = format!("M {x0} {y0}");
                for i in 0..n {
                    let (a, b) = vertex(j, i);
                    if area {
                        write!(path, " L {a} {b}").map_err(|_| LIMIT)?;
                    } else if i > 0 {
                        let (u, v) = vertex(j, i - 1);
                        let thick = font * 0.32;
                        scene.push(Item::Drawing(
                            format!(
                                "M {u} {v} L {a} {b} L {} {} L {} {} Z",
                                a + thick,
                                b - thick,
                                u + thick,
                                v - thick
                            ),
                            color.into(),
                            shade(color, -0.24)?,
                            1.2,
                        ))?;
                        line(scene, (u, v), (a, b), color)?;
                    }
                }
                if area {
                    let (a, b) = project(1., scale.fraction(0.), z);
                    write!(path, " L {a} {b} Z").map_err(|_| LIMIT)?;
                    scene.push(Item::Drawing(path, color.into(), shade(color, -0.3)?, 2.))?;
                }
            }
        }
        Ok(())
    }
}
