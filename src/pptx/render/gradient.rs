// CT-70/71. Only generated paint identifiers and numeric/color literals enter SVG.
use super::*;

#[derive(Default)]
pub(super) struct Paints {
    pub(super) defs: String,
    count: usize,
    pub(super) nodes: usize,
}

pub(super) fn fraction(s: &str) -> Option<f64> {
    if let Some(v) = s.strip_suffix('%') {
        v.parse::<f64>()
            .ok()
            .filter(|v| v.is_finite())
            .map(|v| v / 100.)
    } else {
        s.parse::<i32>().ok().map(|v| v as f64 / 100000.)
    }
}

fn adjust(rgb: [f64; 3], op: &str, v: f64) -> [f64; 3] {
    let hi = rgb.into_iter().fold(0., f64::max);
    let lo = rgb.into_iter().fold(1., f64::min);
    let mid = (hi + lo) / 2.;
    let chroma = hi - lo;
    let sat = if chroma == 0. {
        0.
    } else {
        chroma / (1. - (2. * mid - 1.).abs())
    };
    let change = |x: f64| {
        match op {
            "lumMod" | "satMod" => x * v,
            "lumOff" | "satOff" => x + v,
            _ => v,
        }
        .clamp(0., 1.)
    };
    let (l, s) = if op.starts_with("lum") {
        (change(mid), sat)
    } else {
        (mid, change(sat))
    };
    if chroma == 0. {
        return [l; 3];
    }
    let scale = s * (1. - (2. * l - 1.).abs()) / chroma;
    rgb.map(|x| (l + (x - mid) * scale).clamp(0., 1.))
}

fn linear_mix(c: f64, op: &str, v: f64) -> f64 {
    let light = if c <= 0.04045 {
        c / 12.92
    } else {
        ((c + 0.055) / 1.055).powf(2.4)
    };
    let x = if op == "tint" {
        1. - (1. - light) * v
    } else {
        light * v
    };
    if x <= 0.0031308 {
        12.92 * x
    } else {
        1.055 * x.powf(1. / 2.4) - 0.055
    }
}

impl Scene {
    fn stop_color(&self, n: N, reference: Option<N>, approx: &mut bool) -> Result<([f64; 3], f64)> {
        let color = n.first_element_child().ok_or(BROKEN)?;
        self.convert_color(color, reference, approx)
    }
    pub(super) fn single_color(&self, c: N) -> Result<([f64; 3], f64)> {
        self.convert_color(c, None, &mut false)
    }
    fn convert_color(
        &self,
        color: N,
        reference: Option<N>,
        approx: &mut bool,
    ) -> Result<([f64; 3], f64)> {
        let key = attr(color, "val");
        let (mut rgb, mut alpha) = if color.has_tag_name("schemeClr") && key == "phClr" {
            self.stop_color(reference.ok_or(BAD)?, None, approx)?
        } else {
            let value = match color.tag_name().name() {
                "srgbClr" => hex(key),
                "prstClr" => match key {
                    "black" => Some("#000000".into()),
                    "white" => Some("#ffffff".into()),
                    "red" => Some("#ff0000".into()),
                    _ => None,
                },
                "sysClr" => hex(attr(color, "lastClr")),
                "schemeClr" => self.colors.get(key).cloned(),
                _ => None,
            };
            let Some(value) = value else {
                *approx = true;
                return Ok(([0.; 3], 1.));
            };
            let mut channels = [0.; 3];
            for (i, x) in channels.iter_mut().enumerate() {
                *x = u8::from_str_radix(&value[1 + i * 2..3 + i * 2], 16).map_err(|_| BROKEN)?
                    as f64
                    / 255.;
            }
            (channels, 1.0_f64)
        };
        for t in color.children().filter(Node::is_element) {
            let op = t.tag_name().name();
            let Some(v) = fraction(attr(t, "val")) else {
                *approx = true;
                continue;
            };
            match op {
                "alpha" => alpha = v,
                "alphaMod" => alpha *= v,
                "alphaOff" => alpha += v,
                "lum" | "lumMod" | "lumOff" | "sat" | "satMod" | "satOff" => {
                    rgb = adjust(rgb, op, v)
                }
                "tint" | "shade" => rgb = rgb.map(|x| linear_mix(x, op, v.clamp(0., 1.))),
                _ => *approx = true,
            }
            alpha = alpha.clamp(0., 1.);
        }
        Ok((rgb, alpha))
    }

