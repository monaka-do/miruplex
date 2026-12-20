//! WML §§17.3.2.6, 17.4.32: theme colors have priority over cached RGB.
//! Only accent slots with the default mapping are part of this projection.
use super::*;
type Color = ([u8; 3], (u64, usize, bool));
pub(super) struct Palette(BTreeMap<String, Color>);
impl Palette {
    pub(super) fn read(theme: &Node) -> Checked<Self> {
        let scheme = theme.one("a:themeElements")?.one("a:clrScheme")?;
        let mut colors = BTreeMap::new();
        for i in 1..=6 {
            let key = format!("accent{i}");
            let slot = scheme.one(&format!("a:{key}"))?.one("a:srgbClr")?;
            let s = hex(slot.get("val")?, 6)?;
            let rgb = [byte(&s[..2])?, byte(&s[2..4])?, byte(&s[4..])?];
            colors.insert(key, (rgb, slot.origin("val")));
        }
        Ok(Self(colors))
    }
}
fn byte(s: &str) -> Checked<u8> {
    u8::from_str_radix(hex(s, 2)?, 16).map_err(|_| INVALID)
}

// Change HSL lightness only. At constant hue and saturation, all channel
// deviations from l scale by min(l',1-l') / min(l,1-l).
fn adjusted(rgb: [u8; 3], tint: Option<u8>, shade: Option<u8>) -> Checked<String> {
    let [r, g, b] = rgb.map(|c| f64::from(c) / 255.);
    let l = (r.max(g).max(b) + r.min(g).min(b)) / 2.;
    let target = match (tint, shade) {
        (None, None) => l,
        (Some(t), None) => 1. - (1. - l) * f64::from(t) / 255.,
        (None, Some(s)) => l * f64::from(s) / 255.,
        _ => return Err(UNSUPPORTED),
    };
    let m = l.min(1. - l);
    let scale = if m > 0. {
        target.min(1. - target) / m
    } else {
        0.
    };
    let [r, g, b] = [r, g, b].map(|c| ((target + (c - l) * scale) * 255.).round() as u8);
    Ok(format!("{r:02X}{g:02X}{b:02X}"))
}
impl Format {
    pub(super) fn resolved(&mut self, n: &Node, fill: bool) -> Checked<Option<String>> {
        let (name, slot, tint, shade) = if fill {
            ("fill", "w:themeFill", "w:themeFillTint", "w:themeFillShade")
        } else {
            ("color", "w:themeColor", "w:themeTint", "w:themeShade")
        };
        let source = format!("{name}Theme");
        self.origin.remove(&source);
        let Some(key) = n.attr(slot) else {
            supported(n.attr(tint).is_none() && n.attr(shade).is_none())?;
            return Ok(None);
        };
        let &(rgb, at) = self
            .palette
            .as_ref()
            .and_then(|p| p.0.get(key))
            .ok_or(n.err(Fault::Unsupported))?;
        self.origin.insert(source, at);
        self.origin.insert(name.to_string(), n.origin(slot));
        adjusted(
            rgb,
            n.attr(tint).map(byte).transpose()?,
            n.attr(shade).map(byte).transpose()?,
        )
        .map(Some)
    }
}

#[cfg(test)]
#[test]
fn hsl_endpoints_and_identity() {
    let c = [79, 129, 189];
    assert_eq!(adjusted(c, None, None).unwrap(), "4F81BD");
    assert_eq!(adjusted(c, Some(255), None).unwrap(), "4F81BD");
    assert_eq!(adjusted(c, Some(0), None).unwrap(), "FFFFFF");
    assert_eq!(adjusted(c, None, Some(0)).unwrap(), "000000");
    assert_eq!(adjusted([0, 0, 0], Some(128), None).unwrap(), "7F7F7F");
    assert!(adjusted(c, Some(255), Some(255)).is_err());
}
