use super::*;

// CT-111. Keep list counters local to the text body and level.
fn number_label(kind: &str, mut n: u32) -> Option<String> {
    let mut label = String::new();
    match kind {
        "circleNumDbPlain" if (1..=20).contains(&n) => {
            return char::from_u32(0x2460 + n - 1).map(|c| c.to_string())
        }
        _ if kind.starts_with("arabic") => label = n.to_string(),
        _ if kind.starts_with("alphaLc") || kind.starts_with("alphaUc") => {
            while n > 0 {
                n -= 1;
                label.insert(0, (b'A' + (n % 26) as u8) as char);
                n /= 26;
            }
        }
        _ if n < 4000 && (kind.starts_with("romanLc") || kind.starts_with("romanUc")) => {
            for (value, letters) in [
                (1000, "M"),
                (900, "CM"),
                (500, "D"),
                (400, "CD"),
                (100, "C"),
                (90, "XC"),
                (50, "L"),
                (40, "XL"),
                (10, "X"),
                (9, "IX"),
                (5, "V"),
                (4, "IV"),
                (1, "I"),
            ] {
                while n >= value {
                    label.push_str(letters);
                    n -= value;
                }
            }
        }
        _ => return None,
    }
    if kind.contains("Lc") {
        label.make_ascii_lowercase();
    }
    if kind.ends_with("ParenBoth") {
        label.insert(0, '(');
    }
    if kind.ends_with("ParenBoth") || kind.ends_with("ParenR") {
        label.push(')');
    }
    if kind.ends_with("Period") {
        label.push('.');
    }
    Some(label)
}

impl Scene {
    // CT-118. Resolve the selected bullet only. A layout or master can use
    // an rId identical to the current slide's for an unrelated image.
    fn bullet_media(
        &self,
        body: N,
        pic: N,
        local: &Links,
        media: &mut Vec<String>,
    ) -> Result<usize> {
        let refs = if std::ptr::eq(pic.document(), body.document()) {
            local
        } else {
            let index = match pic.document().root_element().tag_name().name() {
                "sldLayout" => 0,
                "sldMaster" => 1,
                _ => return Err(BROKEN),
            };
            self.inherited_refs[index].as_deref().ok_or(BROKEN)?
        };
        let blip = child(pic, "blip").ok_or(BROKEN)?;
        let id = OFFICE
            .iter()
            .find_map(|uri| blip.attribute((*uri, "embed")));
        if id.is_none() && OFFICE.iter().any(|uri| blip.has_attribute((*uri, "link"))) {
            return Err(PreviewError::ExternalResource);
        }
        let image = refs
            .get(id.ok_or(BROKEN)?)
            .filter(|link| link.kind == "image")
            .ok_or(BROKEN)?;
        media_id(
            media,
            image
                .target
                .as_deref()
                .ok_or(PreviewError::ExternalResource)?,
        )
    }

    #[cfg(test)]
    pub(super) fn text(
        &mut self,
        body: N,
        bounds: Box2,
        default: f64,
        parents: &[N],
    ) -> Result<()> {
        self.text_with_links(body, bounds, default, parents, None)
    }

