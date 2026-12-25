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
            use rebuild_xml::package;
            match package::load(bytes) {
                Ok(doc) => (rebuild_xml::bridge::render_loaded(&doc), true),
                Err(stop)=> {
                    let reason=stop.error.kind.code();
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
    fn a28_slide_rule_order() {
        use serde_json::json;
        let rules = [
            "P-MASTER-OVERRIDE-01/1.0",
            "P-NOTES-ORDER-01/1.0",
            "P-BAR-AXIS-01/1.0",
            "P-DUP-PPR-01/1.0",
            "P-BULLET-SIZE-01/1.0",
            "P-CHEVRON-INSET-01/1.0",
            "P-WEB-OFF-01/1.0",
            "P-JPG-MIME-01/1.0",
            "P-LINE-PROFILE-01/1.0",
            "P-PNG-STREAM-01/1.0",
        ];
        let section = |detail| pptx_section(json!({"kind":"pptx","compatibility":detail}));
        for mask in 1..(1 << rules.len()) {
            let list: Vec<_> = rules
                .iter()
                .enumerate()
                .filter_map(|(i, r)| (mask & (1 << i) != 0).then_some(*r))
                .collect();
            let mut detail = json!({"rule":list[0]});
            if list.len() > 1 {
                detail["additional"] = json!(list[1..]
                    .iter()
                    .map(|r| json!({"rule":r}))
                    .collect::<Vec<_>>());
            }
            let (s, status) = section(detail);
            assert_eq!(status, 3);
            assert_eq!(s["compatibility"], json!(list));
        }
        for bad in [
            json!({"rule":"unknown"}),
            json!({"rule":rules[2],"additional":[{"rule":rules[2]}]}),
            json!({"rule":rules[2],"additional":[{"rule":rules[1]}]}),
            json!({"rule":rules[0],"additional":[{"rule":rules[1],"additional":[{"rule":rules[2]}]}]}),
            json!({"rule":rules[1],"additional":[]}),
        ] {
            assert_eq!(section(bad).1, 0);
        }
    }

    #[test]
    fn pptx_warnings_require_explicit_opt_in() {
        let deck = std::fs::read(
            "../../tests/fixtures/office-testset/pptx-02_学習教材_図形矢印_4対3.pptx",
        )
        .unwrap();
        let open = |entry: extern "C" fn(u32) -> u32| {
            STATE.with_borrow_mut(|state| *state = State::Input(deck.clone()));
            assert!(entry(1) > 0);
            let value: serde_json::Value = STATE.with_borrow(|state| {
                let State::Output(json, _) = state else {
                    panic!()
                };
                serde_json::from_str(json).unwrap()
            });
            assert_eq!(entry(1), 0);
            (mp_loaded(), value)
        };
        let (strict, diagnostic) = open(mp_display);
        assert_eq!(strict, 0);
        assert_eq!(diagnostic["package"], "invalid");
        let (compatible, slide) = open(mp_compatible);
        assert_eq!(compatible, 3);
        assert_eq!(
            slide["compatibility"],
            serde_json::json!(["P-MASTER-OVERRIDE-01/1.0", "P-NOTES-ORDER-01/1.0"])
        );
        assert_eq!(slide["items"].as_array().unwrap().len(), 5);
        assert_eq!(open(mp_display), (strict, diagnostic));
    }

    #[test]
    fn pptx_opt_in_excludes_other_formats_before_projection() {
        use rebuild_xml::package::office;
        let word = std::fs::read(
            "../../tests/fixtures/office-testset/docx-04_申込書_罫線結合セル縦書き.docx",
        )
        .unwrap();
        assert!(office::read(&word).is_ok());
        assert!(office::read_pptx_compatible(&word).is_err());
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
    section(position, SectionMode::Strict)
}
// SAFETY: scalar input, isolated one-shot state as in mp_section.
#[unsafe(no_mangle)]
pub extern "C" fn mp_trial(position: u32) -> u32 {
    section(position, SectionMode::Trial)
}
// SAFETY: scalar position, same one-shot state as mp_section.
#[unsafe(no_mangle)]
pub extern "C" fn mp_display(position: u32) -> u32 {
    section(position, SectionMode::Display)
}
// SAFETY: same scalar and one-shot state. Only an explicit PPTX request uses this ABI.
#[unsafe(no_mangle)]
pub extern "C" fn mp_compatible(position: u32) -> u32 {
    section(position, SectionMode::PptxCompatible)
}

enum SectionMode {
    Strict,
    Trial,
    Display,
    PptxCompatible,
}

// Only fixed rule IDs cross the boundary. No offsets, notices or document data
// from the host-side diagnostic become part of the browser's warning.
fn pptx_section(mut value: serde_json::Value) -> (serde_json::Value, u32) {
    use serde_json::json;
    const MASTER: &str = "P-MASTER-OVERRIDE-01/1.0";
    const ORDER: &str = "P-NOTES-ORDER-01/1.0";
    if value.get("kind").is_none() {
        return (value, 0); // suppressed, invalid position or layout stop
    }
    if value["kind"] != "pptx" {
        return (json!({"structure":"unsupported"}), 0);
    }
    let Some(detail) = value.get("compatibility") else {
        return (value, 1);
    };
    const AXIS: &str = "P-BAR-AXIS-01/1.0";
    const PPR: &str = "P-DUP-PPR-01/1.0";
    const LINE: &str = "P-LINE-PROFILE-01/1.0";
    const INSET: &str = "P-CHEVRON-INSET-01/1.0";
    const BULLET: &str = "P-BULLET-SIZE-01/1.0";
    let rejected = || (json!({"structure":"unsupported"}), 0);
    let more = match detail.get("additional") {
        None => &[][..],
        Some(serde_json::Value::Array(a)) if (1..=9).contains(&a.len()) => a.as_slice(),
        _ => return rejected(),
    };
    let mut rules = Vec::new();
    let mut allowed = [
        MASTER,
        ORDER,
        AXIS,
        PPR,
        BULLET,
        INSET,
        "P-WEB-OFF-01/1.0",
        "P-JPG-MIME-01/1.0",
        LINE,
        "P-PNG-STREAM-01/1.0",
    ]
    .into_iter();
    for (i, event) in std::iter::once(detail).chain(more).enumerate() {
        let Some(rule) = event["rule"].as_str() else {
            return rejected();
        };
        if (i > 0 && event.get("additional").is_some()) || !allowed.any(|v| v == rule) {
            return rejected();
        }
        rules.push(rule);
    }
    value["compatibility"] = json!(rules);
    (value, 3)
}

fn section(position: u32, mode: SectionMode) -> u32 {
    use rebuild_xml::package::{office, Stage};
    let read = match mode {
        SectionMode::Strict => office::read,
        SectionMode::Trial => office::read_trial,
        SectionMode::Display => office::read_display,
        SectionMode::PptxCompatible => office::read_pptx_compatible,
    };
    STATE.with_borrow_mut(|state| {
        let State::Input(bytes) = state else { return 0 };
        let (value, loaded) = match read(bytes) {
            Ok(doc) if matches!(mode, SectionMode::PptxCompatible) => {
                pptx_section(doc.section(position))
            }
            Ok(doc) => (doc.section(position), if doc.is_trial() { 2 } else { 1 }),
            Err(e) => {
                let stage = match e.stage {
                    Stage::Zip | Stage::Opc => "package",
                    Stage::Xml => "xml",
                    _ => "structure",
                };
                (serde_json::json!({(stage):e.error.kind.code()}), 0)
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
