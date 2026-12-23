//! §§19.3.1.6–7, 20.1.6, 20.1.2.3. 色表は一度だけ適用。
//! マスターの色対応を共有したまま、上書きのあるページだけ対応先を切り替える。
use super::*;

#[derive(Clone)]
pub(super) struct Palette<'a> {
    map: &'a Node,
    slots: BTreeMap<&'static str, (&'a Node, &'static str)>,
    matrix: &'a Node,
}
impl<'a> Palette<'a> {
    pub(super) fn parse(master: &'a Node, theme: &'a Node) -> Checked<Self> {
        theme.check("a:theme", &["name"])?;
        order(
            theme,
            "!a:themeElements a:objectDefaults? a:extraClrSchemeLst?",
        )?;
        let e = theme.one("a:themeElements")?;
        e.check("a:themeElements", &[])?;
        order(e, "!a:clrScheme !a:fontScheme !a:fmtScheme")?;
        let scheme = e.one("a:clrScheme")?;
        scheme.check("a:clrScheme", &["name"])?;
        scheme.get("name")?;
        let mut slots = BTreeMap::new();
        for (i, slot) in SLOTS.split_ascii_whitespace().enumerate() {
            let entry = scheme.children.get(i).ok_or(INVALID)?;
            entry.check(&format!("a:{slot}"), &[])?;
            order(entry, "^a:sysClr|a:srgbClr")?;
            let c = &entry.children[0];
            let k = if c.name == "a:sysClr" {
                c.leaf("a:sysClr", &["val", "lastClr"])?;
                if !matches!(c.get("val")?, "window" | "windowText") {
                    return Err(c.err(Fault::Unsupported));
                }
                "lastClr"
            } else {
                validate(c)?;
                "val"
            };
            rgb(c, k)?;
            slots.insert(slot, (c, k));
        }
        require(slots.len() == scheme.children.len())?;
        // 母体フォントと線、テーマのグラデーションの描画は範囲外。参照先の種類と個数を照合する。
        let fonts = e.one("a:fontScheme")?;
        fonts.check("a:fontScheme", &["name"])?;
        fonts.get("name")?;
        order(fonts, "!a:majorFont !a:minorFont")?;
        let matrix = e.one("a:fmtScheme")?;
        matrix.check("a:fmtScheme", &["name"])?;
        order(
            matrix,
            "!a:fillStyleLst !a:lnStyleLst !a:effectStyleLst !a:bgFillStyleLst",
        )?;
        for (lst, pattern) in matrix.children.iter().zip([
            "a:solidFill|a:gradFill+",
            "a:ln+",
            "a:effectStyle+",
            "a:solidFill|a:gradFill+",
        ]) {
            lst.check(&lst.name, &[])?;
            require(lst.children.len() >= 3)?;
            order(lst, pattern)?;
        }
        Ok(Self {
            map: master.one("p:clrMap")?,
            slots,
            matrix,
        })
    }

    // Enter the layout only if the slide does not specify a choice.
    // Explicit masterClrMapping always resets to this master, not the layout.
    pub(super) fn override_for(&self, slide: &'a Node, layout: &'a Node) -> Option<Self> {
        let map = slide
            .child("p:clrMapOvr")
            .or_else(|| layout.child("p:clrMapOvr"))?
            .child("a:overrideClrMapping")?;
        Some(Self {
            map,
            ..self.clone()
        })
    }

    pub(super) fn style(&self, style: &Node) -> Checked<()> {
        for (kind, list) in [
            ("a:lnRef", "a:lnStyleLst"),
            ("a:fillRef", "a:fillStyleLst"),
            ("a:effectRef", "a:effectStyleLst"),
        ] {
            let r = style.one(kind)?;
            let idx = num(r, "idx")?;
            if idx > self.matrix.one(list)?.children.len() as i64 {
                return Err(r.err(Fault::Invalid));
            }
        }
        Ok(())
    }

