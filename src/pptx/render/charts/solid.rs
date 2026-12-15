// Static projection of box bars and an unseparated, single-series pie.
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
        if pie {
            if pitch <= 0.
                || chart
                    .descendants()
                    .any(|n| n.has_tag_name("explosion") && attr(n, "val") != "0")
            {
                return Err(BAD);
            }
        } else {
            let grouping = child(chart, "grouping")
                .map(|n| attr(n, "val"))
                .unwrap_or("standard");
            if !matches!(grouping, "clustered" | "standard")
                || (grouping == "standard"
                    && chart.children().filter(|s| s.has_tag_name("ser")).count() > 1)
                || chart
                    .descendants()
                    .any(|n| n.has_tag_name("shape") && attr(n, "val") != "box")
                || !child(chart, "barDir").is_some_and(|n| matches!(attr(n, "val"), "bar" | "col"))
                || (yaw >= 90. && yaw <= 270.)
                || pitch.abs() >= 90.
            {
                return Err(BAD);
            }
        }
        Ok(Self {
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
        let rx = (w * 0.265).min(h * 0.96 / (2. * ratio + thick));
        let ry = rx * ratio;
        let dz = rx * thick;
        let cx = l + w * 0.285;
        let cy = t + (h - dz) / 2.;
        let point = |a: f64| (cx + rx * a.cos(), cy + ry * a.sin());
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
    fn unsupported_depth_series_and_non_box_shapes_fail() {
        for body in [
            "<ser/><ser/>",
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
