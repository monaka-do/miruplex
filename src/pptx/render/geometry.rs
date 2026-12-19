use super::*;

pub(super) fn adjustment(prop: N, key: &str, default: f64) -> f64 {
    child(prop, "prstGeom")
        .and_then(|g| child(g, "avLst"))
        .and_then(|a| {
            a.children()
                .find(|n| n.has_tag_name("gd") && attr(*n, "name") == key)
        })
        .and_then(|v| attr(v, "fmla").strip_prefix("val ")?.parse::<i32>().ok())
        .map(|v| v.clamp(0, 100000) as f64 / 100000.)
        .unwrap_or(default)
}
fn preset(g: &str) -> Result<String> {
    Ok(match g{
        "pieWedge"=>"M0 100 A100 100 0 0 1 100 0 L100 100 Z",
        "actionButtonHome"=>"M0 0 L100 0 100 100 0 100 Z M10 50 L50 10 90 50 80 50 80 85 60 85 60 60 40 60 40 85 20 85 20 50 Z",
        "bentConnector3"=>"M0 0 L50 0 50 100 100 100",
        "curvedConnector3"=>"M0 0 C80 0 20 100 100 100",
        _=>return Err(BAD),
    }.to_owned())
}
fn num(n: N, key: &str) -> Result<f64> {
    let v = attr(n, key).parse::<i64>().map_err(|_| BAD)?;
    if v.unsigned_abs() > 100_000_000_000 {
        return Err(LIMIT);
    }
    Ok(v as f64)
}
#[cfg(test)]
fn custom(path: N) -> Result<String> {
    scaled_custom(path, (1., 1.))
}

fn scaled_custom(path: N, scale: (f64, f64)) -> Result<String> {
    let mut d = String::new();
    let mut current = (0., 0.);
    let mut subpath = current;
    for cmd in path.children().filter(Node::is_element) {
        let name = cmd.tag_name().name();
        if d.is_empty() && name != "moveTo" {
            return Err(BROKEN);
        }
        match name {
            "close" => {
                d.push_str(" Z");
                current = subpath;
            }
            "arcTo" => {
                let (rx, ry) = (num(cmd, "wR")?, num(cmd, "hR")?);
                let start = num(cmd, "stAng")?;
                let sweep = num(cmd, "swAng")?;
                if rx <= 0. || ry <= 0. || sweep.abs() > 21_600_000. {
                    return Err(BAD);
                }
                presets::arc(&mut d, &mut current, rx, ry, start, sweep, scale);
            }
            _ => {
                let (op, count) = match name {
                    "moveTo" => ('M', 1),
                    "lnTo" => ('L', 1),
                    "cubicBezTo" => ('C', 3),
                    "quadBezTo" => ('Q', 2),
                    _ => return Err(BAD),
                };
                d.push(op);
                let mut points = cmd.children().filter(|v| v.has_tag_name("pt"));
                for _ in 0..count {
                    let p = points.next().ok_or(BROKEN)?;
                    current = (num(p, "x")? * scale.0, num(p, "y")? * scale.1);
                    write!(d, " {} {}", current.0, current.1).unwrap();
                }
                if points.next().is_some() {
                    return Err(BROKEN);
                }
                if op == 'M' {
                    subpath = current;
                }
            }
        }
        if d.len() > 262144 {
            return Err(LIMIT);
        }
    }
    if d.is_empty() {
        return Err(BROKEN);
    }
    Ok(d)
}
// CT-134. Tint the solid paint itself, keeping shape opacity and effects on
// the same drawing. A translucent overlay would also tint the background.
fn path_fill(fill: &str, mode: &str) -> String {
    let (target, percent): (u32, u32) = match mode {
        "none" => return "none".into(),
        "lighten" => (255, 40),
        "lightenLess" => (255, 20),
        "darken" => (0, 40),
        "darkenLess" => (0, 20),
        _ => return fill.into(),
    };
    // Keep noFill and non-solid paints intact.
    let Some(rgb) = fill
        .strip_prefix('#')
        .and_then(|v| u32::from_str_radix(v, 16).ok())
    else {
        return fill.into();
    };
    let channel = |shift: u32| {
        let value = (rgb >> shift) & 255;
        (value * (100 - percent) + target * percent + 50) / 100
    };
    format!("#{:02X}{:02X}{:02X}", channel(16), channel(8), channel(0))
}