    // §20.1.4.2.8. Positive indices select entries in document order.
    // idx=0 as "no effect" is a profile hypothesis, not a normative default.
    pub(super) fn effect(&self, reference: &Node) -> Checked<Option<&'a Node>> {
        let idx = num(reference, "idx")?;
        if idx == 0 {
            return Ok(None);
        }
        let style = self
            .matrix
            .one("a:effectStyleLst")?
            .children
            .get((idx - 1) as usize)
            .ok_or(reference.err(Fault::Invalid))?;
        if style.child("a:scene3d").is_some() || style.child("a:sp3d").is_some() {
            return Err(style.err(Fault::Unsupported));
        }
        Ok(Some(style.one("a:effectLst")?))
    }

    // §§19.3.1.1–3. An explicit no-background reference cancels inheritance.
    pub(super) fn background(&self, bg: &Node) -> Checked<Option<Background>> {
        let mut trace = Item::default();
        source(&mut trace, "background", element(bg));
        let colors = if let Some(r) = bg.child("p:bgRef") {
            let (list, index) = match num(r, "idx")? {
                0 | 1000 => return Ok(None),
                n @ 1..=999 => ("a:fillStyleLst", n - 1),
                n => ("a:bgFillStyleLst", n - 1001),
            };
            let fill = self
                .matrix
                .one(list)?
                .children
                .get(index as usize)
                .ok_or(INVALID)?;
            // Only a simple placeholder or a fully validated explicit color.
            if fill.name != "a:solidFill" {
                return Err(fill.err(Fault::Unsupported));
            }
            fill.check("a:solidFill", &[])?;
            order(fill, "^a:schemeClr|a:srgbClr")?;
            let color = &fill.children[0];
            source(&mut trace, "index", r.origin("idx"));
            source(&mut trace, "style", element(fill));
            if color.name == "a:schemeClr" && color.get("val")? == "phClr" {
                color.leaf("a:schemeClr", &["val"])?;
                vec![self.resolve(r, &mut trace, "start")?]
            } else {
                validate(fill)?;
                vec![self.resolve(fill, &mut trace, "start")?]
            }
        } else {
            let p = bg.one("p:bgPr")?;
            if let Some(fill) = p.child("a:solidFill") {
                vec![self.resolve(fill, &mut trace, "start")?]
            } else {
                // §§20.1.8.33, 20.1.8.41. Horizontal end-to-end stops only.
                let fill = p.one("a:gradFill")?;
                let list = fill.one("a:gsLst")?;
                let lin = fill.one("a:lin")?;
                let [left, right] = list.children.as_slice() else {
                    return Err(p.err(Fault::Unsupported));
                };
                source(&mut trace, "direction", lin.origin("ang"));
                vec![
                    self.resolve(left, &mut trace, "start")?,
                    self.resolve(right, &mut trace, "end")?,
                ]
            }
        };
        Ok(Some(Background {
            colors,
            origin: trace.origin,
        }))
    }

    pub(super) fn resolve(&self, fill: &Node, item: &mut Item, field: &str) -> Checked<String> {
        let c = fill.children.first().ok_or(UNSUPPORTED)?;
        source(item, field, c.origin("val"));
        if c.name == "a:srgbClr" {
            return rgb(c, "val");
        }
        let key = c.get("val")?;
        let slot = if let Some(target) = self.map.attr(key) {
            source(item, &format!("{field}Map"), self.map.origin(key));
            target
        } else {
            key
        };
        let (entry, attr) = self.slots.get(slot).ok_or(INVALID)?;
        source(item, &format!("{field}Theme"), entry.origin(attr));
        let mut value = rgb(entry, attr)?;
        if let Some(t) = c.child("a:tint") {
            source(item, &format!("{field}Tint"), t.origin("val"));
            let pct = num(t, "val")? as f64 / 100000.;
            let mut out = String::new();
            for i in [0, 2, 4] {
                let v = u8::from_str_radix(&value[i..i + 2], 16).map_err(|_| INVALID)?;
                out.push_str(&format!("{:02X}", tint(v, pct)));
            }
            value = out;
        }
        Ok(value)
    }
}

// a:tint は原色の割合。線形光で白色との補間を行ってから sRGB に戻す。
fn tint(value: u8, pct: f64) -> u8 {
    let s = f64::from(value) / 255.;
    let l = if s <= 0.04045 {
        s / 12.92
    } else {
        ((s + 0.055) / 1.055).powf(2.4)
    };
    let t = l * pct + (1. - pct);
    let mixed = if t <= 0.0031308 {
        12.92 * t
    } else {
        1.055 * t.powf(1. / 2.4) - 0.055
    };
    (255. * mixed).round() as u8
}
#[test]
fn tint_uses_linear_light() {
    assert_eq!(tint(0, 0.75), 137);
    assert_eq!(tint(19, 1.), 19);
    assert_eq!(tint(9, 0.), 255);
}
