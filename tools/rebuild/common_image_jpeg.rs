//! R03/R04 fixed structural controls only. No XMP, ICC, MPF conformance or HDR claim.
//! No input channel. The two-image control declares the first image as the
//! display candidate by construction, not by interpreting metadata.
#![forbid(unsafe_code)]
use std::io::Write;

const PIXELS: usize = 1 << 20;
type Checked<T> = Result<T, ()>;
const INVALID: () = ();
fn require(ok: bool) -> Checked<()> {
    ok.then_some(()).ok_or(())
}
fn consume<'a>(data: &mut &'a [u8], size: usize) -> Checked<&'a [u8]> {
    let (head, tail) = data.split_at_checked(size).ok_or(())?;
    *data = tail;
    Ok(head)
}
#[path = "../../src/rebuild/src/package/office/media/entropy.rs"]
mod entropy;

// media.rs::grey, T.81 F.1. DC=0 or +8, EOB, then all-one fill bits.
fn block(v: &mut Vec<u8>, aux: bool) {
    v.extend([255, 219, 0, 67, 0]);
    v.extend([1; 64]);
    v.extend([255, 192, 0, 11, 8, 0, 8, 0, 8, 1, 1, 17, 0, 255, 196, 0, 38]);
    for tag in [0, 16] {
        v.extend([tag, 1]);
        v.extend([0; 15]);
        v.push(if aux && tag == 0 { 4 } else { 0 });
    }
    v.extend([255, 218, 0, 8, 1, 1, 0, 0, 63, 0]);
    v.extend([if aux { 0x43 } else { 0x3f }, 255, 217]);
}

fn fixture(pair: bool) -> Vec<u8> {
    let mut v = Vec::with_capacity(365);
    v.extend([255, 216]);
    if pair {
        // Local big-endian two-entry MP Index layout. No external references.
        v.extend([255, 226, 0, 88]);
        v.extend_from_slice(b"MPF\0MM\0*");
        v.extend([0, 0, 0, 8, 0, 3]);
        for (tag, kind, count, value) in [
            (0xb000u16, 7u16, 4u32, 0x30313030u32),
            (0xb001, 4, 1, 2),
            (0xb002, 7, 32, 50),
        ] {
            v.extend(tag.to_be_bytes());
            v.extend(kind.to_be_bytes());
            v.extend(count.to_be_bytes());
            v.extend(value.to_be_bytes());
        }
        v.extend([0; 4]);
        for word in [0x20030000u32, 227, 0, 0, 0, 137, 217, 0] {
            v.extend(word.to_be_bytes());
        }
    }
    block(&mut v, false);
    if pair {
        v.extend([255, 216]);
        block(&mut v, true);
    }
    assert_eq!(v.len(), if pair { 364 } else { 137 });
    v
}

#[repr(u8)]
#[derive(Clone, Copy, PartialEq, Eq)]
enum Stop {
    Shape = 1, Scan, Range, Overlap, Auxiliary, Trailing, Budget, Decode, Layout,
}
type Verdict<T> = Result<T, Stop>;

// Check exactly the local fixture bounds, not an arbitrary MPF parser.
fn split(b: &[u8]) -> Verdict<(&[u8], Option<&[u8]>)> {
    if !b.starts_with(&[255, 216]) {
        return Err(Stop::Layout);
    }
    if b[2..].starts_with(&[255, 219]) {
        return Ok((b, None));
    }
    if b.len() < 92 || !b[2..].starts_with(b"\xff\xe2\0XMPF\0MM\0*")
        || b[14..20] != [0, 0, 0, 8, 0, 3]
    {
        return Err(Stop::Layout);
    }
    let word = |i: usize| u32::from_be_bytes(b[i..i + 4].try_into().unwrap()) as usize;
    if [word(20),word(24),word(28),word(32),word(36),word(40),word(44),word(48),
        word(52),word(56),word(60),word(68),word(72),word(76),word(88)]
        != [0xb0000007,4,0x30313030,0xb0010004,1,2,0xb0020007,32,50,0,0x20030000,0,0,0,0]
    {
        return Err(Stop::Layout);
    }
    let end = word(64);
    let next = 10usize.checked_add(word(84)).ok_or(Stop::Range)?;
    let last = next.checked_add(word(80)).ok_or(Stop::Range)?;
    if end < 92 || end > b.len() || last > b.len() {
        return Err(Stop::Range);
    }
    if next < end {
        return Err(Stop::Overlap);
    }
    if next != end || last != b.len() {
        return Err(Stop::Trailing);
    }
    Ok((&b[..end], Some(&b[next..last])))
}

