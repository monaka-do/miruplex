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
fn custom(path: N) -> Result<String> {
    let mut d = String::new();
    let (mut x, mut y) = (0., 0.);
    for cmd in path.children().filter(|v| v.is_element()) {
        let (op, count) = match cmd.tag_name().name() {
            "moveTo" => ('M', 1),
            "lnTo" => ('L', 1),
            "cubicBezTo" => ('C', 3),
            "quadBezTo" => ('Q', 2),
            "close" => {
                d.push_str(" Z");
                continue;
            }
            "arcTo" => {
                let (rx, ry) = (num(cmd, "wR")?, num(cmd, "hR")?);
                let a = (num(cmd, "stAng")? / 60000.).to_radians();
                let sweep = num(cmd, "swAng")? / 60000.;
                if rx <= 0. || ry <= 0. || sweep.abs() >= 360. {
                    return Err(BAD);
                }
                let b = a + sweep.to_radians();
                x += rx * (b.cos() - a.cos());
                y += ry * (b.sin() - a.sin());
                write!(
                    d,
                    " A {rx} {ry} 0 {} {} {x:.5} {y:.5}",
                    u8::from(sweep.abs() > 180.),
                    u8::from(sweep > 0.)
                )
                .unwrap();
                continue;
            }
            _ => return Err(BAD),
        };
        d.push(op);
        let mut points = cmd.children().filter(|v| v.has_tag_name("pt"));
        for _ in 0..count {
            let p = points.next().ok_or(BROKEN)?;
            x = num(p, "x")?;
            y = num(p, "y")?;
            write!(d, " {x} {y}").unwrap();
        }
        if points.next().is_some() {
            return Err(BROKEN);
        }
        if d.len() > 262144 {
            return Err(LIMIT);
        }
    }
    if !d.starts_with('M') {
        return Err(BROKEN);
    }
    Ok(d)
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
        self.approximate = true;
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
            let pen = if scale > 0. { pen / scale } else { 0. };
            self.push(Item::Drawing(d, ink, stroke, pen))?;
            self.push(Item::End)
        };
        if let Some(g) = child(prop, "custGeom") {
            let paths = child(g, "pathLst").ok_or(BROKEN)?;
            let mut count = 0;
            for p in paths.children().filter(|n| n.has_tag_name("path")) {
                count += 1;
                emit(
                    custom(p)?,
                    extent(p, "w", w)?,
                    extent(p, "h", h)?,
                    if attr(p, "fill") == "none" {
                        "none".into()
                    } else {
                        fill.clone()
                    },
                    if attr(p, "stroke") == "0" {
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
