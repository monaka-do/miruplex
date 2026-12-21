//! T.81 B, C, F and G. jpeg-decoder tolerates missing bits and unused
//! entropy data. Check the exact MCU count separately, retaining only the
//! nonzero masks needed to count progressive AC refinement bits.
use super::*;

struct Bits<'a> {
    rest: &'a [u8],
    value: u8,
    left: u8,
}
impl Bits<'_> {
    fn read(&mut self, n: u8) -> Checked<usize> {
        let mut out = 0;
        for _ in 0..n {
            if self.left == 0 {
                self.value = consume(&mut self.rest, 1)?[0];
                if self.value == 255 {
                    require(consume(&mut self.rest, 1)? == [0])?;
                }
                self.left = 8;
            }
            self.left -= 1;
            out = 2 * out + usize::from((self.value >> self.left) & 1);
        }
        Ok(out)
    }
    fn align(&mut self) -> Checked<()> {
        let left = self.left;
        require(self.read(left)? == (1usize << left) - 1)
    }
    fn symbol(&mut self, table: &[u8]) -> Checked<u8> {
        require(table.len() >= 16)?;
        let mut code = 0;
        let mut offset = 16;
        for &n in &table[..16] {
            code = code * 2 + self.read(1)?;
            if code < usize::from(n) {
                return table.get(offset + code).copied().ok_or(INVALID);
            }
            code -= usize::from(n);
            offset += usize::from(n);
        }
        Err(INVALID)
    }
}

