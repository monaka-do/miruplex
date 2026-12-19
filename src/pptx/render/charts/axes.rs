use super::*;

#[derive(Clone, Copy, Default)]
pub(super) struct Scale {
    low: f64,
    high: f64,
    min: Option<f64>,
    max: Option<f64>,
    major: Option<f64>,
    pub(super) percent: bool,
    reverse: bool,
    pub hidden: bool,
    used: bool,
}

fn number_at(n: N, tag: &str) -> Result<Option<f64>> {
    child(n, tag)
        .map(|v| {
            attr(v, "val")
                .parse::<f64>()
                .ok()
                .filter(|v| v.is_finite() && v.abs() < 1e100)
                .ok_or(BROKEN)
        })
        .transpose()
}

impl Scale {
    fn parse(n: N) -> Result<Self> {
        let scaling = child(n, "scaling").ok_or(BROKEN)?;
        let min = number_at(scaling, "min")?;
        let max = number_at(scaling, "max")?;
        let major = number_at(n, "majorUnit")?;
        if min.zip(max).is_some_and(|(a, b)| a >= b) || major.is_some_and(|v| v <= 0.) {
            return Err(BROKEN);
        }
        let format = child(n, "numFmt")
            .map(|v| attr(v, "formatCode"))
            .unwrap_or("");
        let percent = format.ends_with('%')
            && format
                .trim_end_matches('%')
                .chars()
                .all(|c| matches!(c, '0' | '#' | '.' | ','));
        if format.contains('%') && !percent {
            return Err(BAD);
        }
        let reverse = child(scaling, "orientation").is_some_and(|v| attr(v, "val") == "maxMin");
        Ok(Self {
            min,
            max,
            major,
            percent,
            reverse,
            hidden: enabled(n, "delete"),
            ..Self::default()
        })
    }
    pub(super) fn percent_area(&mut self, axis: N) -> Result<()> {
        self.add(0., false)?;
        self.add(1., false)?;
        if child(axis, "numFmt").is_none() {
            self.percent = true;
        }
        if self.low == 0. && self.high == 1. {
            self.major.get_or_insert(0.2);
        }
        Ok(())
    }
    pub fn add(&mut self, v: f64, include_zero: bool) -> Result<()> {
        // Until clipping is supported, never draw a point outside its plot.
        if self.min.is_some_and(|a| v < a) || self.max.is_some_and(|b| v > b) {
            return Err(BAD);
        }
        if !self.used {
            self.low = v;
            self.high = v;
            self.used = true
        }
        self.low = self.low.min(v);
        self.high = self.high.max(v);
        if include_zero {
            self.low = self.low.min(0.);
            self.high = self.high.max(0.);
        }
        if let Some(a) = self.min {
            self.low = a
        }
        if let Some(b) = self.max {
            self.high = b
        }
        Ok(())
    }
    // Trial auto-scale for linear Office charts. Leave user bounds and
    // intervals untouched, and keep zero on a major gridline.
    pub(super) fn auto_range(&mut self, bubble: bool) {
        if !self.used
            || self.min.is_some()
            || self.max.is_some()
            || self.major.is_some()
            || self.percent
        {
            return;
        }
        let lo = self.low.min(0.) * 1.08;
        let hi = self.high.max(0.) * 1.08;
        let span = hi - lo;
        if span < 1e-9 || !span.is_finite() {
            return;
        }
        let power = 10f64.powf((span / 6.).log10().floor());
        // CT-135. Use fewer grid intervals for area-sized markers.
        let max_intervals = if bubble {
            4.
        } else if lo < 0. && hi > 0. {
            9.
        } else {
            7.
        };
        for factor in [1., 2., 5., 10., 20.] {
            let unit = power * factor;
            let a = (lo / unit).floor();
            let b = (hi / unit).ceil();
            if b - a <= max_intervals {
                self.low = a * unit;
                self.high = b * unit;
                self.major = Some(unit);
                break;
            }
        }
    }
    pub(super) fn solid_range(&mut self, coarse: bool) {
        if !coarse {
            return self.round_range();
        }
        if self.min.is_some() || self.max.is_some() || self.major.is_some() {
            return;
        }
        let span = self.high - self.low;
        if span < 1e-9 {
            return;
        }
        let power = 10f64.powf((span / 3.).log10().floor());
        if let Some(unit) = [1., 2., 5., 10.]
            .into_iter()
            .map(|v| power * v)
            .find(|v| span / v <= 3.5)
        {
            self.low = (self.low / unit).floor() * unit;
            self.high = (self.high / unit).ceil() * unit;
            self.major = Some(unit);
        }
    }
    pub(super) fn boundaries(&self) -> Result<Vec<f64>> {
        let step = self.major.unwrap_or((self.high - self.low) / 4.);
        let mut cuts = (0..self.ticks()?.len())
            .map(|i| self.low + i as f64 * step)
            .collect::<Vec<_>>();
        if cuts.last().is_some_and(|v| *v < self.high) {
            cuts.push(self.high);
        }
        Ok(cuts)
    }
    pub(super) fn round_range(&mut self) {
        if self.min.is_some() || self.max.is_some() || self.major.is_some() {
            return;
        }
        let span = self.high - self.low;
        if !span.is_finite() || span < 1e-9 {
            return;
        }
        let power = 10f64.powf((span / 5.).log10().floor());
        let unit = [1., 2., 5., 10.]
            .into_iter()
            .map(|f| power * f)
            .find(|s| span / s <= 7.)
            .unwrap_or(power * 10.);
        self.low = (self.low / unit).floor() * unit;
        self.high = (self.high / unit).ceil() * unit;
        self.major = Some(unit);
    }
    pub fn fraction(&self, v: f64) -> f64 {
        let span = self.high - self.low;
        let f = if span > 0. {
            (v.clamp(self.low, self.high) - self.low) / span
        } else {
            0.5
        };
        if self.reverse {
            1. - f
        } else {
            f
        }
    }
    pub fn ticks(&self) -> Result<Vec<(f64, String)>> {
        let span = self.high - self.low;
        let step = self.major.unwrap_or(span / 4.);
        let n = if span == 0. {
            0
        } else if let Some(major) = self.major {
            let count = span / major;
            if count > 12. {
                return Err(BAD);
            }
            (count + 1e-9).floor() as usize
        } else {
            4
        };
        let mut ticks = Vec::new();
        for i in 0..=n {
            let v = self.low + i as f64 * step;
            let label = if self.percent {
                format!("{}%", tick(100. * v))
            } else {
                tick(v)
            };
            if ticks.iter().any(|(_, s)| s == &label) {
                return Err(BAD);
            }
            ticks.push((self.fraction(v), label));
        }
        Ok(ticks)
    }
}

