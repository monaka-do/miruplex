// Private, pinned host diagnostic only. No Reader entry point.
#![forbid(unsafe_code)]
use std::io::{self, Write};

#[allow(dead_code)]
#[path = "a28_raster_probe.rs"]
mod host;

// Reuse the exact scan checker with the pinned source pixel count in this
// standalone crate only. This does not turn the production D11 into a pass.
const PIXELS: usize = 1500 * 2000;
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

fn verify_scan(data: &[u8]) -> usize {
    // Offsets are part of the pinned SOF0 + four DHT + single SOS contract.
    assert_eq!(data.len(), 369711);
    assert_eq!(&data[1648..1652], &[255, 192, 0, 17]);
    let mut frame = entropy::Frame::default();
    frame.start(&data[1652..1667], false).unwrap();
    for (start, end) in [(1667, 1697), (1697, 1770), (1770, 1799), (1799, 1844)] {
        assert_eq!(&data[start..start + 2], &[255, 196]);
        frame.tables(&data[start + 4..end]).unwrap();
    }
    // Like media::jpeg, separate the end of this scan from the end of the
    // part. The fixed frame has no restart interval. Return the verified first EOI boundary.
    let end = 1948
        + data[1948..]
            .windows(2)
            .position(|p| p[0] == 255 && p[1] != 0)
            .unwrap();
    assert_eq!(&data[end..end + 2], &[255, 217]);
    frame.scan(&data[1938..1948], &data[1948..end]).unwrap();
    assert!(frame.complete());
    assert_eq!(end + 2, 368020);
    end + 2
}

// Count the completed PNG without storing or forwarding an oversized file.
#[derive(Default)]
struct Count(usize);
impl Write for Count {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.0 = self
            .0
            .checked_add(buf.len())
            .ok_or(io::ErrorKind::InvalidData)?;
        Ok(buf.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let (w, h) = match mode.as_str() {
        "A" => (750, 1000),
        "B" => (431, 574),
        _ => std::process::exit(2),
    };
    let bytes = host::DATA;
    let end = verify_scan(bytes);
    // Keep the original full-part rejection. Only the explicitly pinned
    // primary experiment may give a bounded first frame to the decoder.
    if std::env::args().nth(2).as_deref() != Some("--primary") {
        std::process::exit(3);
    }
    let bytes = &bytes[..end];
    let rgb = {
        let mut d = jpeg_decoder::Decoder::new(bytes);
        d.set_max_decoding_buffer_size(750 * 1000 * 3);
        d.read_info().unwrap();
        let info = d.info().unwrap();
        assert_eq!((info.width, info.height), (1500, 2000));
        assert_eq!(
            info.coding_process,
            jpeg_decoder::CodingProcess::DctSequential
        );
        assert_eq!(info.pixel_format, jpeg_decoder::PixelFormat::RGB24);
        assert_eq!(d.scale(750, 1000).unwrap(), (750, 1000));
        d.decode().unwrap()
    };
    assert_eq!(rgb.len(), 750 * 1000 * 3);
    let surface = if mode == "B" {
        let out = host::fit(&rgb, 750, 1000, w, h);
        drop(rgb);
        out
    } else {
        rgb
    };
    assert_eq!(surface.len(), w * h * 3);
    let mut rgba = Vec::with_capacity(w * h * 4);
    for p in surface.chunks_exact(3) {
        rgba.extend_from_slice(p);
        rgba.push(255);
    }
    drop(surface);
    let mut count = Count::default();
    let mut enc = png::Encoder::new(&mut count, w as u32, h as u32);
    enc.set_color(png::ColorType::Rgba);
    enc.set_depth(png::BitDepth::Eight);
    let mut writer = enc.write_header().unwrap();
    writer.write_image_data(&rgba).unwrap();
    writer.finish().unwrap();
    assert!(count.0 > 0);
    let mut out = io::stdout().lock();
    out.write_all(&(count.0 as u64).to_le_bytes()).unwrap();
    out.write_all(&rgba).unwrap();
    out.flush().unwrap();
}
