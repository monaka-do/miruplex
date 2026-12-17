// Offline country maps from the document's own cached geography.
use super::*;
use flate2::{Decompress, FlushDecompress, Status};

fn unpack(text: &str) -> Result<String> {
    if text.len() > 768 * 1024 {
        return Err(LIMIT);
    }
    let mut compressed = Vec::with_capacity(text.len() * 3 / 4 + 2);
    let (mut acc, mut bits, mut pad) = (0u32, 0, 0);
    for c in text.bytes().filter(|c| !c.is_ascii_whitespace()) {
        if c == b'=' {
            pad += 1;
            continue;
        }
        if pad != 0 {
            return Err(BROKEN);
        }
        let n = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            _ => return Err(BROKEN),
        };
        acc = (acc << 6) | n as u32;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            compressed.push((acc >> bits) as u8);
        }
    }
    if !matches!((bits, pad), (0, 0) | (2, 1) | (4, 2)) || acc & ((1 << bits) - 1) != 0 {
        return Err(BROKEN);
    }
    // A sync-flushed raw DEFLATE cache lacks the final empty block.
    if compressed.ends_with(&[0, 0, 255, 255]) {
        compressed.extend_from_slice(&[3, 0]);
    }
    let mut stream = Decompress::new(false);
    let mut raw = Vec::with_capacity(1 << 20);
    let status = stream
        .decompress_vec(&compressed, &mut raw, FlushDecompress::Finish)
        .map_err(|_| BROKEN)?;
    if raw.len() >= 1 << 20 {
        return Err(LIMIT);
    }
    if status != Status::StreamEnd || stream.total_in() != compressed.len() as u64 {
        return Err(BROKEN);
    }
    String::from_utf8(raw).map_err(|_| BROKEN)
}

// Bing point compression uses base-32 varints of paired zigzag deltas.
fn ring(code: &str, mut emit: impl FnMut(f64, f64)) -> Result<usize> {
    let (mut x, mut y, mut z, mut shift, mut count) = (0i64, 0i64, 0u64, 0, 0);
    for b in code.bytes() {
        let k = match b {
            b'A'..=b'Z' => b - b'A',
            b'a'..=b'z' => b - b'a' + 26,
            b'0'..=b'9' => b - b'0' + 52,
            b'_' => 62,
            b'-' => 63,
            _ => return Err(BROKEN),
        };
        if shift > 50 {
            return Err(BROKEN);
        }
        z |= ((k & 31) as u64) << shift;
        if k >= 32 {
            shift += 5;
            continue;
        }
        let mut sum = (((8 * z + 1) as f64).sqrt() as u64 - 1) / 2;
        if sum * (sum + 1) / 2 > z {
            sum -= 1
        }
        let dy = z - sum * (sum + 1) / 2;
        if dy > sum {
            return Err(BROKEN);
        }
        let unzig = |n: u64| (n >> 1) as i64 ^ -((n & 1) as i64);
        x += unzig(sum - dy);
        y += unzig(dy);
        if x.abs() > 18000000 || y.abs() > 9000000 {
            return Err(BROKEN);
        }
        emit(x as f64 / 1e5, y as f64 / 1e5);
        count += 1;
        z = 0;
        shift = 0;
    }
    if shift != 0 || count < 3 {
        return Err(BROKEN);
    }
    Ok(count)
}
fn tint(v: f64) -> String {
    let channel = |a: f64, b: f64| (a + (b - a) * v).round() as u8;
    format!(
        "#{:02x}{:02x}{:02x}",
        channel(164., 20.),
        channel(203., 75.),
        channel(239., 150.)
    )
}

