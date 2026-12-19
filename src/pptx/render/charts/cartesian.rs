use super::*;

impl Chart<'_> {
    fn category_label(
        &self,
        layout: &Layout,
        i: usize,
        slot_index: usize,
        u: f64,
        scale: axes::Scale,
        zero: f64,
    ) -> Item {
        let Box2(l, t, pw, ph) = layout.area;
        let text = self
            .labels
            .get(i)
            .map(|s| (*s).to_owned())
            .unwrap_or_else(|| (i + 1).to_string());
        let label_size = if self.horizontal {
            layout
                .size
                .min(layout.category_width.max(layout.size * 2.5) / label_width(&text, 1.).max(1.))
                .min(ph / self.count as f64 * 0.85)
        } else {
            layout.size
        };
        let (ax, ay) = if self.horizontal {
            (
                if layout.compact && layout.inside {
                    l + pw * scale.fraction(0.) - layout.size * 2.4
                } else {
                    l - label_width(&text, label_size) - layout.size * 0.45
                },
                t + ph * (1. - (slot_index as f64 + 0.5) / self.count as f64) + label_size * 0.32,
            )
        } else {
            (
                u - label_width(&text, layout.size) * 0.5,
                if layout.compact && layout.inside {
                    zero + layout.size * 1.65
                } else {
                    t + ph + layout.size * 1.45
                },
            )
        };
        Item::Label(ax, ay, label_size, layout.ink.into(), text, false)
    }
    pub(super) fn cartesian(
        &self,
        scene: &mut Scene,
        layout: &Layout,
        j: usize,
        slot: usize,
        foreground: &mut Foreground,
    ) -> Result<()> {
        let series = &self.sets[j];
        let Series {
            kind,
            values: ys,
            x_values: xs,
            color,
            side,
            labels: Labels {
                show_value: show, ..
            },
            ..
        } = series;
        let Box2(x, _, w, _) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        let scale = self.axes.y[*side];
        let cy = |v: f64| t + ph * (1. - scale.fraction(v));
        let zero = cy(0.);
        let c = color.as_str();

        let edge = self.count > 1
            && self.groups == 1
            && matches!(*kind, ChartKind::Line | ChartKind::Area)
            && child(self.plot, "valAx")
                .and_then(|ax| child(ax, "crossBetween"))
                .is_some_and(|v| attr(v, "val") == "midCat");
        let step = pw / (self.count - usize::from(edge)) as f64;
        let start = l + if edge { 0. } else { step / 2. };
        let mut prev = None;
        let mut area = if *kind == ChartKind::Area {
            format!(
                "M {} {}",
                start,
                if self.stacked {
                    cy(series.base(0))
                } else {
                    zero
                }
            )
        } else {
            String::new()
        };
        for (i, &v) in ys.iter().enumerate() {
            let slot_index = if self.axes.reverse_categories {
                self.count - 1 - i
            } else {
                i
            };
            let mut u = start + step * slot_index as f64;
            let z = cy(v);
            if self.scatter {
                u = l + pw * self.axes.x.fraction(xs[i]);
            }
            if j == 0 && !self.scatter {
                if layout.outer_ticks {
                    scene.push(Item::Drawing(
                        format!("M{u} {zero} L{u} {}", zero + layout.size / 3.),
                        "none".into(),
                        layout.ink.into(),
                        1.,
                    ))?;
                }
                foreground
                    .category_labels
                    .push(self.category_label(layout, i, slot_index, u, scale, zero));
            }
            let mut label_x = u;
            let mut label_center_y = None;
            let base = series.base(i);
            let zero = cy(base);
            if self.stock {
                let k = self.sets.len() - 3;
                let (hi, lo, close) = (
                    self.sets[k].values[i],
                    self.sets[k + 1].values[i],
                    self.sets[k + 2].values[i],
                );
                if !(lo..=hi).contains(&close) {
                    return Err(BROKEN);
                }
                scene.push(Item::Line(u, cy(hi), u, cy(lo), layout.ink.into()))?;
                if k == 1 {
                    let open = ys[i];
                    if !(lo..=hi).contains(&open) {
                        return Err(BROKEN);
                    }
                    scene.push(Item::Rect(
                        Box2(
                            u - step * 0.22,
                            cy(open).min(cy(close)),
                            step * 0.44,
                            (cy(open) - cy(close)).abs().max(1.),
                        ),
                        if close >= open { "#ffffff" } else { layout.ink }.into(),
                        layout.ink.into(),
                        0.,
                    ))?;
                } else {
                    scene.push(Item::Line(
                        u,
                        cy(close),
                        u + step * 0.21,
                        cy(close),
                        layout.ink.into(),
                    ))?;
                    for (v, col) in [(hi, PALETTE[0]), (lo, PALETTE[1]), (close, PALETTE[2])] {
                        scene.push(Item::Oval(
                            Box2(u - 2., cy(v) - 2., 4., 4.),
                            col.into(),
                            "none".into(),
                        ))?;
                    }
                }
                continue;
            }
            match *kind {
                ChartKind::Bar => {
                    let fraction = if self.stacked || self.bars == 1 {
                        self.gap
                    } else {
                        self.bars as f64 / (self.bars as f64 + 1. / self.gap - 1.)
                    };
                    let ratio = if self.stacked {
                        fraction
                    } else {
                        fraction / self.bars as f64
                    };
                    let width = step * ratio;
                    let bx = u - step * fraction * 0.5
                        + width * if self.stacked { 0. } else { slot as f64 };
                    label_x = bx + width / 2.;
                    let bar = if self.horizontal {
                        let x0 = l + scale.fraction(base) * pw;
                        let x1 = l + scale.fraction(v) * pw;
                        Box2(
                            x0.min(x1),
                            t + ph * (1. - (bx - l + width) / pw),
                            (x1 - x0).abs(),
                            ph * width / pw,
                        )
                    } else {
                        Box2(bx, z.min(zero), width, (zero - z).abs())
                    };
                    if self.horizontal {
                        label_x = l + scale.fraction(v) * pw;
                        label_center_y = Some(bar.1 + bar.3 / 2.);
                    }
                    if self.solid.is_some() {
                        foreground.boxes.push((bar, c.to_owned()));
                    } else {
                        scene.push(Item::Rect(
                            bar,
                            if let Some(fill) = series.point_fills.get(&i) {
                                fill.clone()
                            } else if v < base && series.invert {
                                "#ffffff".into()
                            } else if self.vary {
                                accent(scene, i)
                            } else {
                                c.into()
                            },
                            if v < base && series.invert {
                                c.into()
                            } else {
                                "none".into()
                            },
                            0.,
                        ))?;
                    }
                }
                ChartKind::Area => {
                    if self.percent_area {
                        label_center_y = Some((zero + z) / 2.);
                    }
                    write!(area, " L {u} {z}").map_err(|_| LIMIT)?;
                }
                ChartKind::Pie => return Err(BAD),
                ChartKind::Line | ChartKind::Scatter => {
                    let LineStyle {
                        connect,
                        no_marker,
                        radius,
                        dashed,
                        pen,
                    } = series.line;
                    if connect {
                        if let Some((a, b)) = prev {
                            if dashed || pen.is_some() {
                                let width = pen.unwrap_or(2.);
                                if dashed {
                                    scene.extra(
                                        scene.items.len(),
                                        format!(
                                            " stroke-dasharray='{:.2} {:.2}'",
                                            width * 4.,
                                            width * 3.
                                        ),
                                    );
                                }
                                scene.push(Item::Drawing(
                                    format!("M{a} {b} L{u} {z}"),
                                    "none".into(),
                                    c.into(),
                                    width,
                                ))?;
                            } else {
                                scene.push(Item::Line(a, b, u, z, c.into()))?;
                            }
                        }
                    }
                    let r = if let Some(sizes) = &series.bubble_sizes {
                        // Include the horizontal axis label strip in the trial
                        // diameter reference. Area stays proportional to size.
                        let height = ph + layout.size * 1.45;
                        height.min(pw) * 0.125 * (sizes[i] / self.largest).sqrt()
                    } else if layout.compact {
                        layout.size * 0.31
                    } else {
                        3.
                    };
                    if !no_marker {
                        let r = radius.unwrap_or(r);
                        scene.push(Item::Oval(
                            Box2(u - r, z - r, 2. * r, 2. * r),
                            c.into(),
                            if radius.is_some() { "#ffffff" } else { "none" }.into(),
                        ))?;
                    }
                    prev = Some((u, z));
                }
            }
            let custom = series.labels.points.get(&i);
            if custom.map_or(*show, |p| p.visible) {
                let v = series.stack.as_ref().map_or(v, |stack| stack.amounts[i]);
                let font = layout.size * 0.86;
                let label_y = if (v < 0. && z + font * 1.4 < t + ph) || z < t + font {
                    z + font * 1.4
                } else {
                    z - font * 0.42
                };
                let value = custom.and_then(|p| p.text.clone()).unwrap_or_else(|| {
                    let code = series.labels.code;
                    let percent = if self.percent_area {
                        code.ends_with('%')
                    } else {
                        scale.percent
                    };
                    label_number(v, code, percent)
                });
                let space = if custom.is_some() || self.horizontal {
                    pw
                } else {
                    step
                };
                let bw = (label_width(&value, font) + font * 0.7).min(space);
                let mut label_y = label_center_y.map_or(label_y, |center| center + font * 0.35);
                if self.horizontal && series.labels.outside {
                    label_x += if v < 0. { -bw / 2. } else { bw / 2. };
                } else if custom.is_some_and(|p| p.position == "b") {
                    label_y = z + font * 1.4;
                } else if custom.is_some() || series.labels.outside && v >= 0. {
                    label_y = z - font * 0.5 - series.line.radius.unwrap_or(0.);
                }
                let (lo, hi) = if self.horizontal || custom.is_some() {
                    (x, x + w)
                } else {
                    (l, l + pw)
                };
                label_x = label_x.clamp(lo + bw / 2., (hi - bw / 2.).max(lo + bw / 2.));
                foreground.data_labels.push(DataLabel {
                    value,
                    x: label_x,
                    y: label_y,
                    font,
                    space,
                });
            }
        }
        if *kind == ChartKind::Area {
            if self.stacked {
                for i in (0..self.count).rev() {
                    write!(
                        area,
                        " L {} {}",
                        start + step * i as f64,
                        cy(series.base(i))
                    )
                    .map_err(|_| LIMIT)?;
                }
            } else {
                write!(area, " L {} {zero}", start + step * (self.count - 1) as f64)
                    .map_err(|_| LIMIT)?;
            }
            area.push_str(" Z");
            scene.push(Item::Path(area, c.into()))?
        }
        series.overlay.draw(scene, Box2(l, t, pw, ph), step, cy)?;
        Ok(())
    }
}
