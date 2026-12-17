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
        let dash: &[u8] = match child(ln, "prstDash").map(|p| attr(p, "val")).unwrap_or("") {
            "dash" => &[4, 3],
            "dot" => &[1, 3],
            "lgDash" => &[8, 3],
            "dashDot" => &[4, 3, 1, 3],
            "lgDashDot" => &[8, 3, 1, 3],
            "lgDashDotDot" => &[8, 3, 1, 3, 1, 3],
            "sysDash" => &[3, 1],
            "sysDot" => &[1, 1],
            _ => &[],
        };
        if !dash.is_empty() {
            let values = dash
                .iter()
                .map(|v| (*v as f64 * width).to_string())
                .collect::<Vec<_>>()
                .join(" ");
            self.extra(self.items.len(), format!(" stroke-dasharray='{values}'"));
        }
        self.push(Item::Drawing(d, "none".into(), color.into(), width))
    }
}
