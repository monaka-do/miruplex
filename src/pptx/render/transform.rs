// CT-143. DrawingML scales child offsets and extents before child rotation.
// Leaving a nonuniform scale on the parent SVG group would shear the child.
use super::*;

#[derive(Clone, Copy)]
pub(super) struct Space {
    origin: (f64, f64),
    offset: (f64, f64),
    scale: (f64, f64),
    // Orientation of the ancestor groups in the form rotate(angle) * flipH.
    angle: f64,
    reflected: bool,
}

fn angle(t: N) -> f64 {
    attr(t, "rot").parse::<i32>().unwrap_or(0) as f64 / 60000.
}

impl Space {
    pub(super) const ROOT: Self = Self {
        origin: (0., 0.),
        offset: (0., 0.),
        scale: (1., 1.),
        angle: 0.,
        reflected: false,
    };

    // The frame supplies the translation for an embedded diagram.
    pub(super) fn local(self) -> Self {
        Self {
            origin: (0., 0.),
            offset: (0., 0.),
            ..self
        }
    }

    pub(super) fn bounds(self, t: N) -> Result<Box2> {
        let Box2(x, y, w, h) = bounds(t)?;
        let (sx, sy) = self.scale;
        let x = self.offset.0 + (x - self.origin.0) * sx;
        let y = self.offset.1 + (y - self.origin.1) * sy;
        let (w, h) = (w * sx, h * sy);
        // Apply the same coordinate bound as number() after composition.
        if [x, y, w, h]
            .iter()
            .any(|p| !p.is_finite() || p.abs() > 100_000_000_000. / PX)
        {
            return Err(LIMIT);
        }
        Ok(Box2(x, y, w, h))
    }

    fn rotated(self, rot: f64) -> f64 {
        self.angle + if self.reflected { -rot } else { rot }
    }

    pub(super) fn nested(self, t: N) -> Result<(Self, Item)> {
        let Box2(x, y, w, h) = self.bounds(t)?;
        let o = child(t, "chOff").ok_or(BROKEN)?;
        let e = child(t, "chExt").ok_or(BROKEN)?;
        let (cw, ch) = (number(e, "cx")?, number(e, "cy")?);
        if cw <= 0. || ch <= 0. {
            return Err(BROKEN);
        }
        let rot = angle(t);
        let flip = |k| {
            if matches!(attr(t, k), "1" | "true") {
                -1
            } else {
                1
            }
        };
        let (fx, fy) = (flip("flipH"), flip("flipV"));
        let (cx, cy) = (x + w / 2., y + h / 2.);
        let space = Self {
            origin: (number(o, "x")?, number(o, "y")?),
            offset: (x, y),
            scale: (w / cw, h / ch),
            angle: self.rotated(rot) + if fy < 0 { 180. } else { 0. },
            reflected: self.reflected ^ (fx != fy),
        };
        let orientation = Item::Group(format!(
            "rotate({rot} {cx} {cy}) translate({cx} {cy}) scale({fx} {fy}) translate({} {})",
            -cx, -cy
        ));
        Ok((space, orientation))
    }

    pub(super) fn text_transform(
        self,
        rot: f64,
        b: Box2,
        tx: Option<N>,
        props: Option<N>,
    ) -> Option<Item> {
        let upright = props.is_some_and(|n| matches!(attr(n, "upright"), "1" | "true"));
        let cancel = if upright { self.rotated(rot) } else { 0. };
        let relative = tx.map_or(0., angle) + props.map_or(0., angle) - cancel;
        if !self.reflected && relative == 0. {
            return None;
        }
        let (cx, cy) = (b.0 + b.2 / 2., b.1 + b.3 / 2.);
        let prefix = if self.reflected {
            format!(
                "translate({cx} {cy}) scale(-1 1) translate({} {}) ",
                -cx, -cy
            )
        } else {
            String::new()
        };
        Some(Item::Group(format!("{prefix}rotate({relative} {cx} {cy})")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct143_group_order_and_orientation() {
        let xml = parse(
            "<root><xfrm rot='2700000' flipH='1'><off x='952500' y='0'/><ext cx='1905000' cy='952500'/><chOff x='95250' y='0'/><chExt cx='952500' cy='952500'/></xfrm>
            <box><off x='190500' y='95250'/><ext cx='285750' cy='381000'/></box>
            <bodyPr upright='1' rot='5400000'/></root>",
        )
        .unwrap();
        let n = xml.root_element();
        let (parent, _) = Space::ROOT.nested(child(n, "xfrm").unwrap()).unwrap();
        let b = parent.bounds(child(n, "box").unwrap()).unwrap();
        assert_eq!((b.0, b.1, b.2, b.3), (120., 10., 60., 40.));
        let Some(Item::Group(t)) = parent.text_transform(30., b, None, child(n, "bodyPr")) else {
            panic!("expected text counter-transform")
        };
        // 45° parent with H reflection and 30° child yields 15° mirrored.
        // Remove reflection and add 75° to leave the body at +90°.
        assert!(t.contains("scale(-1 1)"));
        assert!(t.ends_with("rotate(75 150 30)"));
    }

    #[test]
    fn ct143_group_bounds_keep_coordinate_limit() {
        let xml = parse(
            "<xfrm><off x='0' y='0'/><ext cx='100000000000' cy='1'/><chOff x='0' y='0'/><chExt cx='1' cy='1'/></xfrm>",
        )
        .unwrap();
        let t = xml.root_element();
        let (parent, _) = Space::ROOT.nested(t).unwrap();
        assert!(matches!(parent.bounds(t), Err(LIMIT)));
    }
}
