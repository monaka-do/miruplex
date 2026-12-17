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
fn star(points: usize, inner: f64) -> String {
    let mut d = String::new();
    for i in 0..points * 2 {
        let a = std::f64::consts::PI * i as f64 / points as f64;
        let r = if i % 2 == 0 { 50. } else { inner };
        write!(
            d,
            "{} {:.3} {:.3} ",
            if i == 0 { "M" } else { "L" },
            50. + r * a.sin(),
            50. - r * a.cos()
        )
        .unwrap();
    }
    d + "Z"
}
fn preset(g: &str, prop: N) -> Result<String> {
    let ring = "M50 0 A50 50 0 1 1 50 100 A50 50 0 1 1 50 0 Z";
    Ok(match g{
        "pieWedge"=>"M0 100 A100 100 0 0 1 100 0 L100 100 Z",
        "diamond"=>"M50 0 L100 50 50 100 0 50 Z",
        "parallelogram"=>"M25 0 L100 0 75 100 0 100 Z",
        "trapezoid"=>"M20 0 L80 0 100 100 0 100 Z",
        "hexagon"=>"M25 0 L75 0 100 50 75 100 25 100 0 50 Z",
        "octagon"=>"M29 0 L71 0 100 29 100 71 71 100 29 100 0 71 0 29 Z",
        "rtTriangle"=>"M0 0 L100 100 0 100 Z",
        "star5"=>return Ok(star(5,adjustment(prop,"adj",0.191).min(0.5)*100.)),
        "star12"=>return Ok(star(12,37.5)),
        "sun"=>return Ok(star(8,30.)),
        "irregularSeal1"=>"M20 0 L47 11 65 0 68 18 100 14 84 37 99 51 81 60 98 89 67 76 53 100 37 77 3 94 17 65 0 48 24 33 Z",
        "donut"|"noSmoking"=>{
            let r=50.-100.*adjustment(prop,"adj",0.25).min(0.5);
            let slash=if g=="noSmoking"{"M19 30 L30 19 81 70 70 81 Z"}else{""};
            return Ok(format!("{ring} M50 {} A{r} {r} 0 1 0 50 {} A{r} {r} 0 1 0 50 {} Z {slash}",50.-r,50.+r,50.-r))
        }
        "blockArc"=>"M0 50 A50 50 0 0 1 100 50 L75 50 A25 25 0 0 0 25 50 Z",
        "heart"=>"M50 100 C-55 24 31 -28 50 18 C69 -28 155 24 50 100 Z",
        "smileyFace"=>return Ok(format!("{ring} M30 30 A5 6 0 1 0 30 42 A5 6 0 1 0 30 30 Z M70 30 A5 6 0 1 0 70 42 A5 6 0 1 0 70 30 Z M20 65 Q50 88 80 65 Q50 96 20 65 Z")),
        "moon"=>"M100 0 A100 50 0 0 0 100 100 A65 50 0 0 1 100 0 Z",
        "lightningBolt"=>"M0 14 L48 0 74 41 59 39 91 75 76 72 100 100 36 64 51 63 14 40 31 40 Z",
        "cloud"|"cloudCallout"=>"M18 75 C-6 75 -5 42 9 39 Q3 14 28 15 Q45 -9 64 9 Q90 4 90 28 C110 34 99 67 89 67 Q89 86 65 84 Q46 109 28 86 Q17 88 18 75 Z",
        "wedgeRectCallout"=>"M0 0 L100 0 100 100 34 100 29 113 17 100 0 100 Z",
        "can"=>"M0 14 A50 14 0 0 1 100 14 L100 86 A50 14 0 0 1 0 86 Z M0 14 A50 14 0 0 0 100 14",
        "cube"=>"M0 25 L25 0 100 0 100 75 75 100 0 100 Z M0 25 L75 25 100 0 M75 25 L75 100",
        "bevel"=>"M0 0 L100 0 100 100 0 100 Z M0 0 L14 14 86 14 100 0 M86 14 L86 86 100 100 M86 86 L14 86 0 100 M14 86 L14 14",
        "foldedCorner"=>"M0 0 L100 0 100 80 80 100 0 100 Z M100 80 L80 80 80 100",
        "flowChartDocument"=>"M0 0 L100 0 100 85 C60 60 40 115 0 90 Z",
        "plus"=>"M33 0 L67 0 67 33 100 33 100 67 67 67 67 100 33 100 33 67 0 67 0 33 33 33 Z",
        "homePlate"=>"M0 0 L72 0 100 50 72 100 0 100 Z",
        "actionButtonHome"=>"M0 0 L100 0 100 100 0 100 Z M10 50 L50 10 90 50 80 50 80 85 60 85 60 60 40 60 40 85 20 85 20 50 Z",
        "leftRightArrow"=>"M0 50 L25 0 25 25 75 25 75 0 100 50 75 100 75 75 25 75 25 100 Z",
        "bentArrow"=>"M0 100 L0 50 Q0 15 35 15 L70 15 70 0 100 30 70 60 70 45 40 45 Q30 45 30 55 L30 100 Z",
        "uturnArrow"=>"M0 100 L0 35 A37 35 0 0 1 74 35 L74 60 93 60 62 95 31 60 50 60 50 35 A13 11 0 0 0 24 35 L24 100 Z",
        "circularArrow"=>"M97 52 A47 47 0 1 1 82 15 L92 5 96 40 61 35 70 26 A31 31 0 1 0 81 52 Z",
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
                preset(geom, prop)?,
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
        assert_eq!(preset("unimplemented", d.root_element()), Err(BAD));
    }
}
