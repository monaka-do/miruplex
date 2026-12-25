//! DrawingML text frame and outer shadow for rectangular shapes.
use super::*;

pub(super) fn resolve(item: &mut Item, chain: &[&Node], palette: &Palette) -> Checked<()> {
    if item.preset.is_none() {
        let bodies = chain
            .iter()
            .map(|sp| sp.one("p:txBody")?.one("a:bodyPr"))
            .collect::<Checked<Vec<_>>>()?;
        text_frame(item, &bodies)?;
    }
    // Presence of an explicit effect list, even empty, supersedes a
    // theme reference. The parent chain admits direct formatting only.
    for sp in chain {
        let list = if let Some(direct) = sp.one("p:spPr")?.child("a:effectLst") {
            direct
        } else if let Some(style) = sp.child("p:style") {
            let reference = style.one("a:effectRef")?;
            source(item, "effectRef", reference.origin("idx"));
            let Some(list) = palette.effect(reference)? else {
                return Ok(());
            };
            list
        } else {
            continue;
        };
        source(item, "effectLst", element(list));
        if let Some(shadow) = list.child("a:outerShdw") {
            // A28: rectangular transparent text box. Only identity shadow
            // transforms on a single run, never approximate it with a filled box.
            if item.fill.is_none()
                && !(chain.len() == 1
                    && flag(sp.one("p:nvSpPr")?.one("p:cNvSpPr")?, "txBox", false)?
                    && sp.one("p:spPr")?.child("a:noFill").is_some()
                    && sp.one("p:txBody")?.one("a:p")?.one("a:r").is_ok()
                    && !item.text.is_empty()
                    && item.angle.is_none()
                    && shadow.attr("sx") == Some("100000")
                    && shadow.attr("sy") == Some("100000")
                    && shadow.attr("kx") == Some("0")
                    && shadow.attr("ky") == Some("0")
                    && shadow.attr("algn") == Some("bl")
                    && !flag(shadow, "rotWithShape", true)?)
            {
                return Err(shadow.err(Fault::Unsupported));
            }
            outer_shadow(item, shadow)?;
        }
        break;
    }
    Ok(())
}

// §21.1.2.1.1. Each attribute cascades independently; explicit zero wins.
fn text_frame(item: &mut Item, bodies: &[&Node]) -> Checked<()> {
    let owner = |key: &str| {
        bodies
            .iter()
            .copied()
            .find(|b| b.attr(key).is_some())
            .unwrap_or(bodies[0])
    };
    let mut insets = [0.; 4];
    for (i, key) in ["lIns", "tIns", "rIns", "bIns"].iter().enumerate() {
        let n = owner(key);
        source(item, key, n.origin(key));
        let value = if n.attr(key).is_some() {
            num(n, key)?
        } else if i % 2 == 0 {
            91440
        } else {
            45720
        };
        insets[i] = value as f64 / EMU;
    }
    item.insets = Some(insets);
    let anchor = owner("anchor");
    source(item, "anchor", anchor.origin("anchor"));
    item.anchor = match anchor.attr("anchor").unwrap_or("t") {
        "t" => 0,
        "ctr" => 1,
        "b" => 2,
        _ => return Err(anchor.err(Fault::Unsupported)),
    };
    Ok(())
}

// §20.1.8.45. Origin at top left, positive angles clockwise, in 1/60000°.
// Keep exact axis-aligned vectors also at the resource limits.
pub(super) fn offset(dist: f64, dir: i64) -> (f64, f64) {
    match dir {
        0 => (dist, 0.),
        5400000 => (0., dist),
        10800000 => (-dist, 0.),
        16200000 => (0., -dist),
        _ => {
            let (sin, cos) = (dir as f64 / 60000.).to_radians().sin_cos();
            (dist * cos, dist * sin)
        }
    }
}

