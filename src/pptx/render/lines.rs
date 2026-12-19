use super::*;

impl Scene {
    pub(super) fn connector(
        &mut self,
        geom: &str,
        prop: N,
        Box2(x, y, w, h): Box2,
        line: Line,
        (color, opacity): (String, f64),
    ) -> Result<()> {
        if color == "none" {
            return Ok(());
        }
        let pen = line
            .width_emu()
            .map_or(2., |w| w as f64 / PX)
            .clamp(0.1, 168.);
        let style = self.stroke_style_for(line, opacity);
        let (u, v) = (x + w, y + h);
        let mid = x + w * geometry::adjustment(prop, "adj1", 0.5);
        let d = match geom {
            "bentConnector3" => format!("M{x} {y} L{mid} {y} L{mid} {v} L{u} {v}"),
            // CT-141. DrawingML has two cubic segments meeting at a vertical tangent.
            "curvedConnector3" => format!(
                "M{x} {y} C{} {y} {mid} {} {mid} {} C{mid} {} {} {v} {u} {v}",
                (x + mid) / 2.,
                y + h / 4.,
                y + h / 2.,
                y + 3. * h / 4.,
                (mid + u) / 2.
            ),
            // CT-150. A round or square cap extends beyond the endpoint.
            // Inset the solid shaft under pointed tips without moving the tips
            // themselves or shifting the phase of a dashed/compound line.
            _ if style.pattern.is_empty() && style.cap.is_some() && w.hypot(h) > pen * 3. => {
                let inset = |key| {
                    let kind = line.element(key).and_then(|n| n.attribute("type"));
                    let widths = match kind {
                        Some("triangle" | "stealth") => 1.5,
                        Some("arrow") => 0.5,
                        _ => 0.,
                    };
                    widths * pen / w.hypot(h)
                };
                let (a, b) = (inset("headEnd"), inset("tailEnd"));
                format!("M{} {} L{} {}", x + w * a, y + h * a, u - w * b, v - h * b)
            }
            _ => format!("M{x} {y} L{u} {v}"),
        };
        // Each compound band is offset along the straight shaft's unit normal.
        // Keep the original width for dash lengths, and draw arrowheads only once.
        let bands: &[(f64, f64)] = match line.attribute("cmpd").unwrap_or("") {
            "dbl" => &[(-1. / 3., 1. / 3.), (1. / 3., 1. / 3.)],
            "thickThin" => &[(-0.2, 0.6), (0.4, 0.2)],
            "thinThick" => &[(-0.4, 0.2), (0.2, 0.6)],
            "tri" => &[(-5. / 12., 1. / 6.), (0., 1. / 3.), (5. / 12., 1. / 6.)],
            _ => &[],
        };
        let length = w.hypot(h);
        if !bands.is_empty() && length > 0. && matches!(geom, "line" | "straightConnector1") {
            for &(offset, scale) in bands {
                let normal = offset * pen / length;
                let (a, b) = (x - h * normal, y + w * normal);
                let path = format!("M{a} {b} L{} {}", a + w, b + h);
                self.stroke_style(self.items.len(), pen, &style);
                self.push(Item::Drawing(
                    path,
                    "none".into(),
                    color.clone(),
                    pen * scale,
                ))?;
            }
        } else {
            if !bands.is_empty() {
                self.note("fallbackLine");
            }
            self.stroke_style(self.items.len(), pen, &style);
            self.push(Item::Drawing(d, "none".into(), color.clone(), pen))?;
        }
        let angle = if geom.ends_with("Connector3") {
            0.
        } else {
            h.atan2(w).to_degrees()
        };
        for (k, a, b, rot) in [("headEnd", x, y, angle + 180.), ("tailEnd", u, v, angle)] {
            let Some(end) = line.element(k) else { continue };
            let sz = |k| {
                pen * match attr(end, k) {
                    "sm" => 2.,
                    "lg" => 5.,
                    _ => 3.,
                }
            };
            let (l, r) = (sz("len"), sz("w") / 2.);
            let tip = match attr(end, "type") {
                "oval" => Item::Oval(Box2(-l / 2., -r, l, 2. * r), color.clone(), "none".into()),
                "diamond" => Item::Path(
                    format!("M{} 0 L0 {r} L{} 0 L0 {} Z", l / 2., -l / 2., -r),
                    color.clone(),
                ),
                "triangle" | "stealth" | "arrow" => {
                    let mut pts = format!("M{} {} L0 0 L{} {r}", -l, -r, -l);
                    if attr(end, "type") == "arrow" {
                        Item::Drawing(pts, "none".into(), color.clone(), pen)
                    } else {
                        if attr(end, "type") == "stealth" {
                            pts += &format!(" L{} 0", -l * 0.65)
                        }
                        Item::Path(pts + " Z", color.clone())
                    }
                }
                _ => continue,
            };
            self.push(Item::Group(format!("translate({a} {b}) rotate({rot})")))?;
            if opacity < 1. {
                let paint = if matches!(tip, Item::Drawing(..)) {
                    "stroke"
                } else {
                    "fill"
                };
                self.extra(self.items.len(), format!(" {paint}-opacity='{opacity}'"));
            }
            self.push(tip)?;
            self.push(Item::End)?;
        }
        Ok(())
    }
    fn line_style(&mut self, ln: N) -> StrokeStyle {
        let opacity = child(ln, "solidFill")
            .and_then(|f| self.paint(f).ok())
            .map_or(1., |(_, a)| a);
        self.stroke_style_for(Line::new(Some(ln), None), opacity)
    }