#[derive(Default)]
pub(super) struct Axes<'a> {
    defs: BTreeMap<&'a str, N<'a>>,
    pub y: [Scale; 2],
    pub x: Scale,
    pub dual: bool,
    pub reverse_categories: bool,
    horizontal_bound: bool,
}

impl<'a> Axes<'a> {
    pub fn parse(plot: N<'a>) -> Result<Self> {
        let mut axes = Self::default();
        let mut sides = [false; 3];
        for n in plot
            .children()
            .filter(|n| matches!(n.tag_name().name(), "catAx" | "dateAx" | "valAx" | "serAx"))
        {
            let id = attr(child(n, "axId").ok_or(BROKEN)?, "val");
            if id.is_empty() || axes.defs.insert(id, n).is_some() {
                return Err(BROKEN);
            }
            if axes.defs.len() > 4 {
                return Err(BAD);
            }
            if !n.has_tag_name("valAx") {
                continue;
            }
            let pos = attr(child(n, "axPos").ok_or(BROKEN)?, "val");
            let side = match pos {
                "l" => 0,
                "r" => 1,
                "b" | "t" => 2,
                _ => return Err(BAD),
            };
            if sides[side] {
                return Err(BAD);
            }
            sides[side] = true;
            let scale = Scale::parse(n)?;
            if side == 2 {
                axes.x = scale
            } else {
                axes.y[side] = scale
            }
        }
        axes.dual = sides[0] && sides[1];
        if sides[1] && !sides[0] {
            axes.y.swap(0, 1)
        }
        Ok(axes)
    }

