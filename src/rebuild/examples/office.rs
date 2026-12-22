//! Host-only witness. Match every original part with an independent ZIP reader.
use std::io::{self, Cursor, Read};
fn main() {
    let mut raw = Vec::new();
    io::stdin()
        .take(office::MAX_INPUT as u64 + 1)
        .read_to_end(&mut raw)
        .unwrap();
    use rebuild_xml::package::office;
    let mode = std::env::args().nth(1);
    if matches!(mode.as_deref(), Some("--summary" | "--summary-compatible")) {
        let (r, detail) = office::diagnose(&raw, mode.as_deref() == Some("--summary-compatible"));
        let out = match r {
            Ok(doc) => match doc.compatibility() {
                Some(detail) => {
                    serde_json::json!({"load":"compatible","compatibility":{"rule":detail["rule"]}})
                }
                None => serde_json::json!({"load":"strict"}),
            },
            Err(e) => {
                serde_json::json!({"status":e.error.kind.code(),"stage":format!("{:?}",e.stage),"part":e.error.part_id,"detail":detail})
            }
        };
        return println!("{out}");
    }
    let entry = match std::env::args().nth(1).as_deref() {
        Some("--images") => return println!("{}", office::image_report(&raw)),
        Some("--image-table") => return println!("{}", office::image_table()),
        None => office::read,
        Some("--compatible") => office::read_compatible,
        Some("--trial") => office::read_trial,
        _ => std::process::exit(2),
    };
    let out = match entry(&raw) {
        Err(e) => {
            serde_json::json!({"status":e.error.kind.code(),"stage":format!("{:?}",e.stage),"part":e.error.part_id,"byte":e.error.byte})
        }
        Ok(doc) => {
            let mut zip = zip::ZipArchive::new(Cursor::new(raw)).unwrap();
            assert_eq!(zip.len(), doc.parts().count());
            for (path, id, data) in doc.parts() {
                let mut member = zip.by_index(id as usize - 1).unwrap();
                assert_eq!(path, member.name());
                let mut bytes = Vec::new();
                member.read_to_end(&mut bytes).unwrap();
                assert_eq!(bytes, data);
            }
            let mut v = doc.report();
            v["retained"] = true.into();
            v
        }
    };
    println!("{out}");
}
