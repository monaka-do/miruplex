use super::*;

impl Scene {
    pub(super) fn effect(&mut self, index: usize, props: N) -> Result<()> {
        let Some(list) = child(props, "effectLst") else {
            return Ok(());
        };
        // CT-139. CT_EffectList allows each kind at most once. Never copy XML
        // into the metadata, even when a malformed list contains duplicates.
        let mut seen = [false; 6];
        let mut effects = Vec::new();
        for effect in list.children().filter(Node::is_element) {
            let kind = match effect.tag_name().name() {
                "outerShdw" => 1,
                "innerShdw" => 2,
                "glow" => 3,
                "softEdge" => 4,
                "reflection" => 5,
                _ => {
                    self.note("fallbackEffect");
                    continue;
                }
            };
            if seen[kind] {
                self.note("fallbackEffect");
                continue;
            }
            seen[kind] = true;
            self.note(match kind {
                1 => "shadow",
                2 => "innerShadow",
                3 => "glow",
                4 => "softEdge",
                _ => "reflection",
            });
            let blur = number(
                effect,
                if matches!(kind, 3 | 4) {
                    "rad"
                } else {
                    "blurRad"
                },
            )
            .unwrap_or(4.)
            .clamp(0., 64.);
            let distance = number(effect, "dist").unwrap_or(0.).clamp(0., 256.);
            let angle =
                (attr(effect, "dir").parse::<i32>().unwrap_or(0) as f64 / 60000.).to_radians();
            let (ink, opacity) = self.paint(effect).unwrap_or(("#000000".into(), 0.5));
            let ratio = |k, default| {
                attr(effect, k)
                    .parse::<u32>()
                    .map(|a| a.min(100000) as f64 / 100000.)
                    .unwrap_or(default)
            };
            let rgb = u32::from_str_radix(&ink[1..], 16).map_err(|_| BAD)?;
            let opacity = if kind == 5 { ratio("stA", 1.) } else { opacity };
            let mut item = format!(
                "{kind},{blur:.5},{:.5},{:.5},{rgb},{opacity:.5}",
                distance * angle.cos(),
                distance * angle.sin()
            );
            if kind == 5 {
                let edge = child(props, "xfrm")
                    .and_then(|x| bounds(x).ok())
                    .map(|b| b.1 + b.3)
                    .unwrap_or(0.);
                write!(
                    item,
                    ",{:.5},{:.5},{:.5},{edge:.4}",
                    ratio("stPos", 0.),
                    ratio("endPos", 1.),
                    ratio("endA", 0.)
                )
                .unwrap();
            }
            effects.push(item);
        }
        if !effects.is_empty() {
            self.extra(index, format!(" data-effect='{}'", effects.join(";")));
        }
        Ok(())
    }
    pub(super) fn depth(&mut self, p: N, b: Box2) -> Result<bool> {
        let Some(scene) = child(p, "scene3d") else {
            return Ok(false);
        };
        let camera = child(scene, "camera");
        let preset = camera.map(|c| attr(c, "prst")).unwrap_or("");
        let (transform, dx, dy) = match camera.and_then(|c| child(c, "rot")) {
            // Project the central plane of a perspective camera with an
            // affine transform. The varying scale across its depth is approximate.
            Some(rot) if matches!(preset, "orthographicFront" | "perspectiveFront") => rotated(rot),
            _ => projection(preset),
        };
        let (x, y) = (b.0 + b.2 / 2., b.1 + b.3 / 2.);
        let sp = child(p, "sp3d").unwrap_or(p);
        let extent = number(sp, "extrusionH").unwrap_or(0.).clamp(0., 128.);
        let bevel = child(sp, "bevelT")
            .map(|n| number(n, "w").unwrap_or(76200. / PX))
            .unwrap_or(0.)
            .clamp(0., 32.);
        let contour = number(sp, "contourW").unwrap_or(0.).clamp(0., 32.);
        if contour > 0. {
            if let Some((ink, _)) = child(sp, "contourClr").and_then(|c| self.paint(c).ok()) {
                self.extra(
                    self.items.len(),
                    format!(" data-contour='{contour:.4},{ink}'"),
                );
            }
        }
        let material = match attr(sp, "prstMaterial") {
            "metal" => 1,
            "plastic" => 2,
            "legacyWireframe" => 3,
            _ => 0,
        };
        // -1 inherits the resolved front paint, including theme fills.
        let (rgb, alpha) = match child(sp, "extrusionClr").and_then(|c| self.paint(c).ok()) {
            Some((ink, alpha)) => (i32::from_str_radix(&ink[1..], 16).map_err(|_| BAD)?, alpha),
            None => (-1, 1.),
        };
        let (lx, ly) = match child(scene, "lightRig").map(|r| attr(r, "dir")) {
            Some("tl") => (-1, -1),
            Some("tr") => (1, -1),
            Some("l") => (-1, 0),
            Some("r") => (1, 0),
            Some("b") => (0, 1),
            Some("bl") => (-1, 1),
            Some("br") => (1, 1),
            _ => (0, -1),
        };
        if preset == "perspectiveFront"
            && child(scene, "lightRig").is_some_and(|r| attr(r, "rig") == "threePt")
        {
            // CT-139. Approximate the three-point rig on the projected front
            // plane. Its normal in local coordinates is proportional to
            // (-dx,-dy,1). A key light 45 degrees to the left of the rig
            // gives a Blinn highlight, with a weaker diffuse fill.
            let (x, y) = (lx as f64, ly as f64);
            let len = x.hypot(y);
            let norm = dx.hypot(dy).hypot(1.);
            let diffuse = (-(dx * x + dy * y) / (len * norm)).clamp(0., 1.);
            let specular = ((std::f64::consts::FRAC_1_SQRT_2
                - (dx * (x + y) + dy * (y - x)) / (2. * len))
                / norm)
                .clamp(0., 1.)
                .powi(16);
            let light = 0.04 + 0.08 * diffuse + 0.32 * specular;
            self.extra(self.items.len(), format!(" data-front-light='{light:.5}'"));
        }
        self.extra(
            self.items.len(),
            format!(
                " data-depth='{:.4},{:.4},{bevel:.4},{material},{rgb},{alpha:.5},{lx},{ly}'",
                dx * extent,
                dy * extent
            ),
        );
        self.push(Item::Group(format!(
            "translate({x} {y}) {transform} translate({} {})",
            -x, -y
        )))?;
        self.note("depth");
        Ok(true)
    }
}

