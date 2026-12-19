//! Shared DrawingML style resolution. Callers own XML documents, color
//! conversion, unit conversion and output-specific fallback diagnostics.
type N<'a> = roxmltree::Node<'a, 'a>;

fn child<'a>(n: N<'a>, tag: &str) -> Option<N<'a>> {
    n.children().find(|v| v.has_tag_name(tag))
}

pub(crate) fn fraction(s: &str) -> Option<f64> {
    if let Some(v) = s.strip_suffix('%') {
        v.parse::<f64>()
            .ok()
            .filter(|v| v.is_finite())
            .map(|v| v / 100.)
    } else {
        s.parse::<i32>().ok().map(|v| v as f64 / 100000.)
    }
}

/// CT-150. Properties inherit independently, except for mutually exclusive
/// choices such as solidFill/noFill and prstDash/custDash.
#[derive(Clone, Copy)]
pub(crate) struct Line<'a> {
    direct: Option<N<'a>>,
    theme: Option<N<'a>>,
}

impl<'a> Line<'a> {
    pub(crate) fn new(direct: Option<N<'a>>, theme: Option<N<'a>>) -> Self {
        Self { direct, theme }
    }

    pub(crate) fn resolve(direct: Option<N<'a>>, reference: Option<N>, styles: &[N<'a>]) -> Self {
        let theme = reference
            .and_then(|r| r.attribute("idx"))
            .and_then(|v| v.parse::<usize>().ok())
            .and_then(|i| i.checked_sub(1))
            .and_then(|i| styles.get(i))
            .copied();
        Self::new(direct, theme)
    }

    fn layers(self) -> impl Iterator<Item = N<'a>> {
        [self.direct, self.theme].into_iter().flatten()
    }

    pub(crate) fn width_emu(self) -> Option<i64> {
        self.layers().find_map(|n| {
            n.attribute("w")?
                .parse::<i64>()
                .ok()
                .filter(|w| w.unsigned_abs() <= 100_000_000_000)
        })
    }

    pub(crate) fn attribute(self, name: &str) -> Option<&'a str> {
        self.layers().find_map(|n| n.attribute(name))
    }

    pub(crate) fn element(self, name: &str) -> Option<N<'a>> {
        self.layers().find_map(|n| child(n, name))
    }

    pub(crate) fn fill(self) -> Option<N<'a>> {
        self.layers().find_map(|n| {
            child(n, "noFill")
                .or_else(|| child(n, "gradFill"))
                .or_else(|| child(n, "solidFill"))
        })
    }

    pub(crate) fn has_theme(self) -> bool {
        self.theme.is_some()
    }

    pub(crate) fn pattern(self) -> Option<Vec<f64>> {
        dash_pattern(self.direct, self.theme)
    }
}

fn dash_pattern(line: Option<N>, theme: Option<N>) -> Option<Vec<f64>> {
    // An explicit solid or custom pattern suppresses the theme's preset.
    let dash = [line, theme]
        .into_iter()
        .flatten()
        .find_map(|n| child(n, "prstDash").or_else(|| child(n, "custDash")));
    if let Some(custom) = dash.filter(|n| n.has_tag_name("custDash")) {
        // Match the viewer limit of eight numbers. Never truncate a cycle.
        let mut pattern = Vec::new();
        for ds in custom.children().filter(roxmltree::Node::is_element) {
            if !ds.has_tag_name("ds") || pattern.len() >= 8 {
                return None;
            }
            for key in ["d", "sp"] {
                let v = fraction(ds.attribute(key)?)?;
                if !(0.0..=21475.0).contains(&v) {
                    return None;
                }
                pattern.push(v);
            }
        }
        return (pattern.iter().sum::<f64>() >= 0.01).then_some(pattern);
    }
    let preset: &[u8] = match dash.and_then(|p| p.attribute("val")).unwrap_or("") {
        "dash" => &[4, 3],
        "dot" => &[1, 3],
        "lgDash" => &[8, 3],
        "dashDot" => &[4, 3, 1, 3],
        "lgDashDot" => &[8, 3, 1, 3],
        "lgDashDotDot" => &[8, 3, 1, 3, 1, 3],
        "sysDash" => &[3, 1],
        "sysDot" => &[1, 1],
        "sysDashDot" => &[3, 1, 1, 1],
        "sysDashDotDot" => &[3, 1, 1, 1, 1, 1],
        _ => &[],
    };
    Some(preset.iter().map(|v| f64::from(*v)).collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct150_line_layers_inherit_independent_properties() {
        let doc = roxmltree::Document::parse("<root><ln w='57150' cap='rnd'><solidFill/><prstDash val='dash'/><tailEnd type='oval'/></ln><lnRef idx='2'/><lnRef idx='0'/><lnRef idx='3'/><ln w='19050'><noFill/><prstDash val='solid'/></ln></root>").unwrap();
        let mut nodes = doc.root_element().children();
        let theme = nodes.next().unwrap();
        let styles = [doc.root_element(), theme];
        let reference = nodes.next();
        let inherited = Line::resolve(None, reference, &styles);
        assert_eq!(inherited.width_emu(), Some(57150));
        assert_eq!(inherited.pattern().unwrap(), [4., 3.]);
        assert!(!Line::resolve(None, nodes.next(), &styles).has_theme());
        assert!(!Line::resolve(None, nodes.next(), &styles).has_theme());
        let explicit = Line::resolve(nodes.next(), reference, &styles);
        assert_eq!(explicit.width_emu(), Some(19050));
        assert_eq!(explicit.attribute("cap"), Some("rnd"));
        assert_eq!(
            explicit.element("tailEnd").unwrap().attribute("type"),
            Some("oval")
        );
        assert!(explicit.fill().unwrap().has_tag_name("noFill"));
        assert!(explicit.pattern().unwrap().is_empty());
    }
}
