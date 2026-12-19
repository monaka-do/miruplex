// Keep the reviewed XML in source control. Encode each shape independently
// so a single preset never needs the full catalog in WASM memory.
#[path = "src/pptx/render/preset_data.rs"]
mod source;
use flate2::{write::DeflateEncoder, Compression};
use std::{env, fs::File, io::Write, path::PathBuf};

fn main() -> std::io::Result<()> {
    println!("cargo:rerun-if-changed=src/pptx/render/preset_data.rs");
    let dir = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let mut out = File::create(dir.join("presets.rs"))?;
    writeln!(
        out,
        "#[cfg(test)] pub(super) const NAMES: &[&str] = &{:?};",
        source::NAMES
    )?;
    writeln!(
        out,
        "pub(super) fn definition(name: &str) -> Option<&'static [u8]> {{ Some(match name {{"
    )?;
    for &name in source::NAMES {
        let xml = source::definition(name).unwrap();
        assert!(xml.len() < 16 * 1024);
        let mut encoder = DeflateEncoder::new(Vec::new(), Compression::best());
        encoder.write_all(xml.as_bytes())?;
        writeln!(out, "{name:?} => &{:?},", encoder.finish()?)?;
    }
    writeln!(out, "_ => return None, }}) }}")
}
