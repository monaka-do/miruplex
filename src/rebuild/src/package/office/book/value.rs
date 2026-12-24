//! §§18.3.1.4, 18.4, 18.17.4.1. No evaluator or formula text in the projection.
use super::*;
use style::Format;

fn date(serial: u32, profile: Profile, date1904: bool) -> Checked<String> {
    // Day zero is 1899-12-30 in Strict; only the Transitional 1900 system adds Feb 29.
    let serial = if date1904 {
        serial + 1462
    } else if profile == Profile::Transitional {
        match serial {
            0 => return Err(UNSUPPORTED),
            1..=59 => serial + 1,
            60 => return Ok("1900-02-29".into()),
            _ => serial,
        }
    } else {
        serial
    };
    if serial < 2 {
        return Ok(format!("1899-12-{}", 30 + serial));
    }
    let mut day = serial - 2;
    for year in 1900..=9999 {
        let leap = u32::from(year % 4 == 0 && (year % 100 != 0 || year % 400 == 0));
        if day >= 365 + leap {
            day -= 365 + leap;
            continue;
        }
        for (month, len) in [31, 28 + leap, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
            .into_iter()
            .enumerate()
        {
            if day < len {
                return Ok(format!("{year}-{:02}-{:02}", month + 1, day + 1));
            }
            day -= len;
        }
    }
    Err(UNSUPPORTED)
}
// Round 0.0% at the decimal boundary (e.g. 1.0015) before binary rounding
// can move a tie below the midpoint. The raw number and magnitude are already validated.
fn rounded(raw: &str, power: i64) -> Checked<(bool, u64)> {
    let raw = raw.trim();
    let magnitude = raw.trim_start_matches(['+', '-']);
    let (mantissa, exponent) = magnitude.split_once(['e', 'E']).unwrap_or((magnitude, "0"));
    let shift = exponent.parse::<i32>().map_err(|_| UNSUPPORTED)?;
    let before = mantissa.find('.').unwrap_or(mantissa.len()) as i64;
    let mut digits = mantissa
        .bytes()
        .filter(|&b| b != b'.')
        .skip_while(|&b| b == b'0');
    let leading = mantissa
        .bytes()
        .filter(|&b| b != b'.')
        .take_while(|&b| b == b'0')
        .count() as i64;
    let places = before - leading + power + i64::from(shift);
    if places > 14 {
        return Err(UNSUPPORTED);
    }
    let mut a = 0u64;
    for _ in 0..places {
        a = a * 10 + u64::from(digits.next().unwrap_or(b'0') - b'0');
    }
    if places >= 0 && digits.next().is_some_and(|b| b >= b'5') {
        a += 1;
    }
    Ok((raw.starts_with('-') && a > 0, a))
}

fn grouped(raw: &str) -> Checked<String> {
    let (negative, n) = rounded(raw, 0)?;
    let digits = n.to_string();
    let mut result = if negative {
        "-".to_string()
    } else {
        String::new()
    };
    for (i, ch) in digits.char_indices() {
        if i != 0 && (digits.len() - i) % 3 == 0 {
            result.push(',');
        }
        result.push(ch);
    }
    Ok(result)
}

fn percent(raw: &str, tenth: bool) -> Checked<String> {
    let (negative, a) = rounded(raw, 2 + i64::from(tenth))?;
    let sign = if negative { "-" } else { "" };
    if tenth {
        Ok(format!("{}{}.{}%", sign, a / 10, a % 10))
    } else {
        Ok(format!("{sign}{a}%"))
    }
}
fn display(raw: &str, v: f64, fmt: Format, b: &Workbook) -> Checked<String> {
    Ok(match fmt {
        Format::General => v.to_string(),
        Format::YenRed if v == 0. => "¥0".into(),
        Format::YenRed => {
            let amount = grouped(raw)?;
            format!(
                "{}¥{}",
                if v < 0. { "-" } else { "" },
                amount.trim_start_matches('-')
            )
        }
        Format::Grouped if v == 0. => "0".into(),
        Format::Grouped => grouped(raw)?,
        Format::Percent if v == 0. => "0.0%".into(),
        Format::Percent if v.abs() <= 1e10 => percent(raw, true)?,
        Format::WholePercent if v == 0. => "0%".into(),
        Format::WholePercent if v.abs() <= 1e10 => percent(raw, false)?,
        Format::Date if (0.0..2958466.).contains(&v) => {
            date(v.floor() as u32, b.profile, b.date1904)?
        }
        Format::Time if (0.0..2958466.).contains(&v) => {
            let m = (v.fract() * 1440.).round() as u32 % 1440;
            format!("{:02}:{:02}", m / 60, m % 60)
        }
        _ => return Err(UNSUPPORTED),
    })
}

// Finite syntax only. Ranges name coordinates, including empty cells, not required c records.
fn formula(s: &str, sheets: &BTreeSet<String>) -> Checked<()> {
    require(!s.is_empty())?;
    let operand = |term: &str| -> Checked<()> {
        if term.as_bytes().first().is_some_and(|b| b.is_ascii_digit()) {
            return number(term).map(|_| ());
        }
        let mut reference = term;
        if let Some((owner, addr)) = term.split_once('!') {
            let sheet = if let Some(q) = owner.strip_prefix('\'') {
                q.strip_suffix('\'').ok_or(INVALID)?
            } else {
                owner
            };
            require(sheets.contains(&sheet.to_lowercase()))?;
            reference = addr;
        }
        area(reference).map(|_| ())
    };
    if let Some(args) = s.strip_prefix("SUM(").and_then(|v| v.strip_suffix(')')) {
        return args.split(',').try_for_each(operand);
    }
    if let Some(args) = s.strip_prefix("IF(").and_then(|v| v.strip_suffix(')')) {
        let mut fields = args.split(',');
        let (left, right) = fields
            .next()
            .ok_or(INVALID)?
            .split_once(">=")
            .ok_or(UNSUPPORTED)?;
        operand(left)?;
        operand(right)?;
        for _ in 0..2 {
            let v = fields.next().ok_or(INVALID)?;
            if v.len() < 2
                || !v.starts_with('"')
                || !v.ends_with('"')
                || v[1..v.len() - 1].contains('"')
            {
                return Err(UNSUPPORTED);
            }
        }
        return require(fields.next().is_none());
    }
    if s.contains(['(', ')', '[', ']', '#']) {
        return Err(UNSUPPORTED);
    }
    if let Some((a, b)) = s.split_once(['+', '-', '/', '*']) {
        operand(a)?;
        operand(b)
    } else {
        operand(s)
    }
}

#[derive(Default)]
pub(super) struct Value {
    pub text: String,
    pub align: u8,
    pub zero: bool,
    pub red: bool,
    pub references: Vec<(usize, Address)>,
    pub sum_range: Option<(Address, Address)>,
    pub value: Option<Origin>,
    pub shared: Option<Origin>,
    pub formula: Option<Origin>,
    pub definition: Option<Origin>,
}
pub(super) fn read(
    c: &Node,
    b: &Workbook,
    position: usize,
    style: &style::Style,
    strings: &[(&str, Origin)],
    t: &mut grid::Totals,
) -> Checked<Value> {
    sequence(c, &["x:f", "x:v", "x:is"])?;
    let mut result = Value::default();
    if let Some(f) = c.child("x:f") {
        let expr = text(f, &[])?;
        result.definition = b.definitions.resolve(position, expr);
        if result.definition.is_none() {
            // §18.17. Only recognize these bounded expressions. Never
            // evaluate them, and retain dependency positions for visibility.
            if let Some((guard, ratio)) = expr
                .strip_prefix("IF(")
                .and_then(|s| s.strip_suffix(')'))
                .and_then(|s| s.split_once("=0,0,"))
            {
                let (num, den) = ratio.split_once('/').ok_or(UNSUPPORTED)?;
                require(address(guard)? == address(den)?)?;
                result
                    .references
                    .extend([(position, address(num)?), (position, address(den)?)]);
            } else if let Some((source, name)) =
                expr.strip_suffix(')').and_then(|s| s.split_once("*(1+"))
            {
                let (sheet, cell) = source.split_once('!').ok_or(UNSUPPORTED)?;
                let table = b
                    .tables
                    .iter()
                    .find(|t| {
                        t.entry
                            .attr("name")
                            .is_some_and(|s| s.eq_ignore_ascii_case(sheet))
                    })
                    .ok_or(INVALID)?;
                let origin = b.definitions.resolve(position, name).ok_or(INVALID)?;
                result.definition = Some(origin);
                result.references.extend([
                    (table.position, address(cell)?),
                    b.definitions.cell(origin)?,
                ]);
            } else {
                formula(expr, &b.names)?;
                // A24 may depend on a numeric SUM of a single local range.
                // Other formulas keep their old behaviour in isolation.
                if c.attr("t").unwrap_or("n") == "n" {
                    result.sum_range = expr
                        .strip_prefix("SUM(")
                        .and_then(|v| v.strip_suffix(')'))
                        .and_then(|v| area(v).ok());
                }
            }
            if !result.references.is_empty() {
                require(c.attr("t").unwrap_or("n") == "n")?;
            }
        }
        result.formula = Some(explicit(f));
    }
    let ty = c.attr("t").unwrap_or("n");
    if result.formula.is_some() {
        match ty {
            "n" | "b" | "e" | "str" => (),
            "d" => return Err(UNSUPPORTED),
            _ => return Err(INVALID),
        }
    }
    let raw = if ty == "inlineStr" {
        require(result.formula.is_none() && c.child("x:v").is_none())?;
        let inline = c.one("x:is")?;
        result.value = Some(explicit(inline));
        string(inline)?
    } else {
        require(c.child("x:is").is_none())?;
        let Some(v) = c.child("x:v") else {
            if result.formula.is_none() && ty != "n" {
                return Err(UNSUPPORTED);
            }
            return Ok(result);
        };
        let raw = text(v, &[])?;
        // An empty numeric cache is also produced by writers that leave recalculation to Excel.
        // A present empty string cache, in contrast, is a real stored value.
        if result.formula.is_some() && ty == "n" && raw.is_empty() {
            return Ok(result);
        }
        result.value = Some(explicit(v));
        raw
    };
    let stored;
    let out = match ty {
        "n" => {
            let n = number(raw)?;
            result.zero = n == 0.;
            result.red = n < 0. && matches!(style.fmt, Format::YenRed);
            result.align = 2;
            stored = display(raw, n, style.fmt, b)?;
            stored.as_str()
        }
        "s" => {
            require(result.formula.is_none())?;
            let &(s, o) = strings.get(uint(raw)? as usize).ok_or(INVALID)?;
            t.strings += 1;
            result.shared = Some(o);
            s
        }
        "str" | "inlineStr" => {
            t.strings += 1;
            plain(raw)?
        }
        "b" => {
            result.align = 1;
            match raw {
                "1" => "TRUE",
                "0" => "FALSE",
                _ => return Err(INVALID),
            }
        }
        "e" => {
            require(matches!(
                raw,
                "#NULL!" | "#DIV/0!" | "#VALUE!" | "#REF!" | "#NAME?" | "#NUM!" | "#N/A"
            ))?;
            result.align = 1;
            raw
        }
        "d" => return Err(UNSUPPORTED),
        _ => return Err(INVALID),
    };
    t.bytes += out.len();
    if t.bytes > 256 * 1024 {
        return Err(LIMIT);
    }
    result.text = out.into();
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn decimal_percent_ties() {
        for (raw, expected) in [
            ("1.0015", "100.2%"),
            ("-0.0005", "-0.1%"),
            ("1.2345e-6", "0.0%"),
            ("0099.95e-1", "999.5%"),
            ("0.99949999999999999", "99.9%"),
        ] {
            assert_eq!(percent(raw, true).unwrap(), expected);
        }
    }
    #[test]
    fn date_systems() {
        for (profile, feb) in [
            (Profile::Strict, ["27", "28"]),
            (Profile::Transitional, ["28", "29"]),
        ] {
            assert_eq!(
                date(59, profile, false).unwrap(),
                format!("1900-02-{}", feb[0])
            );
            assert_eq!(
                date(60, profile, false).unwrap(),
                format!("1900-02-{}", feb[1])
            );
            assert_eq!(date(61, profile, false).unwrap(), "1900-03-01");
            assert_eq!(date(0, profile, true).unwrap(), "1904-01-01");
            assert_eq!(date(59, profile, true).unwrap(), "1904-02-29");
            assert_eq!(date(46210, profile, false).unwrap(), "2026-07-07");
        }
    }
    #[test]
    fn formula_owners() {
        let names = BTreeSet::from(["実績".to_owned()]);
        assert!(formula("SUM('実績'!A1,'実績'!$C$3)", &names).is_ok());
        for s in [
            "SUM('欠落'!A1)",
            "1+XFE1",
            "B1/A0",
            "SUM('実績'!B1,'実績'!C1048577)",
        ] {
            assert!(formula(s, &names).is_err());
        }
    }
}