    pub(super) fn paint(&self, n: N) -> Result<(String, f64)> {
        self.paint_ref(n, None)
    }
    pub(super) fn paint_ref(&self, n: N, reference: Option<N>) -> Result<(String, f64)> {
        if n.first_element_child().is_none() && n.has_tag_name("solidFill") {
            return Ok(("#000000".into(), 1.));
        }
        let mut approx = false;
        let (rgb, alpha) = self.stop_color(n, reference, &mut approx)?;
        if approx && child(n, "schemeClr").is_some_and(|v| attr(v, "val") == "phClr") {
            return Err(BAD);
        }
        let [r, g, b] = rgb.map(|v| (v * 255.).round() as u8);
        Ok((format!("#{r:02X}{g:02X}{b:02X}"), alpha))
    }

    pub(super) fn gradient(
        &mut self,
        g: N,
        reference: Option<N>,
        b: Box2,
        rot: f64,
    ) -> Result<String> {
        let list = child(g, "gsLst").ok_or(BAD)?;
        let mut points = Vec::new();
        for stop in list.children().filter(|n| n.has_tag_name("gs")) {
            if points.len() >= 256 {
                return Err(LIMIT);
            }
            let pos = fraction(attr(stop, "pos")).ok_or(BROKEN)?.clamp(0., 1.);
            let mut approx = false;
            let (rgb, a) = self.stop_color(stop, reference, &mut approx)?;
            if approx {
                self.note("fallbackColor");
            }
            // CT-112. SVG interpolates stop RGB and opacity independently.
            // Replacing a transparent endpoint with black darkens the entire ramp.
            points.push((pos, rgb.map(|x| (255. * x).round() as u8), a));
        }
        if points.is_empty() {
            return Err(BROKEN);
        }
        points.sort_by(|a, b| a.0.total_cmp(&b.0));
        // Approximate the eased, linear-light ramp used for two-color backgrounds.
        if g.parent().is_some_and(|v| v.has_tag_name("bgPr"))
            && points.len() == 2
            && points[0].0 == 0.
            && points[1].0 == 1.
            && points.iter().all(|t| t.2 == 1.)
            && child(g, "lin").is_some()
        {
            let (a, b) = (points[0].1, points[1].1);
            points = (0..=16)
                .map(|i| {
                    let t = i as f64 / 16.;
                    let weight = t * t * (3. - 2. * t);
                    let rgb = std::array::from_fn(|k| {
                        ((1. - weight) * (a[k] as f64).powf(2.2) + weight * (b[k] as f64).powf(2.2))
                            .powf(1. / 2.2)
                            .round() as u8
                    });
                    (t, rgb, 1.)
                })
                .collect();
        }
        let mut stops = String::new();
        for (offset, [r, g, b], alpha) in &points {
            write!(stops,"<stop offset='{offset}' stop-color='#{r:02x}{g:02x}{b:02x}' stop-opacity='{alpha}'/>").map_err(|_|LIMIT)?;
        }
        if child(g, "path").is_some_and(|v| !matches!(attr(v, "path"), "circle" | "rect")) {
            self.note("gradient");
        }
        let p = &mut self.paints;
        p.count += 1;
        let id = format!("mpg{}", p.count);
        p.nodes += 1 + points.len();
        let w = b.2.max(0.0001);
        let h = b.3.max(0.0001);
        if let Some(path) = child(g, "path") {
            let inset = |k| {
                child(path, "fillToRect")
                    .and_then(|n| fraction(attr(n, k)))
                    .unwrap_or(0.)
            };
            let x = ((1. + inset("l") - inset("r")) / 2.).clamp(0., 1.);
            let y = ((1. + inset("t") - inset("b")) / 2.).clamp(0., 1.);
            if attr(path, "path") == "rect" {
                // Each sector interpolates perpendicular to one edge. The
                // pattern is a single tile in normalized shape coordinates.
                let mut faces = String::new();
                for (i, (u, v, d)) in [
                    (x, 0., "M0 0 L1 0"),
                    (1., y, "M1 0 L1 1"),
                    (x, 1., "M1 1 L0 1"),
                    (0., y, "M0 1 L0 0"),
                ]
                .into_iter()
                .enumerate()
                {
                    if (x, y) == (u, v) {
                        continue;
                    }
                    p.nodes += 2 + points.len();
                    write!(p.defs,"<linearGradient id='{id}s{i}' gradientUnits='userSpaceOnUse' x1='{x}' y1='{y}' x2='{u}' y2='{v}'>{stops}</linearGradient>").map_err(|_|LIMIT)?;
                    write!(faces, "<path d='{d} L{x} {y} Z' fill='url(#{id}s{i})'/>")
                        .map_err(|_| LIMIT)?;
                }
                write!(p.defs,"<pattern shape-rendering='crispEdges' id='{id}' width='1' height='1' patternContentUnits='objectBoundingBox'>{faces}</pattern>").map_err(|_|LIMIT)?;
            } else {
                let r = (w * x.max(1. - x)).hypot(h * y.max(1. - y));
                let (x, y) = (b.0 + x * w, b.1 + y * h);
                write!(
                    p.defs,
                    "<radialGradient gradientUnits='userSpaceOnUse' id='{id}' cx='{x}' cy='{y}' r='{r}'>{stops}</radialGradient>"
                )
                .map_err(|_| LIMIT)?;
            }
        } else {
            let lin = child(g, "lin").unwrap_or(g);
            let angle = attr(lin, "ang").parse::<i32>().unwrap_or(0) as f64 / 60000.;
            let (mut dy, mut dx) = angle.to_radians().sin_cos();
            if matches!(attr(lin, "scaled"), "1" | "true") {
                dx *= w;
                dy *= h;
            }
            if matches!(attr(g, "rotWithShape"), "0" | "false") {
                let (s, c) = rot.to_radians().sin_cos();
                (dx, dy) = (dx * c + dy * s, dy * c - dx * s);
            }
            // Project all four corners onto the physical gradient axis.
            // SVG objectBoundingBox scales the normal by (1/w,1/h).
            if dx.abs() < 1e-12 {
                dx = 0.;
            }
            if dy.abs() < 1e-12 {
                dy = 0.;
            }
            let (a, b) = (dx * w, dy * h);
            let scale = (a.abs() + b.abs()) / (2. * (a * a + b * b));
            let (u, v) = (a * scale, b * scale);
            write!(p.defs,"<linearGradient id='{id}' x1='{}' y1='{}' x2='{}' y2='{}'>{stops}</linearGradient>",0.5-u,0.5-v,0.5+u,0.5+v).map_err(|_|LIMIT)?;
        }
        if p.defs.len() > 4 << 20 || p.nodes + self.items.len() > 50000 {
            return Err(LIMIT);
        }
        Ok(format!("url(#{id})"))
    }
}

