//! Separate synthetic PPTX cdylib only. Not a Cargo auto-discovered example.
//! The dedicated Worker owns this instance. No caller pointers cross the ABI.
#![crate_type = "cdylib"]
#![deny(unsafe_op_in_unsafe_fn)]
mod response;

use rebuild_xml::package::office::{self, Book, MAX_INPUT};
use std::cell::{Cell, RefCell};

struct Document {
    book: Book,
    compatible: bool,
    last: u64,
}

enum State {
    Empty,
    Input(Vec<u8>),
    Ready(Document),
    // A read failure carries a terminal diagnostic without a live document.
    Output(Option<Document>, String, u32, u64),
    Failed,
    Closed,
}

thread_local! {
    static READS: Cell<u32> = const { Cell::new(0) };
    static BUILDS: Cell<u32> = const { Cell::new(0) };
    static SESSION: RefCell<State> = const { RefCell::new(State::Empty) };
}

// SAFETY: value-only observations for this instance. No user data.
#[unsafe(no_mangle)]
pub extern "C" fn s1_reads() -> u32 {
    READS.with(Cell::get)
}

#[unsafe(no_mangle)]
pub extern "C" fn s1_builds() -> u32 {
    BUILDS.with(Cell::get)
}

// SAFETY: s1_* symbols belong only to the dedicated module. The Worker writes
// exactly len bytes before open and never retains a view across WASM calls.
#[unsafe(no_mangle)]
pub extern "C" fn s1_input(len: u32) -> *mut u8 {
    SESSION.with_borrow_mut(|state| {
        let mut bytes = Vec::new();
        let n = len as usize;
        if !matches!(state, State::Empty) || n == 0 || n > MAX_INPUT
            || bytes.try_reserve_exact(n).is_err()
        {
            *state = State::Failed;
            return std::ptr::null_mut();
        }
        bytes.resize(n, 0);
        let ptr = bytes.as_mut_ptr();
        *state = State::Input(bytes);
        ptr
    })
}

// SAFETY: scalar mode only. 0 = Ready, positive = diagnostic length, -1 = fatal.
#[unsafe(no_mangle)]
pub extern "C" fn s1_open(mode: u32) -> i32 {
    SESSION.with_borrow_mut(|state| {
        let State::Input(bytes) = std::mem::replace(state, State::Failed) else {
            return -1;
        };
        let read = match mode {
            0 => office::read_display,
            1 => office::read_pptx_compatible,
            _ => return -1,
        };
        READS.with(|n| n.set(n.get() + 1));
        match read(&bytes) {
            Ok(book) => {
                BUILDS.with(|n| n.set(n.get() + 1));
                *state = State::Ready(Document { book, compatible: mode == 1, last: 0 });
                0
            }
            Err(error) => {
                let (value, loaded) = response::rejected(error);
                let source = response::bounded(value);
                let size = source.len();
                *state = State::Output(None, source, loaded, 0);
                size as i32
            }
        }
    })
}

// SAFETY: one instance per generation. The immutable output lease is keyed
// by the monotone request number, including for repeated page positions.
#[unsafe(no_mangle)]
pub extern "C" fn s1_render(id: u64, position: u32, fragment: u32) -> u32 {
    SESSION.with_borrow_mut(|state| {
        let State::Ready(mut doc) = std::mem::replace(state, State::Failed) else {
            return 0;
        };
        if id <= doc.last || id >= (1_u64 << 53) || position == 0 || fragment != 1 {
            return 0;
        }
        doc.last = id;
        let page = doc.book.section(position);
        let (value, loaded) = if doc.compatible {
            response::pptx_section(page)
        } else {
            (page, 1)
        };
        let source = response::bounded(value);
        let size = source.len();
        *state = State::Output(Some(doc), source, loaded, id);
        size as u32
    })
}

// SAFETY: read-only metadata, -1 outside Output.
#[unsafe(no_mangle)]
pub extern "C" fn s1_loaded() -> i32 {
    SESSION.with_borrow(|state| match state {
        State::Output(_, _, loaded, _) => *loaded as i32,
        _ => -1,
    })
}

// SAFETY: view valid only for the synchronous read of the returned length.
#[unsafe(no_mangle)]
pub extern "C" fn s1_output() -> *const u8 {
    SESSION.with_borrow(|state| match state {
        State::Output(_, s, _, _) => s.as_ptr(),
        _ => std::ptr::null(),
    })
}

// SAFETY: no memory address supplied by the caller. A stale release poisons
// the session, never authorizing another render.
#[unsafe(no_mangle)]
pub extern "C" fn s1_release(id: u64) -> u32 {
    SESSION.with_borrow_mut(|state| {
        let State::Output(doc, _, _, owner) = std::mem::replace(state, State::Failed) else {
            return 0;
        };
        if id != owner {
            return 0;
        }
        *state = doc.map_or(State::Closed, State::Ready);
        1
    })
}

// SAFETY: terminal discard, including an outstanding output.
#[unsafe(no_mangle)]
pub extern "C" fn s1_close() {
    SESSION.with_borrow_mut(|state| *state = State::Closed);
}