fn outer_shadow(item: &mut Item, shadow: &Node) -> Checked<()> {
    source(item, "shadow", element(shadow));
    let mut value = |key: &str| {
        source(item, key, shadow.origin(key));
        if shadow.attr(key).is_some() {
            num(shadow, key)
        } else {
            Ok(0)
        }
    };
    let (distance, mut direction) = (value("dist")? as f64 / EMU, value("dir")?);
    let radius = value("blurRad")? as f64 / EMU;
    if let Some(angle) = item.angle {
        source(item, "rotWithShape", shadow.origin("rotWithShape"));
        if flag(shadow, "rotWithShape", true)? {
            direction = (direction + i64::from(angle)).rem_euclid(rotation::FULL);
        }
    }
    let (dx, dy) = offset(distance, direction);
    let color = shadow.one("a:srgbClr")?;
    source(item, "shadowColor", color.origin("val"));
    let opacity = if let Some(a) = color.child("a:alpha") {
        source(item, "shadowAlpha", a.origin("val"));
        num(a, "val")? as f64 / 100000.
    } else {
        1.
    };
    item.shadow = Some((dx, dy, radius, rgb(color, "val")?, opacity));
    Ok(())
}

// Conservative paint guard. A later shadow can obscure a label even
// when the two source rectangles never intersect. Accumulate maximum
// 8-bit opacity over the earlier line box, including the blur budget.
pub(super) struct TextArea {
    edges: [f64; 4],
    transmission: f64,
}

