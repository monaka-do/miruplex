// CT-79/80. Fit in normalized category coordinates to avoid large powers.
use super::*;

#[derive(Default)]
pub(super) struct Overlay {
    line: Vec<(f64, f64)>,
    note: Vec<String>,
    errors: Vec<(f64, f64)>,
    caps: bool,
    pub(super) name: String,
    dashed: bool,
}

fn option(n: N, k: &str, default: &str) -> String {
    child(n, k)
        .map(|v| attr(v, "val"))
        .unwrap_or(default)
        .to_owned()
}
fn fit(y: &[f64], degree: usize) -> Result<Vec<f64>> {
    if !(1..=6).contains(&degree) || y.len() <= degree {
        return Err(BAD);
    }
    let mid = (y.len() + 1) as f64 / 2.;
    let mut m = [[0.; 8]; 7];
    for (i, v) in y.iter().enumerate() {
        let x = (i as f64 + 1. - mid) / mid;
        for (a, row) in m.iter_mut().take(degree + 1).enumerate() {
            for (b, cell) in row.iter_mut().take(degree + 1).enumerate() {
                *cell += x.powi((a + b) as i32)
            }
            row[degree + 1] += v * x.powi(a as i32);
        }
    }
    for i in 0..=degree {
        let p = m[i][i];
        if p.abs() < 1e-12 {
            return Err(BAD);
        }
        for k in i..=degree + 1 {
            m[i][k] /= p
        }
        for j in 0..=degree {
            if i == j {
                continue;
            }
            let q = m[j][i];
            for k in i..=degree + 1 {
                m[j][k] -= q * m[i][k]
            }
        }
    }
    // Convert from (x/mid - 1) to 1-based category indices for the label.
    let mut out = vec![0.; degree + 1];
    for j in (0..=degree).rev() {
        for k in (1..=degree).rev() {
            out[k] = out[k - 1] / mid - out[k]
        }
        out[0] = m[j][degree + 1] - out[0];
    }
    Ok(out)
}
fn predict(c: &[f64], x: f64) -> f64 {
    c.iter().rev().fold(0., |a, b| a * x + b)
}
fn fmt(x: f64) -> String {
    if x != 0. && (x.abs() < 0.0001 || x.abs() >= 1e6) {
        return format!("{x:.3e}");
    }
    format!("{x:.4}")
        .trim_end_matches('0')
        .trim_end_matches('.')
        .to_string()
}
impl Overlay {
    pub(super) fn has_curve(&self) -> bool {
        !self.line.is_empty()
    }
    pub(super) fn active(&self) -> bool {
        self.has_curve() || !self.errors.is_empty()
    }
    pub(super) fn read(s: N, ys: &[f64], scale: &mut axes::Scale) -> Result<Self> {
        let mut out = Self::default();
        let n = ys.len();
        if n < 2 {
            return Err(BAD);
        }
        let mean = ys.iter().sum::<f64>() / n as f64;
        let sd = (ys.iter().map(|v| (v - mean).powi(2)).sum::<f64>() / (n - 1) as f64).sqrt();
        if let Some(e) = child(s, "errBars") {
            let val = option(e, "val", "1")
                .parse::<f64>()
                .ok()
                .filter(|x| x.is_finite() && *x >= 0.)
                .ok_or(BAD)?;
            let kind = option(e, "errValType", "");
            let dir = option(e, "errBarType", "both");
            if !matches!(dir.as_str(), "plus" | "minus" | "both") || option(e, "errDir", "y") != "y"
            {
                return Err(BAD);
            }
            out.caps = !enabled(e, "noEndCap");
            for &v in ys {
                let (center, d) = match kind.as_str() {
                    "fixedVal" => (v, val),
                    "percentage" => (v, v.abs() * val / 100.),
                    "stdErr" => (v, sd / (n as f64).sqrt()),
                    "stdDev" => (mean, sd * val),
                    _ => return Err(BAD),
                };
                let lo = if dir == "plus" { center } else { center - d };
                let hi = if dir == "minus" { center } else { center + d };
                if !lo.is_finite() || !hi.is_finite() {
                    return Err(BAD);
                }
                scale.add(lo, true)?;
                scale.add(hi, true)?;
                out.errors.push((lo, hi))
            }
        }
        if let Some(t) = child(s, "trendline") {
            if ["intercept", "forward", "backward"]
                .iter()
                .any(|k| child(t, k).is_some())
            {
                return Err(BAD);
            }
            let kind = option(t, "trendlineType", "");
            out.dashed = find(t, "prstDash").is_some_and(|v| attr(v, "val") == "dash");
            out.name = match kind.as_str() {
                "movingAvg" => format!("{} 区間移動平均", option(t, "period", "2")),
                "linear" => "線形".into(),
                "exp" => "指数".into(),
                _ => "多項式".into(),
            };
            if kind == "movingAvg" {
                let period = option(t, "period", "2")
                    .parse::<usize>()
                    .ok()
                    .filter(|p| *p >= 2 && *p <= n)
                    .ok_or(BAD)?;
                for (i, w) in ys.windows(period).enumerate() {
                    out.line
                        .push(((i + period) as f64, w.iter().sum::<f64>() / period as f64))
                }
            } else {
                let degree = match kind.as_str() {
                    "linear" | "exp" => 1,
                    "poly" => option(t, "order", "2").parse().map_err(|_| BAD)?,
                    _ => return Err(BAD),
                };
                let exp = kind == "exp";
                let values = if exp {
                    if ys.iter().any(|v| *v <= 0.) {
                        return Err(BAD);
                    }
                    ys.iter().map(|v| v.ln()).collect::<Vec<_>>()
                } else {
                    ys.to_vec()
                };
                let c = fit(&values, degree)?;
                for i in 0..=96 {
                    let x = 1. + i as f64 * (n - 1) as f64 / 96.;
                    let y = predict(&c, x);
                    let y = if exp { y.exp() } else { y };
                    if !y.is_finite() {
                        return Err(BAD);
                    }
                    scale.add(y, true)?;
                    out.line.push((x, y));
                }
                if enabled(t, "dispEq") {
                    let mut label = String::from("y = ");
                    if exp {
                        write!(label, "{}e^({}x)", fmt(c[0].exp()), fmt(c[1])).map_err(|_| LIMIT)?
                    } else {
                        for k in (0..=degree).rev() {
                            if c[k] < 0. {
                                label.push('−')
                            } else if k < degree {
                                label.push('+')
                            }
                            label.push_str(&fmt(c[k].abs()));
                            label.push_str(["", "x", "x²", "x³", "x⁴", "x⁵", "x⁶"][k])
                        }
                    }
                    out.note.push(label)
                }
                if enabled(t, "dispRSqr") {
                    // Excel reports squared correlation in the original value space.
                    let predicted = (1..=n)
                        .map(|i| {
                            let v = predict(&c, i as f64);
                            if exp {
                                v.exp()
                            } else {
                                v
                            }
                        })
                        .collect::<Vec<_>>();
                    let pm = predicted.iter().sum::<f64>() / n as f64;
                    let mut xy = 0.;
                    let mut xx = 0.;
                    let mut yy = 0.;
                    for (a, b) in ys.iter().zip(predicted) {
                        xy += (a - mean) * (b - pm);
                        xx += (a - mean).powi(2);
                        yy += (b - pm).powi(2);
                    }
                    if xx > 0. && yy > 0. {
                        let r2 = (xy / xx.sqrt() / yy.sqrt()).powi(2);
                        if !r2.is_finite() {
                            return Err(BAD);
                        }
                        out.note.push(format!("R² = {:.4}", r2.clamp(0., 1.)))
                    }
                }
            }
        }
        Ok(out)
    }
    pub(super) fn draw(
        &self,
        scene: &mut Scene,
        b: Box2,
        step: f64,
        cy: impl Fn(f64) -> f64,
    ) -> Result<()> {
        let Box2(x, y, w, h) = b;
        if self.line.len() > 1 {
            let mut d = String::new();
            for (i, (u, v)) in self.line.iter().enumerate() {
                write!(
                    d,
                    "{} {} {} ",
                    if i == 0 { "M" } else { "L" },
                    x + step * (u - 0.5),
                    cy(*v)
                )
                .map_err(|_| LIMIT)?;
            }
            if self.dashed {
                scene.extra(scene.items.len(), " stroke-dasharray='8 5'".into());
            }
            scene.push(Item::Drawing(d, "none".into(), "#c00000".into(), 2.))?;
            for (i, note) in self.note.iter().enumerate() {
                let font = (w * 0.88 / label_width(note, 1.).max(1.))
                    .min(h * 0.11)
                    .min(13.);
                scene.push(Item::Label(
                    x + 3.,
                    y + font * (1. + i as f64 * 1.25),
                    font,
                    "#212433".into(),
                    note.clone(),
                    false,
                ))?;
            }
        }
        for (i, (lo, hi)) in self.errors.iter().enumerate() {
            let u = x + step * (i as f64 + 0.5);
            let (a, b) = (cy(*lo), cy(*hi));
            let cap = step.min(24.) * 0.18;
            let mut d = format!("M {u} {a} L {u} {b}");
            if self.caps {
                for z in [a, b] {
                    write!(d, " M {} {z} L {} {z}", u - cap, u + cap).map_err(|_| LIMIT)?
                }
            }
            scene.push(Item::Drawing(d, "none".into(), "#262626".into(), 1.6))?;
        }
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exponential_r2() {
        let d = parse(
            "<ser><trendline><trendlineType val='exp'/><dispRSqr val='1'/></trendline></ser>",
        )
        .unwrap();
        let o = Overlay::read(
            d.root_element(),
            &[12., 19., 17., 28., 35., 52.],
            &mut axes::Scale::default(),
        )
        .unwrap();
        assert_eq!(o.note, ["R² = 0.9642"]);
    }
    #[test]
    fn coefficients() {
        for (i, c) in fit(&[2., 9., 28., 65., 126.], 3)
            .unwrap()
            .iter()
            .enumerate()
        {
            assert!((c - [1., 0., 0., 1.][i]).abs() < 1e-8)
        }
    }
    #[test]
    fn error_range() {
        let d =
            parse("<ser><errBars><errValType val='percentage'/><val val='20'/></errBars></ser>")
                .unwrap();
        let o = Overlay::read(d.root_element(), &[10., 20.], &mut axes::Scale::default()).unwrap();
        assert_eq!(o.errors, vec![(8., 12.), (16., 24.)]);
    }
}
