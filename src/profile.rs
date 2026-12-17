//! Only the isolated benchmark WASM links these imports. The host records
//! synchronous start/end events. No document bytes or pointers cross the ABI.
macro_rules! profile_scope {
    ($name:ident) => {
        let _scope = {
            struct Scope;
            impl Scope {
                #[allow(unsafe_code)]
                fn emit(enter: i32) {
                    #[link(wasm_import_module = "profile")]
                    extern "C" {
                        #[link_name = stringify!($name)]
                        fn event(enter: i32);
                    }
                    // SAFETY: tests/perf.mjs supplies a passive (i32) -> ()
                    // callback that never calls back into the engine. No borrows escape.
                    unsafe { event(enter) }
                }
            }
            impl Drop for Scope {
                fn drop(&mut self) {
                    Scope::emit(0);
                }
            }
            Scope::emit(1);
            Scope
        };
    };
}