pub(super) fn check_coverage(areas: &mut Vec<TextArea>, item: &Item) -> Checked<()> {
    let [x, y, w, h] = item.slide_bounds();
    if let Some((dx, dy, radius, _, opacity)) = &item.shadow {
        let spread = 2. * radius;
        let [x, y, w, h] = preset::paint_bounds(item);
        // Protect the union, but charge the opacity only once.
        let (px, py) = (
            item.shadow_offset(*dx, *radius),
            item.shadow_offset(*dy, *radius),
        );
        let (sx, sy) = (x + dx.min(px), y + dy.min(py));
        let transmission = 1. - (opacity * 255.).round() / 255.;
        for area in &mut *areas {
            let [left, top, right, bottom] = area.edges;
            if sx - spread < right
                && sy - spread < bottom
                && x + dx.max(px) + w + spread > left
                && y + dy.max(py) + h + spread > top
            {
                area.transmission *= transmission;
                if area.transmission * 255. < 0.5 {
                    return Err(UNSUPPORTED);
                }
            }
        }
    }
    if !item.text.is_empty() {
        let [l, t, r, b] = item.insets.ok_or(INVALID)?;
        let lines = if item.preset.as_ref().is_some_and(|p| p.split.is_some()) {
            h
        } else {
            item.text.split('\n').count() as f64 * 1.25 * item.px
        };
        let top = y + t + (h - t - b - lines) * f64::from(item.anchor) / 2.;
        areas.push(TextArea {
            edges: if item.angle.unwrap_or(0) != 0 {
                [x, y, x + w, y + h]
            } else {
                [x + l, top, x + w - r, top + lines]
            },
            transmission: 1.,
        });
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn node(name: &str, part: u64, attrs: &[(&str, &str)]) -> Node {
        Node {
            name: name.into(),
            attrs: attrs
                .iter()
                .enumerate()
                .map(|(i, (k, v))| (k.to_string(), (v.to_string(), 10 + i)))
                .collect(),
            children: vec![],
            text: String::new(),
            part,
            byte: 2,
        }
    }

    #[test]
    fn defaults_and_per_attribute_inheritance_have_separate_origins() {
        let local = node("a:bodyPr", 1, &[("lIns", "0")]);
        let layout = node("a:bodyPr", 2, &[("lIns", "9525"), ("anchor", "b")]);
        let master = node("a:bodyPr", 3, &[("anchor", "ctr"), ("tIns", "19050")]);
        let mut item = Item::default();
        text_frame(&mut item, &[&local, &layout, &master]).unwrap();
        assert_eq!(item.insets, Some([0., 2., 9.6, 4.8]));
        assert_eq!(item.anchor, 2);
        assert_eq!(item.origin["lIns"], (1, 10, true));
        assert_eq!(item.origin["tIns"], (3, 11, true));
        assert_eq!(item.origin["rIns"], (1, 2, false));
        assert_eq!(item.origin["anchor"], (2, 11, true));
    }

    #[test]
    fn transitional_unit_literals_are_outside_the_integer_profile() {
        for unit in ["1cm", "-3.14mm", "9pt", "9pi", "9pc", "1in"] {
            let body = node("a:bodyPr", 1, &[("lIns", unit)]);
            assert_eq!(validate(&body).unwrap_err().kind, Fault::Unsupported);
        }
        for unit in ["mm", "1.cm", "1em", "1e3mm", "+1cm", "1.2.3cm", " 1in "] {
            let body = node("a:bodyPr", 1, &[("bIns", unit)]);
            assert_eq!(validate(&body).unwrap_err().kind, Fault::Invalid);
        }
        let mut list = node("a:effectLst", 1, &[]);
        list.children.push(node("a:outerShdw", 1, &[]));
        list.children[0]
            .children
            .push(node("a:srgbClr", 1, &[("val", "AABBCC")]));
        for (val, fault) in [
            ("35%", Fault::Unsupported),
            ("35.01%", Fault::Unsupported),
            ("100%", Fault::Unsupported),
            ("101%", Fault::Invalid),
            (" 35% ", Fault::Invalid),
            ("-1%", Fault::Invalid),
            ("35.001%", Fault::Invalid),
        ] {
            list.children[0].children[0].children = vec![node("a:alpha", 1, &[("val", val)])];
            assert_eq!(validate(&list).unwrap_err().kind, fault);
        }
    }

    #[test]
    fn later_shadows_cannot_cover_prior_text_even_if_shapes_do_not_intersect() {
        let trial = |dy, opacity, count| {
            let mut items = vec![Item {
                text: "label".into(),
                px: 12.,
                ink: "000000".into(),
                anchor: 1,
                rect: [0., 0., 100., 40.],
                insets: Some([0.; 4]),
                ..Item::default()
            }];
            for _ in 0..count {
                items.push(Item {
                    rect: [0., 40., 100., 40.],
                    fill: Some("FFFFFF".into()),
                    shadow: Some((0., dy, 0., "000000".into(), opacity)),
                    ..Item::default()
                });
            }
            place(
                Plan {
                    byte: 0,
                    background: None,
                    part: 1,
                    hidden: false,
                    items,
                },
                [100., 80.],
            )
        };
        assert!(trial(0., 1., 1).is_ok());
        assert!(trial(-40., 0., 1).is_ok());
        assert!(trial(-40., 0.35, 1).is_ok());
        assert_eq!(trial(-40., 1., 1).unwrap_err(), UNSUPPORTED);
        assert_eq!(trial(-40., 0.99999, 1).unwrap_err(), UNSUPPORTED);
        assert_eq!(trial(-40., 0.99, 2).unwrap_err(), UNSUPPORTED);
    }

    #[test]
    fn clockwise_offsets_use_fixed_angle_units() {
        assert_eq!(offset(256., 0), (256., 0.));
        assert_eq!(offset(256., 5400000), (0., 256.));
        assert_eq!(offset(256., 10800000), (-256., 0.));
        assert_eq!(offset(256., 16200000), (0., -256.));
        let (x, y) = offset(2., 13500000);
        for v in [x, y] {
            assert!((v + std::f64::consts::SQRT_2).abs() < 1e-12);
        }
    }

    #[test]
    fn alpha_is_local_to_shadow_and_must_be_a_single_fixed_percentage() {
        let mut list = node("a:effectLst", 1, &[]);
        let mut shadow = node("a:outerShdw", 1, &[("dir", "21599999")]);
        let mut color = node("a:srgbClr", 1, &[("val", " ab12cd ")]);
        color.children.push(node("a:alpha", 1, &[("val", "0")]));
        assert!(validate(&color).is_err());
        shadow.children.push(color);
        list.children.push(shadow);
        validate(&list).unwrap();
        let mut item = Item::default();
        outer_shadow(&mut item, &list.children[0]).unwrap();
        assert_eq!(item.shadow, Some((0., 0., 0., "AB12CD".into(), 0.)));
        let alpha = &mut list.children[0].children[0].children;
        alpha.push(node("a:alpha", 1, &[("val", "1")]));
        assert!(validate(&list).is_err());
        list.children[0].children[0].children = vec![node("a:alpha", 1, &[("val", "100001")])];
        assert!(validate(&list).is_err());
        list.children[0].children[0].children.clear();
        list.children[0].attrs.get_mut("dir").unwrap().0 = "21600000".into();
        assert!(validate(&list).is_err());
    }
}
