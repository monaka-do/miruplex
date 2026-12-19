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
                if self.solid_key || self.legend.is_none() && !*show && !*pct {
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
                    legend: self.legend.is_some(),
                    ink: layout.ink,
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
    // CT-136. Put the grid rings behind the fills and the spokes and tick
    // labels in front. Later series cover earlier ones in document order.
    fn filled_radar(&self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let chart = child(self.plot, "radarChart").ok_or(BROKEN)?;
        let scale = self.axes.y[self.sets[0].side];
        let ticks = scale.ticks()?;
        let Box2(l, t, w, h) = if self.legend.is_none() && layout.heading_h == 0. {
            layout.bounds
        } else {
            layout.area
        };
        let size = layout.size.min(w.min(h) / 10.).max(3.);
        let rad = (w.min(h) * 0.5 - 2. * size).max(0.);
        let (cx, cy) = (l + w * 0.5, t + h * 0.5);
        let coord = |i: usize, f: f64| {
            let angle = std::f64::consts::TAU * i as f64 / self.count as f64;
            let x = if self.axes.reverse_categories {
                -angle.sin()
            } else {
                angle.sin()
            };
            (cx + rad * f * x, cy - rad * f * angle.cos())
        };
        let polygon = |points: &[f64]| {
            let mut d = String::new();
            for (i, &f) in points.iter().enumerate() {
                let (x, y) = coord(i, f);
                let op = if i == 0 { 'M' } else { 'L' };
                write!(d, "{op}{x:.4} {y:.4}").unwrap();
            }
            d.push('Z');
            d
        };
        if child(self.plot, "valAx")
            .and_then(|a| child(a, "majorGridlines"))
            .is_some()
        {
            for &(f, _) in &ticks {
                if f > 0. {
                    scene.push(Item::Drawing(
                        polygon(&vec![f; self.count]),
                        "none".into(),
                        layout.ink.into(),
                        1.,
                    ))?;
                }
            }
        }
        // CT-142. Chart style 18 (118 in Chart 2010) casts a soft shadow
        // under each series. An explicit effect list takes precedence.
        let shadow = self
            .plot
            .parent_element()
            .and_then(|p| p.parent_element())
            .and_then(|root| find(root, "style"))
            .is_some_and(|s| matches!(attr(s, "val"), "18" | "118"));
        let sources = chart.children().filter(|s| s.has_tag_name("ser"));
        for (series, source) in self.sets.iter().zip(sources) {
            let props = child(source, "spPr");
            let pts: Vec<_> = series.values.iter().map(|v| scale.fraction(*v)).collect();
            let d = polygon(&pts);
            if props.is_none_or(|n| child(n, "noFill").is_none()) {
                let opacity = props
                    .and_then(|n| child(n, "solidFill"))
                    .and_then(|n| scene.paint(n).ok())
                    .map_or(1., |(_, a)| a);
                if let Some(p) = props.filter(|n| child(*n, "effectLst").is_some()) {
                    scene.effect(scene.items.len(), p)?;
                    scene.extra(scene.items.len(), format!(" opacity='{opacity}'"));
                    scene.push(Item::Path(d.clone(), series.color.clone()))?;
                } else if shadow {
                    scene.extra(
                        scene.items.len(),
                        format!(" opacity='{opacity}' data-effect='1,4,0,3,0,0.35'"),
                    );
                    scene.push(Item::Path(d.clone(), series.color.clone()))?;
                } else {
                    scene.push(Item::Pixels(d.clone(), series.color.clone(), opacity))?;
                }
            }
            if let Some(line) = props
                .and_then(|n| child(n, "ln"))
                .filter(|l| child(*l, "noFill").is_none())
            {
                scene.pen(
                    d,
                    &scene.color(line, &series.color),
                    number(line, "w").unwrap_or(1.).clamp(0., 168.),
                    line,
                )?;
            }
        }
        let axis = child(self.plot, "catAx");
        for i in 0..self.count {
            let (x, y) = coord(i, 1.);
            if axis.and_then(|a| child(a, "majorGridlines")).is_some() {
                scene.push(Item::Drawing(
                    format!("M{cx:.4} {cy:.4} L{x:.4} {y:.4}"),
                    "none".into(),
                    layout.ink.into(),
                    1.,
                ))?;
            }
            if !axis.is_some_and(|a| enabled(a, "delete")) {
                let label = self
                    .labels
                    .get(i)
                    .map(|s| (*s).to_owned())
                    .unwrap_or_else(|| (i + 1).to_string());
                let font = size
                    .min((w * 0.5 - rad - size * 0.2) / label_width(&label, 1.).max(1.))
                    .max(3.);
                let width = label_width(&label, font);
                let (x, y) = if (x - cx).abs() < 0.001 {
                    (x - width * 0.5, y + if y < cy { -font } else { font })
                } else if x < cx {
                    (x - font * 0.2 - width, y)
                } else {
                    (x + font * 0.2, y)
                };
                scene.push(Item::Label(
                    x,
                    y + font * 0.3,
                    font,
                    layout.ink.into(),
                    label,
                    false,
                ))?;
            }
        }
        if !scale.hidden {
            for (fraction, label) in ticks {
                let (x, y) = coord(0, fraction);
                scene.push(Item::Label(
                    x - size - label_width(&label, size),
                    y + size * 0.35,
                    size,
                    layout.ink.into(),
                    label,
                    false,
                ))?;
            }
        }
        Ok(())
    }

    pub(super) fn draw_radar(&self, scene: &mut Scene, layout: &Layout, j: usize) -> Result<()> {
        let series = &self.sets[j];
        if series.kind == ChartKind::Area {
            // The filled chart has shared gridlines above and below the series.
            return if j == 0 {
                self.filled_radar(scene, layout)
            } else {
                Ok(())
            };
        }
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

#[cfg(test)]
mod tests {
    use super::*;

    const RADAR: &str = r#"<chart><plotArea><radarChart><radarStyle val="filled"/>
        <ser><spPr><solidFill><srgbClr val="135790"><alpha val="40000"/></srgbClr></solidFill>
        <ln><solidFill><srgbClr val="999999"/></solidFill></ln></spPr>
        <val><ptCount val="3"/><pt idx="0"><v>3</v></pt><pt idx="1"><v>5</v></pt><pt idx="2"><v>2</v></pt></val></ser>
        <ser><spPr><solidFill><srgbClr val="ABCDEF"/></solidFill></spPr>
        <val><ptCount val="3"/><pt idx="0"><v>4</v></pt><pt idx="1"><v>2</v></pt><pt idx="2"><v>3</v></pt></val></ser>
        <axId val="1"/><axId val="2"/></radarChart>
        <catAx><axId val="1"/><majorGridlines/></catAx>
        <valAx><axId val="2"/><scaling/><axPos val="l"/><majorGridlines/></valAx>
        </plotArea></chart>"#;

    fn render(xml: &str) -> Scene {
        let doc = parse(xml).unwrap();
        let mut scene = Scene::default();
        draw(&mut scene, doc.root_element(), Box2(0., 0., 600., 300.)).unwrap();
        scene
    }

    #[test]
    fn ct136_filled_radar_uses_series_paint_and_grid_order() {
        let scene = render(RADAR);
        let polygons: Vec<_> = scene
            .items
            .iter()
            .enumerate()
            .filter_map(|(i, item)| match item {
                Item::Pixels(d, paint, a) => Some((i, d.as_str(), paint.as_str(), *a)),
                _ => None,
            })
            .collect();
        assert_eq!(polygons.len(), 2);
        assert_eq!((polygons[0].2, polygons[0].3), ("#135790", 0.4));
        assert_eq!((polygons[1].2, polygons[1].3), ("#ABCDEF", 1.));
        assert!(polygons
            .iter()
            .all(|(_, d, _, _)| d.ends_with('Z') && d.matches('L').count() == 2));
        assert!(scene.items[..polygons[0].0]
            .iter()
            .any(|it| matches!(it,Item::Drawing(d,..) if d.ends_with('Z'))));
        assert!(scene.items[polygons[1].0 + 1..]
            .iter()
            .any(|it| matches!(it,Item::Label(_,_,_,_,s,_) if s=="6")));
        assert!(!scene.items.iter().any(|it| matches!(it, Item::Oval(..))));
    }

    #[test]
    fn ct136_marker_radar_stays_unfilled() {
        let scene = render(&RADAR.replace("filled", "marker"));
        assert!(!scene.items.iter().any(|it| matches!(it, Item::Pixels(..))));
        assert_eq!(
            scene
                .items
                .iter()
                .filter(|it| matches!(it, Item::Oval(..)))
                .count(),
            6
        );
        assert!(scene
            .items
            .iter()
            .any(|it| matches!(it,Item::Line(_,_,_,_,ink) if ink=="#999999")));
    }
}
