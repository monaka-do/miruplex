use super::*;

pub(super) struct CompactLegend {
    left: f64,
    scale: f64,
    offset: f64,
}
fn slot(title: &str, size: f64) -> f64 {
    label_width(title, size) + size * 1.6
}

impl Chart<'_> {
    pub(super) fn titles(&mut self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        if let Some(text) = self.heading.take() {
            centered(
                scene,
                text,
                x + w / 2.,
                y + layout.size
                    * if layout.compact || self.solid_key {
                        2.3
                    } else {
                        1.15
                    },
                layout.size
                    * if layout.compact || self.solid_key {
                        1.63
                    } else {
                        1.16
                    },
                w,
                if self.solid_key { "#101010" } else { "#162d52" },
            )?;
        }
        for axis in self
            .plot
            .children()
            .filter(|n| matches!(n.tag_name().name(), "catAx" | "valAx" | "dateAx"))
        {
            if let Some(title) = child(axis, "title") {
                let pos = attr(child(axis, "axPos").ok_or(BROKEN)?, "val");
                let text = caption(title)?;
                match pos {
                    "b" | "t" => centered(
                        scene,
                        text,
                        l + pw / 2.,
                        y + h - layout.size * if layout.bottom { 1.8 } else { 0.2 },
                        layout.size * 0.85,
                        pw,
                        "#334766",
                    )?,
                    "l" | "r" => {
                        let cx = if pos == "l" {
                            l - layout.size * 3.5
                        } else {
                            l + pw + layout.size * 3.6
                        };
                        let cy = t + ph / 2.;
                        scene.push(Item::Group(format!("rotate(-90 {cx} {cy})")))?;
                        centered(scene, text, cx, cy, layout.size * 0.85, ph, "#334766")?;
                        scene.push(Item::End)?;
                    }
                    _ => return Err(BAD),
                }
            }
        }
        if pw <= 0. || ph <= 0. {
            return Err(BAD);
        }
        Ok(())
    }
    pub(super) fn draw_axes(&self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let Box2(l, t, pw, ph) = layout.area;
        if self.sets[0].kind != ChartKind::Pie && !self.radar {
            if self.horizontal {
                if !self.axes.y[0].hidden {
                    for (fraction, text) in self.axes.y[0].ticks()? {
                        let u = l + pw * fraction;
                        scene.push(Item::Line(
                            u,
                            t,
                            u,
                            t + ph,
                            if layout.compact { "#999999" } else { "#e4ebf6" }.into(),
                        ))?;
                        centered(
                            scene,
                            text,
                            u,
                            t + ph + layout.size * 1.4,
                            layout.size,
                            pw / 5.,
                            layout.ink,
                        )?;
                    }
                }
                let axis = l + self.axes.y[0].fraction(0.) * pw;
                scene.push(Item::Line(axis, t, axis, t + ph, layout.ink.into()))?;
            } else {
                for side in 0..=usize::from(self.axes.dual) {
                    let scale = self.axes.y[side];
                    let zero = t + ph * (1. - scale.fraction(0.));
                    let color = if self.axes.dual && !layout.compact {
                        self.sets
                            .iter()
                            .find(|s| s.side == side)
                            .ok_or(BROKEN)?
                            .color
                            .as_str()
                    } else {
                        layout.ink
                    };
                    if side == 0 {
                        scene.push(Item::Line(l, zero, l + pw, zero, "#b1c3dd".into()))?;
                    }
                    if scale.hidden {
                        continue;
                    }
                    for (fraction, label) in scale.ticks()? {
                        let line_y = t + ph * (1. - fraction);
                        if side == 0 && (line_y - zero).abs() > 1. {
                            if self.analytical {
                                scene.push(Item::Drawing(
                                    format!("M{l} {line_y} L{} {line_y}", l + pw),
                                    "none".into(),
                                    "#666666".into(),
                                    0.8,
                                ))?;
                            } else {
                                scene.push(Item::Line(
                                    l,
                                    line_y,
                                    l + pw,
                                    line_y,
                                    if layout.compact { "#999999" } else { "#e4ebf6" }.into(),
                                ))?;
                            }
                        }
                        let font = layout.size.min(layout.size * 4.3 / label.len() as f64);
                        let tx = if side == 0 {
                            l - if layout.compact {
                                label_width(&label, font) + layout.size * 0.65
                            } else {
                                layout.size * 3.
                            }
                        } else {
                            l + pw + layout.size * 0.55
                        };
                        scene.push(Item::Label(
                            tx,
                            line_y + font * 0.32,
                            font,
                            color.into(),
                            label,
                            false,
                        ))?;
                    }
                }
            }
        }
        if self.scatter {
            for (fraction, label) in self.axes.x.ticks()? {
                scene.push(Item::Label(
                    l + pw * fraction - layout.size * 0.28 * label.len() as f64,
                    t + ph + layout.size * 1.45,
                    layout.size,
                    layout.ink.into(),
                    label,
                    false,
                ))?;
            }
        }
        Ok(())
    }
    pub(super) fn compact_legend(&self, layout: &Layout) -> Option<CompactLegend> {
        if !layout.compact || self.analytical || self.vary || self.axes.dual {
            return None;
        }
        let Box2(x, _, w, _) = layout.bounds;
        let total = self
            .sets
            .iter()
            .map(|s| slot(s.title, layout.size))
            .sum::<f64>();
        let scale = (layout.area.2 / total).min(1.);
        Some(CompactLegend {
            left: x + (w - total * scale) / 2.,
            scale,
            offset: 0.,
        })
    }
    pub(super) fn legend_entry(
        &self,
        scene: &mut Scene,
        layout: &Layout,
        j: usize,
        legend: Option<&mut CompactLegend>,
    ) -> Result<()> {
        let series = &self.sets[j];
        let Series { title, side, .. } = series;
        let c = series.color.as_str();
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, _) = layout.area;
        let (kx, ky, kw) = if let Some(legend) = legend {
            let width = slot(title, layout.size);
            let left = legend.left + legend.offset * legend.scale;
            legend.offset += width;
            (left, y + h - layout.size * 1.12, width * legend.scale)
        } else if layout.side_legend {
            (
                if self.legend_pos == "l" {
                    x
                } else {
                    x + w - layout.side_w
                },
                t + layout.size * 1.6 * (j + 1) as f64,
                layout.side_w,
            )
        } else {
            let width = pw / self.sets.len() as f64;
            (
                l + j as f64 * width,
                if layout.bottom {
                    y + h - layout.size * if layout.compact { 1.12 } else { 0.15 }
                } else {
                    y + layout.heading_h + layout.size
                },
                width,
            )
        };
        if self.vary
            && self.analytical
            && layout.bottom
            && !self.labels.is_empty()
            && self.labels.len() <= 10
            && !series.overlay.has_curve()
        {
            let delta = kw / self.labels.len() as f64;
            for (i, label) in self.labels.iter().enumerate() {
                let u = kx + delta * i as f64;
                scene.push(Item::Rect(
                    Box2(
                        u,
                        ky - layout.size * 0.7,
                        layout.size * 0.65,
                        layout.size * 0.65,
                    ),
                    accent(scene, i),
                    "none".into(),
                    0.,
                ))?;
                scene.push(Item::Label(
                    u + layout.size * 0.8,
                    ky,
                    layout.size * 0.9,
                    layout.ink.into(),
                    (*label).to_owned(),
                    false,
                ))?;
            }
        } else if (self.axes.dual || (self.legend.is_some() && !title.is_empty()))
            && (!self.stock || layout.bottom)
            && !(self.pie && (layout.compact || self.solid_key))
        {
            let key = if self.axes.dual {
                format!("{}（{}軸）", title, if *side == 0 { "左" } else { "右" })
            } else {
                title.to_string()
            };
            let mark = if layout.compact {
                layout.size * 0.8
            } else if self.legend.is_some() {
                layout.size * 1.2
            } else {
                0.
            };
            let font = layout.size.min((kw - mark) / label_width(&key, 1.).max(1.));
            if font < 3. || ky > y + h {
                return Err(BAD);
            }
            if mark > 0. {
                scene.push(Item::Rect(
                    Box2(kx, ky - font * 0.77, font * 0.77, font * 0.77),
                    c.into(),
                    "none".into(),
                    2.,
                ))?;
            }
            if layout.bottom && series.overlay.has_curve() {
                let start = kx + kw * 0.36;
                scene.push(Item::Line(
                    start,
                    ky - font * 0.35,
                    start + font * 2.,
                    ky - font * 0.35,
                    "#C00000".into(),
                ))?;
                scene.push(Item::Label(
                    start + font * 2.3,
                    ky,
                    font,
                    layout.ink.into(),
                    series.overlay.name.clone(),
                    false,
                ))?;
            }
            scene.push(Item::Label(
                kx + mark,
                ky,
                font,
                if layout.compact { layout.ink } else { c }.into(),
                key,
                !layout.compact,
            ))?;
        }
        Ok(())
    }
}
