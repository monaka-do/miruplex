// Only the bundled definitions are interpreted. A slide can override declared
// adjustments with signed integer constants, never supply its own formulas.
use super::super::inherited::Parsed;
use super::*;
use flate2::{Decompress, FlushDecompress, Status};
use std::collections::BTreeMap;

// A small FIFO per slide. Only the built-in XML is shared. Guides depend on
// the shape's dimensions and adjustments and must be evaluated on every draw.
#[derive(Default)]
pub(super) struct Definitions(Vec<(&'static [u8], Parsed)>);

impl Definitions {
    pub(super) fn root(&mut self, encoded: &'static [u8]) -> Result<N<'_>> {
        if let Some(i) = self.0.iter().position(|(k, _)| std::ptr::eq(*k, encoded)) {
            return Ok(self.0[i].1.borrow_dependent().root_element());
        }
        if self.0.len() == 4 {
            self.0.remove(0);
        }
        // Only build-time constants reach this decoder. The same upper
        // bound is checked when generating the lookup table.
        let mut raw = Vec::with_capacity(16 * 1024);
        let mut stream = Decompress::new(false);
        let status = stream
            .decompress_vec(encoded, &mut raw, FlushDecompress::Finish)
            .map_err(|_| BROKEN)?;
        if status != Status::StreamEnd || stream.total_in() != encoded.len() as u64 {
            return Err(BROKEN);
        }
        let xml = String::from_utf8(raw).map_err(|_| BROKEN)?;
        self.0.push((encoded, Parsed::try_new(xml, |s| parse(s))?));
        Ok(self.0.last().unwrap().1.borrow_dependent().root_element())
    }
}

type Guides<'a> = BTreeMap<&'a str, f64>;
const DEG: f64 = 60000.;
fn value(vars: &Guides, key: &str) -> Result<f64> {
    vars.get(key)
        .copied()
        .or_else(|| key.parse().ok())
        .ok_or(BAD)
}
fn formula(vars: &Guides, expr: &str) -> Result<f64> {
    let mut parts = expr.split_whitespace();
    let op = parts.next().ok_or(BAD)?;
    let mut next = || value(vars, parts.next().unwrap_or("0"));
    let (a, b, c) = (next()?, next()?, next()?);
    let angle = (b / DEG).to_radians();
    Ok(match op {
        "val" => a,
        "+-" => a + b - c,
        "*/" | "+/" if c == 0. => 0.,
        "*/" => a * b / c,
        "+/" => (a + b) / c,
        "abs" => a.abs(),
        "min" => a.min(b),
        "max" => a.max(b),
        "pin" => b.max(a).min(c),
        "?:" => {
            if a > 0. {
                b
            } else {
                c
            }
        }
        "mod" => a.hypot(b).hypot(c),
        "sqrt" => a.max(0.).sqrt(),
        "at2" => b.atan2(a).to_degrees() * DEG,
        "cos" => a * angle.cos(),
        "sin" => a * angle.sin(),
        "tan" => a * angle.tan(),
        "cat2" => a * c.atan2(b).cos(),
        "sat2" => a * c.atan2(b).sin(),
        _ => return Err(BAD),
    })
}
pub(super) fn guides<'a>(def: N<'a>, prop: N, w: f64, h: f64) -> Result<Guides<'a>> {
    let mut vars = Guides::from([
        ("w", w),
        ("h", h),
        ("l", 0.),
        ("t", 0.),
        ("r", w),
        ("b", h),
        ("ss", w.min(h)),
        ("vc", h / 2.),
        ("hc", w / 2.),
        ("wd2", w / 2.),
        ("hd2", h / 2.),
        ("wd3", w / 3.),
        ("hd3", h / 3.),
        ("wd4", w / 4.),
        ("hd4", h / 4.),
        ("wd5", w / 5.),
        ("hd5", h / 5.),
        ("wd6", w / 6.),
        ("hd6", h / 6.),
        ("wd8", w / 8.),
        ("hd8", h / 8.),
        ("wd12", w / 12.),
        ("wd32", w / 32.),
        ("ssd6", w.min(h) / 6.),
        ("ssd8", w.min(h) / 8.),
        ("ssd16", w.min(h) / 16.),
        ("ssd32", w.min(h) / 32.),
        ("cd2", 180. * DEG),
        ("cd4", 90. * DEG),
        ("3cd4", 270. * DEG),
    ]);
    let overrides = child(prop, "prstGeom").and_then(|n| child(n, "avLst"));
    for list in ["avLst", "gdLst"] {
        let Some(nodes) = child(def, list) else {
            continue;
        };
        for gd in nodes.children().filter(Node::is_element) {
            let key = attr(gd, "name");
            let mut v = formula(&vars, attr(gd, "fmla"))?;
            if list == "avLst" {
                if let Some(n) = overrides.and_then(|a| {
                    a.children()
                        .find(|g| g.has_tag_name("gd") && attr(*g, "name") == key)
                }) {
                    if let Some(raw) = attr(n, "fmla")
                        .strip_prefix("val ")
                        .and_then(|s| s.parse::<i32>().ok())
                    {
                        v = raw as f64;
                    }
                }
            }
            if !v.is_finite() {
                return Err(LIMIT);
            }
            vars.insert(key, v);
        }
    }
    Ok(vars)
}
// DrawingML gives the polar angle of the radius, not the ellipse parameter.
// Split full turns so SVG never drops an arc with coincident endpoints.
pub(super) fn arc(
    d: &mut String,
    current: &mut (f64, f64),
    rx: f64,
    ry: f64,
    start: f64,
    sweep: f64,
    scale: (f64, f64),
) {
    if rx <= 0. || ry <= 0. || sweep == 0. {
        return;
    }
    let offset = |degrees: f64| {
        let (s, c) = (degrees / DEG).to_radians().sin_cos();
        let theta = (rx * s).atan2(ry * c);
        (rx * theta.cos() * scale.0, ry * theta.sin() * scale.1)
    };
    let initial = *current;
    let (ox, oy) = offset(start);
    let center = (current.0 - ox, current.1 - oy);
    let steps = if sweep.abs() >= 360. * DEG { 2 } else { 1 };
    let (a, b) = (rx * scale.0, ry * scale.1);
    let large = (sweep.abs() / steps as f64 > 180. * DEG) as u8;
    let forward = (sweep > 0.) as u8;
    for i in 1..=steps {
        // Avoid accumulating floating-point drift at full-turn joins.
        *current = if i == steps && sweep.abs() == 360. * DEG {
            initial
        } else {
            let delta = offset(start + sweep * i as f64 / steps as f64);
            (center.0 + delta.0, center.1 + delta.1)
        };
        write!(
            d,
            "A{a:.4} {b:.4} 0 {large} {forward} {:.4} {:.4}",
            current.0, current.1
        )
        .unwrap();
    }
}
fn path(p: N, vars: &Guides, Box2(x, y, w, h): Box2) -> Result<String> {
    let scale = |k: &str, size: f64| {
        p.attribute(k)
            .map_or(1., |v| size / v.parse::<f64>().unwrap())
    };
    let (sx, sy) = (scale("w", w), scale("h", h));
    let mut d = String::new();
    let mut current = (x, y);
    for cmd in p.children().filter(Node::is_element) {
        let v = |k| value(vars, attr(cmd, k));
        d.push(match cmd.tag_name().name() {
            "moveTo" => 'M',
            "lnTo" => 'L',
            "quadBezTo" => 'Q',
            "cubicBezTo" => 'C',
            "close" => 'Z',
            "arcTo" => {
                arc(
                    &mut d,
                    &mut current,
                    v("wR")?,
                    v("hR")?,
                    v("stAng")?,
                    v("swAng")?,
                    (sx, sy),
                );
                continue;
            }
            _ => return Err(BAD),
        });
        for pt in cmd.children().filter(Node::is_element) {
            current = (
                x + value(vars, attr(pt, "x"))? * sx,
                y + value(vars, attr(pt, "y"))? * sy,
            );
            write!(d, " {:.4} {:.4}", current.0, current.1).unwrap();
        }
    }
    Ok(d)
}
pub(super) fn draw(
    scene: &mut Scene,
    def: N,
    prop: N,
    b: Box2,
    fill: String,
    line: String,
    pen: f64,
) -> Result<Box2> {
    let Box2(_, _, w, h) = b;
    let vars = guides(def, prop, w, h)?;
    {
        // CT-137. Direct paths are drawn from the bundled definitions.
        // Unsupported adjustment expressions use their preset defaults.
        if child(prop, "prstGeom")
            .and_then(|g| child(g, "avLst"))
            .is_some_and(|a| {
                a.children().filter(Node::is_element).any(|g| {
                    attr(g, "fmla")
                        .strip_prefix("val ")
                        .and_then(|v| v.parse::<i32>().ok())
                        .is_none()
                        || !child(def, "avLst").is_some_and(|list| {
                            list.children()
                                .any(|d| d.has_tag_name("gd") && attr(d, "name") == attr(g, "name"))
                        })
                })
            })
        {
            scene.note("fallbackAdjustment");
        }
        for p in child(def, "pathLst")
            .ok_or(BAD)?
            .children()
            .filter(Node::is_element)
        {
            let mut d = path(p, &vars, b)?;
            // Keep all painted faces on the same objectBoundingBox gradient.
            // Zero-length subpaths add bounds without adding any filled area.
            if fill.starts_with("url(")
                && matches!(
                    def.tag_name().name(),
                    "can" | "bevel" | "cube" | "smileyFace" | "foldedCorner"
                )
                && attr(p, "fill") != "none"
            {
                for (x, y) in [(b.0, b.1), (b.0 + w, b.1 + h)] {
                    write!(d, "M{x:.4} {y:.4}Z").unwrap();
                }
            }
            let mode = attr(p, "fill");
            let ink = if mode == "none" {
                "none".into()
            } else {
                fill.clone()
            };
            let stroke = if attr(p, "stroke") == "false" {
                "none".into()
            } else {
                line.clone()
            };
            let tint = match mode {
                "lighten" => Some(("#ffffff", 0.4)),
                "lightenLess" => Some(("#ffffff", 0.2)),
                "darken" => Some(("#000000", 0.4)),
                "darkenLess" => Some(("#000000", 0.2)),
                _ => None,
            };
            if let Some((color, alpha)) = tint.filter(|_| ink != "none") {
                scene.note("tint");
                scene.push(Item::Path(d.clone(), ink))?;
                scene.push(Item::Pixels(d.clone(), color.into(), alpha))?;
                if stroke != "none" {
                    scene.push(Item::Drawing(d, "none".into(), stroke, pen))?;
                }
            } else {
                scene.push(Item::Drawing(d, ink, stroke, pen))?;
            }
        }
    }
    text_rect(def, &vars, b)
}
pub(super) fn text_rect(def: N, vars: &Guides, b: Box2) -> Result<Box2> {
    let Box2(x, y, _, _) = b;
    // CT-130. Chart markers and line presets omit DrawingML's optional text rectangle.
    let Some(rect) = child(def, "rect") else {
        return Ok(b);
    };
    let v = |k| value(vars, attr(rect, k));
    let (l, t, r, bt) = (v("l")?, v("t")?, v("r")?, v("b")?);
    Ok(Box2(x + l, y + t, (r - l).max(0.), (bt - t).max(0.)))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn compressed_presets_match_all_source_definitions() {
        let mut defs = Definitions::default();
        for &name in preset_source::NAMES {
            let node = defs.root(preset_data::definition(name).unwrap()).unwrap();
            assert_eq!(
                node.document().input_text(),
                preset_source::definition(name).unwrap()
            );
        }
        assert!(defs.root(&[0xff, 0xff]).is_err());
    }

    #[test]
    fn preset_cache_shares_only_definitions() {
        let mut defs = Definitions::default();
        let xml = preset_data::definition("roundRect").unwrap();
        let adjusted = parse(
            "<spPr><prstGeom><avLst><gd name='adj' fmla='val 35000'/></avLst></prstGeom></spPr>",
        )
        .unwrap();
        let plain = parse("<spPr/>").unwrap();
        let a = guides(defs.root(xml).unwrap(), adjusted.root_element(), 100., 50.).unwrap();
        assert_eq!(a["adj"], 35000.);
        let b = guides(defs.root(xml).unwrap(), plain.root_element(), 200., 100.).unwrap();
        assert_ne!(b["adj"], 35000.);
        assert_eq!(b["w"], 200.);
        assert_eq!(defs.0.len(), 1);
        for name in ["ellipse", "cube", "donut", "downArrow"] {
            defs.root(preset_data::definition(name).unwrap()).unwrap();
        }
        assert_eq!(defs.0.len(), 4);
        assert_eq!(defs.root(xml).unwrap().tag_name().name(), "roundRect");
    }

    fn sample(name: &str, props: &str) -> (Scene, Box2) {
        let doc = parse(props).unwrap();
        let mut scene = Scene::default();
        let b = draw(
            &mut scene,
            Definitions::default()
                .root(preset_data::definition(name).unwrap())
                .unwrap(),
            doc.root_element(),
            Box2(0., 0., 200., 100.),
            "#4477aa".into(),
            "#111111".into(),
            1.,
        )
        .unwrap();
        (scene, b)
    }
    // CT-130. Run each bundled definition through the evaluator irrespective
    // of the faster paths used by native rectangles, ellipses and connectors.
    #[test]
    fn ct130_every_preset_draws_finite_paths() {
        assert_eq!(preset_data::NAMES.len(), 187);
        assert!(preset_data::definition("unknownShape").is_none());
        let prop = parse("<spPr/>").unwrap();
        let mut defs = Definitions::default();
        for &name in preset_data::NAMES {
            let def = defs.root(preset_data::definition(name).unwrap()).unwrap();
            assert_eq!(def.tag_name().name(), name);
            for (w, h) in [(200., 100.), (100., 200.), (100., 100.)] {
                let mut scene = Scene::default();
                let Box2(x, y, tw, th) = draw(
                    &mut scene,
                    def,
                    prop.root_element(),
                    Box2(0., 0., w, h),
                    "#abcdef".into(),
                    "#123456".into(),
                    1.,
                )
                .unwrap_or_else(|e| panic!("{name} {w}×{h}: {e:?}"));
                assert!([x, y, tw, th].iter().all(|v| v.is_finite()), "{name}");
                let svg = scene.svg(w, h).unwrap();
                let doc = parse(&svg).unwrap();
                let paths: Vec<_> = doc.descendants().filter_map(|n| n.attribute("d")).collect();
                assert!(!paths.is_empty(), "{name}");
                for d in paths {
                    assert!(
                        d.starts_with('M')
                            && d.bytes().all(|c| b"MLAZCQ0123456789. -".contains(&c)),
                        "{name}"
                    );
                }
            }
        }
    }
    #[test]
    fn ct130_math_not_equal_uses_tangent_and_frame_has_hole() {
        // DrawingML angles are expressed in units of 1/60000 degree.
        assert!((formula(&Guides::new(), "tan 3 2700000").unwrap() - 3.).abs() < 1e-12);
        let (neq, _) = sample("mathNotEqual", "<spPr/>");
        assert!(matches!(&neq.items[0],Item::Drawing(d,..) if d.matches('L').count()>=12));
        let (frame, _) = sample("frame", "<spPr/>");
        assert!(
            matches!(&frame.items[0],Item::Drawing(d,..) if d.matches('M').count()==2 && d.matches('Z').count()==2)
        );
    }
    #[test]
    fn ct130_adjustments_change_wave_and_callout_bounds() {
        let (wave, _) = sample("wave", "<spPr><prstGeom><avLst><gd name='adj1' fmla='val 20000'/><gd name='adj2' fmla='val -10000'/></avLst></prstGeom></spPr>");
        assert!(
            matches!(&wave.items[0], Item::Drawing(d,..) if d.starts_with("M 40.0000 20.0000C") && d.matches('C').count()==2)
        );
        let (_, text) = sample(
            "rightArrowCallout",
            "<spPr><prstGeom><avLst><gd name='adj4' fmla='val 70000'/></avLst></prstGeom></spPr>",
        );
        assert_eq!((text.0, text.1, text.2, text.3), (0., 0., 140., 100.));
    }

    #[test]
    fn ct94_97_rounded_tail_and_down_arrow() {
        let (s,_)=sample("wedgeRoundRectCallout","<spPr><prstGeom><avLst><gd name='adj1' fmla='val 35000'/><gd name='adj2' fmla='val 72000'/></avLst></prstGeom></spPr>");
        assert!(
            matches!(&s.items[0],Item::Drawing(d,..) if d.contains("170.0000 122.0000") && d.matches('A').count()==4)
        );
        let (s, _) = sample("downArrow", "<spPr/>");
        assert!(
            matches!(&s.items[0],Item::Drawing(d,..) if d.contains("100.0000 100.0000") && d.contains("50.0000 0.0000"))
        );
    }
    #[test]
    fn ct83_elliptic_hole_and_signed_adjustment() {
        let (s, _) = sample("donut", "<spPr/>");
        assert!(
            matches!(&s.items[0],Item::Drawing(d,..) if d.contains("A75.0000 25.0000") && d.matches('A').count()>=4)
        );
        let (s,_)=sample("wedgeRectCallout","<spPr><prstGeom><avLst><gd name='adj1' fmla='val -25000'/><gd name='adj2' fmla='val 90000'/></avLst></prstGeom></spPr>");
        assert!(matches!(&s.items[0],Item::Drawing(d,..) if d.contains("50.0000 140.0000")));
    }
    #[test]
    fn ct84_facets_have_separate_shading_and_outline() {
        let (s, _) = sample("cube", "<spPr/>");
        assert_eq!(
            s.items
                .iter()
                .filter(|i| matches!(i, Item::Pixels(..)))
                .count(),
            2
        );
        assert!(
            matches!(s.items.last(),Some(Item::Drawing(_,fill,line,_)) if fill=="none" && line=="#111111")
        );
    }
    #[test]
    fn ct85_triangle_text_inside_lower_half() {
        let (_, b) = sample("triangle", "<spPr/>");
        assert_eq!((b.0, b.1, b.2, b.3), (50., 50., 100., 50.));
    }
}
