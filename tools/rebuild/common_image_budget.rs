//! Synthetic arithmetic only. No input, codec, document, image or pixel allocation.
//! The source fingerprint pins the cases, literal oracles and result codes together.
use std::io::{self, Write};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Gate {
    Width, Height, Single, Document, Screen, Count, Part, Input, Png,
    Overflow, Conflict, Format, Reserve, Cancel,
}
use Gate::*;
type Check<T> = Result<T, Gate>;

fn charge(gate: Gate, old: u64, amount: u64) -> Check<u64> {
    let limit = match gate {
        Width | Height => 4096,
        Single | Screen => 1 << 20,
        Document => 4 << 20,
        Count => 32,
        Part | Input | Png => 512 << 10,
        _ => return Err(gate),
    };
    let total = old.checked_add(amount).ok_or(Overflow)?;
    if total > limit { Err(gate) } else { Ok(total) }
}

fn product(x: u64, y: u64) -> Check<u64> {
    x.checked_mul(y).ok_or(Overflow)
}

fn pixels([w, h]: [u64; 2]) -> Check<u64> {
    if w == 0 { return Err(Width); }
    if h == 0 { return Err(Height); }
    charge(Width, 0, w)?;
    charge(Height, 0, h)?;
    charge(Single, 0, product(w, h)?)
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Source {
    primary: [u64; 2],
    aux: Option<[u64; 2]>,
    bytes: u64, // whole part, not per embedded image
}
const PAIR: Source = Source { primary: [8, 8], aux: Some([8, 8]), bytes: 100 };

#[derive(Clone, Copy, Default, PartialEq, Eq)]
struct Page {
    placements: u64,
    pixels: u64,
    input: u64,
    png: u64,
}

#[derive(Clone, Copy, Default, PartialEq, Eq)]
struct Book {
    // Only two synthetic identities; these are not proposed document limits.
    parts: [Option<Source>; 2],
    original: u64,
    page: Page,
}

impl Book {
    // Transactional check before the simulated target allocation. png is
    // declared accounting data, never a result of encoding in this probe.
    fn place(&mut self, id: usize, src: Source, output: [u64; 2], png: u64) -> Check<()> {
        let mut next = *self;
        match next.parts.get(id).ok_or(Conflict)? {
            Some(old) if *old != src => return Err(Conflict),
            Some(_) => (),
            None => {
                charge(Part, 0, src.bytes)?;
                next.original = charge(Document, next.original, pixels(src.primary)?)?;
                if let Some(aux) = src.aux {
                    next.original = charge(Document, next.original, pixels(aux)?)?;
                }
                next.parts[id] = Some(src);
            }
        }
        let p = &mut next.page;
        p.placements = charge(Count, p.placements, 1)?;
        p.pixels = charge(Screen, p.pixels, pixels(output)?)?;
        p.input = charge(Input, p.input, src.bytes)?;
        p.png = charge(Png, p.png, png)?;
        *self = next;
        Ok(())
    }
}

type Contract = [u64; 12];
// id, generation, placement, original w/h, output w/h, RGBA8, opaque,
// sRGB primaries, sRGB transfer, bytes. Code 1 in each descriptor field.
fn contract(id: u64, generation: u64, src: Source, output: [u64; 2], format: u64) -> Check<Contract> {
    if format != 1 { return Err(Format); }
    let length = product(pixels(output)?, 4)?;
    Ok([id, generation, 1, src.primary[0], src.primary[1], output[0], output[1],
        format, 1, 1, 1, length])
}

// Logical reservations only. A failed second reservation or cancellation
// rolls back the first. Never infer actual allocator or browser peaks here.
#[derive(Default)]
struct Probe {
    cases: u32,
    rejects: u32,
    recoveries: u32,
    live: u64,
    targets: u32,
}
impl Probe {
    fn transaction(&mut self, preflight: Check<()>, capacity: u64, cancel: bool) -> Check<()> {
        let before = self.live;
        let result = (|| {
            preflight?;
            for _ in 0..2 {
                let next = self.live.checked_add(989_576).ok_or(Overflow)?;
                if next > capacity { return Err(Reserve); }
                self.live = next;
                if cancel { return Err(Cancel); }
            }
            self.targets += 1;
            Ok(())
        })();
        self.live = before;
        result
    }

    fn case(&mut self, check: Check<()>, expected: Check<()>) {
        self.trial(check, 1_979_152, false, expected);
    }
    fn trial(&mut self, check: Check<()>, capacity: u64, cancel: bool, expected: Check<()>) {
        let old = self.targets;
        let got = self.transaction(check, capacity, cancel);
        assert!(got == expected && self.live == 0);
        self.cases += 1;
        if got.is_err() {
            assert!(self.targets == old);
            self.rejects += 1;
            let recovery = Book::default().place(0, PAIR, [8, 8], 10);
            assert!(self.transaction(recovery, 1_979_152, false).is_ok());
            self.recoveries += 1;
        }
        assert!(self.targets == old + 1 && self.live == 0);
    }
}

fn run() -> io::Result<()> {
    let mut probe = Probe::default();
    // 01..27: counter-only neighbours in row order, including totals not
    // necessarily expressible with a single rectangular image.
    for (gate, at) in [
        (Width, 4096), (Height, 4096), (Single, 1_048_576), (Screen, 1_048_576),
        (Document, 4_194_304), (Count, 32), (Part, 524_288), (Input, 524_288),
        (Png, 524_288),
    ] {
        for n in [at - 1, at, at + 1] {
            let got = charge(gate, 0, n);
            if n <= at { assert!(got == Ok(n)); }
            probe.case(got.map(|_| ()), if n > at { Err(gate) } else { Ok(()) });
        }
    }
    // 28..32: overflow, unsupported high precision, second reservation, interruption.
    probe.case(product(1 << 63, 2).map(|_| ()), Err(Overflow));
    probe.case(charge(Screen, 1, u64::MAX).map(|_| ()), Err(Overflow));
    probe.case(contract(2, 1, PAIR, [8, 8], 2).map(|_| ()), Err(Format));
    probe.trial(Ok(()), 1_979_151, false, Err(Reserve));
    probe.trial(Ok(()), 1_979_152, true, Err(Cancel));

    // 33: two placements of one part, another part, reuse on a new page.
    let mut book = Book::default();
    let placed = (|| {
        book.place(0, PAIR, [8, 8], 10)?;
        book.place(0, PAIR, [8, 8], 10)?;
        assert!(book.original == 128);
        assert!(book.page == Page { placements: 2, pixels: 128, input: 200, png: 20 });
        book.place(1, PAIR, [8, 8], 10)?;
        assert!(book.original == 256);
        book.page = Page::default();
        book.place(1, PAIR, [8, 8], 10)?;
        assert!(book.original == 256);
        assert!(book.page == Page { placements: 1, pixels: 64, input: 100, png: 10 });
        Ok(())
    })();
    probe.case(placed, Ok(()));
    // 34..40: each failure must preserve the exact previous accounting.
    for (gate, src, output, png, repetitions) in [
        (Conflict, Source { bytes: 99, ..PAIR }, [8, 8], 10, 0),
        (Input, Source { bytes: 262_145, ..PAIR }, [8, 8], 10, 1),
        (Png, PAIR, [8, 8], 262_145, 1),
        (Screen, Source { primary: [1024, 513], ..PAIR }, [1024, 513], 10, 1),
        (Count, PAIR, [8, 8], 10, 32),
        (Single, Source { aux: Some([1024, 1025]), ..PAIR }, [8, 8], 10, 0),
        (Part, Source { bytes: 524_289, ..PAIR }, [8, 8], 10, 0),
    ] {
        let mut b = if gate == Conflict { book } else { Book::default() };
        for _ in 0..repetitions { assert!(b.place(0, src, output, png).is_ok()); }
        let before = b;
        probe.case(b.place(0, src, output, png), Err(gate));
        assert!(b == before);
    }

    // 41..43: independent descriptors. Each generation is a fresh request.
    // No compressed lengths are assumed for either companion experiment.
    let surface = Source { primary: [431, 574], aux: None, bytes: 0 };
    let mut descriptors = [[0; 12]; 3];
    let mut original = [0; 3];
    for (i, (id, generation, src, length, doc)) in [
        (1, 1, surface, 989_576, 247_394),
        (1, 2, surface, 989_576, 247_394),
        (2, 1, PAIR, 256, 128),
    ].into_iter().enumerate() {
        let result = (|| {
            let mut n = charge(Document, 0, pixels(src.primary)?)?;
            if let Some(aux) = src.aux { n = charge(Document, n, pixels(aux)?)?; }
            original[i] = n;
            Ok(())
        })();
        probe.case(result, Ok(()));
        let Ok(d) = contract(id, generation, src, src.primary, 1) else { panic!() };
        assert!(d[11] == length && original[i] == doc);
        descriptors[i] = d;
    }

    // 44: synthetic phase ledger (bytes). Columns: primary scan, auxiliary
    // scan, intermediate RGB, interpolated RGB, converted RGBA, retained
    // output, dedicated transfer copy. Rows denote live sets, not totals.
    // The conversion target becomes retained output without a second copy.
    // Toy scan is one u64 for a single 8x8 component block; no estimate of
    // section 5's decoder. Interpolation is hypothetical accounting only.
    let scan = product(1, 8).ok();
    let rgb = product(64, 3).ok();
    let small = descriptors[2][11];
    assert!(scan == Some(8) && rgb == Some(192));
    let (Some(s), Some(r)) = (scan, rgb) else { panic!() };
    let big = descriptors[0][11];
    let rows = [
        [s,0,0,0,0,0,0], [0,s,0,0,0,0,0], [0,0,r,0,0,0,0],
        [0,0,r,r,0,0,0], [0,0,0,r,small,0,0], [0,0,0,0,0,small,0],
        [0,0,0,0,0,0,0], [0,0,0,0,big,0,0], [0,0,0,0,0,big,big],
        [0,0,0,0,0,0,big], [0,0,0,0,0,0,0],
    ];
    let mut totals = [0u64; 11];
    for (total, row) in totals.iter_mut().zip(rows) {
        *total = row.into_iter().try_fold(0u64, u64::checked_add).expect("total");
    }
    assert!(totals == [8,8,192,384,448,256,0,989576,1979152,989576,0]);
    probe.case(Ok(()), Ok(()));
    assert!((probe.cases, probe.rejects, probe.recoveries, probe.live) == (44, 21, 21, 0));

    let mut bytes = [0u8; 4096];
    let mut out = io::Cursor::new(&mut bytes[..]);
    writeln!(out, "{{\"cases\":{},\"rejects\":{},\"recoveries\":{},\"live\":{},\"contracts\":{:?},\"doc_pixels\":[{},{}],\"transfer_peak\":{},\"phases\":{:?}}}",
        probe.cases, probe.rejects, probe.recoveries, probe.live, descriptors,
        original[0], original[2], totals[8], totals)?;
    let len = out.position() as usize;
    let mut stdout = io::stdout().lock();
    stdout.write_all(&bytes[..len])?;
    stdout.flush()
}

fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    if !matches!(std::panic::catch_unwind(run), Ok(Ok(()))) { std::process::exit(1); }
}
