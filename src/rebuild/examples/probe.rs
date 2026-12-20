//! L1a 独立照合用。標準入力の一部品を最後まで検査し、分類だけを返す。
#![forbid(unsafe_code)]

use rebuild_xml::xml::{parse, Kind, Limits};
use std::io::{self, Read};

fn main() -> io::Result<()> {
    let limits = Limits::default();
    let mut bytes = Vec::new();
    io::stdin()
        .take(limits.input_bytes as u64 + 1)
        .read_to_end(&mut bytes)?;
    let result = match parse(0, &bytes, limits) {
        Ok(_) => "ok",
        Err(error) => match error.kind() {
            Kind::Invalid => "invalid",
            Kind::Forbidden => "forbidden",
            Kind::Unsupported => "unsupported",
            Kind::Limit => "limit",
        },
    };
    println!("{result}");
    Ok(())
}
