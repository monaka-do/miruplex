use super::*;

impl Chart<'_> {
    pub(super) fn draw_pie(
        &self,
        scene: &mut Scene,
        layout: &Layout,
        series: &Series,
    ) -> Result<()> {
        let Series {
            values: ys,
            labels:
                Labels {
                    show_value: show,
                    show_percent: pct,
                    ..
                },
            ..
        } = series;
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        if let Some(view) = self.solid {
            view.pie(
                scene,
                if self.solid_key {
                    Box2(x, y + layout.heading_h, w, h - layout.heading_h)
                } else {
                    Box2(l, t, pw, ph)
                },
                solid::Pie {
                    values: ys,
                    labels: &self.labels,
                    colors: &self.point_colors,
                    show: *show,
                    percent: *pct,
                },
                layout.size,
            )?;
            return Ok(());
        }
        let sum: f64 = ys.iter().sum();
        if self.sets.len() != 1 || sum <= 0. || ys.iter().any(|v| *v < 0.) {
            return Err(BAD);
        }
        let (cx, cy, r) = if self.legend.is_none() && !*show && !*pct {
            (
                x + w / 2.,
                y + layout.heading_h + (h - layout.heading_h) / 2.,
                w.min(h - layout.heading_h) * 0.47,
            )
        } else if layout.compact {
            (
                x + w * 0.5,
                t + ph * 0.5,
                ph.min(pw) * if self.hole.is_some() { 0.46 } else { 0.395 },
            )
        } else {
            (l + pw * 0.27, t + ph / 2., (pw * 0.24).min(ph / 2.))
        };
        let angle = find(self.plot, "firstSliceAng")
            .and_then(|n| attr(n, "val").parse::<u16>().ok())
            .unwrap_or(0);
        let mut a = (angle as f64 - 90.).to_radians();
        let key_size = layout.size.min(12.);
        let key_width = |v: &str| label_width(v, key_size) + 22.;
        let mut key_x = x + (w - self.labels.iter().map(|s| key_width(s)).sum::<f64>()) / 2.;
        for (i, v) in ys.iter().enumerate() {
            let b = a + std::f64::consts::TAU * v / sum;
            let color = series
                .point_fills
                .get(&i)
                .cloned()
                .unwrap_or_else(|| accent(scene, i));
            if let Some(ratio) = self.hole {
                if *v > 0. {
                    let path = sector(cx, cy, r, ratio, a, b);
                    scene.push(Item::Path(path, color.clone()))?;
                }
            } else if *v == sum {
                scene.push(Item::Oval(
                    Box2(cx - r, cy - r, r * 2., r * 2.),
                    color.clone(),
                    "none".into(),
                ))?
            } else if *v > 0. {
                scene.push(Item::Path(
                    format!(
                        "M {cx} {cy} L {} {} A {r} {r} 0 {} 1 {} {} Z",
                        cx + r * a.cos(),
                        cy + r * a.sin(),
                        u8::from(*v > sum / 2.),
                        cx + r * b.cos(),
                        cy + r * b.sin()
                    ),
                    color.clone(),
                ))?
            }
            if layout.compact {
                let baseline = y + h - layout.size * 1.12;
                scene.push(Item::Rect(
                    Box2(
                        key_x,
                        baseline - key_size * 0.69,
                        key_size * 0.6,
                        key_size * 0.6,
                    ),
                    color,
                    "none".into(),
                    0.,
                ))?;
                scene.push(Item::Label(
                    key_x + key_size * 0.9,
                    baseline,
                    key_size,
                    layout.ink.into(),
                    self.labels[i].to_owned(),
                    false,
                ))?;
                key_x += key_width(self.labels[i]);
                if (*show || *pct) && *v > 0. {
                    let radius = r * (self.hole.unwrap_or(0.5) + 1.) / 2.;
                    let theta = (a + b) / 2.;
                    centered(
                        scene,
                        pie_value(*v, sum, *show, *pct),
                        cx + radius * theta.cos(),
                        cy + radius * theta.sin() + layout.size * 0.3,
                        layout.size * 0.9,
                        r * 0.8,
                        layout.ink,
                    )?;
                }
            } else if self.legend.is_some() || *show || *pct {
                scene.push(Item::Label(
                    l + pw * 0.56,
                    t + layout.size * 1.35 * (i + 1) as f64,
                    layout.size,
                    color,
                    format!(
                        "{}  {}",
                        self.labels
                            .get(i)
                            .map(|s| (*s).to_owned())
                            .unwrap_or_else(|| (i + 1).to_string()),
                        pie_value(*v, sum, *show, *pct)
                    ),
                    true,
                ))?;
            }
            a = b;
        }
        Ok(())
    }
    pub(super) fn draw_radar(&self, scene: &mut Scene, layout: &Layout, j: usize) -> Result<()> {
        let series = &self.sets[j];
        let ys = &series.values;
        let c = series.color.as_str();
        let scale = self.axes.y[series.side];
        let Box2(l, t, pw, ph) = layout.area;
        let rad = pw.min(ph) * 0.38;
        let coord = |i: usize, frac: f64| {
            let angle = std::f64::consts::TAU * i as f64 / self.count as f64;
            (
                l + pw * 0.5 + rad * frac * angle.sin(),
                t + ph * 0.5 - rad * frac * angle.cos(),
            )
        };
        for i in 0..self.count {
            let next = (i + 1) % self.count;
            if j == 0 {
                let (a, b) = coord(i, 1.);
                scene.push(Item::Line(
                    l + pw * 0.5,
                    t + ph * 0.5,
                    a,
                    b,
                    "#aabacc".into(),
                ))?;
                for k in 1..=4 {
                    let (x, y) = coord(i, k as f64 / 4.);
                    let (u, v) = coord(next, k as f64 / 4.);
                    scene.push(Item::Line(x, y, u, v, "#dbe3ec".into()))?;
                }
                let (x, y) = coord(i, 1.2);
                centered(
                    scene,
                    self.labels
                        .get(i)
                        .map(|s| (*s).to_owned())
                        .unwrap_or_else(|| (i + 1).to_string()),
                    x,
                    y + layout.size * 0.35,
                    layout.size,
                    pw * 0.27,
                    layout.ink,
                )?;
            }
            let (a, b) = coord(i, scale.fraction(ys[i]));
            let (x, y) = coord(next, scale.fraction(ys[next]));
            scene.push(Item::Line(a, b, x, y, c.into()))?;
            scene.push(Item::Oval(
                Box2(a - 2., b - 2., 4., 4.),
                c.into(),
                "none".into(),
            ))?;
        }
        Ok(())
    }
}
// Two arcs per boundary handle the single nonzero slice as well.
pub(super) fn sector(cx: f64, cy: f64, r: f64, hole: f64, a: f64, b: f64) -> String {
    let mid = (a + b) * 0.5;
    let pt = |k: f64, t: f64| format!("{} {}", cx + k * t.cos(), cy + k * t.sin());
    let q = r * hole;
    format!(
        "M {} A {r} {r} 0 0 1 {} A {r} {r} 0 0 1 {} L {} A {q} {q} 0 0 0 {} A {q} {q} 0 0 0 {} Z",
        pt(r, a),
        pt(r, mid),
        pt(r, b),
        pt(q, b),
        pt(q, mid),
        pt(q, a)
    )
}
