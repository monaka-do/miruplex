#![deny(unsafe_code)]
mod error;
// The normal build has no profiling imports or timing instructions.
#[cfg(all(feature = "profile-stages", target_arch = "wasm32"))]
#[macro_use]
mod profile;

#[cfg(not(all(feature = "profile-stages", target_arch = "wasm32")))]
macro_rules! profile_scope {
    ($name:ident) => {};
}

mod drawing;
#[cfg(any(test, feature = "ooxml-prototype"))]
pub mod ooxml;
mod opc;
mod package;
mod pptx;
mod session;
use serde_json::{json, Value};
use std::cell::RefCell;

#[derive(Default)]
struct State {
    input: Vec<u8>,
    session: session::Session,
    output: Vec<u8>,
}
thread_local! {static STATE:RefCell<State>=RefCell::new(State::default());}

// Single Worker ABI. JS may only write the newly allocated slice before open.
// Output is read synchronously and copied before any further mutation.
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn miruplex_probe(value: u32) -> u32 {
    value.wrapping_add(1)
}

#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn input_buffer(len: usize) -> *mut u8 {
    STATE.with_borrow_mut(|s| {
        *s = State::default();
        if len == 0 || len > package::INPUT || s.input.try_reserve_exact(len).is_err() {
            return std::ptr::null_mut();
        }
        s.input.resize(len, 0);
        s.input.as_mut_ptr()
    })
}
fn reply(f: impl FnOnce(&mut State) -> package::Result<Value>) -> usize {
    STATE.with_borrow_mut(|s| {
        let result = f(s).unwrap_or_else(|error| json!({"error":error.code()}));
        profile_scope!(json_encode);
        s.output = result.to_string().into_bytes();
        s.output.len()
    })
}
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn open_deck() -> usize {
    resume_deck(0)
}

// Query the installed reader without changing the open/resume JSON ABI.
// 0 means no document, 1 a presentation. See the Worker protocol.
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn document_kind() -> u32 {
    STATE.with_borrow(|s| s.session.kind())
}

// Reopening the same document must not replenish its ZIP expansion allowance.
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn expanded_bytes() -> u32 {
    STATE.with_borrow(|s| s.session.expanded_bytes())
}

#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn resume_deck(prior: u32) -> usize {
    reply(|s| s.session.open(std::mem::take(&mut s.input), prior))
}
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn inspect_slide(index: usize) -> usize {
    reply(|s| s.session.render(session::RenderTarget::Slide(index)))
}
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn output_buffer() -> *const u8 {
    STATE.with_borrow(|s| s.output.as_ptr())
}

// Same synchronous copy contract as output_buffer. Zero signals failure.
#[allow(unsafe_code)]
#[no_mangle]
pub extern "C" fn image_bytes(id: usize) -> usize {
    STATE.with_borrow_mut(|s| {
        s.output = s.session.resource(id).unwrap_or_default();
        s.output.len()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use error::PreviewError::*;

    #[test]
    fn worker_error_responses_keep_their_public_codes() {
        for (error, code) in [
            (LimitExceeded, "LimitExceeded"),
            (BrokenRequiredPart, "BrokenRequiredPart"),
            (InvalidPackage, "InvalidPackage"),
            (UnsupportedDrawing, "UnsupportedDrawing"),
            (UnsupportedDocument, "UnsupportedDocument"),
            (EmptyPresentation, "EmptyPresentation"),
            (InvalidSlideIndex, "InvalidSlideIndex"),
            (ExternalResource, "ExternalResource"),
            (NoDocument, "NoDocument"),
        ] {
            let len = reply(|_| Err(error));
            STATE.with_borrow(|s| {
                assert_eq!(len, s.output.len());
                assert_eq!(
                    serde_json::from_slice::<Value>(&s.output).unwrap(),
                    json!({"error": code})
                );
            });
        }
    }
}
