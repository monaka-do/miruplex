// Standalone prototype. Never linked into the presentation viewer.
#![deny(unsafe_code)]
macro_rules! profile_scope {
    ($name:ident) => {};
}
#[allow(dead_code)]
mod error;
mod opc;
#[allow(dead_code)]
mod package;
mod reader;
#[cfg(test)]
mod unit;
use std::{
    cell::RefCell,
    io::{self, Write},
};

// Bound JSON bytes during serialization, before copying an answer to the Worker.
struct Response<'a>(&'a mut Vec<u8>);

impl Write for Response<'_> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if bytes.len() > (4 << 20) - self.0.len() {
            return Err(io::ErrorKind::WriteZero.into());
        }
        self.0.extend_from_slice(bytes);
        Ok(bytes.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

thread_local! { static BUFFER: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) }; }

// One file per dedicated Worker. The caller copies input before parse,
// then reads the output without calling allocate again.
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn allocate(size: usize) -> *mut u8 {
    BUFFER.with_borrow_mut(|buffer| {
        if !(1..=8 * 1024 * 1024).contains(&size) || !buffer.is_empty() {
            return std::ptr::null_mut();
        }
        buffer.resize(size, 0);
        buffer.as_mut_ptr()
    })
}

#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn parse_docx() -> usize {
    BUFFER.with_borrow_mut(|buffer| {
        let reply = reader::read(std::mem::take(buffer))
            .unwrap_or_else(|error| serde_json::json!({"error":error.code()}));
        if serde_json::to_writer(Response(buffer), &reply).is_err() {
            buffer.clear();
            buffer.extend_from_slice(br#"{"error":"LimitExceeded"}"#);
        }
        buffer.len()
    })
}

#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn output() -> *const u8 {
    BUFFER.with_borrow(|buffer| buffer.as_ptr())
}