    pub fn bind(&mut self, chart: N, horizontal: bool) -> Result<usize> {
        let mut ids: Vec<_> = chart
            .children()
            .filter(|n| n.has_tag_name("axId"))
            .map(|n| attr(n, "val"))
            .collect();
        if ids.is_empty()
            && self.defs.is_empty()
            && (chart.has_tag_name("doughnutChart")
                || chart.has_tag_name("pieChart")
                || chart.has_tag_name("ofPieChart")
                || chart.has_tag_name("pie3DChart"))
        {
            return Ok(0);
        }
        if matches!(
            chart.tag_name().name(),
            "bar3DChart" | "line3DChart" | "area3DChart" | "surface3DChart"
        ) && ids.len() == 3
        {
            if chart.has_tag_name("bar3DChart")
                && ids[2] == "0"
                && !self.defs.contains_key("0")
                && !self.defs.values().any(|v| v.has_tag_name("serAx"))
            {
                ids.pop();
            } else {
                let count = ids.len();
                ids.retain(|id| {
                    !self
                        .defs
                        .get(id)
                        .is_some_and(|axis| axis.has_tag_name("serAx"))
                });
                if ids.len() + 1 != count {
                    return Err(BROKEN);
                }
            }
        }
        if ids
            .iter()
            .any(|id| self.defs.get(id).is_some_and(|n| n.has_tag_name("serAx")))
        {
            return Err(BROKEN);
        }
        if ids.len() != 2 || ids[0] == ids[1] {
            return Err(BROKEN);
        }
        let scatter = chart.has_tag_name("scatterChart") || chart.has_tag_name("bubbleChart");
        let mut value = None;
        let mut bottom = false;
        for (i, id) in ids.iter().enumerate() {
            let axis = *self.defs.get(id).ok_or(BROKEN)?;
            if let Some(cross) = child(axis, "crossAx") {
                if attr(cross, "val") != ids[1 - i] {
                    return Err(BROKEN);
                }
            }
            if !axis.has_tag_name("valAx") {
                if child(axis, "scaling")
                    .and_then(|v| child(v, "orientation"))
                    .is_some_and(|n| attr(n, "val") == "maxMin")
                {
                    if !horizontal || !chart.has_tag_name("barChart") {
                        return Err(BAD);
                    }
                    self.reverse_categories = true;
                }
                continue;
            }
            let pos = attr(child(axis, "axPos").ok_or(BROKEN)?, "val");
            if matches!(pos, "b" | "t") {
                bottom = true;
                if horizontal {
                    if self.dual || self.x.reverse {
                        return Err(BAD);
                    }
                    // The bar renderer uses y for the value scale in either direction.
                    // Copy only once so multiple groups keep their accumulated range.
                    if !self.horizontal_bound {
                        self.y[0] = self.x;
                        self.horizontal_bound = true;
                    }
                    value = Some(0);
                }
            } else {
                if value.is_some() || horizontal {
                    return Err(BAD);
                }
                value = Some(usize::from(self.dual && pos == "r"));
            }
        }
        if bottom != (scatter || horizontal) || (scatter && self.dual) {
            return Err(BAD);
        }
        value.ok_or(BROKEN)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct87_auto_range_keeps_zero_and_respects_explicit_bounds() {
        let mut scale = Scale::default();
        for value in [-5., 19.] {
            scale.add(value, true).unwrap();
        }
        scale.auto_range(false);
        assert_eq!(
            scale
                .ticks()
                .unwrap()
                .iter()
                .map(|t| t.1.as_str())
                .collect::<Vec<_>>(),
            ["-10", "-5", "0", "5", "10", "15", "20", "25"]
        );
        let mut fixed = Scale {
            min: Some(1.),
            max: Some(9.),
            major: Some(2.),
            ..Scale::default()
        };
        fixed.add(5., false).unwrap();
        fixed.auto_range(false);
        assert_eq!(fixed.ticks().unwrap().len(), 5);
        assert_eq!(fixed.fraction(5.), 0.5);
    }
    #[test]
    fn ct135_bubble_auto_axes_and_fixed_interval() {
        for (hi, expected) in [(6., "8"), (5., "6")] {
            let mut axis = Scale::default();
            axis.add(1., false).unwrap();
            axis.add(hi, false).unwrap();
            let mut scatter = axis;
            axis.auto_range(true);
            scatter.auto_range(false);
            assert_eq!(axis.ticks().unwrap().last().unwrap().1, expected);
            assert_eq!(axis.major, Some(2.));
            assert_eq!(scatter.major, Some(1.));
        }
        let mut fixed = Scale {
            min: Some(1.),
            max: Some(6.),
            major: Some(1.),
            ..Scale::default()
        };
        fixed.add(4., false).unwrap();
        fixed.auto_range(true);
        assert_eq!(fixed.fraction(4.), 0.6);
        assert_eq!(fixed.ticks().unwrap().len(), 6);
    }
    #[test]
    fn reversed_percent_axis_and_clip_guard() {
        let doc=parse("<valAx><scaling><orientation val='maxMin'/><max val='1'/><min val='0.2'/></scaling><majorUnit val='0.2'/><numFmt formatCode='0%'/></valAx>").unwrap();
        let mut scale = Scale::parse(doc.root_element()).unwrap();
        scale.add(0.6, true).unwrap();
        assert!((scale.fraction(0.6) - 0.5).abs() < 1e-10);
        assert_eq!(scale.fraction(0.), 1.);
        assert_eq!(scale.ticks().unwrap().last().unwrap().1, "100%");
        assert_eq!(scale.add(1.1, true), Err(BAD));
    }
    #[test]
    fn reject_invalid_or_excessive_ticks() {
        for step in ["0", "-1", "NaN", "1e-20"] {
            let input = format!("<valAx><scaling/><majorUnit val='{step}'/></valAx>");
            let doc = parse(&input).unwrap();
            let result = Scale::parse(doc.root_element()).and_then(|mut s| {
                s.add(1., true)?;
                s.ticks()
            });
            assert!(result.is_err())
        }
    }
}

#[cfg(test)]
mod depth_tests {
    use super::*;
    #[test]
    fn ct67_only_undefined_trailing_zero_is_optional() {
        for (kind, id, ok) in [
            ("bar3DChart", "0", true),
            ("bar3DChart", "9", false),
            ("line3DChart", "0", false),
        ] {
            let xml=format!("<plotArea><{kind}><axId val='1'/><axId val='2'/><axId val='{id}'/></{kind}><catAx><axId val='1'/><crossAx val='2'/></catAx><valAx><axId val='2'/><scaling/><axPos val='l'/><crossAx val='1'/></valAx></plotArea>");
            let d = parse(&xml).unwrap();
            let root = d.root_element();
            assert_eq!(
                Axes::parse(root)
                    .unwrap()
                    .bind(child(root, kind).unwrap(), false)
                    .is_ok(),
                ok
            )
        }
    }
}