struct Plane {
    id: u8,
    samples: usize,
    nonzero: Vec<u64>,
    low: [u8; 64],
}
#[derive(Default)]
pub(super) struct Frame<'a> {
    progressive: bool,
    mcus: usize,
    planes: Vec<Plane>,
    tables: [[&'a [u8]; 4]; 2],
    interval: usize,
}

impl<'a> Frame<'a> {
    pub(super) fn start(&mut self, sof: &[u8], progressive: bool) -> Checked<()> {
        self.progressive = progressive;
        let w = usize::from(u16::from_be_bytes([sof[3], sof[4]]));
        let h = usize::from(u16::from_be_bytes([sof[1], sof[2]]));
        require(w > 0 && h > 0 && w <= 4096 && h <= 4096 && w * h <= PIXELS as usize)?;
        let mut mx = 1;
        let mut my = 1;
        for c in sof[6..].chunks_exact(3) {
            let (x, y) = (usize::from(c[1] >> 4), usize::from(c[1] & 15));
            require((1..=4).contains(&x) && (1..=4).contains(&y))?;
            mx = mx.max(x);
            my = my.max(y);
        }
        self.mcus = w.div_ceil(8 * mx) * h.div_ceil(8 * my);
        for c in sof[6..].chunks_exact(3) {
            let (x, y) = (usize::from(c[1] >> 4), usize::from(c[1] & 15));
            require(!self.planes.iter().any(|p| p.id == c[0]))?;
            let blocks = (w * x).div_ceil(8 * mx) * (h * y).div_ceil(8 * my);
            self.planes.push(Plane {
                id: c[0],
                samples: x * y,
                nonzero: vec![0; blocks],
                low: [255; 64],
            });
        }
        Ok(())
    }
    pub(super) fn restart(&mut self, segment: &[u8]) -> Checked<()> {
        self.interval = usize::from(u16::from_be_bytes(segment.try_into().map_err(|_| INVALID)?));
        Ok(())
    }
    pub(super) fn tables(&mut self, mut segment: &'a [u8]) -> Checked<()> {
        while !segment.is_empty() {
            let tag = consume(&mut segment, 1)?[0];
            require(tag >> 4 <= 1 && tag & 15 <= 3)?;
            let counts = segment.get(..16).ok_or(INVALID)?;
            let mut slots = 1i32;
            for &count in counts {
                slots = slots * 2 - i32::from(count);
                require(slots > 0)?;
            }
            let size = counts.iter().map(|&n| usize::from(n)).sum::<usize>();
            require(size <= 256)?;
            self.tables[(tag >> 4) as usize][(tag & 15) as usize] =
                consume(&mut segment, 16 + size)?;
        }
        Ok(())
    }
    pub(super) fn complete(&self) -> bool {
        self.planes.iter().all(|p| p.low[0] != 255)
    }

    pub(super) fn scan(&mut self, sos: &[u8], data: &[u8]) -> Checked<()> {
        let count = usize::from(*sos.first().ok_or(INVALID)?);
        require(count > 0 && count <= self.planes.len() && sos.len() == 4 + count * 2)?;
        let tail = &sos[1 + 2 * count..];
        let (first, last) = (usize::from(tail[0]), usize::from(tail[1]));
        let (high, low) = (tail[2] >> 4, tail[2] & 15);
        require(first <= last && last < 64 && high <= 13 && low <= 13)?;
        if self.progressive {
            require(
                (first == 0 && last == 0 || first > 0 && count == 1)
                    && (high == 0 || high == low + 1),
            )?;
        } else {
            require(tail == [0, 63, 0])?;
        }
        let mut targets = Vec::new();
        let mut mcus = self.mcus;
        for c in sos[1..1 + 2 * count].chunks_exact(2) {
            let index = self
                .planes
                .iter()
                .position(|p| p.id == c[0])
                .ok_or(INVALID)?;
            let p = &mut self.planes[index];
            require(first == 0 || p.low[0] != 255)?;
            for level in &mut p.low[first..=last] {
                require(*level == if high == 0 { 255 } else { high })?;
                *level = low;
            }
            let (dc, ac) = ((c[1] >> 4) as usize, (c[1] & 15) as usize);
            require(dc <= 3 && ac <= 3)?;
            if count == 1 {
                mcus = p.nonzero.len();
            }
            targets.push((index, self.tables[0][dc], self.tables[1][ac]));
        }
        let mut bits = Bits {
            rest: data,
            left: 0,
            value: 0,
        };
        let mut skip = 0;
        for mcu in 0..mcus {
            if self.interval != 0 && mcu != 0 && mcu % self.interval == 0 {
                require(skip == 0)?;
                bits.align()?;
                let rst = 0xd0 + ((mcu / self.interval - 1) % 8) as u8;
                require(consume(&mut bits.rest, 2)? == [255, rst])?;
            }
            for &(index, dc, ac) in &targets {
                let p = &mut self.planes[index];
                for _ in 0..if count == 1 { 1 } else { p.samples } {
                    if first == 0 {
                        let n = if high > 0 { 1 } else { bits.symbol(dc)? };
                        require(n <= 11)?;
                        bits.read(n)?;
                    }
                    if last > 0 {
                        // Interleaved sequential scans never need refinement.
                        let mut unused = 0;
                        let flags = if self.progressive {
                            &mut p.nonzero[mcu]
                        } else {
                            &mut unused
                        };
                        check_ac(
                            &mut bits,
                            ac,
                            first.max(1),
                            last,
                            high > 0,
                            flags,
                            &mut skip,
                        )?;
                        require(self.progressive || skip == 0)?;
                    }
                }
            }
        }
        bits.align()?;
        require(skip == 0 && bits.rest.is_empty())
    }
}

fn check_ac(
    bits: &mut Bits<'_>,
    table: &[u8],
    mut k: usize,
    last: usize,
    refine: bool,
    flags: &mut u64,
    skip: &mut usize,
) -> Checked<()> {
    while k <= last && *skip == 0 {
        let symbol = bits.symbol(table)?;
        let (run, size) = (symbol >> 4, symbol & 15);
        if size == 0 && run != 15 {
            *skip = (1 << run) + bits.read(run)?;
            break;
        }
        require(size <= if refine { 1 } else { 10 })?;
        bits.read(size)?;
        let mut zeros = run;
        loop {
            require(k <= last)?;
            let mask = 1u64 << k;
            k += 1;
            if *flags & mask != 0 {
                bits.read(1)?;
            } else if zeros > 0 {
                zeros -= 1;
            } else {
                if size != 0 {
                    *flags |= mask;
                }
                break;
            }
        }
    }
    if *skip > 0 {
        *skip -= 1;
        if refine {
            for i in k..=last {
                if *flags & (1 << i) != 0 {
                    bits.read(1)?;
                }
            }
        }
    }
    Ok(())
}
