//! Fixed synthetic frame for the isolated transfer probe. No input image or heap.
#![no_std]

use core::sync::atomic::{AtomicU8, Ordering::Relaxed};

const WIDTH: usize = 431;
const HEIGHT: usize = 574;
const LEN: usize = WIDTH * HEIGHT * 4;
static PIXELS: [AtomicU8; LEN] = [const { AtomicU8::new(0) }; LEN];
static LIVE: AtomicU8 = AtomicU8::new(0);

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    core::arch::wasm32::unreachable()
}

// Single synchronous caller, unshared memory. Publish only after the last pixel.
#[no_mangle]
pub extern "C" fn generate(generation: u32) -> usize {
    if !matches!(generation, 1 | 2) || LIVE.load(Relaxed) != 0 {
        return 0;
    }
    let g = generation as usize;
    for (i, pixel) in PIXELS.chunks_exact(4).enumerate() {
        let x = i % WIDTH;
        let y = i / WIDTH;
        pixel[0].store((x + 17 * g) as u8, Relaxed);
        pixel[1].store((y + 23 * g) as u8, Relaxed);
        pixel[2].store((3 * x + 5 * y + g) as u8, Relaxed);
        pixel[3].store(255, Relaxed);
    }
    LIVE.store(generation as u8, Relaxed);
    LEN
}

#[no_mangle]
pub extern "C" fn output(generation: u32) -> usize {
    if generation != 0 && generation == u32::from(LIVE.load(Relaxed)) {
        PIXELS.as_ptr() as usize
    } else {
        0
    }
}

#[no_mangle]
pub extern "C" fn invalidate() {
    LIVE.store(0, Relaxed);
    for byte in &PIXELS {
        byte.store(0, Relaxed);
    }
}
