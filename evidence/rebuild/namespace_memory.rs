// Linux host measurement for the namespace storage hypothesis. Synthetic input only.
#![forbid(unsafe_code)]
use rebuild_xml::xml::{parse, Limits};
use std::hint::black_box;

fn rss_kib() -> u64 {
    let data = std::fs::read_to_string("/proc/self/status").unwrap();
    data.lines()
        .find(|s| s.starts_with("VmRSS:"))
        .unwrap()
        .split_ascii_whitespace()
        .nth(1)
        .unwrap()
        .parse()
        .unwrap()
}

fn main() {
    let mut args = std::env::args().skip(1);
    let uri: usize = args.next().unwrap().parse().unwrap();
    let count: usize = args.next().unwrap().parse().unwrap();
    assert!([4096, 8192].contains(&uri) && [2048, 4096].contains(&count));
    let source = format!(
        "<r xmlns:p='urn:{}'>{}</r>",
        "a".repeat(uri - 4),
        "<p:x/>".repeat(count)
    );
    let before = rss_kib();
    let doc = parse(0, source.as_bytes(), Limits::default()).unwrap();
    let after = rss_kib();
    black_box(&doc);
    println!(
        "{uri},{count},{before},{after},{}",
        after.saturating_sub(before)
    );
}