fn body(b: &[u8], indexed: bool) -> Verdict<&[u8]> {
    let d = b.get(if indexed { 92.. } else { 2.. }).ok_or(Stop::Shape)?;
    if !b.starts_with(&[255, 216]) || d.len() < 135
        || d[..5] != [255,219,0,67,0] || d[5..69] != [1;64]
        || d[69..82] != [255,192,0,11,8,0,8,0,8,1,1,17,0]
        || d[82..86] != [255,196,0,38]
        || d[122..132] != [255,218,0,8,1,1,0,0,63,0]
        || !d.ends_with(&[255,217])
    {
        return Err(Stop::Shape);
    }
    Ok(d)
}

struct Decoded {
    samples: Vec<u8>,
    width: usize,
    height: usize,
}

fn decode(b: &[u8], d: &[u8], aux: bool) -> Verdict<Decoded> {
    let stop = if aux { Stop::Auxiliary } else { Stop::Scan };
    {
        let mut f = entropy::Frame::default();
        f.start(&d[73..82], false).map_err(|_| stop)?;
        f.tables(&d[86..122]).map_err(|_| stop)?;
        f.scan(&d[126..132], &d[132..d.len() - 2]).map_err(|_| stop)?;
        if !f.complete() { return Err(stop); }
    }
    let mut decoder = jpeg_decoder::Decoder::new(b);
    decoder.set_max_decoding_buffer_size(64);
    let samples = decoder.decode().map_err(|_| Stop::Decode)?;
    let info = decoder.info().ok_or(Stop::Decode)?;
    let width = usize::from(info.width);
    let height = usize::from(info.height);
    if info.pixel_format != jpeg_decoder::PixelFormat::L8
        || width.checked_mul(height) != Some(samples.len()) || samples.len() != 64
    {
        return Err(Stop::Decode);
    }
    Ok(Decoded { samples, width, height })
}

type Contract = [usize; 12];
// These five tags are declarations of this synthetic placement only.
const IMAGE_ID: usize = 2;
const GENERATION: usize = 1;
const PLACEMENT: usize = 1;
const COLOR_SRGB: usize = 1;
const TRANSFER_SRGB: usize = 1;

fn inspect(b: &[u8], available: usize, held: &mut usize) -> Verdict<([u8; 256], Contract)> {
    if b.len() > 512 << 10 { return Err(Stop::Budget); }
    let (main, second) = split(b)?;
    let md = body(main, second.is_some())?;
    let ad = second.map(|bytes| body(bytes, false)).transpose()?;
    let pixels = if second.is_some() { 128 } else { 64 };
    if pixels > available { return Err(Stop::Budget); }
    assert_eq!(*held, 0);
    *held = pixels;
    let result = (|| {
        // Complete the auxiliary before producing any main output.
        if let (Some(bytes), Some(d)) = (second, ad) {
            let aux = decode(bytes, d, true)?;
            if (aux.width, aux.height) != (8, 8) || aux.samples != [129; 64] {
                return Err(Stop::Decode);
            }
        }
        let raw = decode(main, md, false)?;
        // SOF0 dimensions from the checked segment, distinct from decoder output.
        let source_h = usize::from(u16::from_be_bytes([md[74], md[75]]));
        let source_w = usize::from(u16::from_be_bytes([md[76], md[77]]));
        if (source_w, source_h) != (raw.width, raw.height) { return Err(Stop::Decode); }
        let mut rgba = [255; 256];
        for (v, p) in raw.samples.iter().zip(rgba.chunks_exact_mut(4)) {
            p[..3].fill(*v);
        }
        let rgba8 = rgba.len() == raw.samples.len() * 4;
        let opaque = rgba.chunks_exact(4).all(|p| p[3] == 255);
        let contract = [
            IMAGE_ID, GENERATION, PLACEMENT, source_w, source_h, raw.width, raw.height,
            rgba8 as usize, opaque as usize, COLOR_SRGB, TRANSFER_SRGB, rgba.len(),
        ];
        Ok((rgba, contract))
    })();
    *held = 0;
    result
}