    pub(super) fn pen(&mut self, d: String, color: &str, width: f64, ln: N) -> Result<()> {
        let style = self.line_style(ln);
        self.stroke_style(self.items.len(), width, &style);
        self.push(Item::Drawing(d, "none".into(), color.into(), width))
    }

    // CT-123. Apply the preset to each stroked path, not to the surrounding
    // transform group or text. Custom paths use local viewport units.
    pub(super) fn shape_outline(&mut self, start: usize, width: f64, line: Line, opacity: f64) {
        let style = self.stroke_style_for(line, opacity);
        if style.pattern.is_empty() && style.cap.is_none() && opacity >= 1. {
            return;
        }
        for i in start..self.items.len() {
            let pen = match &self.items[i] {
                Item::Rect(_, _, stroke, _) | Item::Oval(_, _, stroke) if stroke != "none" => width,
                Item::Drawing(_, _, stroke, pen) if stroke != "none" => *pen,
                _ => continue,
            };
            self.stroke_style(i, pen, &style);
        }
    }

    fn stroke_style_for(&mut self, line: Line, opacity: f64) -> StrokeStyle {
        let cap = match line.attribute("cap") {
            Some("rnd") => Some("round"),
            Some("sq") => Some("square"),
            _ => None,
        };
        let mut pattern = line.pattern().unwrap_or_else(|| {
            self.note("fallbackLine");
            Vec::new()
        });
        // Extended caps each cover half a stroke width. Preserve the period and
        // represent a one-width dot as a zero-length segment with a round cap.
        if cap.is_some() {
            for pair in pattern.chunks_exact_mut(2) {
                let extension = pair[0].min(1.);
                pair[0] -= extension;
                pair[1] += extension;
            }
        }
        StrokeStyle {
            opacity,
            cap,
            pattern,
        }
    }

    fn stroke_style(&mut self, index: usize, width: f64, style: &StrokeStyle) {
        let StrokeStyle {
            opacity,
            cap,
            pattern,
        } = style;
        if let Some(cap) = cap {
            self.extra(index, format!(" stroke-linecap='{cap}'"));
        }
        // CT-125. The stroke is independent of the interior paint and any text.
        if *opacity < 1. {
            self.extra(index, format!(" stroke-opacity='{opacity}'"));
        }
        if width > 0. && !pattern.is_empty() {
            let values = pattern
                .iter()
                .map(|v| (*v * width).to_string())
                .collect::<Vec<_>>()
                .join(" ");
            self.extra(index, format!(" stroke-dasharray='{values}'"));
        }
    }
}

struct StrokeStyle {
    opacity: f64,
    cap: Option<&'static str>,
    pattern: Vec<f64>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct150_round_shaft_stays_under_arrow_tips() {
        let doc = parse("<spPr><ln w='38100' cap='rnd'><headEnd type='triangle'/><tailEnd type='stealth'/></ln></spPr>").unwrap();
        let mut scene = Scene::default();
        scene
            .connector(
                "line",
                doc.root_element(),
                Box2(2., 4., 100., 0.),
                Line::new(child(doc.root_element(), "ln"), None),
                ("#112233".into(), 1.),
            )
            .unwrap();
        let svg = scene.svg(110., 20.).unwrap();
        assert!(svg.contains("M8 4 L96 4"));
        assert!(svg.contains("translate(2 4)") && svg.contains("translate(102 4)"));
    }

    #[test]
    fn ct141_compound_line_tracks_normal_and_keeps_one_arrow() {
        let doc = parse("<spPr><ln w='114300' cmpd='tri'><tailEnd type='triangle'/></ln></spPr>")
            .unwrap();
        let mut scene = Scene::default();
        scene
            .connector(
                "line",
                doc.root_element(),
                Box2(12., 3., 0., 90.),
                Line::new(child(doc.root_element(), "ln"), None),
                ("#000000".into(), 1.),
            )
            .unwrap();
        let svg = scene.svg(100., 100.).unwrap();
        let doc = parse(&svg).unwrap();
        let paths = doc
            .descendants()
            .filter_map(|n| Some((n.attribute("d")?, n.attribute("stroke-width")?)))
            .collect::<Vec<_>>();
        assert_eq!(
            paths,
            [
                ("M17 3 L17 93", "2"),
                ("M12 3 L12 93", "4"),
                ("M7 3 L7 93", "2")
            ]
        );
        assert_eq!(svg.matches("translate(12 93)").count(), 1);
    }