// Front plane and rear displacement in *local* coordinates, before the
// group's transform. In an isometric view all three projected unit axes
// have length sqrt(2/3). The third is a signed sum of the first two.
fn projection(camera: &str) -> (String, f64, f64) {
    let diagonal = 0.3 * std::f64::consts::FRAC_1_SQRT_2;
    let flat = "scale(1 1)";
    let (transform, dx, dy) = match camera {
        "orthographicFront" | "perspectiveFront" | "legacyPerspectiveFront" => (flat, 0., 0.),
        "obliqueTopRight" => (flat, diagonal, -diagonal),
        "obliqueTopLeft" => (flat, -diagonal, -diagonal),
        "obliqueBottomRight" => (flat, diagonal, diagonal),
        "obliqueBottomLeft" => (flat, -diagonal, diagonal),
        "obliqueTop" => (flat, 0., -0.3),
        "obliqueBottom" => (flat, 0., 0.3),
        "obliqueRight" => (flat, 0.3, 0.),
        "obliqueLeft" => (flat, -0.3, 0.),
        "isometricOffAxis1Right" => return camera_rotation(-20., 20., 0.),
        "isometricTopUp" => ("scale(1 0.57735027) rotate(-45)", -1., 1.),
        "isometricTopDown" => ("scale(1 0.57735027) rotate(45)", 1., 1.),
        "isometricBottomUp" => ("scale(1 0.57735027) rotate(-45)", 1., -1.),
        "isometricBottomDown" => ("scale(1 0.57735027) rotate(45)", -1., -1.),
        "isometricLeftDown" => ("rotate(60) scale(1 0.57735027) rotate(-45)", 1., -1.),
        "isometricRightDown" => ("rotate(60) scale(1 0.57735027) rotate(-45)", -1., 1.),
        "isometricLeftUp" => ("rotate(-60) scale(1 0.57735027) rotate(45)", 1., 1.),
        "isometricRightUp" => ("rotate(-60) scale(1 0.57735027) rotate(45)", -1., -1.),
        "perspectiveContrastingRightFacing" => ("rotate(-10) scale(0.82 1)", -0.55, -0.28),
        _ => (flat, -0.36, 0.26),
    };
    (transform.into(), dx, dy)
}

// CT-110. Before roll, the projected x, y and depth axes are
// (cos lon, sin lat sin lon), (0, cos lat), (sin lon, -sin lat cos lon).
// Align the foreshortened axis with y, scale it and rotate back. This
// keeps text and paths under the same allowlisted SVG transform.
fn rotated(rot: N) -> (String, f64, f64) {
    let degrees = |key| (attr(rot, key).parse::<i32>().unwrap_or(0) % 21600000) as f64 / 60000.;
    camera_rotation(degrees("lat"), degrees("lon"), degrees("rev"))
}

