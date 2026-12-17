// Static subset only. No GDI, escape execution, external fonts or OLE activation.
use super::*;
type Point = (i32, i32);
pub(super) const MAX_BYTES: usize = 2 << 20;
const MAX_POINTS: usize = 32768;
const MAX_RECORDS: usize = 8192;
const MAX_HANDLES: usize = 512;
fn slice(b: &[u8], at: usize, len: usize) -> Result<&[u8]> {
    b.get(at..at.checked_add(len).ok_or(LIMIT)?).ok_or(BROKEN)
}
fn word(b: &[u8], at: usize) -> Result<u16> {
    Ok(u16::from_le_bytes(
        slice(b, at, 2)?.try_into().map_err(|_| BROKEN)?,
    ))
}
fn dword(b: &[u8], at: usize) -> Result<u32> {
    Ok(u32::from_le_bytes(
        slice(b, at, 4)?.try_into().map_err(|_| BROKEN)?,
    ))
}
fn point(b: &[u8], at: usize, short: bool) -> Result<Point> {
    if short {
        Ok((word(b, at)? as i16 as i32, word(b, at + 2)? as i16 as i32))
    } else {
        Ok((dword(b, at)? as i32, dword(b, at + 4)? as i32))
    }
}
fn rgb(b: &[u8], at: usize) -> Result<u32> {
    Ok(dword(b, at)? & 0xffffff)
}
fn paint(c: Option<u32>) -> String {
    c.map_or_else(
        || "none".into(),
        |v| format!("#{:02x}{:02x}{:02x}", v & 255, (v >> 8) & 255, v >> 16),
    )
}
#[derive(Clone, Copy)]
enum Object {
    Brush(Option<u32>),
    Pen(Option<u32>, u32),
    Font(u32),
}
#[derive(Clone, Copy)]
struct State {
    brush: Option<u32>,
    pen: Option<u32>,
    width: u32,
    font: u32,
    text: u32,
}
struct Player<'a> {
    scene: &'a mut Scene,
    dc: State,
    stack: Vec<State>,
    objects: Vec<Option<Object>>,
    bounds: Point,
    path: String,
    // Keep just enough geometry to recognize a redundant rectangular clip.
    corners: Vec<Point>,
    points: usize,
    visible: bool,
    building: bool,
}
impl Player<'_> {
    fn add(&mut self, id: Option<usize>, obj: Object) -> Result<()> {
        let pos = match id {
            Some(i) => i,
            None => self.objects.iter().position(Option::is_none).ok_or(LIMIT)?,
        };
        if self
            .objects
            .get_mut(pos)
            .ok_or(BROKEN)?
            .replace(obj)
            .is_some()
        {
            return Err(BROKEN);
        }
        Ok(())
    }
    fn select(&mut self, id: u32) -> Result<()> {
        let obj = match id {
            0x80000000 => Object::Brush(Some(0xffffff)),
            0x80000001 => Object::Brush(Some(0xc0c0c0)),
            0x80000004 => Object::Brush(Some(0)),
            0x80000005 => Object::Brush(None),
            0x80000007 => Object::Pen(Some(0), 1),
            0x80000008 => Object::Pen(None, 0),
            0x8000000d => Object::Font(0),
            _ => self
                .objects
                .get(id as usize)
                .copied()
                .flatten()
                .ok_or(BROKEN)?,
        };
        match obj {
            Object::Brush(c) => self.dc.brush = c,
            Object::Pen(c, w) => {
                self.dc.pen = c;
                self.dc.width = w;
            }
            Object::Font(z) => self.dc.font = z,
        }
        Ok(())
    }
    fn delete(&mut self, id: usize) -> Result<()> {
        self.objects
            .get_mut(id)
            .and_then(Option::take)
            .ok_or(BROKEN)?;
        Ok(())
    }
    fn save(&mut self) -> Result<()> {
        if self.stack.len() >= 32 {
            return Err(LIMIT);
        }
        self.stack.push(self.dc);
        Ok(())
    }
    fn restore(&mut self) -> Result<()> {
        self.dc = self.stack.pop().ok_or(BROKEN)?;
        Ok(())
    }
    fn vertex(&mut self, op: &str, (x, y): Point) -> Result<()> {
        self.points += 1;
        if self.points > MAX_POINTS {
            return Err(LIMIT);
        }
        // Approximate clipping at the picture bounds, including overscan borders.
        let (w, h) = self.bounds;
        let p = (x.clamp(0, w), y.clamp(0, h));
        if self.building && self.corners.len() < 6 {
            if !matches!(op, "L" | "M") || (op == "M" && !self.corners.is_empty()) {
                self.corners.resize(6, (0, 0));
            } else if self.corners.last() != Some(&p) {
                self.corners.push(p)
            }
        }
        write!(self.path, "{op} {} {} ", p.0, p.1).map_err(|_| LIMIT)
    }
    fn finish(&mut self, fill: bool, stroke: bool) -> Result<()> {
        if !self.path.starts_with('M') || self.building {
            return Err(BROKEN);
        }
        let brush = if fill { self.dc.brush } else { None };
        let pen = if stroke { self.dc.pen } else { None };
        let d = std::mem::take(&mut self.path);
        if brush.is_some() || pen.is_some() {
            self.scene.push(Item::Drawing(
                d,
                paint(brush),
                paint(pen),
                self.dc.width.max(1) as f64,
            ))?;
            self.visible = true;
        }
        Ok(())
    }
    fn poly(&mut self, b: &[u8], n: usize, short: bool, op: &str) -> Result<()> {
        if n > MAX_POINTS - self.points {
            return Err(LIMIT);
        }
        if n == 0 || op == "C" && n % 3 != 0 {
            return Err(BROKEN);
        }
        let stride = if short { 4 } else { 8 };
        if b.len() != n * stride {
            return Err(BROKEN);
        }
        for i in 0..n {
            self.vertex(
                match op {
                    "M" if i > 0 => "L",
                    "C" if i % 3 != 0 => "",
                    _ => op,
                },
                point(b, i * stride, short)?,
            )?;
        }
        Ok(())
    }
    fn shape(&mut self, (l, t): Point, (r, b): Point, ellipse: bool) -> Result<()> {
        if l < 0 || t < 0 || r <= l || b <= t || r > self.bounds.0 || b > self.bounds.1 {
            return Err(BAD);
        }
        let brush = paint(self.dc.brush);
        let pen = paint(self.dc.pen);
        if self.dc.brush.is_some() || self.dc.pen.is_some() {
            self.visible = true;
            let bounds = Box2(l as f64, t as f64, (r - l) as f64, (b - t) as f64);
            self.scene.push(if ellipse {
                Item::Oval(bounds, brush, pen)
            } else {
                Item::Rect(bounds, brush, pen, 0.)
            })?;
        }
        Ok(())
    }
    fn emf(&mut self, b: &[u8], t: u32) -> Result<()> {
        match t {
            17 if dword(b, 8)? == 8 => (),
            9 | 11 => {
                let (w, h) = point(b, 8, false)?;
                if w <= 0 || h <= 0 {
                    return Err(BAD);
                }
            }
            10 | 12 if point(b, 8, false)? == (0, 0) => (),
            18 if dword(b, 8)? == 1 => (),
            20 if dword(b, 8)? == 13 => (),
            21 | 13 => {
                slice(b, 8, 4)?;
            }
            22 if dword(b, 8)? == 24 => (),
            24 => self.dc.text = rgb(b, 8)?,
            30 if point(b, 8, false)? == (0, 0) && point(b, 16, false)? == self.bounds => (),
            33 => self.save()?,
            34 if dword(b, 8)? == u32::MAX => self.restore()?,
            37 => self.select(dword(b, 8)?)?,
            38 | 39 => {
                let style = dword(b, 12)?;
                let obj = if t == 38 {
                    Object::Pen(
                        match style {
                            0 => Some(rgb(b, 24)?),
                            5 => None,
                            _ => return Err(BAD),
                        },
                        dword(b, 16)?.min(65535),
                    )
                } else {
                    Object::Brush(match style {
                        0 => Some(rgb(b, 16)?),
                        1 => None,
                        _ => return Err(BAD),
                    })
                };
                self.add(Some(dword(b, 8)? as usize), obj)?;
            }
            42 | 43 if !self.building => {
                self.shape(point(b, 8, false)?, point(b, 16, false)?, t == 42)?
            }
            40 => self.delete(dword(b, 8)? as usize)?,
            3 | 4 | 86 | 87 if !self.building && self.path.is_empty() => {
                let closed = t == 3 || t == 86;
                self.poly(
                    b.get(28..).ok_or(BROKEN)?,
                    dword(b, 24)? as usize,
                    t >= 86,
                    "M",
                )?;
                if closed {
                    self.path.push('Z')
                }
                self.finish(closed, true)?;
            }
            59 if !self.building && self.path.is_empty() => {
                self.corners.clear();
                self.building = true;
            }
            27 if self.building => self.vertex("M", point(b, 8, false)?)?,
            54 if self.building => self.vertex("L", point(b, 8, false)?)?,
            5 | 6 | 88 | 89 if self.building => self.poly(
                b.get(28..).ok_or(BROKEN)?,
                dword(b, 24)? as usize,
                t >= 88,
                if t == 5 || t == 88 { "C" } else { "L" },
            )?,
            61 if self.building => self.path.push('Z'),
            60 if self.building => self.building = false,
            62..=64 => self.finish(t != 64, t != 62)?,
            67 if !self.building && dword(b, 8)? == 5 && !self.path.is_empty() => {
                // Only a full-window rectangular clip is redundant.
                let (w, h) = self.bounds;
                let c = &mut self.corners;
                if c.len() == 5 && c.first() == c.last() {
                    c.pop();
                }
                if c.len() != 4
                    || ![(0, 0), (w, 0), (0, h), (w, h)]
                        .iter()
                        .all(|p| c.contains(p))
                    || (0..4).any(|i| {
                        let (a, b) = (c[i], c[(i + 1) % 4]);
                        a.0 != b.0 && a.1 != b.1
                    })
                {
                    return Err(BAD);
                }
                self.path.clear();
            }
            75 if dword(b, 8)? == 0 && dword(b, 12)? == 5 => (),
            70 => {
                let data = slice(b, 12, dword(b, 8)? as usize)?;
                if !(data.starts_with(b"EMF+") || data.starts_with(b"GDIC")) {
                    return Err(BAD);
                }
            }
            82 => {
                let z = (dword(b, 12)? as i32).unsigned_abs();
                if z == 0 || z > 65535 || dword(b, 20)? != 0 {
                    return Err(BAD);
                }
                self.add(Some(dword(b, 8)? as usize), Object::Font(z))?;
            }
            84 => {
                let (x, y) = point(b, 36, false)?;
                let count = dword(b, 44)? as usize;
                let start = dword(b, 48)? as usize;
                if count == 0
                    || count > 1024
                    || start < 76
                    || dword(b, 52)? != 0
                    || self.dc.font == 0
                    || x < 0
                    || y < 0
                    || x > self.bounds.0
                    || y > self.bounds.1
                {
                    return Err(BAD);
                }
                let units = slice(b, start, count * 2)?
                    .chunks_exact(2)
                    .map(|v| u16::from_le_bytes([v[0], v[1]]))
                    .collect::<Vec<_>>();
                let text = String::from_utf16(&units).map_err(|_| BROKEN)?;
                if text.chars().any(char::is_control) {
                    return Err(BAD);
                }
                self.visible |= !text.trim().is_empty();
                self.scene.push(Item::Label(
                    x as f64,
                    y as f64,
                    self.dc.font as f64,
                    paint(Some(self.dc.text)),
                    text,
                    false,
                ))?;
            }
            114 => self.blend(b)?,
            _ => return Err(BAD),
        }
        Ok(())
    }
    fn wmf(&mut self, b: &[u8], t: u32) -> Result<()> {
        match t {
            0x20b if point(b, 6, true)? == (0, 0) => (),
            0x20c => {
                let (h, w) = point(b, 6, true)?;
                if (w, h) != self.bounds {
                    return Err(BAD);
                }
            }
            0x102 if word(b, 6)? == 1 => (),
            0x104 if word(b, 6)? == 13 => (),
            0x12e | 0x107 => {
                word(b, 6)?;
            }
            0x209 => self.dc.text = rgb(b, 6)?,
            0x416 if point(b, 10, true)? == (0, 0) => {
                let (h, w) = point(b, 6, true)?;
                if (w, h) != self.bounds {
                    return Err(BAD);
                }
            }
            0x418 | 0x41b => {
                let (bottom, right) = point(b, 6, true)?;
                let (top, left) = point(b, 10, true)?;
                self.shape((left, top), (right, bottom), t == 0x418)?;
            }
            0x1e => self.save()?,
            0x127 if word(b, 6)? == 0xffff => self.restore()?,
            0x12d => self.select(word(b, 6)? as u32)?,
            0x1f0 => self.delete(word(b, 6)? as usize)?,
            0x2fa => self.add(
                None,
                Object::Pen(
                    match word(b, 6)? {
                        0 => Some(rgb(b, 12)?),
                        5 => None,
                        _ => return Err(BAD),
                    },
                    word(b, 8)? as u32,
                ),
            )?,
            0x2fc => self.add(
                None,
                Object::Brush(match word(b, 6)? {
                    0 => Some(rgb(b, 8)?),
                    1 => None,
                    _ => return Err(BAD),
                }),
            )?,
            0x2fb => self.add(None, Object::Font(0))?,
            0x324 | 0x325 | 0x538 => {
                let closed = t != 0x325;
                let at = if t == 0x538 {
                    if word(b, 6)? != 1 {
                        return Err(BAD);
                    }
                    8
                } else {
                    6
                };
                let n = word(b, at)? as usize;
                self.poly(b.get(at + 2..).ok_or(BROKEN)?, n, true, "M")?;
                if closed {
                    self.path.push('Z')
                }
                self.finish(closed, true)?;
            }
            // Inert WMFC metadata. Only play the actual WMF records.
            0x626
                if word(b, 6)? == 15
                    && slice(b, 10, word(b, 8)? as usize)?.starts_with(b"WMFC") =>
            {
                ()
            }
            _ => return Err(BAD),
        }
        Ok(())
    }
    // Small embedded premultiplied BGRA icons only. Merge adjacent pixels
    // into horizontal runs and batch by color instead of one DOM node per pixel.
    fn blend(&mut self, b: &[u8]) -> Result<()> {
        if dword(b, 40)? != 0x01ff0000 || point(b, 44, false)? != (0, 0) || dword(b, 80)? != 0 {
            return Err(BAD);
        }
        for i in 0..6 {
            if dword(b, 52 + i * 4)? != if i == 0 || i == 3 { 1f32.to_bits() } else { 0 } {
                return Err(BAD);
            }
        }
        let info = dword(b, 84)? as usize;
        let offset = dword(b, 92)? as usize;
        let dib = slice(b, info, dword(b, 88)? as usize)?;
        if info < 108
            || offset < info + dib.len()
            || dword(dib, 0)? != 40
            || word(dib, 12)? != 1
            || word(dib, 14)? != 32
            || dword(dib, 16)? != 3
            || slice(dib, 40, 12)? != [0, 0, 255, 0, 0, 255, 0, 0, 255, 0, 0, 0]
        {
            return Err(BAD);
        }
        let (w, h) = point(dib, 4, false)?;
        if w <= 0 || h <= 0 || w > 128 || h > 128 || point(b, 100, false)? != (w, h) {
            return Err(BAD);
        }
        let pixels = slice(b, offset, dword(b, 96)? as usize)?;
        if pixels.len() != (w * h * 4) as usize {
            return Err(BROKEN);
        }
        let (x, y) = point(b, 24, false)?;
        let (dw, dh) = point(b, 32, false)?;
        if dw <= 0
            || dh <= 0
            || dw > self.bounds.0
            || dh > self.bounds.1
            || x < 0
            || y < -dh / 10
            || x as i64 + dw as i64 > self.bounds.0 as i64
            || y as i64 + dh as i64 > self.bounds.1 as i64
        {
            return Err(BAD);
        }
        let mut paths = BTreeMap::<[u8; 4], String>::new();
        for (j, row) in pixels.chunks_exact(w as usize * 4).rev().enumerate() {
            let mut i = 0;
            while i < w as usize {
                let start = i;
                let color: [u8; 4] = row[4 * i..4 * i + 4].try_into().map_err(|_| BROKEN)?;
                i += 1;
                while i < w as usize && row[4 * i..4 * i + 4] == color {
                    i += 1;
                }
                if color[3] == 0 {
                    continue;
                }
                self.points += 4;
                if self.points > MAX_POINTS || (paths.len() >= 1024 && !paths.contains_key(&color))
                {
                    return Err(LIMIT);
                }
                write!(
                    paths.entry(color).or_default(),
                    "M {start} {j} L {i} {j} {i} {} {start} {} Z ",
                    j + 1,
                    j + 1
                )
                .map_err(|_| LIMIT)?;
            }
        }
        if paths.is_empty() {
            return Err(BROKEN);
        }
        self.scene.push(Item::Group(format!(
            "translate({x} {}) scale({} {})",
            y.max(0),
            dw as f64 / w as f64,
            dh as f64 / h as f64
        )))?;
        for ([b, g, r, a], d) in paths {
            let channel = |v: u8| (u32::from(v) * 255 / u32::from(a)).min(255);
            self.scene.push(Item::Pixels(
                d,
                format!("#{:02x}{:02x}{:02x}", channel(r), channel(g), channel(b)),
                a as f64 / 255.,
            ))?;
        }
        self.visible = true;
        self.scene.push(Item::End)
    }
}