// Without a path viewport DrawingML coordinates are already EMUs.
fn extent(path: N, key: &str, pixels: f64) -> Result<f64> {
    if path.has_attribute(key) {
        num(path, key)
    } else {
        Ok(pixels * PX)
    }
}
impl Scene {
    pub(super) fn shape_path(
        &mut self,
        prop: N,
        geom: &str,
        Box2(x, y, w, h): Box2,
        fill: String,
        line: String,
    ) -> Result<()> {
        let mut emit = |d: String, pw: f64, ph: f64, ink: String, stroke: String| -> Result<()> {
            if pw <= 0. || ph <= 0. {
                return Err(BROKEN);
            }
            self.push(Item::Group(format!(
                "translate({x} {y}) scale({} {})",
                w / pw,
                h / ph
            )))?;
            // Compensate for the local viewport transform, preserving slide zoom.
            // Non-uniform transforms use a geometric mean as an approximation.
            let pen = child(prop, "ln")
                .and_then(|ln| number(ln, "w").ok())
                .unwrap_or(1.)
                .max(0.);
            let scale = ((w / pw) * (h / ph)).sqrt();
            if stroke != "none" && pen > 0. && (w / pw - h / ph).abs() > 1e-6 {
                self.note("stroke");
            }
            let pen = if scale > 0. { pen / scale } else { 0. };
            self.push(Item::Drawing(d, ink, stroke, pen))?;
            self.push(Item::End)
        };
        if let Some(g) = child(prop, "custGeom") {
            let paths = child(g, "pathLst").ok_or(BROKEN)?;
            let mut count = 0;
            for p in paths.children().filter(|n| n.has_tag_name("path")) {
                count += 1;
                let (pw, ph) = (extent(p, "w", w)?, extent(p, "h", h)?);
                // CT-141. Scale points and ellipse radii in slide space before
                // stroking. Scaling the pen distorts round caps and dash periods.
                let (sx, sy, vw, vh) =
                    if pw > 0. && ph > 0. && w > 0. && h > 0. && (w / pw - h / ph).abs() > 1e-6 {
                        (w / pw, h / ph, w, h)
                    } else {
                        (1., 1., pw, ph)
                    };
                emit(
                    scaled_custom(p, (sx, sy))?,
                    vw,
                    vh,
                    path_fill(&fill, attr(p, "fill")),
                    if matches!(attr(p, "stroke"), "0" | "false") {
                        "none".into()
                    } else {
                        line.clone()
                    },
                )?;
            }
            if count == 0 {
                return Err(BROKEN);
            }
            Ok(())
        } else {
            let connector = geom.contains("Connector");
            emit(
                preset(geom)?,
                100.,
                100.,
                if connector { "none".into() } else { fill },
                line,
            )
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct134_custom_path_fill_modes() {
        // The reference PDF's triangle is #747DA7 over #18276C.
        let xml = "<spPr><custGeom><pathLst>
            <path fill='lighten' stroke='0'><moveTo><pt x='100' y='300'/></moveTo>
            <lnTo><pt x='900' y='300'/></lnTo><lnTo><pt x='500' y='500'/></lnTo><close/></path>
            <path fill='none'><moveTo><pt x='0' y='0'/></moveTo><lnTo><pt x='1' y='1'/></lnTo></path>
            </pathLst></custGeom></spPr>";
        let doc = parse(xml).unwrap();
        let mut scene = Scene::default();
        scene
            .shape_path(
                doc.root_element(),
                "",
                Box2(0., 0., 1., 1.),
                "#18276C".into(),
                "#FFC000".into(),
            )
            .unwrap();
        assert!(
            matches!(&scene.items[1], Item::Drawing(_, fill, line, _) if fill == "#747DA7" && line == "none")
        );
        assert!(
            matches!(&scene.items[4], Item::Drawing(_, fill, line, _) if fill == "none" && line == "#FFC000")
        );
        assert_eq!(path_fill("none", "lighten"), "none");
        assert_eq!(path_fill("url(#mpg0)", "lighten"), "url(#mpg0)");
        assert_eq!(path_fill("#000000", "lightenLess"), "#333333");
        assert_eq!(path_fill("#FFFFFF", "darken"), "#999999");
        assert_eq!(path_fill("#FFFFFF", "darkenLess"), "#CCCCCC");
    }

    #[test]
    fn ct141_nonuniform_path_preserves_arc_angles() {
        let doc = parse("<path><moveTo><pt x='10' y='0'/></moveTo><arcTo wR='10' hR='10' stAng='0' swAng='5400000'/></path>").unwrap();
        assert_eq!(
            scaled_custom(doc.root_element(), (2., 3.)).unwrap(),
            "M 20 0A20.0000 30.0000 0 0 1 0.0000 30.0000"
        );
    }

    #[test]
    fn ct131_freeform_arcs() {
        let draw = |rx: i64, sweep: i64| {
            let xml = format!(
                "<path><moveTo><pt x='20' y='5'/></moveTo><arcTo wR='{rx}' hR='5' stAng='0' swAng='{sweep}'/></path>"
            );
            custom(parse(&xml).unwrap().root_element())
        };
        for (sign, flag) in [(1, 1), (-1, 0)] {
            let path = draw(10, sign * 21_600_000).unwrap();
            let arc = format!("A10.0000 5.0000 0 0 {flag}");
            assert_eq!(
                path,
                format!("M 20 5{arc} 0.0000 5.0000{arc} 20.0000 5.0000")
            );
            assert_eq!(draw(10, sign * 21_600_001), Err(BAD));
        }
        // A 45-degree ray intersects this ellipse at equal x/y offsets.
        assert!(draw(10, 2_700_000).unwrap().ends_with("14.4721 9.4721"));
        assert_eq!(draw(10, 0).unwrap(), "M 20 5");
        assert_eq!(draw(0, 21_600_000), Err(BAD));
        assert_eq!(draw(-1, 21_600_000), Err(BAD));
        assert_eq!(draw(10, i64::MIN), Err(LIMIT));
    }

    #[test]
    fn ct131_arc_path_budget() {
        let arcs = "<arcTo wR='10' hR='5' stAng='0' swAng='21600000'/>".repeat(4000);
        let xml = format!("<path><moveTo><pt x='20' y='5'/></moveTo>{arcs}</path>");
        assert_eq!(custom(parse(&xml).unwrap().root_element()), Err(LIMIT));
    }

    #[test]
    fn ct56_optional_viewport() {
        for (attrs, ok) in [
            ("", true),
            ("w='100'", true),
            ("h='bad'", false),
            ("w='0'", false),
        ] {
            let xml=format!("<spPr><custGeom><pathLst><path {attrs}><moveTo><pt x='0' y='0'/></moveTo><lnTo><pt x='9525' y='19050'/></lnTo></path></pathLst></custGeom></spPr>");
            let doc = parse(&xml).unwrap();
            let mut s = Scene::default();
            assert_eq!(
                s.shape_path(
                    doc.root_element(),
                    "",
                    Box2(0., 0., 1., 2.),
                    "none".into(),
                    "#000000".into()
                )
                .is_ok(),
                ok
            );
            if attrs.is_empty() {
                assert!(matches!(&s.items[1],Item::Drawing(_,_,_,pen) if (*pen-PX).abs()<0.001));
                assert!(s
                    .svg(1., 2.)
                    .unwrap()
                    .contains(&format!("scale({0} {0})", 1. / PX)));
            }
        }
    }
    #[test]
    fn ct52_paths_reject_non_numeric_and_unknown_geometry() {
        let d =
            parse("<path><moveTo><pt x='1' y='2'/></moveTo><lnTo><pt x='4' y='3'/></lnTo></path>")
                .unwrap();
        assert_eq!(custom(d.root_element()).unwrap(), "M 1 2L 4 3");
        let bad = parse("<path><moveTo><pt x='guide' y='2'/></moveTo></path>").unwrap();
        assert_eq!(custom(bad.root_element()), Err(BAD));
        assert_eq!(preset("unimplemented"), Err(BAD));
    }
}
