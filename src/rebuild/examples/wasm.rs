//! 試験用・一回限りの Worker ABI。ポインターは JS が線形メモリの
//! オフセットとして使用する。Rust は外部ポインターを受け取らない。
#![deny(unsafe_op_in_unsafe_fn)]
use std::cell::RefCell;

use rebuild_xml::package::office::MAX_INPUT;
const OUTPUT_LIMIT: usize = 1 << 20;
enum State {
    Ready,
    Input(Vec<u8>),
    Output(String, u32),
    Finished,
}
thread_local! {
    static STATE: RefCell<State> = const { RefCell::new(State::Ready) };
}

// SAFETY: mp_ はこの単一モジュール専用の一意なエクスポート名。
// 呼出し元は次の呼出し前に len バイトだけ書き込む。
#[unsafe(no_mangle)]
pub extern "C" fn mp_input(len: u32) -> *mut u8 {
    allocate(len, 1 << 20)
}

// SAFETY: Same one-shot buffer as mp_input, sized for section rendering only.
#[unsafe(no_mangle)]
pub extern "C" fn mp_section_input(len: u32) -> *mut u8 {
    allocate(len, MAX_INPUT)
}

fn allocate(len: u32, limit: usize) -> *mut u8 {
    STATE.with_borrow_mut(|state| {
        let len = len as usize;
        if !matches!(state, State::Ready) || len == 0 || len > limit {
            return std::ptr::null_mut();
        }
        let mut bytes = Vec::new();
        if bytes.try_reserve_exact(len).is_err() {
            return std::ptr::null_mut();
        }
        bytes.resize(len, 0);
        let offset = bytes.as_mut_ptr();
        *state = State::Input(bytes);
        offset
    })
}

// SAFETY: 読込の単独測定用。バイトや部品名は外に出さない。描画とは排他。
#[unsafe(no_mangle)]
pub extern "C" fn mp_load() -> u32 {
    STATE.with_borrow_mut(|state| {
        let State::Input(bytes) = state else { return 0 };
        let accepted = rebuild_xml::package::load(bytes).is_ok();
        *state = State::Finished;
        if accepted {
            1
        } else {
            2
        }
    })
}

// SAFETY: mp_render は本モジュールのみが定義する。引数・外部参照なし。
#[unsafe(no_mangle)]
pub extern "C" fn mp_render() -> u32 {
    render(false)
}

// SAFETY: 独立した文書読込入口。外部ポインターを受け取らない。
#[unsafe(no_mangle)]
pub extern "C" fn mp_document() -> u32 {
    render(true)
}

// SAFETY: この要求の読込確定だけを通知する。描画失敗時も区別する。
#[unsafe(no_mangle)]
pub extern "C" fn mp_loaded() -> u32 {
    STATE.with_borrow(|s| match s {
        State::Output(_, status) => *status,
        _ => 0,
    })
}

fn render(document: bool) -> u32 {
    STATE.with_borrow_mut(|state| {
        let State::Input(bytes) = state else {
            return 0;
        };
        let (result, loaded) = if document {
            use rebuild_xml::{package,Fault};
            match package::load(bytes) {
                Ok(doc) => (rebuild_xml::bridge::render_loaded(&doc), true),
                Err(stop)=> {
                    let reason=match stop.error.kind {
                        Fault::Limit=>"limit", Fault::Invalid=>"invalid",Fault::Unsupported=>"unsupported",Fault::Forbidden=>"forbidden"
                    };
                    let stage=match stop.stage {
                        package::Stage::Zip|package::Stage::Opc=>"package",
                        package::Stage::Xml=>"xml",
                        package::Stage::Mce|package::Stage::Xsd|package::Stage::Structure=>"structure",
                    };
                    (Err(serde_json::json!({(stage):reason,"diagnostic":{"part":stop.error.part_id,"byte":stop.error.byte,"retryable":false}})),false)
                }
            }
        } else {
            (rebuild_xml::bridge::render_zip(bytes),false)
        };
        let result=result.unwrap_or_else(|stop|stop.to_string());
        if result.is_empty() || result.len() > OUTPUT_LIMIT {
            *state = State::Finished;
            return 0;
        }
        let len = result.len() as u32;
        *state = State::Output(result,u32::from(loaded));
        len
    })
}

// SAFETY: mp_output は本モジュールだけで宣言。生成後の状態は不変。
// JS は mp_render の返した長さだけ読み、Worker と一緒に破棄する。
#[unsafe(no_mangle)]
pub extern "C" fn mp_output() -> *const u8 {
    STATE.with_borrow(|state| match state {
        State::Output(s, _) => s.as_ptr(),
        _ => std::ptr::null(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn document_failure_is_terminal() {
        assert_eq!(mp_loaded(), 0);
        assert_eq!(mp_document(), 0);
        assert!(!mp_input(10).is_null());
        assert!(mp_document() > 0);
        assert_eq!(mp_loaded(), 0);
        assert_eq!(mp_document(), 0);
        assert_eq!(mp_render(), 0);
        assert!(mp_input(3).is_null());
    }

    #[test]
    fn one_shot() {
        assert!(mp_output().is_null());
        assert_eq!(mp_render(), 0);
        assert!(mp_input(0).is_null());
        assert!(mp_section_input(MAX_INPUT as u32 + 1).is_null());
        assert!(!mp_section_input(MAX_INPUT as u32).is_null());
        assert!(mp_input(1).is_null());
        assert!(mp_render() > 0);
        let result = mp_output();
        assert!(!result.is_null());
        assert_eq!(mp_render(), 0);
        assert!(mp_input(4).is_null());
        assert_eq!(mp_output(), result);
    }
}

// SAFETY: one-shot request with a scalar, one-based position. No caller pointers.
#[unsafe(no_mangle)]
pub extern "C" fn mp_section(position: u32) -> u32 {
    section(position, false)
}
// SAFETY: scalar input, isolated one-shot state as in mp_section.
#[unsafe(no_mangle)]
pub extern "C" fn mp_trial(position: u32) -> u32 {
    section(position, true)
}
fn section(position: u32, trial: bool) -> u32 {
    use rebuild_xml::package::{office, Stage};
    let read = if trial {
        office::read_trial
    } else {
        office::read
    };
    STATE.with_borrow_mut(|state| {
        let State::Input(bytes) = state else { return 0 };
        let (value, loaded) = match read(bytes) {
            Ok(doc) => (doc.section(position), if doc.is_trial() { 2 } else { 1 }),
            Err(e) => {
                let stage = match e.stage {
                    Stage::Zip | Stage::Opc => "package",
                    Stage::Xml => "xml",
                    _ => "structure",
                };
                (
                    serde_json::json!({(stage):format!("{:?}", e.error.kind).to_ascii_lowercase()}),
                    0,
                )
            }
        };
        let mut result = value.to_string();
        if result.len() > OUTPUT_LIMIT {
            result = serde_json::json!({"drawing":"limit"}).to_string();
        }
        let length = result.len() as u32;
        *state = State::Output(result, loaded);
        length
    })
}
