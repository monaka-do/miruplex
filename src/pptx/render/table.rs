use super::*;

pub(super) struct Style {
    kind: u8,
    accent: String,
    first: bool,
    last: bool,
    first_col: bool,
    bands: bool,
}
fn mix(rgb: &str, base: u8, amount: f64) -> String {
    let mut out = String::from("#");
    for i in [1, 3, 5] {
        let c = u8::from_str_radix(&rgb[i..i + 2], 16).unwrap_or(base);
        let value = (c as f64 * (1. - amount) + base as f64 * amount).round() as u8;
        out += &format!("{value:02X}");
    }
    out
}
impl Style {
    pub(super) fn parse(scene: &Scene, t: N) -> Self {
        let p = child(t, "tblPr").unwrap_or(t);
        let flag = |k| matches!(attr(p, k), "1" | "true");
        let kind = match child(p, "tableStyleId")
            .and_then(|id| id.text())
            .unwrap_or("")
            .to_ascii_uppercase()
            .as_str()
        {
            "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}" => 1,
            "{69012ECD-51FC-41F1-AA8D-1B2483CD663E}" => 2,
            "{125E5076-3810-47DD-B79F-674D7AD40C01}" => 3,
            "{5940675A-B579-460E-94D1-54222C63F5DA}" => 4,
            _ => 0,
        };
        Self {
            kind,
            accent: scene
                .colors
                .get("accent1")
                .cloned()
                .unwrap_or("#4F81BD".into()),
            first: flag("firstRow"),
            last: flag("lastRow"),
            first_col: flag("firstCol"),
            bands: flag("bandRow"),
        }
    }
    pub(super) fn draw(
        &self,
        scene: &mut Scene,
        cell: N,
        b: Box2,
        i: usize,
        j: usize,
        rows: usize,
    ) -> Result<()> {
        let header = self.first && i == 0;
        let footer = self.last && i + 1 == rows;
        let side = self.first_col && j == 0;
        let band = self.bands && i % 2 == usize::from(self.first);
        let white = "#FFFFFF".to_owned();
        let black = "#000000".to_owned();
        let accent = &self.accent;
        let (fill, stroke, light) = match self.kind {
            1 if header || footer || side => (accent.clone(), white.clone(), true),
            1 => (
                mix(&mix(accent, 135, 0.27), 255, if band { 0.69 } else { 0.85 }),
                white.clone(),
                false,
            ),
            2 if header => (accent.clone(), white.clone(), true),
            2 => (white.clone(), accent.clone(), false),
            3 if header => (black.clone(), white.clone(), true),
            3 => (
                mix(
                    accent,
                    0,
                    if footer {
                        0.36
                    } else if band || side {
                        0.21
                    } else {
                        0.
                    },
                ),
                white.clone(),
                true,
            ),
            4 => (white.clone(), black.clone(), false),
            _ => (
                (if i == 0 { "#dbe7fa" } else { "#ffffff" }).into(),
                "#c7d5ea".into(),
                false,
            ),
        };
        let props = child(cell, "tcPr").unwrap_or(cell);
        let bg = if child(props, "noFill").is_some() {
            "none".to_string()
        } else {
            scene.color(props, &fill)
        };
        scene.push(Item::Rect(b, bg, stroke, 0.))?;
        if let Some(body) = child(cell, "txBody") {
            let begin = scene.items.len();
            let explicit = find(body, "solidFill").is_some();
            scene.text(body, b, if self.kind == 0 { 16. } else { 24. }, &[])?;
            for item in &mut scene.items[begin..] {
                if let Item::Label(_, _, _, ink, _, bold) = item {
                    if light && !explicit {
                        *ink = white.clone()
                    }
                    *bold |= self.kind != 0 && (header || footer || side);
                }
            }
        }
        Ok(())
    }
}
pub(super) fn borders(scene: &mut Scene, p: N, Box2(x, y, w, h): Box2) -> Result<()> {
    let (u, v) = (x + w, y + h);
    for (tag, a, b, c, d) in [
        ("lnL", x, y, x, v),
        ("lnR", u, y, u, v),
        ("lnT", x, y, u, y),
        ("lnB", x, v, u, v),
        ("lnTlToBr", x, y, u, v),
        ("lnBlToTr", x, v, u, y),
    ] {
        if let Some(ln) = child(p, tag).filter(|l| child(*l, "noFill").is_none()) {
            let width = number(ln, "w").unwrap_or(1.).clamp(0., 168.);
            let ink = scene.color(ln, "#000000");
            scene.pen(format!("M{a} {b} L{c} {d}"), &ink, width, ln)?;
        }
    }
    Ok(())
}