impl Scene {
    pub(super) fn hatch(&mut self, p: N) -> Result<String> {
        let fg = child(p, "fgClr")
            .and_then(|n| self.paint(n).ok())
            .map(|v| v.0)
            .unwrap_or("#000000".into());
        let bg = child(p, "bgClr")
            .and_then(|n| self.paint(n).ok())
            .map(|v| v.0)
            .unwrap_or("#ffffff".into());
        // Fixed tile geometry only. No paths or identifiers from the document.
        let (size,d)=match attr(p,"prst"){
            // CT-140. DrawingML patterns repeat on a fixed pixel grid.
            "wdUpDiag"=>(8,"M0 5 L5 0 8 0 0 8 Z M5 8 L8 5 8 8 Z"),
            "pct5"=>(8,"M0 0 L1 0 1 1 0 1 Z M4 4 L5 4 5 5 4 5 Z"),
            "dkHorz"=>(4,"M0 0 L4 0 4 2 0 2 Z"),
            "trellis"=>(8,"M0 0 L8 0 8 8 0 8 Z M1 1 L1 3 3 3 3 1 Z M5 1 L5 3 7 3 7 1 Z M3 5 L3 7 5 7 5 5 Z M7 5 L7 7 8 7 8 5 Z M0 5 L0 7 1 7 1 5 Z"),
            "divot"=>(8,"M0 0 L2 0 2 2 1 2 1 1 0 1 Z M4 4 L6 4 6 5 5 5 5 6 4 6 Z"),
            "zigZag"=>(8,"M0 0 L4 4 8 0 8 2 4 6 0 2 Z"),
            "pct20"|"pct25"=>(4,"M0 0 L1 0 1 2 0 2 Z M2 2 L3 2 3 4 2 4 Z"),
            "pct50"=>(2,"M0 0 L1 0 1 1 0 1 Z M1 1 L2 1 2 2 1 2 Z"),
            "horz"=>(8,"M0 0 L8 0 8 1 0 1 Z"),
            "vert"=>(8,"M0 0 L1 0 1 8 0 8 Z"),
            "cross"=>(8,"M0 0 L8 0 8 1 1 1 1 8 0 8 Z"),
            "dnDiag"=>(8,"M0 0 L1 0 8 7 8 8 7 8 0 1 Z"),
            "diagBrick"=>(16,"M0 0 L1 0 0 1 Z M0 7 L7 0 9 0 0 9 Z M0 15 L15 0 16 0 16 1 1 16 0 16 Z M7 16 L16 7 16 9 9 16 Z M0 8 L1 7 5 11 4 12 Z M8 0 L9 0 13 3 12 4 Z M4 4 L5 3 9 7 8 8 Z M12 12 L13 11 16 14 16 16 Z"),
            "smCheck"=>(4,"M0 0 L2 0 2 2 0 2 Z M2 2 L4 2 4 4 2 4 Z"),
            _=>{self.note("fallbackPattern");return Ok(bg)}
        };
        let paint = &mut self.paints;
        paint.nodes += 3;
        paint.count += 1;
        let id = format!("mpg{}", paint.count);
        write!(paint.defs,"<pattern id='{id}' patternUnits='userSpaceOnUse' width='{size}' height='{size}'><path fill='{bg}' d='M0 0 L{size} 0 {size} {size} 0 {size} Z'/><path fill='{fg}' d='{d}'/></pattern>").map_err(|_|LIMIT)?;
        if paint.defs.len() > 4 << 20 {
            return Err(LIMIT);
        }
        Ok(format!("url(#{id})"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn theme_and_alpha() {
        let d=parse("<gradFill><gsLst><gs pos='100000'><schemeClr val='phClr'><satMod val='0'/><lumMod val='50000'/><alpha val='40000'/></schemeClr></gs><gs pos='0'><srgbClr val='123456'/></gs></gsLst><lin ang='5400000' scaled='1'/></gradFill>").unwrap();
        let reference = parse("<fillRef><schemeClr val='accent1'/></fillRef>").unwrap();
        let mut s = Scene::default();
        s.colors.insert("accent1".into(), "#ff0000".into());
        s.gradient(
            d.root_element(),
            Some(reference.root_element()),
            Box2(0., 0., 300., 150.),
            0.,
        )
        .unwrap();
        let svg = s.svg(300., 150.).unwrap();
        assert!(svg.contains("y1='0'") && svg.contains("y2='1'"));
        assert!(svg.contains("#404040' stop-opacity='0.4'"));
        assert!(svg.find("#123456") < svg.find("#404040"));
    }
    #[test]
    fn ct112_transparent_stops_retain_rgb() {
        let d = parse(concat!(
            "<gradFill><gsLst>",
            "<gs pos='0'><srgbClr val='7030A0'/></gs>",
            "<gs pos='50000'><srgbClr val='7030A0'><alpha val='0'/></srgbClr></gs>",
            "<gs pos='100000'><schemeClr val='accent1'><alpha val='0'/></schemeClr></gs>",
            "</gsLst><lin ang='0'/></gradFill>"
        ))
        .unwrap();
        let mut scene = Scene::default();
        scene.colors.insert("accent1".into(), "#125699".into());
        scene
            .gradient(d.root_element(), None, Box2(0., 0., 100., 50.), 0.)
            .unwrap();
        let svg = scene.svg(100., 50.).unwrap();
        assert!(svg.contains("offset='0.5' stop-color='#7030a0' stop-opacity='0'"));
        assert!(svg.contains("offset='1' stop-color='#125699' stop-opacity='0'"));
    }

    #[test]
    fn ct140_hatches_are_distinct_and_unknown_patterns_are_reported() {
        let mut scene = Scene::default();
        for (i, name) in ["wdUpDiag", "pct5", "dkHorz", "trellis", "divot", "zigZag"]
            .iter()
            .enumerate()
        {
            let xml = format!("<pattFill prst='{name}'/>");
            let doc = parse(&xml).unwrap();
            assert_eq!(
                scene.hatch(doc.root_element()).unwrap(),
                format!("url(#mpg{})", i + 1)
            );
        }
        assert!(!scene.approximate);
        let unknown = parse("<pattFill prst='unknown'/>").unwrap();
        assert_eq!(scene.hatch(unknown.root_element()).unwrap(), "#ffffff");
        assert!(scene.approximate);
        assert_eq!(scene.paints.nodes, 18);
    }

    #[test]
    fn cap_stops() {
        let xml = format!(
            "<gradFill><gsLst>{}</gsLst></gradFill>",
            "<gs pos='0'><srgbClr val='ffffff'/></gs>".repeat(257)
        );
        let d = parse(&xml).unwrap();
        assert_eq!(
            Scene::default().gradient(d.root_element(), None, Box2(0., 0., 1., 1.), 0.),
            Err(LIMIT)
        );
    }
}