// Independent fixture expectation: one 8x8 block, no scaling, four bytes per pixel.
fn matches_fixture(c: Contract) -> bool {
    c == [2, 1, 1, 8, 8, 8, 8, 1, 1, 1, 1, 8 * 8 * 4]
}

fn normal(b: &[u8], held: &mut usize) -> Contract {
    let (rgba, contract) = inspect(b, 128, held).unwrap_or_else(|_| panic!());
    // Inverse DCT of all zeros with level shift 128. No ICC conversion.
    assert!(rgba.chunks_exact(4).all(|p| p == [128, 128, 128, 255]));
    assert_eq!(*held, 0);
    assert!(matches_fixture(contract));
    contract
}

fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    assert_eq!(std::env::args_os().count(), 1);
    let mut held = 0;
    let mut observed = None;
    let mut fingerprints = [0u64; 9];
    let fingerprint = |b: &[u8]| b.iter().fold(0xcbf29ce484222325u64,
        |h, &v| (h ^ u64::from(v)).wrapping_mul(0x100000001b3));
    for (i, expected) in [Stop::Shape, Stop::Scan, Stop::Range, Stop::Overlap,
        Stop::Auxiliary, Stop::Trailing, Stop::Budget].into_iter().enumerate()
    {
        let pair = i >= 2;
        let mut bytes = fixture(pair);
        fingerprints[pair as usize] = fingerprint(&bytes);
        let before = normal(&bytes, &mut held);
        assert_eq!(*observed.get_or_insert(before), before);
        let (pos, original, change) = match i {
            0 => (79, 8, 16),
            1 => (135, 255, 0),
            2 => (87, 217, 255),
            3 => (87, 217, 216),
            4 => (361, 0x43, 0x42),
            5 => (364, 0, 0),
            _ => (0, 255, 255),
        };
        if i == 1 || i == 5 {
            bytes.insert(pos, change);
        } else {
            assert_eq!(bytes[pos], original);
            bytes[pos] = change;
        }
        fingerprints[i+2] = fingerprint(&bytes);
        assert_eq!(fingerprints[i+2] == fingerprints[pair as usize], i == 6);
        let available = if i == 6 { 127 } else { 128 };
        assert!(matches!(inspect(&bytes, available, &mut held), Err(s) if s == expected));
        assert_eq!(held, 0);
        if i == 1 || i == 5 { bytes.remove(pos); } else { bytes[pos] = original; }
        assert_eq!(fingerprint(&bytes), fingerprints[pair as usize]);
        assert_eq!(normal(&bytes, &mut held), before);
    }
    let contract = observed.unwrap();
    for field in 0..contract.len() {
        let mut altered = contract;
        altered[field] ^= 1;
        assert!(!matches_fixture(altered));
    }
    // The contract's two sRGB tags are synthetic assumptions, not measurements.
    let json = format!("{{\"contracts\":[{:?}],\"synthetic\":1,\"xmp_run\":0,\"icc_run\":0,\"normal\":7,\"reject\":[1,2,3,4,5,6,7],\"recovered\":7,\"held\":{},\"fnv64\":{:?}}}\n", contract, held, fingerprints);
    assert!(json.len() <= 4096);
    std::io::stdout().write_all(json.as_bytes()).unwrap();
}
