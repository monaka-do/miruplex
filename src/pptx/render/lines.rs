use super::*;

impl Scene {
    pub(super) fn connector(
        &mut self,
        geom: &str,
        prop: N,
        Box2(x, y, w, h): Box2,
        color: String,
    ) -> Result<()> {
        let ln = child(prop, "ln").unwrap_or(prop);
        if child(ln, "noFill").is_some() {
            return Ok(());
        }
        let pen = number(ln, "w").unwrap_or(2.).clamp(0.1, 168.);
        let (u, v) = (x + w, y + h);
        let mid = x + w * geometry::adjustment(prop, "adj1", 0.5);
        let d = match geom {
            "bentConnector3" => format!("M{x} {y} L{mid} {y} L{mid} {v} L{u} {v}"),
            "curvedConnector3" => format!("M{x} {y} C{mid} {y} {mid} {v} {u} {v}"),
            _ => format!("M{x} {y} L{u} {v}"),
        };
        self.pen(d, &color, pen, ln)?;
        let angle = if geom.ends_with("Connector3") {
            0.
        } else {
            h.atan2(w).to_degrees()
        };
        for (k, a, b, rot) in [("headEnd", x, y, angle + 180.), ("tailEnd", u, v, angle)] {
            let Some(end) = child(ln, k) else { continue };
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
            self.push(tip)?;
            self.push(Item::End)?;
        }
        Ok(())
    }
    pub(super) fn pen(&mut self, d: String, color: &str, width: f64, ln: N) -> Result<()> {
        let opacity = child(ln, "solidFill")
            .and_then(|f| self.paint(f).ok())
            .map_or(1., |(_, a)| a);
        self.stroke_style(
            self.items.len(),
            width,
            dash_pattern(Some(ln), None),
            opacity,
        );
        self.push(Item::Drawing(d, "none".into(), color.into(), width))
    }

    // CT-123. Apply the preset to each stroked path, not to the surrounding
    // transform group or text. Custom paths use local viewport units.
    pub(super) fn shape_outline(
        &mut self,
        start: usize,
        width: f64,
        line: Option<N>,
        theme: Option<N>,
        opacity: f64,
    ) {
        let pattern = dash_pattern(line, theme);
        if pattern.is_empty() && opacity >= 1. {
            return;
        }
        for i in start..self.items.len() {
            let pen = match &self.items[i] {
                Item::Rect(_, _, stroke, _) | Item::Oval(_, _, stroke) if stroke != "none" => width,
                Item::Drawing(_, _, stroke, pen) if stroke != "none" => *pen,
                _ => continue,
            };
            self.stroke_style(i, pen, pattern, opacity);
        }
    }

    fn stroke_style(&mut self, index: usize, width: f64, pattern: &[u8], opacity: f64) {
        // CT-125. The stroke is independent of the interior paint and any text.
        if opacity < 1. {
            self.extra(index, format!(" stroke-opacity='{opacity}'"));
        }
        if width > 0. && !pattern.is_empty() {
            let values = pattern
                .iter()
                .map(|v| (*v as f64 * width).to_string())
                .collect::<Vec<_>>()
                .join(" ");
            self.extra(index, format!(" stroke-dasharray='{values}'"));
        }
    }
}

fn dash_pattern(line: Option<N>, theme: Option<N>) -> &'static [u8] {
    // An explicit solid or custom pattern suppresses the theme's preset.
    let dash = [line, theme]
        .into_iter()
        .flatten()
        .find_map(|n| child(n, "prstDash").or_else(|| child(n, "custDash")));
    match dash.map(|p| attr(p, "val")).unwrap_or("") {
        "dash" => &[4, 3],
        "dot" => &[1, 3],
        "lgDash" => &[8, 3],
        "dashDot" => &[4, 3, 1, 3],
        "lgDashDot" => &[8, 3, 1, 3],
        "lgDashDotDot" => &[8, 3, 1, 3, 1, 3],
        "sysDash" => &[3, 1],
        "sysDot" => &[1, 1],
        "sysDashDot" => &[3, 1, 1, 1],
        "sysDashDotDot" => &[3, 1, 1, 1, 1, 1],
        _ => &[],
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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
        scene.shape_outline(0, 1., Some(ln), None, alpha);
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
        scene.shape_outline(0, 2., None, theme, 1.);
        scene.push(Item::Oval(b, none(), black())).unwrap();
        scene.shape_outline(3, 2., Some(solid.root_element()), theme, 1.);
        scene.push(Item::Oval(b, none(), black())).unwrap();
        scene.shape_outline(4, 2., Some(dot.root_element()), theme, 1.);
        let svg = scene.svg(100., 50.).unwrap();
        let parsed = parse(&svg).unwrap();
        let patterns: Vec<_> = parsed
            .descendants()
            .filter_map(|n| n.attribute("stroke-dasharray"))
            .collect();
        assert_eq!(patterns, ["8 6", "2 1.5", "2 6"]);
    }
}
