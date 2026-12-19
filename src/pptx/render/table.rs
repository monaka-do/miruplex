use super::*;

// CT-144. A table style selects its own text colors independently
// of the slide's tx1 mapping. Resolve theme colors once per slide.
#[derive(Default, Clone)]
pub(super) struct TextColors {
    body: Option<String>,
    header: Option<String>,
    footer: Option<String>,
    side: Option<String>,
}
impl Scene {
    pub(super) fn load_table_styles(&mut self, root: N) -> Result<()> {
        for style in root.children().filter(|n| n.has_tag_name("tblStyle")) {
            let id = attr(style, "styleId");
            if id.len() > 128 || self.table_styles.len() >= 512 {
                return Err(LIMIT);
            }
            let color = |section: &str| {
                let tx = child(child(style, section)?, "tcTxStyle")?;
                let node = tx.children().find(|n| {
                    n.is_element()
                        && matches!(
                            n.tag_name().name(),
                            "schemeClr" | "srgbClr" | "sysClr" | "prstClr"
                        )
                })?;
                let (rgb, _) = self.single_color(node).ok()?;
                let [r, g, b] = rgb.map(|v| (v * 255.).round() as u8);
                Some(format!("#{r:02X}{g:02X}{b:02X}"))
            };
            let colors = TextColors {
                body: color("wholeTbl"),
                header: color("firstRow"),
                footer: color("lastRow"),
                side: color("firstCol"),
            };
            if self
                .table_styles
                .insert(id.to_ascii_uppercase(), colors)
                .is_some()
            {
                return Err(BROKEN);
            }
        }
        Ok(())
    }
}
pub(super) struct Style {
    text: TextColors,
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
        let id = child(p, "tableStyleId")
            .and_then(|id| id.text())
            .unwrap_or("")
            .to_ascii_uppercase();
        let kind = match id.as_str() {
            "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}" => 1,
            "{69012ECD-51FC-41F1-AA8D-1B2483CD663E}" => 2,
            "{125E5076-3810-47DD-B79F-674D7AD40C01}" => 3,
            "{5940675A-B579-460E-94D1-54222C63F5DA}" => 4,
            _ => 0,
        };
        Self {
            text: scene.table_styles.get(&id).cloned().unwrap_or_default(),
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
        (i, j): (usize, usize),
        rows: usize,
        resources: (&Links, &mut Vec<String>),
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
        } else if let Some(g) = child(props, "gradFill") {
            scene.gradient(g, None, b, 0.)?
        } else {
            scene.color(props, &fill)
        };
        scene.push(Item::Rect(b, bg, stroke, 0.))?;
        if let Some(body) = child(cell, "txBody") {
            let begin = scene.items.len();
            let region = if header {
                &self.text.header
            } else if footer {
                &self.text.footer
            } else if side {
                &self.text.side
            } else {
                &None
            };
            scene.cell_ink = region.as_ref().or(self.text.body.as_ref()).cloned().or({
                if light {
                    Some(white)
                } else if self.kind != 0 {
                    Some(black)
                } else {
                    None
                }
            });
            let rendered = scene.text_with_links(
                body,
                b,
                if self.kind == 0 { 16. } else { 24. },
                &[],
                Some(resources),
            );
            scene.cell_ink = None;
            rendered?;
            for item in &mut scene.items[begin..] {
                if let Item::Label(_, _, _, _, _, bold) = item {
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

impl Scene {
    pub(super) fn table(
        &mut self,
        t: N,
        Box2(x, y, w, h): Box2,
        refs: &Links,
        media: &mut Vec<String>,
    ) -> Result<()> {
        let widths = child(t, "tblGrid")
            .ok_or(BROKEN)?
            .children()
            .filter(|n| n.has_tag_name("gridCol"))
            .map(|n| number(n, "w"))
            .collect::<Result<Vec<_>>>()?;
        let rows: Vec<_> = t.children().filter(|n| n.has_tag_name("tr")).collect();
        let total = widths.iter().sum::<f64>();
        let mut heights = rows
            .iter()
            .map(|n| number(*n, "h"))
            .collect::<Result<Vec<_>>>()?;
        let mut full = heights.iter().sum::<f64>();
        if h > full {
            for (row, rh) in rows.iter().zip(heights.iter_mut()) {
                let lines = row
                    .children()
                    .filter(|v| v.has_tag_name("tc") && v.attribute("rowSpan").is_none())
                    .filter_map(|v| child(v, "txBody"))
                    .map(|v| v.children().filter(|p| p.has_tag_name("p")).count())
                    .max()
                    .unwrap_or(0);
                if lines > 1 {
                    let extra = (lines as f64 * 28.8 + 9.6 - *rh).max(0.).min(h - full);
                    *rh += extra;
                    full += extra;
                }
            }
        }
        if total <= 0. || full <= 0. {
            return Err(BROKEN);
        }
        if widths.len().saturating_mul(rows.len()) > 50000 {
            return Err(LIMIT);
        }
        let style = table::Style::parse(self, t);
        if style.kind == 0
            && child(t, "tblPr")
                .and_then(|v| child(v, "tableStyleId"))
                .is_some()
        {
            self.note("fallbackTable");
        }
        let mut borders = Vec::new();
        let mut covered = vec![vec![false; widths.len()]; rows.len()];
        let mut top = y;
        for (i, row) in rows.iter().enumerate() {
            let mut left = x;
            let rh = h * heights[i] / full;
            let cells: Vec<_> = row.children().filter(|n| n.has_tag_name("tc")).collect();
            if cells.len() != widths.len() {
                return Err(BROKEN);
            }
            for (j, cell) in cells.into_iter().enumerate() {
                let cw = w * widths[j] / total;
                let merged = ["vMerge", "hMerge"]
                    .iter()
                    .any(|key| matches!(attr(cell, key), "1" | "true"));
                if merged != covered[i][j] {
                    return Err(BROKEN);
                }
                if merged {
                    left += cw;
                    continue;
                }
                let span = |key: &str, max: usize| {
                    cell.attribute(key)
                        .unwrap_or("1")
                        .parse::<usize>()
                        .ok()
                        .filter(|v| *v > 0 && *v <= max)
                        .ok_or(BROKEN)
                };
                let cols = span("gridSpan", widths.len() - j)?;
                let rows = span("rowSpan", heights.len() - i)?;
                for row in &mut covered[i..i + rows] {
                    for slot in &mut row[j..j + cols] {
                        if *slot {
                            return Err(BROKEN);
                        }
                        *slot = true;
                    }
                }
                let b = Box2(
                    left,
                    top,
                    w * widths[j..j + cols].iter().sum::<f64>() / total,
                    h * heights[i..i + rows].iter().sum::<f64>() / full,
                );
                style.draw(self, cell, b, (i, j), heights.len(), (refs, media))?;
                if let Some(p) = child(cell, "tcPr") {
                    borders.push((p, b));
                }
                left += cw;
            }
            top += rh;
        }
        for (p, b) in borders {
            table::borders(self, p, b)?
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct144_distinguish_table_ink_and_font_reference() {
        let doc=parse("<tblStyleLst><tblStyle styleId='ab'><wholeTbl><tcTxStyle><fontRef><srgbClr val='FF0000'/></fontRef><schemeClr val='dk1'/></tcTxStyle></wholeTbl></tblStyle></tblStyleLst>").unwrap();
        let mut scene = Scene::default();
        scene.colors.insert("tx1".into(), "#FFFFFF".into());
        scene.colors.insert("dk1".into(), "#223344".into());
        scene.load_table_styles(doc.root_element()).unwrap();
        assert_eq!(scene.table_styles["AB"].body.as_deref(), Some("#223344"));
        assert_eq!(scene.load_table_styles(doc.root_element()), Err(BROKEN));
    }
}
