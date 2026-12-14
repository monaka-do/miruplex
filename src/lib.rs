//! Phase 0 の接続確認専用。製品 API は未定義。
#[no_mangle]
pub extern "C" fn miruplex_probe(value: u32) -> u32 {
    value.wrapping_add(1)
}
