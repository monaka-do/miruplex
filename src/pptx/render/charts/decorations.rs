use super::*;

pub(super) struct CompactLegend {
    left: f64,
    scale: f64,
    offset: f64,
}
fn slot(title: &str, size: f64) -> f64 {
    label_width(title, size) + size * 1.6
}

// CT-147. Static SVG legend text is not measured in the browser. Reserve
// extra space for bold capitals and wide Latin glyphs in a side legend.
fn side_label_width(text: &str) -> f64 {
    text.chars()
        .map(|c| match c {
            'W' | 'M' | 'w' | 'm' | '@' | '%' => 1.,
            'A'..='Z' => 0.75,
            'a'..='z' | '0'..='9' => 0.64,
            _ if c.is_ascii() => 0.57,
            _ => 1.,
        })
        .sum()
}

impl Chart<'_> {
    pub(super) fn titles(&mut self, scene: &mut Scene, layout: &Layout) -> Result<()> {
        let Box2(x, y, w, h) = layout.bounds;
        let Box2(l, t, pw, ph) = layout.area;
        if let Some(text) = self.heading.take() {
            let padded =
                layout.outer_ticks || self.pie && self.solid.is_some() && self.legend.is_none();
            let ink = self
                .plot
                .parent_element()
                .and_then(|c| child(c, "title"))
                .and_then(|title| find(title, "rPr").or_else(|| find(title, "defRPr")))
                .map(|p| scene.color(p, layout.ink));
            centered(
                scene,
                text,
                x + w / 2.,
                y + layout.size
                    * if layout.compact || self.solid_key {
                        2.3
                    } else if padded {
                        1.75
                    } else {
                        1.15
                    },
                layout.size
                    * if layout.compact || self.solid_key {
                        1.63
                    } else if padded {
                        1.3
                    } else {
                        1.16
                    },
                w,
                ink.as_deref().unwrap_or(layout.ink),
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
                        layout.ink,
                    )?,
                    "l" | "r" => {
                        let cx = if pos == "l" {
                            l - layout.size * 3.5
                        } else {
                            l + pw + layout.size * 3.6
                        };
                        let cy = t + ph / 2.;
                        scene.push(Item::Group(format!("rotate(-90 {cx} {cy})")))?;
                        centered(scene, text, cx, cy, layout.size * 0.85, ph, layout.ink)?;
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
    // CT-142. This layout handles explicit, outward ticks on the primary
    // left and bottom axes. Keep other axis arrangements on their own path.
    pub(super) fn outer_ticks(&self) -> bool {
        if self.groups != 1
            || self.axes.dual
            || self.axes.y[0].fraction(0.) != 0.
            || (self.scatter && self.axes.x.fraction(0.) != 0.)
            || !(self.percent_area || self.sets[0].bubble_sizes.is_some())
        {
            return false;
        }
        ["l", "b"].iter().all(|pos| {
            self.plot.children().any(|axis| {
                matches!(axis.tag_name().name(), "catAx" | "valAx")
                    && child(axis, "axPos").is_some_and(|n| attr(n, "val") == *pos)
                    && child(axis, "majorTickMark").is_some_and(|n| attr(n, "val") == "out")
                    && !enabled(axis, "delete")
                    && child(axis, "spPr")
                        .and_then(|p| child(p, "ln"))
                        .is_none_or(|l| child(l, "noFill").is_none())
            })
        })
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
                    let tick = layout.size / 3.;
                    if layout.outer_ticks {
                        let axis = if self.scatter {
                            l + self.axes.x.fraction(0.) * pw
                        } else {
                            l
                        };
                        scene.push(Item::Drawing(
                            format!(
                                "M{axis} {t} L{axis} {} M{l} {zero} L{} {zero}",
                                t + ph,
                                l + pw
                            ),
                            "none".into(),
                            layout.ink.into(),
                            1.,
                        ))?;
                    } else if side == 0 {
                        scene.push(Item::Line(l, zero, l + pw, zero, "#b1c3dd".into()))?;
                    }
                    if scale.hidden {
                        continue;
                    }
                    for (fraction, label) in scale.ticks()? {
                        let line_y = t + ph * (1. - fraction);
                        if layout.outer_ticks {
                            let grid = (line_y - zero).abs() > 1.
                                && self.plot.children().any(|a| {
                                    a.has_tag_name("valAx")
                                        && child(a, "axPos").is_some_and(|p| attr(p, "val") == "l")
                                        && child(a, "majorGridlines").is_some()
                                });
                            let end = if grid { l + pw } else { l };
                            scene.push(Item::Drawing(
                                format!("M{} {line_y} L{end} {line_y}", l - tick),
                                "none".into(),
                                layout.ink.into(),
                                1.,
                            ))?;
                        } else if side == 0 && (line_y - zero).abs() > 1. {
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
                            l - if layout.compact || layout.outer_ticks {
                                // The percent sign occupies more than a digit.
                                let extra = if layout.outer_ticks && label.ends_with('%') {
                                    font * 0.4
                                } else {
                                    0.
                                };
                                label_width(&label, font) + extra + layout.size * 0.65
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
                if layout.outer_ticks {
                    let u = l + pw * fraction;
                    let zero = t + ph * (1. - self.axes.y[0].fraction(0.));
                    scene.push(Item::Drawing(
                        format!("M{u} {zero} L{u} {}", zero + layout.size / 3.),
                        "none".into(),
                        layout.ink.into(),
                        1.,
                    ))?;
                }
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
            let j = if self.percent_area {
                self.sets.len() - 1 - j
            } else {
                j
            };
            (
                if self.legend_pos == "l" {
                    x
                } else {
                    x + w - layout.side_w
                },
                t + (layout.area.3
                    + if layout.outer_ticks {
                        layout.size * 1.2
                    } else {
                        0.
                    })
                    * 0.5
                    + layout.size * (0.35 + 1.6 * (j as f64 - (self.sets.len() - 1) as f64 * 0.5)),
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
            let mut font = layout.size.min((kw - mark) / label_width(&key, 1.).max(1.));
            if font < 3. || ky > y + h || ky < y {
                return Err(BAD);
            }
            if layout.side_legend {
                // Preserve short labels. Fit only overflowing keys and leave
                // a gutter without moving the axes or resizing the plot.
                let width = side_label_width(&key);
                if font * width > kw - mark {
                    font = ((kw - mark - layout.size * 0.3) / width).max(3.);
                }
            }
            if mark > 0. && (layout.outer_ticks || series.bubble_sizes.is_some()) {
                let key = Box2(kx + font * 0.2, ky - font * 0.65, font * 0.56, font * 0.56);
                scene.push(if series.bubble_sizes.is_some() {
                    Item::Oval(key, c.into(), "none".into())
                } else {
                    Item::Rect(key, c.into(), "none".into(), 0.)
                })?;
            } else if mark > 0. {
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
                layout.ink.into(),
                key,
                !layout.compact && !layout.outer_ticks,
            ))?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct135_theme_auto_title_and_no_implicit_pie_legend() {
        for (attrs, expected) in [
            (r#"<autoTitleDeleted val="0"/>"#, Some(("売上", "#FFFFFF"))),
            (r#"<autoTitleDeleted val="1"/>"#, None),
            (
                r#"<title><tx><rich><p><r><rPr><solidFill><srgbClr val="FF0000"/></solidFill></rPr><t>明示</t></r></p></rich></tx></title><autoTitleDeleted val="0"/>"#,
                Some(("明示", "#FF0000")),
            ),
        ] {
            let raw = format!(
                r#"<chartSpace><chart>{attrs}<plotArea>
                <pie3DChart><ser><tx><v>売上</v></tx>
                <cat><ptCount val="2"/><pt idx="0"><v>A</v></pt><pt idx="1"><v>B</v></pt></cat>
                <val><ptCount val="2"/><pt idx="0"><v>2</v></pt><pt idx="1"><v>3</v></pt></val>
                </ser></pie3DChart></plotArea></chart>
                <txPr><p><pPr><defRPr sz="1800"/></pPr></p></txPr></chartSpace>"#
            );
            let long = raw.replace("売上", &"A".repeat(2049));
            let oversized = parse(&long).unwrap();
            assert!(matches!(
                Chart::parse(&Scene::default(), oversized.root_element()),
                Err(LIMIT)
            ));
            let xml = parse(&raw).unwrap();
            let mut scene = Scene::default();
            scene.colors.insert("tx1".into(), "#FFFFFF".into());
            draw(&mut scene, xml.root_element(), Box2(0., 0., 600., 270.)).unwrap();
            let text: Vec<_> = scene
                .items
                .iter()
                .filter_map(|i| match i {
                    Item::Label(_, _, size, color, value, _) => {
                        assert!(*size > 24.);
                        Some((value.as_str(), color.as_str()))
                    }
                    _ => None,
                })
                .collect();
            assert_eq!(text, expected.as_slice());
            assert!(scene.items.iter().any(|i| matches!(i, Item::Path(..))));
        }
    }
}
