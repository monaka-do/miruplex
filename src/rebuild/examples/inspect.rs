#![forbid(unsafe_code)]
use rebuild_xml::{structure, xml, Fault, Profile, Role};
use std::io::{self, Read};

fn classify(data: &[u8], profile: Profile, role: Role) -> &'static str {
    let part = match xml::parse(1, data, xml::Limits::default()) {
        Ok(v) => v,
        Err(e) => {
            return match e.kind() {
                xml::Kind::Invalid => "invalid",
                xml::Kind::Forbidden => "forbidden",
                xml::Kind::Unsupported => "unsupported",
                xml::Kind::Limit => "limit",
            }
        }
    };
    match structure::validate(&part, profile, role, &[]) {
        Ok(_) => "ok",
        Err(e) => match e.kind {
            Fault::Invalid => "invalid",
            Fault::Forbidden => "forbidden",
            Fault::Unsupported => "unsupported",
            Fault::Limit => "limit",
        },
    }
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let profile = match args.next().as_deref() {
        Some(mode @ ("package" | "layout" | "lineage")) => {
            let mut bytes = Vec::new();
            io::stdin().take((1 << 20) + 1).read_to_end(&mut bytes)?;
            let observation = match mode {
                "lineage" => rebuild_xml::bridge::lineage(&bytes),
                "layout" => rebuild_xml::bridge::placements(&bytes),
                _ => rebuild_xml::bridge::observe(&bytes),
            };
            println!("{observation}");
            return Ok(());
        }
        Some("Strict") => Profile::Strict,
        Some("Transitional") => Profile::Transitional,
        _ => std::process::exit(2),
    };
    let role = match args.next().as_deref() {
        Some("Document") => Role::Document,
        Some("Worksheet") => Role::Worksheet,
        Some("Slide") => Role::Slide,
        Some("Layout") => Role::Layout,
        Some("Master") => Role::Master,
        Some("Theme") => Role::Theme,
        _ => std::process::exit(2),
    };
    let mut buf = Vec::new();
    io::stdin()
        .take(xml::Limits::default().input_bytes as u64 + 1)
        .read_to_end(&mut buf)?;
    println!("{}", classify(&buf, profile, role));
    Ok(())
}
