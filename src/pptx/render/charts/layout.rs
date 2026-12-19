use super::*;

impl Chart<'_> {
    pub(super) fn layout<'a>(
        &self,
        bounds: Box2,
        ink: &'a str,
        font: Option<f64>,
    ) -> Result<Layout<'a>> {
        profile_scope!(chart_layout);
        let Box2(x, y, w, h) = bounds;
        let mut size = (w / 34.).min(h / 12.).clamp(3., 18.);
        if self.solid_key {
            size = size.min(44. / 3.);
        }
        let bottom_pie = self.pie
            && self.solid.is_none()
            && self.count <= 10
            && self.labels.len() == self.count
            && self
                .labels
                .iter()
                .map(|v| label_width(v, 12.) + 22.)
                .sum::<f64>()
                <= w;
        let compact = (self.flat || bottom_pie || self.radar)
            && self.legend.is_some()
            && self.legend_pos == "b"
            && w >= 240.
            && h >= 180.;
        if compact {
            size = (w / 18.).min(h / 13.).min(11. * 96. / 72.);
        }
        // Keep the shared tick and title spacing used by the dual-axis layout.
        if !self.axes.dual && !compact && !self.solid_key && (self.flat || self.pie || self.radar) {
            if let Some(requested) = font {
                size = requested.min(w / 22.).min(h / 12.).clamp(3., 24.);
            }
        }
        let outer_ticks = self.outer_ticks() && !compact;
        let heading_h = if self.heading.is_some() && self.solid_key {
            size * 3.9
        } else if self.heading.is_some()
            && self.pie
            && self.solid.is_some()
            && self.legend.is_none()
        {
            size * 2.65
        } else if self.heading.is_some() && outer_ticks {
            size * 2.05
        } else if self.heading.is_some() {
            size * 1.85
        } else {
            0.
        };
        let bottom = !self.pie && self.legend.is_some() && self.legend_pos == "b";
        let side_legend =
            !self.pie && self.legend.is_some() && matches!(self.legend_pos, "l" | "r" | "tr");
        let side_w = if side_legend && (self.axes.dual || !self.flat) {
            w * 0.25
        } else if side_legend {
            self.sets
                .iter()
                .map(|s| label_width(s.title, size) + size * 1.6)
                .fold(0., f64::max)
                .min(w * 0.25)
        } else {
            0.
        };
        let top_key = (self.legend.is_some() || self.axes.dual) && !bottom && !side_legend;
        // CT-142. A percentage scale needs room for the full "100%" tick,
        // whereas a short numeric scale can use a narrower gutter.
        let left = if outer_ticks {
            self.axes.y[0]
                .ticks()?
                .iter()
                .map(|(_, label)| label_width(label, size))
                .fold(0., f64::max)
                .min(w * 0.32)
                + size * 1.25
        } else {
            size * 3.
        };
        let right = if self.axes.dual {
            size * 4.
        } else if outer_ticks {
            size * if self.percent_area { 1.45 } else { 1.15 }
        } else {
            size
        };
        let l = x + left + if self.legend_pos == "l" { side_w } else { 0. };
        let t = y + heading_h + size * if top_key { 2. } else { 1. };
        let pw = w - side_w - left - right;
        let inset = if self.solid.is_some() && !self.pie {
            w.min(h) * 0.075
        } else {
            0.
        };
        let l = l + inset;
        let t = t + inset;
        let pw = pw - 2. * inset;
        // Reserve space for category names and end self.labels outside self.horizontal self.bars.
        let category_width = if self.horizontal {
            self.labels
                .iter()
                .map(|s| label_width(s, size))
                .fold(0., f64::max)
                .min(w * 0.43)
        } else {
            0.
        };
        let extra_left = if self.horizontal {
            (category_width - size * 2.5).max(0.)
        } else {
            0.
        };
        let extra_right = if self.horizontal && self.sets.iter().any(|s| s.labels.outside) {
            size * 2.5
        } else {
            0.
        };
        let l = l + extra_left;
        let pw = pw - extra_left - extra_right;
        let has_axis_title = self.plot.children().any(|n| child(n, "title").is_some());
        let pad = if has_axis_title { size * 1.5 } else { 0. };
        let l = l + pad;
        let pw = pw - 2. * pad;
        let ph = h
            - 2. * inset
            - heading_h
            - size
                * (if top_key {
                    4.
                } else if bottom {
                    5.
                } else if outer_ticks {
                    3.25
                } else {
                    3.
                })
            - pad;

        // With hidden ticks leave headroom for the outside self.labels on unbounded self.bars.
        let (t, ph) = if !self.horizontal
            && self.axes.y[0].hidden
            && self.sets[0].kind == ChartKind::Bar
            && self.sets.iter().any(|s| s.labels.outside)
            && ph > size * 5.
        {
            let headroom = ph * 0.12;
            (t + headroom, ph - headroom)
        } else {
            (t, ph)
        };
        let inside = self.axes.y[0].fraction(0.) > 0. && self.axes.y[0].fraction(0.) < 1.;
        let (l, t, pw, ph) = if compact && !has_axis_title && extra_left == 0. && extra_right == 0.
        {
            let top = if self.heading.is_some() {
                size * 3.95
            } else {
                size
            };
            let left = if self.horizontal && inside {
                size * 1.65
            } else {
                let widest = self.axes.y[0]
                    .ticks()?
                    .iter()
                    .map(|(_, s)| s.len())
                    .max()
                    .unwrap_or(1);
                size * (1.15 + 0.53 * widest as f64)
            };
            let right = size
                * if self.axes.dual {
                    1.95
                } else if self.horizontal
                    || self.sets[0].kind == ChartKind::Scatter
                    || self.sets[0].kind == ChartKind::Area
                {
                    1.45
                } else {
                    1.
                };
            let foot = size
                * if self.pie || self.radar {
                    2.9
                } else if inside && !self.horizontal {
                    3.4
                } else {
                    4.83
                };
            (x + left, y + top, w - left - right, h - top - foot)
        } else {
            (l, t, pw, ph)
        };

        Ok(Layout {
            bounds,
            area: Box2(l, t, pw, ph),
            size,
            compact,
            heading_h,
            bottom,
            side_legend,
            outer_ticks,
            side_w,
            category_width,
            inside,
            ink,
        })
    }
}
