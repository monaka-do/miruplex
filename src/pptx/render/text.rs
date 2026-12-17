use super::*;

impl Scene {
    pub(super) fn text(
        &mut self,
        body: N,
        Box2(x, y, w, h): Box2,
        default: f64,
        parents: &[N],
    ) -> Result<()> {
        profile_scope!(text);
        let props = child(body, "bodyPr").unwrap_or(body);
        let left = number(props, "lIns").unwrap_or(9.6);
        let mut top = y + number(props, "tIns").unwrap_or(4.8);
        let shape = body.parent().unwrap_or(body);
        let cell_props = child(shape, "tcPr").unwrap_or(props);
        let warp = child(props, "prstTxWarp")
            .map(|p| attr(p, "prst"))
            .unwrap_or("");
        let bend = match warp {
            "textArchUp" => 1,
            "textArchDown" => 2,
            "textCircle" => 3,
            "textWave1" => 4,
            "textInflate" => 5,
            "textDeflate" => 6,
            "textChevron" => 7,
            "textTriangle" => 8,
            "textSlantUp" => 9,
            "textFadeRight" => 10,
            "textButton" => 11,
            _ => 0,
        };
        let layout = parents
            .first()
            .and_then(|root| placeholder_shape(shape, *root));
        let kind = find(shape, "ph")
            .and_then(|ph| ph.attribute("type"))
            .or_else(|| layout.and_then(|sp| find(sp, "ph")?.attribute("type")));
        let master = parents
            .iter()
            .find(|n| n.has_tag_name("sldMaster"))
            .and_then(|m| child(*m, "txStyles"))
            .and_then(|styles| {
                child(
                    styles,
                    match kind {
                        Some("title" | "ctrTitle") => "titleStyle",
                        Some("body" | "obj" | "subTitle") => "bodyStyle",
                        _ => "otherStyle",
                    },
                )
            });
        let begin = self.items.len();
        for p in body.children().filter(|n| n.has_tag_name("p")) {
            let para = child(p, "pPr");
            let level = para
                .and_then(|n| attr(n, "lvl").parse::<u8>().ok())
                .unwrap_or(0)
                .min(8);
            let key = format!("lvl{}pPr", level + 1);
            let levels = [
                para,
                child(body, "lstStyle").and_then(|n| child(n, &key)),
                layout
                    .and_then(|n| child(child(n, "txBody")?, "lstStyle"))
                    .and_then(|n| child(n, &key)),
                parents
                    .iter()
                    .find(|n| n.has_tag_name("sldMaster"))
                    .filter(|_| matches!(kind, Some("dt" | "ftr" | "sldNum" | "hdr")))
                    .and_then(|root| placeholder_shape(shape, *root))
                    .and_then(|sp| child(child(child(sp, "txBody")?, "lstStyle")?, &key)),
                master.and_then(|n| child(n, &key)),
            ];
            let defaults = levels
                .iter()
                .flatten()
                .filter_map(|n| child(*n, "defRPr"))
                .collect::<Vec<_>>();
            let align = levels
                .iter()
                .flatten()
                .find_map(|p| p.attribute("algn"))
                .unwrap_or("");
            let right = number(props, "rIns").unwrap_or(9.6);
            let scale = child(props, "normAutofit")
                .and_then(|v| attr(v, "fontScale").parse::<u32>().ok())
                .unwrap_or(100000)
                .clamp(1000, 100000) as f64
                / 100000.;
            let mut line = self.items.len();
            let mut height: f64 = 0.;
            let spacing = |tag: &str| {
                levels
                    .iter()
                    .flatten()
                    .find_map(|n| {
                        child(child(*n, tag)?, "spcPts")?
                            .attribute("val")?
                            .parse::<u32>()
                            .ok()
                    })
                    .unwrap_or(0)
                    .min(158400) as f64
                    / 75.
            };
            top += spacing("spcBef");
            for r in p.children().filter(|n| n.is_element()) {
                if r.has_tag_name("br") {
                    for item in &mut self.items[line..] {
                        if let Item::Label(_, baseline, ..) = item {
                            *baseline += height * 1.03;
                        }
                    }
                    top += (if height > 0. { height } else { default }) * 1.2;
                    height = 0.;
                    line = self.items.len();
                    continue;
                }
                let equation = r.has_tag_name("m") || r.has_tag_name("oMath");
                let t = if equation {
                    ""
                } else if let Some(t) = child(r, "t").and_then(|n| n.text()) {
                    t
                } else {
                    continue;
                };
                let direct = if equation {
                    r.descendants()
                        .find(|v| v.has_tag_name("rPr") && v.has_attribute("sz"))
                } else {
                    child(r, "rPr")
                };
                let styles = direct
                    .into_iter()
                    .chain(defaults.iter().copied())
                    .collect::<Vec<_>>();
                let prop = |key: &str| styles.iter().find_map(|v| v.attribute(key)).unwrap_or("");
                let size = prop("sz")
                    .parse::<u32>()
                    .map(|n| n as f64 / 75.)
                    .unwrap_or(default)
                    * scale;
                if !(0.1..=6000.).contains(&size) || t.len() > 262144 {
                    return Err(LIMIT);
                }
                // A fontRef without an explicit color only selects a typeface (CT-82).
                let shape_ink = child(shape, "style")
                    .and_then(|v| child(v, "fontRef"))
                    .filter(|_| {
                        direct.is_none_or(|v| {
                            child(v, "solidFill").is_none() && child(v, "noFill").is_none()
                        })
                    })
                    .filter(|_| child(shape, "nvSpPr").is_some_and(|v| find(v, "ph").is_none()))
                    .and_then(|v| self.paint(v).ok());
                let color = if let Some((ink, _)) = shape_ink {
                    ink
                } else {
                    let ink = styles
                        .iter()
                        .find(|v| {
                            child(**v, "solidFill").is_some() || child(**v, "noFill").is_some()
                        })
                        .map(|n| {
                            if child(*n, "noFill").is_some() {
                                "none".into()
                            } else {
                                self.color(*n, "#000000")
                            }
                        })
                        .unwrap_or_else(|| {
                            let default = self
                                .colors
                                .get("dk1")
                                .map(String::as_str)
                                .unwrap_or("#000000");
                            child(shape, "style")
                                .and_then(|s| child(s, "fontRef"))
                                .and_then(|f| child(f, "schemeClr"))
                                .and_then(|c| self.colors.get(attr(c, "val")))
                                .cloned()
                                .unwrap_or_else(|| default.into())
                        });
                    ink
                };
                height = height.max(size);
                let color = if let Some(g) = direct.and_then(|r| child(r, "gradFill")) {
                    self.gradient(g, None, Box2(x, y, w, h), 0.)?
                } else {
                    color
                };
                if let Some(run) = direct {
                    self.effect(self.items.len(), run)?;
                }
                if bend > 0 {
                    self.extra(self.items.len(), format!(" data-warp='{bend}'"));
                    self.approximate = true;
                }
                let mut data = self.run_style(&styles);
                data["line"] = json!(line);
                data["box"] = json!(begin);
                data["width"] = json!((w - left - right).max(0.));
                data["align"] = json!(match align {
                    "ctr" => 0.5,
                    "r" => 1.,
                    _ => 0.,
                });
                data["diagram"] = json!(child(shape, "txXfrm").is_some() || !warp.is_empty());
                data["wrap"] = json!(attr(props, "wrap") != "none");
                data["vertical"] = json!(match attr(cell_props, "vert") {
                    "eaVert" => 1,
                    "vert" => 2,
                    "vert270" => 3,
                    "wordArtVert" => 4,
                    _ => 0,
                });
                data["height"] = json!((h
                    - number(props, "tIns").unwrap_or(4.8)
                    - number(props, "bIns").unwrap_or(4.8))
                .max(0.));
                data["columns"] = json!(attr(props, "numCol")
                    .parse::<usize>()
                    .unwrap_or(1)
                    .clamp(1, 16));
                if !attr(props, "numCol").is_empty() {
                    data["rtlColumns"] = json!(matches!(attr(props, "rtlCol"), "1" | "true"));
                    data["hanging"] = json!(levels
                        .iter()
                        .flatten()
                        .find_map(|n| n.attribute("hangingPunct"))
                        .is_some_and(|v| matches!(v, "1" | "true")));
                }
                data["gap"] = json!(number(props, "spcCol").unwrap_or(0.).max(0.));
                data["reduction"] = json!(
                    child(props, "normAutofit")
                        .and_then(|v| attr(v, "lnSpcReduction").parse::<u32>().ok())
                        .unwrap_or(0)
                        .min(20000) as f64
                        / 100000.
                );
                if equation {
                    if r.descendants().take(513).count() > 512
                        || r.range().len() > 32768
                        || r.descendants().any(|v| {
                            v.attributes()
                                .any(|a| a.name() == "val" && a.value().len() > 80)
                        })
                    {
                        return Err(LIMIT);
                    }
                    data["math"] = math::convert(r, 0)?;
                    data["block"] = json!(child(r, "oMathPara").is_some());
                    self.approximate = true;
                }
                let encoded = data
                    .to_string()
                    .replace('&', "&amp;")
                    .replace('<', "&lt;")
                    .replace('\'', "&apos;");
                self.run_bytes += encoded.len();
                if self.run_bytes > 8 << 20 {
                    return Err(LIMIT);
                }
                self.runs
                    .insert(self.items.len(), format!(" data-run='{encoded}'"));
                self.push(Item::Label(
                    x + left,
                    top,
                    size,
                    color,
                    t.into(),
                    matches!(prop("b"), "1" | "true"),
                ))?;
            }
            if height == 0. {
                height = default * scale;
            }
            let reduction = child(props, "normAutofit")
                .and_then(|v| attr(v, "lnSpcReduction").parse::<u32>().ok())
                .unwrap_or(0)
                .min(20000) as f64
                / 100000.;
            let advance = height * 1.2 * (1. - reduction);
            for item in &mut self.items[line..] {
                if let Item::Label(_, baseline, ..) = item {
                    *baseline += height * 1.03;
                }
            }
            top += advance + spacing("spcAft");
        }
        let dy = (h - number(props, "bIns").unwrap_or(4.8) - (top - y)).max(0.)
            * match attr(cell_props, "anchor") {
                "ctr" => 0.5,
                "b" => 1.,
                _ => 0.,
            };
        for item in &mut self.items[begin..] {
            if let Item::Label(_, a, ..) = item {
                *a += dy
            }
        }
        Ok(())
    }
}