fn camera_rotation(lat: f64, lon: f64, roll: f64) -> (String, f64, f64) {
    let (sl, cl) = lat.to_radians().sin_cos();
    let (so, co) = lon.to_radians().sin_cos();
    let theta = (-so * cl).atan2(sl).to_degrees();
    let phi = so.atan2(sl * co).to_degrees() - roll;
    // At grazing angles the inverse becomes singular. Retain a narrow
    // front and bound local offsets to 10 times the capped extrusion.
    let det = cl * co;
    let scale = det.abs().max(0.1).copysign(det);
    (
        format!("rotate({phi:.8}) scale(1 {scale:.8}) rotate({theta:.8})"),
        so * cl / scale,
        -sl / scale,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn metadata(camera: &str, solid: &str) -> String {
        let xml = format!(
            "<spPr><scene3d><camera prst='{camera}'/><lightRig dir='br'/></scene3d>{solid}</spPr>"
        );
        let doc = parse(&xml).unwrap();
        let mut s = Scene::default();
        assert!(s
            .depth(doc.root_element(), Box2(0., 0., 100., 100.))
            .unwrap());
        assert!(s.approximate);
        s.svg(100., 100.).unwrap()
    }

    #[test]
    fn ct139_bounded_effect_list() {
        let doc = parse(concat!(
            "<spPr><effectLst><unknown/><glow rad='190500'><srgbClr val='FFC000'/></glow>",
            "<glow rad='9525'/><reflection stA='45000' endPos='40000' endA='300'/>",
            "</effectLst></spPr>"
        ))
        .unwrap();
        let mut scene = Scene::default();
        scene.effect(0, doc.root_element()).unwrap();
        let attr = &scene.extras[&0];
        assert_eq!(attr.matches("data-effect=").count(), 1);
        assert_eq!(attr.matches(';').count(), 1);
        assert!(attr.contains("3,20.00000,"));
        assert!(attr.contains(";5,"));
        assert!(attr.contains(",0.45000,0.00000,0.40000,0.00300,"));
        let notes = scene.reasons();
        for key in ["glow", "reflection", "fallbackEffect"] {
            assert!(notes.get(key).is_some());
        }
    }

    #[test]
    fn ct139_off_axis_and_default_bevel() {
        let svg = metadata("isometricOffAxis1Right", "<sp3d><bevelT/></sp3d>");
        assert!(svg.contains(",8.0000,0,-1,"));
        assert!(svg.contains("rotate("));
        assert!(!metadata("orthographicFront", "<sp3d/>").contains(",8.0000,"));
    }

    #[test]
    fn ct108_camera_is_independent_of_material() {
        for (name, code) in [
            ("matte", 0),
            ("metal", 1),
            ("plastic", 2),
            ("legacyWireframe", 3),
        ] {
            let sp = format!("<sp3d extrusionH='685800' prstMaterial='{name}'/>");
            let svg = metadata("obliqueTopRight", &sp);
            assert!(svg.contains(&format!(
                "data-depth='15.2735,-15.2735,0.0000,{code},-1,1.00000,1,1'"
            )));
        }
        let sp = "<sp3d extrusionH='99999999'><extrusionClr><srgbClr val='FF0000'><alpha val='50000'/></srgbClr></extrusionClr></sp3d>";
        assert!(metadata("isometricLeftDown", sp)
            .contains("128.0000,-128.0000,0.0000,0,16711680,0.50000"));
    }

    #[test]
    fn ct109_depth_directions() {
        for (camera, x, y) in [
            ("orthographicFront", 0., 0.),
            ("isometricTopUp", -1., 1.),
            ("isometricTopDown", 1., 1.),
            ("isometricBottomUp", 1., -1.),
            ("isometricBottomDown", -1., -1.),
            ("isometricLeftDown", 1., -1.),
            ("isometricLeftUp", 1., 1.),
            ("isometricRightDown", -1., 1.),
            ("isometricRightUp", -1., -1.),
        ] {
            let (_, dx, dy) = projection(camera);
            assert_eq!((dx, dy), (x, y));
        }
    }

    #[test]
    fn ct110_rotated_depth_is_bounded() {
        for angle in [0, 30, 90, 180, 270, 330] {
            let xml = format!("<rot lat='1800000' lon='{}' rev='1800000'/>", angle * 60000);
            let doc = parse(&xml).unwrap();
            let (transform, x, y) = rotated(doc.root_element());
            assert!(!transform.contains("NaN") && x.abs() <= 10. && y.abs() <= 10.);
            if angle == 30 {
                assert!((x - 1. / 3f64.sqrt()).abs() < 1e-8);
                assert!((y + 2. / 3.).abs() < 1e-8);
            }
        }
    }
}
