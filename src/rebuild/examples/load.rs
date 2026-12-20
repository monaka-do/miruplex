//! 非配信用。保持した順番・内容を別のZIP読取器で突き合わせる。
use rebuild_xml::package::{load, Stage};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io::{self, Cursor, Read};
fn observe(bytes: &[u8], origins: bool) -> Value {
    let doc = match load(bytes) {
        Err(e) => {
            return json!({"status":format!("{:?}",e.error.kind).to_ascii_lowercase(),
            "stage":match e.stage {Stage::Zip=>"ZIP",Stage::Opc=>"OPC",Stage::Structure=>"structure",Stage::Xml=>"XML",Stage::Mce=>"MCE",Stage::Xsd=>"XSD"},
            "part":e.error.part_id,"byte":e.error.byte})
        }
        Ok(doc) => doc,
    };
    if origins {
        return rebuild_xml::bridge::origins(&doc).unwrap_or_else(|stop| stop);
    }
    let mut archive = zip::ZipArchive::new(Cursor::new(bytes)).unwrap();
    let mut parts = Vec::new();
    for (path, id, data) in doc.parts() {
        let mut member = archive.by_index(id as usize - 1).unwrap();
        assert_eq!(member.name(), path);
        let mut raw = Vec::new();
        member.read_to_end(&mut raw).unwrap();
        assert_eq!(raw, data);
        parts.push(path);
    }
    assert_eq!(parts.len(), archive.len());
    let mut links = BTreeMap::new();
    for (owner, id, kind, path) in doc.relationships() {
        links
            .entry(owner)
            .or_insert_with(BTreeMap::new)
            .insert(id, [kind, path]);
    }
    json!({"status":"strict","parts":parts,"relationships":links,"retained":true})
}
fn main() {
    let mut bytes = Vec::new();
    io::stdin()
        .take((1 << 20) + 1)
        .read_to_end(&mut bytes)
        .unwrap();
    let mode = std::env::args().nth(1);
    if mode.as_deref() == Some("--selected-layout") {
        use std::io::Write;
        let document = load(&bytes).unwrap();
        io::stdout()
            .write_all(document.selected_layout().unwrap())
            .unwrap();
        return;
    }
    println!("{}", observe(&bytes, mode.as_deref() == Some("--origins")));
}