pub(super) fn draw(scene: &mut Scene, s: N, data: N, Box2(x, y, w, h): Box2) -> Result<()> {
    let labels = level(child(child(data, "strDim").ok_or(BROKEN)?, "lvl").ok_or(BROKEN)?)?;
    let vals = amounts(data, "colorVal")?;
    if labels.len() != vals.len() || vals.len() > 256 {
        return Err(BROKEN);
    }
    let geo = find(s, "geography").ok_or(BAD)?;
    let text = find(geo, "binary").and_then(|v| v.text()).ok_or(BAD)?;
    let xml = unpack(text)?;
    let doc = parse(&xml)?;
    let root = doc.root_element();
    if !root.has_tag_name((NS, "clear")) {
        return Err(BROKEN);
    }
    let mut aliases = BTreeMap::new();
    for pair in root
        .descendants()
        .filter(|n| n.has_tag_name("geoLocationQueryResult"))
    {
        let q = child(pair, "geoLocationQuery").ok_or(BROKEN)?;
        if attr(q, "entityType") != "countryRegion" {
            continue;
        }
        let mut hits = pair.descendants().filter(|n| n.has_tag_name("geoLocation"));
        let name = attr(hits.next().ok_or(BROKEN)?, "entityName");
        if hits.next().is_some() || aliases.insert(attr(q, "countryRegion"), name).is_some() {
            return Err(BAD);
        }
    }
    let min = vals.iter().copied().fold(f64::INFINITY, f64::min);
    let max = vals.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let mut values = BTreeMap::new();
    for (label, value) in labels.iter().zip(vals) {
        let key = label.ok_or(BROKEN)?;
        if key.is_empty() {
            return Err(BROKEN);
        }
        let name = aliases.get(key).copied().unwrap_or(key);
        if name.is_empty() || values.insert(name, value).is_some() {
            return Err(BAD);
        }
    }
    let (mut l, mut r, mut top, mut bottom) = (180f64, -180f64, -90f64, 90f64);
    let mut countries = Vec::new();
    let mut total = scene.map_points;
    for pair in root
        .descendants()
        .filter(|n| n.has_tag_name("geoDataEntityQueryResult"))
    {
        let query = child(pair, "geoDataEntityQuery").ok_or(BROKEN)?;
        if attr(query, "entityType") != "countryRegion" {
            continue;
        }
        let entity = child(pair, "geoData").ok_or(BROKEN)?;
        if attr(query, "entityId") != attr(entity, "entityId") {
            return Err(BROKEN);
        }
        let name = attr(entity, "entityName");
        if name.is_empty() || countries.iter().any(|(other, _, _)| *other == name) {
            return Err(BROKEN);
        }
        let mut codes = Vec::new();
        for p in entity
            .descendants()
            .filter(|n| n.has_tag_name("geoPolygon"))
        {
            let mut parts = attr(p, "pcaRings").split(',');
            if parts.next() != Some("1") {
                return Err(BAD);
            }
            let mut n = 0;
            for part in parts {
                n += ring(part, |a, b| {
                    l = l.min(a);
                    r = r.max(a);
                    top = top.max(b);
                    bottom = bottom.min(b)
                })?;
                codes.push(part);
            }
            if n == 0 || Some(n) != attr(p, "numPoints").parse().ok() {
                return Err(BROKEN);
            }
            total += n;
            if total > 65536 {
                return Err(LIMIT);
            }
        }
        if codes.is_empty() || countries.len() >= 512 {
            return Err(BAD);
        }
        countries.push((name, codes, values.remove(name)));
    }
    if !values.is_empty() || r <= l || top <= bottom || r - l > 180. {
        return Err(BAD);
    }
    scene.map_points = total;
    let scale = (w * 0.82 / (r - l)).min(h * 0.92 / (top - bottom));
    let cx = x + w * 0.43 - (r + l) * scale / 2.;
    let cy = y + h * 0.47 + (top + bottom) * scale / 2.;
    let mut captions = vec![];
    for (name, codes, value) in countries {
        let mut path = String::new();
        for code in codes {
            let mut prev = None;
            ring(code, |a, b| {
                let p = (
                    ((cx + a * scale) * 10.).round() as i64,
                    ((cy - b * scale) * 10.).round() as i64,
                );
                if prev != Some(p) {
                    let cmd = if prev.is_none() { "M" } else { "L" };
                    write!(path, "{cmd}{:.1} {:.1}", p.0 as f64 / 10., p.1 as f64 / 10.).unwrap();
                    prev = Some(p);
                }
            })?;
            path.push('Z');
        }
        let fill = if let Some(v) = value {
            let color = tint(if max > min {
                (v - min) / (max - min)
            } else {
                0.5
            });
            captions.push((name, v, color.clone()));
            color
        } else {
            "#dfe3ea".into()
        };
        scene.push(Item::Drawing(path, fill, "#ffffff".into(), 0.45))?;
    }
    let font = (w * 0.024).min(h * 0.82 / captions.len() as f64);
    if font < 4. {
        return Err(BAD);
    }
    for (j, (name, value, color)) in captions.iter().enumerate() {
        let base = y + font * (1.4 * j as f64 + 1.);
        scene.push(Item::Rect(
            Box2(x + 0.82 * w, base - font * 0.75, font * 0.72, font * 0.72),
            color.clone(),
            "none".into(),
            0.,
        ))?;
        let label = format!("{}  {}", name, tick(*value));
        let fs = font.min(w * 0.162 / label_width(&label, 1.).max(1.));
        if fs < 3. {
            return Err(BAD);
        }
        scene.push(Item::Label(
            x + 0.82 * w + font,
            base,
            fs,
            "#253551".into(),
            label,
            false,
        ))?;
    }
    if let Some(source) = geo.attribute("attribution") {
        centered(scene, source.into(), x + w / 2., y + h, font, w, "#53657a")?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct69_decode_checked_points() {
        let mut points = vec![];
        // (0,0), then +1 longitude, then +1 latitude in 1e-5 degree units.
        assert_eq!(ring("ADF", |x, y| points.push((x, y))).unwrap(), 3);
        assert_eq!(points, [(0., 0.), (1e-5, 0.), (1e-5, 1e-5)]);
        for invalid in ["", "AD", "AD!", "ADF_", "A____________D"] {
            assert!(ring(invalid, |_, _| {}).is_err());
        }
        assert!(unpack("Zm9v").is_err());
        assert!(unpack("=>").is_err());
        assert_eq!(unpack(&"A".repeat(768 * 1024 + 1)), Err(LIMIT));
    }
}