    #[test]
    fn ct141_caps_preserve_custom_period_and_override_theme() {
        let theme = parse("<ln cap='sq'><prstDash val='dot'/></ln>").unwrap();
        let doc = parse("<ln cap='rnd'><custDash><ds d='300000' sp='100000'/><ds d='50%' sp='100000'/></custDash></ln>").unwrap();
        let mut scene = Scene::default();
        let style = scene.stroke_style_for(
            Line::new(Some(doc.root_element()), Some(theme.root_element())),
            1.,
        );
        assert_eq!(style.cap, Some("round"));
        assert_eq!(style.pattern, [2., 2., 0., 1.5]);
        assert!(!scene.approximate);
    }

    #[test]
    fn ct141_invalid_or_long_cycles_fall_back_without_unsafe_svg() {
        for cycle in [
            "<ds d='-1' sp='200000'/>".to_string(),
            "<ds d='NaN%' sp='2'/>".to_string(),
            "<ds d='0' sp='0'/>".to_string(),
            "<ds d='100000' sp='100000'/>".repeat(5),
        ] {
            let xml = format!("<ln><custDash>{cycle}</custDash></ln>");
            let doc = parse(&xml).unwrap();
            let mut scene = Scene::default();
            scene
                .pen("M0 0 L100 0".into(), "#123456", 4., doc.root_element())
                .unwrap();
            assert!(scene.approximate);
            assert!(!scene.svg(100., 100.).unwrap().contains("stroke-dasharray"));
        }
    }

    #[test]
    fn ct125_stroke_and_fill_have_independent_opacity() {
        let line=parse("<ln><solidFill><srgbClr val='FFFFFF'><alpha val='40000'/></srgbClr></solidFill><prstDash val='dash'/></ln>").unwrap();
        let ln = line.root_element();
        let mut scene = Scene::default();
        let (ink, alpha) = scene.paint(child(ln, "solidFill").unwrap()).unwrap();
        scene
            .push(Item::Rect(
                Box2(0., 0., 100., 50.),
                "#000000".into(),
                ink,
                5.,
            ))
            .unwrap();
        scene.extra(0, " fill-opacity='0.2'".into());
        scene.shape_outline(0, 1., Line::new(Some(ln), None), alpha);
        let svg = scene.svg(100., 50.).unwrap();
        let doc = parse(&svg).unwrap();
        let rect = find(doc.root_element(), "rect").unwrap();
        assert_eq!(rect.attribute("stroke-opacity"), Some("0.4"));
        assert_eq!(rect.attribute("fill-opacity"), Some("0.2"));
        assert_eq!(rect.attribute("stroke-dasharray"), Some("4 3"));
    }

    #[test]
    fn ct123_shape_dash_scales_and_respects_explicit_solid() {
        let theme = parse("<ln><prstDash val='dash'/></ln>").unwrap();
        let solid = parse("<ln><prstDash val='solid'/></ln>").unwrap();
        let dot = parse("<ln><prstDash val='dot'/></ln>").unwrap();
        let theme = Some(theme.root_element());
        let mut scene = Scene::default();
        let b = Box2(0., 0., 100., 50.);
        let black = || "#000000".to_owned();
        let none = || "none".to_owned();
        scene.push(Item::Rect(b, none(), black(), 0.)).unwrap();
        scene
            .push(Item::Drawing("M1 2 L3 4".into(), none(), black(), 0.5))
            .unwrap();
        scene.push(Item::Rect(b, black(), none(), 0.)).unwrap();
        scene.shape_outline(0, 2., Line::new(None, theme), 1.);
        scene.push(Item::Oval(b, none(), black())).unwrap();
        scene.shape_outline(3, 2., Line::new(Some(solid.root_element()), theme), 1.);
        scene.push(Item::Oval(b, none(), black())).unwrap();
        scene.shape_outline(4, 2., Line::new(Some(dot.root_element()), theme), 1.);
        let svg = scene.svg(100., 50.).unwrap();
        let parsed = parse(&svg).unwrap();
        let patterns: Vec<_> = parsed
            .descendants()
            .filter_map(|n| n.attribute("stroke-dasharray"))
            .collect();
        assert_eq!(patterns, ["8 6", "2 1.5", "2 6"]);
    }
}
