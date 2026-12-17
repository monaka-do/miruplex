use super::*;

impl Scene {
    pub(super) fn effect(&mut self, index: usize, props: N) -> Result<()> {
        let Some(effect) = child(props, "effectLst").and_then(|e| e.first_element_child()) else {
            return Ok(());
        };
        let kind = match effect.tag_name().name() {
            "outerShdw" => 1,
            "innerShdw" => 2,
            "glow" => 3,
            "softEdge" => 4,
            "reflection" => 5,
            _ => {
                self.approximate = true;
                return Ok(());
            }
        };
        let blur = number(
            effect,
            if kind == 3 || kind == 4 {
                "rad"
            } else {
                "blurRad"
            },
        )
        .unwrap_or(4.)
        .clamp(0., 64.);
        let distance = number(effect, "dist").unwrap_or(0.).clamp(0., 256.);
        let angle = (attr(effect, "dir").parse::<i32>().unwrap_or(0) as f64 / 60000.).to_radians();
        let (ink, opacity) = self.paint(effect).unwrap_or(("#000000".into(), 0.5));
        let opacity = attr(effect, "stA")
            .parse::<u32>()
            .map(|a| (a.min(100000) as f64) / 100000.)
            .unwrap_or(opacity);
        let rgb = u32::from_str_radix(&ink[1..], 16).map_err(|_| BAD)?;
        self.extra(
            index,
            format!(
                " data-effect='{kind},{blur},{},{},{rgb},{opacity}'",
                distance * angle.cos(),
                distance * angle.sin()
            ),
        );
        self.approximate = true;
        Ok(())
    }
    pub(super) fn depth(&mut self, p: N, b: Box2) -> Result<bool> {
        let Some(scene) = child(p, "scene3d") else {
            return Ok(false);
        };
        let camera = child(scene, "camera")
            .map(|c| attr(c, "prst"))
            .unwrap_or("");
        let transform = match camera {
            "isometricTopUp" => "scale(0.92 0.62) rotate(-40)",
            "perspectiveContrastingRightFacing" => "rotate(-10) scale(0.82 1)",
            "isometricLeftDown" => "scale(0.85 0.72) rotate(30)",
            _ => "scale(1 1)",
        };
        let (x, y) = (b.0 + b.2 / 2., b.1 + b.3 / 2.);
        let sp = child(p, "sp3d").unwrap_or(p);
        let extent = number(sp, "extrusionH").unwrap_or(0.).clamp(0., 128.);
        let bevel = child(sp, "bevelT")
            .and_then(|n| number(n, "w").ok())
            .unwrap_or(0.)
            .clamp(0., 32.);
        let surface = match attr(sp, "prstMaterial") {
            "metal" => 1,
            "plastic" => 2,
            "legacyWireframe" => 3,
            _ if camera == "obliqueTopRight" => 4,
            _ if camera == "isometricTopUp" => 5,
            _ if camera == "perspectiveContrastingRightFacing" => 6,
            _ => 0,
        };
        self.extra(
            self.items.len(),
            format!(" data-depth='{extent},{bevel},{surface}'"),
        );
        self.push(Item::Group(format!(
            "translate({x} {y}) {transform} translate({} {})",
            -x, -y
        )))?;
        self.approximate = true;
        Ok(true)
    }
}