    pub(super) fn text_with_links(
        &mut self,
        body: N,
        Box2(x, y, w, h): Box2,
        default: f64,
        parents: &[N],
        mut resources: Option<(&Links, &mut Vec<String>)>,
    ) -> Result<()> {
        profile_scope!(text);
        let refs = resources.as_ref().map(|(links, _)| *links);
        let props = child(body, "bodyPr").unwrap_or(body);
        let shape = body.parent().unwrap_or(body);
        let cell = child(shape, "tcPr");
        let inset = |margin: &str, key: &str, default: f64| {
            cell.and_then(|c| number(c, margin).ok())
                .or_else(|| number(props, key).ok())
                .unwrap_or(default)
        };
        let left = inset("marL", "lIns", 9.6);
        let mut top = y + inset("marT", "tIns", 4.8);
        let cell_props = child(shape, "tcPr").unwrap_or(props);
        let vertical = match attr(cell_props, "vert") {
            "eaVert" => 1,
            "vert" => 2,
            "vert270" => 3,
            "wordArtVert" => 4,
            _ => 0,
        };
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
        let single_warp = bend > 0
            && body
                .descendants()
                .filter(|n| n.has_tag_name("t"))
                .take(2)
                .count()
                == 1;
        let layout = parents
            .first()
            .and_then(|root| placeholder_shape(shape, *root));
        let kind = find(shape, "ph").map(|ph| {
            ph.attribute("type")
                .or_else(|| layout.and_then(|sp| find(sp, "ph")?.attribute("type")))
                .unwrap_or("obj")
        });
        // CT-121. An empty bodyPr on a placeholder inherits its anchor.
        // A layout may change the placeholder index relative to the master.
        let anchor = cell_props
            .attribute("anchor")
            .or_else(|| props.attribute("anchor"))
            .or_else(|| {
                let inherited = |sp| child(child(sp, "txBody")?, "bodyPr")?.attribute("anchor");
                layout.and_then(inherited).or_else(|| {
                    let master = parents.iter().find(|n| n.has_tag_name("sldMaster"))?;
                    let role = match kind? {
                        "ctrTitle" => "title",
                        "obj" | "subTitle" => "body",
                        role => role,
                    };
                    let sp = master
                        .descendants()
                        .filter(|n| n.has_tag_name("sp"))
                        .find(|sp| find(*sp, "ph").is_some_and(|ph| attr(ph, "type") == role))?;
                    inherited(sp)
                })
            })
            .unwrap_or("");
        let anchor_factor = match anchor {
            "ctr" => 0.5,
            "b" => 1.,
            _ => 0.,
        };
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
        let columns = attr(props, "numCol")
            .parse::<usize>()
            .unwrap_or(1)
            .clamp(1, 16);
        let begin = self.items.len();
        let mut counters = [("", 0u32); 9];
        // A single centered SmartArt label already has a fitted text frame.
        // Preserve its placement; apply line spacing only to additional rows.
        let fitted_label = child(shape, "txXfrm").is_some()
            && attr(cell_props, "anchor") == "ctr"
            && body.children().filter(|n| n.has_tag_name("p")).count() == 1
            && find(body, "br").is_none();
        let outer_spacing =
            fitted_label || !matches!(attr(props, "spcFirstLastPara"), "0" | "false");
        let mut paragraphs = body
            .children()
            .filter(|n| n.has_tag_name("p"))
            .enumerate()
            .peekable();
        while let Some((index, p)) = paragraphs.next() {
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
            let right = inset("marR", "rIns", 9.6);
            let scale = child(props, "normAutofit")
                .and_then(|v| attr(v, "fontScale").parse::<u32>().ok())
                .unwrap_or(100000)
                .clamp(1000, 100000) as f64
                / 100000.;
            let paragraph = |key: &str| levels.iter().flatten().find_map(|n| child(*n, key));
            // CT-138. Column order and paragraph direction are independent.
            let rtl = levels
                .iter()
                .flatten()
                .find_map(|n| n.attribute("rtl"))
                .is_some_and(|v| matches!(v, "1" | "true"));
            let tabs = paragraph("tabLst")
                .into_iter()
                .flat_map(|list| list.children())
                .filter(|n| n.has_tag_name("tab"))
                .take(32)
                .filter_map(|n| {
                    Some((
                        number(n, "pos").ok()?,
                        match attr(n, "algn") {
                            "ctr" => 0.5,
                            "r" | "dec" => 1.,
                            _ => 0.,
                        },
                    ))
                })
                .collect::<Vec<_>>();
            let margin = |key: &str| {
                levels
                    .iter()
                    .flatten()
                    .find_map(|n| number(*n, key).ok())
                    .unwrap_or(0.)
            };
            let (mar_l, mar_r, indent) = (margin("marL"), margin("marR"), margin("indent"));
            let bullet = levels.iter().flatten().find_map(|n| {
                n.children().find(|v| {
                    matches!(
                        v.tag_name().name(),
                        "buChar" | "buAutoNum" | "buNone" | "buBlip"
                    )
                })
            });
            let i = level as usize;
            counters[i + 1..].fill(("", 0));
            let mut marker = if let Some(auto) = bullet.filter(|n| n.has_tag_name("buAutoNum")) {
                let kind = attr(auto, "type");
                let start = attr(auto, "startAt")
                    .parse::<u32>()
                    .unwrap_or(1)
                    .clamp(1, 32767);
                let restart = auto.parent() == para && auto.has_attribute("startAt");
                let next = if counters[i].0 == kind && !restart {
                    counters[i].1 + 1
                } else {
                    start
                };
                counters[i] = (kind, next);
                number_label(kind, next)
            } else {
                counters[i] = ("", 0);
                bullet
                    .filter(|n| n.has_tag_name("buChar"))
                    .and_then(|n| attr(n, "char").chars().next())
                    .map(|c| {
                        // Wingdings encodes symbols at legacy ANSI and PUA slots.
                        if paragraph("buFont")
                            .is_some_and(|n| attr(n, "typeface").eq_ignore_ascii_case("Wingdings"))
                        {
                            match c {
                                '§' | '\u{f0a7}' => '▪',
                                'ü' | '\u{f0fc}' => '✓',
                                'Ø' | '\u{f0d8}' => '➢',
                                _ => c,
                            }
                        } else {
                            c
                        }
                    })
                    .map(|c| c.to_string())
            };
            // CT-116. Relationship ids are scoped to the XML part. A bullet
            // inherited from another part must never use this slide's rId.
            let mut picture = bullet.filter(|n| n.has_tag_name("buBlip"));
            let first_indent = if marker.is_some() || picture.is_some() {
                0.
            } else {
                indent
            };
            let spacing_rule = paragraph("lnSpc")
                .and_then(|n| n.first_element_child())
                .and_then(|n| Some((n.tag_name().name(), attr(n, "val").parse::<u32>().ok()?)));
            let reduction = child(props, "normAutofit")
                .and_then(|v| attr(v, "lnSpcReduction").parse::<u32>().ok())
                .unwrap_or(0)
                .min(20000) as f64
                / 100000.;
            let advance = |size: f64| match spacing_rule {
                Some(("spcPts", v)) => v.min(158400) as f64 / 75.,
                Some(("spcPct", v)) => {
                    size * 1.2 * (1. - reduction) * v.min(13200000) as f64 / 100000.
                }
                _ => size * 1.2 * (1. - reduction),
            };
            let finish_line = |items: &mut [Item], height: f64| {
                let size = if height > 0. { height } else { default * scale };
                let (step, baseline) = if fitted_label {
                    (size * 1.2, size * 1.03)
                } else {
                    let step = advance(size);
                    (step, size * 1.03 + (step - size * 1.2 * (1. - reduction)))
                };
                for item in items {
                    if let Item::Label(_, y, ..) = item {
                        *y += baseline;
                    }
                }
                step
            };
            let first_line = self.items.len();
            let mut line = first_line;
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
            if outer_spacing || index > 0 {
                top += spacing("spcBef");
            }
            // PowerPoint also accepts literal line feeds inside a:t. Split
            // them before assigning the line id, preserving the run style.
            let pieces = p.children().filter(|n| n.is_element()).flat_map(|r| {
                let text = child(r, "t").and_then(|n| n.text());
                text.unwrap_or("")
                    .split('\n')
                    .enumerate()
                    .map(move |(i, t)| (r, text, i, t))
            });
            for (r, text, part, t) in pieces {
                if text.is_some_and(|v| v.len() > 262144) || part > 20000 {
                    return Err(LIMIT);
                }
                if r.has_tag_name("br") || part > 0 {
                    top += finish_line(&mut self.items[line..], height);
                    marker = None;
                    picture = None;
                    height = 0.;
                    line = self.items.len();
                    if part == 0 {
                        continue;
                    }
                }
                let equation = r.has_tag_name("m") || r.has_tag_name("oMath");
                if text.is_none() && !equation {
                    continue;
                }
                let t = t.trim_end_matches('\r');
                if t.is_empty() && !equation && picture.is_some() {
                    continue;
                }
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
                if !(0.1..=6000.).contains(&size) {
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
                let click = direct.and_then(|r| child(r, "hlinkClick"));
                let color = if click.is_some()
                    && direct.is_some_and(|r| {
                        child(r, "solidFill").is_none() && child(r, "noFill").is_none()
                    }) {
                    self.colors
                        .get("hlink")
                        .cloned()
                        .unwrap_or_else(|| "#0000FF".into())
                } else if let Some((ink, _)) = shape_ink {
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
                                .cell_ink
                                .as_ref()
                                .or_else(|| self.colors.get("tx1"))
                                .or_else(|| self.colors.get("dk1"))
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
                    if single_warp {
                        let bevel = child(props, "sp3d")
                            .and_then(|sp| child(sp, "bevelT"))
                            .map(|b| number(b, "w").unwrap_or(76200. / PX))
                            .unwrap_or(0.)
                            .clamp(0., 32.);
                        self.extra(
                            self.items.len(),
                            format!(" data-warp-box='{x:.4},{y:.4},{w:.4},{h:.4},{bevel:.4}'"),
                        );
                    }
                    self.note("warp");
                }
                let mut data = self.run_style(&styles);
                // CT-145. Let the browser test the actual Japanese theme
                // face before replacing a single-column fallback.
                if vertical == 0
                    && prop("lang")
                        .split('-')
                        .next()
                        .is_some_and(|lang| lang.eq_ignore_ascii_case("ja"))
                {
                    if let Some(index) = ["+mn-ea", "+mj-ea"]
                        .iter()
                        .position(|name| data["ea"] == *name)
                    {
                        if let Some(font) = &self.japanese_fonts[index] {
                            if columns > 1 {
                                data["ea"] = json!(font);
                            } else {
                                data["themeEa"] = json!(font);
                            }
                        }
                    }
                }
                if let Some(link) = click {
                    if prop("u").is_empty() {
                        data["u"] = json!(1);
                    }
                    if let Some(page) = refs.and_then(|rs| slide_jump(link, rs)) {
                        self.extra(self.items.len(), format!(" data-slide='{page}'"));
                    }
                }
                // Delay registration until a run exists. A blank paragraph
                // cannot own a media entry with no corresponding placement.
                if let Some(pic) = picture.take() {
                    let (links, media) = resources.as_mut().ok_or(BROKEN)?;
                    let id = self.bullet_media(body, pic, links, media)?;
                    data["markerImage"] = json!(id);
                    data["markerOffset"] = json!(indent);
                    let rule = levels.iter().flatten().find_map(|n| {
                        n.children().find(|v| {
                            matches!(v.tag_name().name(), "buSzPct" | "buSzPts" | "buSzTx")
                        })
                    });
                    if let Some(n) = rule {
                        let v = attr(n, "val").parse::<u32>().ok();
                        let edge = match (n.tag_name().name(), v) {
                            ("buSzPct", Some(v)) => size * v.clamp(25000, 400000) as f64 / 100000.,
                            ("buSzPts", Some(v)) => v.clamp(100, 400000) as f64 / 75. * scale,
                            _ => size,
                        };
                        data["markerSize"] = json!(edge);
                    }
                }
                if let Some(symbol) = marker.take() {
                    data["marker"] = json!(symbol);
                    data["markerOffset"] = json!(indent);
                    if let Some((ink, _)) = paragraph("buClr").and_then(|n| self.paint(n).ok()) {
                        data["markerColor"] = json!(ink);
                    }
                }
                if rtl {
                    data["rtl"] = json!(true);
                }
                if self.items.len() == line && !tabs.is_empty() {
                    data["tabs"] = json!(tabs);
                }
                data["line"] = json!(line);
                data["box"] = json!(begin);
                if anchor_factor != 0. && self.items.len() == begin {
                    if vertical == 0 && columns == 1 {
                        // CT-124. Only the horizontal single-column baseline
                        // needs correction for additional wrapped lines.
                        data["wrapAnchor"] = json!(anchor_factor);
                    } else if vertical == 0 || columns == 1 {
                        // CT-138. Align measured columns along the block axis.
                        data["columnAnchor"] = json!(anchor_factor);
                    }
                }
                let margins = if vertical == 0 { mar_l + mar_r } else { 0. };
                data["width"] = json!((w - left - right - margins).max(0.));
                if line == first_line && first_indent != 0. {
                    data["indent"] = json!(first_indent);
                }
                if spacing_rule.is_some() {
                    data["step"] = json!(advance(size));
                }
                if matches!(align, "just" | "dist" | "justLow" | "thaiDist") {
                    data["justify"] = json!(if align == "dist" { 2 } else { 1 });
                }
                data["align"] = json!(match align {
                    "ctr" => 0.5,
                    "r" => 1.,
                    _ => 0.,
                });
                data["diagram"] = json!(child(shape, "txXfrm").is_some() || !warp.is_empty());
                data["wrap"] = json!(attr(props, "wrap") != "none");
                data["vertical"] = json!(vertical);
                // CT-115. Paragraph margins follow the inline axis. In vert270
                // that axis starts at the bottom and runs towards the top.
                let top_inset = number(props, "tIns").unwrap_or(4.8);
                let bottom_inset = inset("marB", "bIns", 4.8);
                let mut extent = h - top_inset - bottom_inset;
                if vertical != 0 {
                    extent -= mar_l + mar_r;
                    data["flowY"] = json!(if vertical == 3 {
                        y + h - bottom_inset - mar_l
                    } else {
                        y + top_inset + mar_l
                    });
                    data["flowOffset"] = json!(top - y - top_inset);
                }
                data["height"] = json!(extent.max(0.));
                data["columns"] = json!(columns);
                if !attr(props, "numCol").is_empty() {
                    data["rtlColumns"] = json!(matches!(attr(props, "rtlCol"), "1" | "true"));
                    data["hanging"] = json!(levels
                        .iter()
                        .flatten()
                        .find_map(|n| n.attribute("hangingPunct"))
                        .is_some_and(|v| matches!(v, "1" | "true")));
                }
                data["gap"] = json!(number(props, "spcCol").unwrap_or(0.).max(0.));
                data["reduction"] = json!(reduction);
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
                    self.note("math");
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
                    x + left + if vertical == 0 { mar_l } else { 0. },
                    top,
                    size,
                    color,
                    t.into(),
                    matches!(prop("b"), "1" | "true"),
                ))?;
            }
            top += finish_line(&mut self.items[line..], height);
            if outer_spacing || paragraphs.peek().is_some() {
                top += spacing("spcAft");
            }
        }
        // Horizontal columns need the tallest measured column, not
        // the sum of explicit paragraph heights, to resolve the anchor.
        if columns > 1 || vertical != 0 {
            return Ok(());
        }
        let dy = (h - inset("marB", "bIns", 4.8) - (top - y)).max(0.) * anchor_factor;
        for item in &mut self.items[begin..] {
            if let Item::Label(_, a, ..) = item {
                *a += dy
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct121_title_anchor_precedence() {
        let master = parse(r#"<sldMaster><sp><ph type="title"/><txBody><bodyPr anchor="ctr"/></txBody></sp></sldMaster>"#).unwrap();
        let baseline = |local: &str, parent: &str| {
            let body_xml = format!(
                r#"<sp><ph idx="9" type="ctrTitle"/><txBody><bodyPr {local}/><p><r><t>T</t></r></p></txBody></sp>"#
            );
            let body = parse(&body_xml).unwrap();
            let layout_xml = format!(
                r#"<sldLayout><sp><ph idx="9"/><txBody><bodyPr {parent}/></txBody></sp></sldLayout>"#
            );
            let layout = parse(&layout_xml).unwrap();
            let mut scene = Scene::default();
            scene
                .text(
                    find(body.root_element(), "txBody").unwrap(),
                    Box2(0., 0., 200., 160.),
                    20.,
                    &[layout.root_element(), master.root_element()],
                )
                .unwrap();
            match scene.items[0] {
                Item::Label(_, y, ..) => y,
                _ => panic!(),
            }
        };
        let top = baseline(r#"anchor="t""#, r#"anchor="b""#);
        let center = baseline("", "");
        let bottom = baseline("", r#"anchor="b""#);
        assert!(bottom > top + 100.);
        assert!((center - (bottom + top) / 2.).abs() < 0.01);
    }

    #[test]
    fn ct124_wrap_anchor_on_first_run_only() {
        for (attr, factor) in [
            (r#"anchor="ctr""#, Some(0.5)),
            (r#"anchor="b""#, Some(1.)),
            (r#"anchor="t""#, None),
            (r#"vert="eaVert" anchor="ctr""#, None),
        ] {
            let xml = format!(
                r#"<txBody><bodyPr {attr}/><p><r><t>ABCDE</t></r></p><p><r><t>Z</t></r></p></txBody>"#
            );
            let body = parse(&xml).unwrap();
            let mut scene = Scene::default();
            scene
                .text(body.root_element(), Box2(0., 0., 60., 90.), 20., &[])
                .unwrap();
            let svg = scene.svg(60., 90.).unwrap();
            let doc = parse(&svg).unwrap();
            let factors: Vec<_> = doc
                .descendants()
                .filter_map(|n| n.attribute("data-run"))
                .map(|v| {
                    serde_json::from_str::<serde_json::Value>(v).unwrap()["wrapAnchor"].as_f64()
                })
                .collect();
            assert_eq!(factors, [factor, None]);
        }
    }

    #[test]
    fn ct115_vertical_list_margins() {
        for (mode, start) in [
            ("eaVert", 40.),
            ("vert", 40.),
            ("wordArtVert", 40.),
            ("vert270", 150.),
        ] {
            let xml = format!(
                r#"<txBody><bodyPr vert="{mode}" tIns="95250" bIns="190500" lIns="0" rIns="0"/>
                <p><pPr marL="285750" marR="95250" indent="-285750"><buChar char="●"/></pPr><r><t>A</t></r></p>
                <p><r><t>B</t></r></p></txBody>"#
            );
            let doc = parse(&xml).unwrap();
            let mut scene = Scene::default();
            scene
                .text(doc.root_element(), Box2(0., 0., 100., 200.), 20., &[])
                .unwrap();
            let svg = scene.svg(100., 200.).unwrap();
            let doc = parse(&svg).unwrap();
            let styles: Vec<serde_json::Value> = doc
                .descendants()
                .filter_map(|n| n.attribute("data-run"))
                .map(|v| serde_json::from_str(v).unwrap())
                .collect();
            assert_eq!(styles[0]["width"], 100.);
            assert_eq!(styles[0]["height"], 130.);
            assert_eq!(styles[0]["flowY"], start);
            assert_eq!(styles[0]["markerOffset"], -30.);
            assert_eq!(styles[1]["flowOffset"], 24.);
        }
    }
    #[test]
    fn ct111_spacing_indents_and_list_numbers() {
        let doc=parse(r#"<txBody><lstStyle><lvl1pPr marL="342900" indent="-342900" algn="dist">
        <lnSpc><spcPts val="3000"/></lnSpc><buAutoNum type="romanUcParenR" startAt="4"/></lvl1pPr></lstStyle>
        <p><r><t>A</t></r><r><t>B</t></r></p><p><r><t>C</t></r></p>
        <p><pPr><lnSpc><spcPct val="150000"/></lnSpc><buNone/></pPr><r><t>D</t></r></p></txBody>"#).unwrap();
        let mut scene = Scene::default();
        scene
            .text(doc.root_element(), Box2(0., 0., 500., 500.), 20., &[])
            .unwrap();
        let svg = scene.svg(500., 500.).unwrap();
        let parsed = parse(&svg).unwrap();
        let styles: Vec<serde_json::Value> = parsed
            .root_element()
            .children()
            .filter(Node::is_element)
            .map(|n| serde_json::from_str(attr(n, "data-run")).unwrap())
            .collect();
        assert_eq!(styles[0]["marker"], "IV)");
        assert_eq!(styles[0]["markerOffset"], -36.);
        assert_eq!(styles[0]["step"], 40.);
        assert_eq!(styles[0]["justify"], 2);
        assert!(styles[1]["marker"].is_null());
        assert_eq!(styles[2]["marker"], "V)");
        assert!(styles[3]["marker"].is_null());
        assert_eq!(styles[3]["step"], 36.);
        assert_eq!(number_label("circleNumDbPlain", 1).as_deref(), Some("①"));
        assert_eq!(
            number_label("alphaLcParenBoth", 27).as_deref(),
            Some("(aa)")
        );
    }

    #[test]
    fn ct111_suppress_outer_spacing_only() {
        let doc = parse(r#"<txBody><bodyPr spcFirstLastPara="0"/>
          <lstStyle><lvl1pPr><spcBef><spcPts val="750"/></spcBef><spcAft><spcPts val="1500"/></spcAft></lvl1pPr></lstStyle>
          <p><r><t>A</t></r></p><p><r><t>B</t></r></p></txBody>"#).unwrap();
        let mut s = Scene::default();
        s.text(doc.root_element(), Box2(0., 0., 500., 500.), 20., &[])
            .unwrap();
        let [Item::Label(_, a, ..), Item::Label(_, b, ..)] = &s.items[..] else {
            panic!()
        };
        assert!((*a - 25.4).abs() < 0.001 && (b - a - 54.).abs() < 0.001);
    }
    #[test]
    fn ct118_relationship_scope_and_overrides() {
        let body = parse(r#"<sp><ph idx="1"/><txBody xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <p><r><t>layout</t></r></p>
            <p><pPr lvl="1"/><r><t>master</t></r></p>
            <p><pPr><buNone/></pPr><r><t>off</t></r></p>
            <p><pPr><buBlip><blip r:embed="same"/></buBlip></pPr><r><t>local</t></r></p>
        </txBody></sp>"#).unwrap();
        let layout = parse(r#"<sldLayout xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <sp><ph idx="1"/><txBody><lstStyle><lvl1pPr><buBlip><blip r:embed="same"/></buBlip></lvl1pPr></lstStyle></txBody></sp>
        </sldLayout>"#).unwrap();
        let master = parse(r#"<sldMaster xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <txStyles><bodyStyle><lvl2pPr><buBlip><blip r:embed="same"/></buBlip></lvl2pPr></bodyStyle></txStyles>
        </sldMaster>"#).unwrap();
        let links = |path: Option<&str>| {
            Links::from([(
                "same".into(),
                Link {
                    kind: "image".into(),
                    target: path.map(String::from),
                    page: None,
                },
            )])
        };
        let render = |master_links: Links| {
            let mut scene = Scene {
                inherited_refs: [
                    Some(links(Some("layout.png")).into()),
                    Some(master_links.into()),
                ],
                ..Scene::default()
            };
            let mut media = Vec::new();
            scene.text_with_links(
                find(body.root_element(), "txBody").unwrap(),
                Box2(0., 0., 600., 400.),
                24.,
                &[layout.root_element(), master.root_element()],
                Some((&links(Some("slide.png")), &mut media)),
            )?;
            let svg = scene.svg(600., 400.)?;
            assert_eq!(svg.matches("markerImage").count(), 3);
            Ok(media)
        };
        assert_eq!(
            render(links(Some("master.png"))).unwrap(),
            ["layout.png", "master.png", "slide.png"]
        );
        assert_eq!(render(links(None)), Err(PreviewError::ExternalResource));
        assert_eq!(render(Links::new()), Err(BROKEN));
    }
}