impl Scene {
    pub(super) fn metafile(&mut self, b: &[u8], Box2(x, y, w, h): Box2) -> Result<()> {
        if b.len() > MAX_BYTES || w <= 0. || h <= 0. {
            return Err(LIMIT);
        }
        let wm = dword(b, 0)? == 0x9ac6cdd7;
        let (mut pos, bounds, handles) = if wm {
            let checksum = (0..10).try_fold(0u16, |s, i| word(b, i * 2).map(|v| s ^ v))?;
            if !matches!(word(b, 22)?, 1 | 2)
                || checksum != word(b, 20)?
                || word(b, 24)? != 9
                || dword(b, 28)? as u64 * 2 + 22 != b.len() as u64
                || point(b, 6, true)? != (0, 0)
                || word(b, 14)? == 0
            {
                return Err(BROKEN);
            }
            (40, point(b, 10, true)?, word(b, 32)?)
        } else {
            if dword(b, 0)? != 1
                || slice(b, 40, 4)? != b" EMF"
                || dword(b, 48)? as usize != b.len()
                || point(b, 24, false)? != (0, 0)
            {
                return Err(BROKEN);
            }
            let size = dword(b, 4)? as usize;
            if size < 88 || size % 4 != 0 || size > b.len() {
                return Err(BROKEN);
            }
            let mut bounds = point(b, 32, false)?;
            // Device bounds map the window for icon exports. Vector exports use
            // a hundredth of a millimetre and supply their frame in those units.
            let device = point(b, 16, false)?;
            let mut window = None;
            let mut viewport = None;
            let mut cursor = size;
            for _ in 0..32 {
                if cursor >= b.len() {
                    break;
                }
                let r = &b[cursor..];
                let len = dword(r, 4)? as usize;
                if len < 8 || len % 4 != 0 || len > r.len() {
                    return Err(BROKEN);
                }
                match dword(r, 0)? {
                    9 => window = Some(point(&r[..len], 8, false)?),
                    11 => viewport = Some(point(&r[..len], 8, false)?),
                    10 | 12 | 17 | 70 => (),
                    _ => break,
                }
                cursor += len;
            }
            if window.is_none() && viewport.is_none() && device.0 > 0 && device.1 > 0 {
                bounds = (
                    device.0.checked_add(1).ok_or(BAD)?,
                    device.1.checked_add(1).ok_or(BAD)?,
                );
            }
            if let (Some(win), Some(view)) = (window, viewport) {
                if device.0.checked_add(1) == Some(view.0)
                    && device.1.checked_add(1) == Some(view.1)
                {
                    bounds = win;
                }
            }
            (size, bounds, word(b, 56)?)
        };
        if handles as usize > MAX_HANDLES
            || bounds.0 <= 0
            || bounds.1 <= 0
            || bounds.0 > 10000000
            || bounds.1 > 10000000
        {
            return Err(LIMIT);
        }
        self.approximate = true;
        self.push(Item::Group(format!(
            "translate({x} {y}) scale({} {})",
            w / bounds.0 as f64,
            h / bounds.1 as f64
        )))?;
        let points = self.meta_points;
        let mut p = Player {
            scene: self,
            dc: State {
                brush: Some(0xffffff),
                pen: Some(0),
                width: 1,
                text: 0,
                font: 0,
            },
            stack: vec![],
            objects: vec![None; handles as usize],
            bounds,
            path: String::new(),
            corners: Vec::with_capacity(6),
            points,
            visible: false,
            building: false,
        };
        // Count actual bounded records. Some producers omit EOF from nRecords.
        for index in 0..MAX_RECORDS {
            let r = b.get(pos..).ok_or(BROKEN)?;
            let (t, len) = if wm {
                (
                    word(r, 4)? as u32,
                    (dword(r, 0)? as usize).checked_mul(2).ok_or(LIMIT)?,
                )
            } else {
                (dword(r, 0)?, dword(r, 4)? as usize)
            };
            if len < if wm { 6 } else { 8 } || !wm && len % 4 != 0 {
                return Err(BROKEN);
            }
            let record = slice(r, 0, len)?;
            pos += len;
            if t == if wm { 0 } else { 14 } {
                if !wm {
                    let declared = dword(b, 52)? as usize;
                    let actual = index + 2;
                    if declared != actual && declared != actual - 1 {
                        return Err(BROKEN);
                    }
                }
                if pos != b.len()
                    || !p.visible
                    || p.building
                    || !p.path.is_empty()
                    || if wm { len != 6 } else { len < 20 }
                {
                    return Err(BROKEN);
                }
                p.scene.meta_points = p.points;
                return p.scene.push(Item::End);
            }
            if wm {
                p.wmf(record, t)?
            } else {
                p.emf(record, t)?
            }
        }
        Err(LIMIT)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn put(b: &mut [u8], i: usize, n: u32) {
        b[i..i + 4].copy_from_slice(&n.to_le_bytes());
    }
    fn sample() -> Vec<u8> {
        let mut b = vec![0; 88 + 24 + 20];
        for (i, n) in [
            (0, 1),
            (4, 88),
            (16, 99),
            (20, 99),
            (32, 100),
            (36, 100),
            (40, 0x464d4520),
            (44, 65536),
            (48, 132),
            (52, 3),
            (56, 1),
            (88, 43),
            (92, 24),
            (104, 50),
            (108, 50),
            (112, 14),
            (116, 20),
            (128, 20),
        ] {
            put(&mut b, i, n);
        }
        b
    }
    fn play(b: &[u8]) -> Result<String> {
        let mut s = Scene::default();
        s.metafile(b, Box2(0., 0., 100., 100.))?;
        s.svg(100., 100.)
    }
    #[test]
    fn ct64_sniff_and_bound() {
        let b = sample();
        assert!(play(&b).unwrap().contains("<rect"));
        for i in 0..b.len() {
            assert!(play(&b[..i]).is_err())
        }
        for (i, n) in [
            (0, 2),
            (40, 0),
            (48, 0),
            (56, 513),
            (88, 0xff),
            (92, 0),
            (92, u32::MAX),
            (112, 40),
            (116, 8),
        ] {
            let mut bad = b.clone();
            put(&mut bad, i, n);
            assert!(play(&bad).is_err());
        }
        assert_eq!(play(&vec![0; MAX_BYTES + 1]), Err(LIMIT));
    }
    #[test]
    fn ct65_count_does_not_replace_eof() {
        let mut b = sample();
        put(&mut b, 52, 2);
        assert!(play(&b).is_ok());
        put(&mut b, 52, 1);
        assert!(play(&b).is_err());
        put(&mut b, 52, 2);
        b.truncate(112);
        put(&mut b, 48, 112);
        assert!(play(&b).is_err());
    }
    #[test]
    fn ct66_state_and_points_are_bounded() {
        let mut b = sample();
        b.splice(88..88, (0..33).flat_map(|_| [33, 0, 0, 0, 8, 0, 0, 0]));
        put(&mut b, 48, 396);
        put(&mut b, 52, 36);
        assert_eq!(play(&b), Err(LIMIT));
        let mut b = sample();
        b.splice(88..112, vec![0; 52]);
        for (i, n) in [(48, 160), (88, 3), (92, 52), (112, 3), (124, 10), (136, 10)] {
            put(&mut b, i, n);
        }
        let mut scene = Scene {
            meta_points: MAX_POINTS - 3,
            ..Default::default()
        };
        let rect = Box2(0., 0., 100., 100.);
        scene.metafile(&b, rect).unwrap();
        assert!(scene.metafile(&b, rect).is_err());
        put(&mut b, 112, u32::MAX);
        assert!(play(&b).is_err());
    }
}
