//! layers.md 1.2 L2 独立審査。対象は到達した AlternateContent の直下の Choice。
//! ルートで再現する場合
//! d=target/rebuild-next/mce-review
//! cargo build --locked --offline --manifest-path src/rebuild/Cargo.toml --target-dir "$d"
//! rustc --edition=2021 -L dependency="$d/debug/deps" --extern rebuild_xml="$d/debug/librebuild_xml.rlib" evidence/rebuild-next/mce-check.rs -o "$d/check"
//! "$d/check"
use rebuild_xml::{
    mce::select,
    xml::{parse, Limits},
    Fault,
};
const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";

fn main() {
    // 3 個の Choice ごとに URI a, b, a+b, c, 未束縛, c+未束縛 の 6 通り。
    // 対応集合のビット 0, 1, 2 は a, b, c。先頭の適合枝を集合の包含だけで求める。
    let patterns = ["a", "b", "alt&#13;b", "c", "undef", "c   undef"];
    let masks = [1, 2, 3, 4];
    let mut counts = [0; 3];
    for i in 0..patterns.len().pow(3) {
        let ids = [i % 6, i / 6 % 6, i / 36];
        for fb in [false, true] {
            let mut s=format!("<t:r xmlns='{MC}' xmlns:a='a:1' xmlns:b='b:2' xmlns:c='c:3' xmlns:alt='a:1' xmlns:t='urn:ordinary'>x<AlternateContent>");
            for (k, &p) in ids.iter().enumerate() {
                s.push_str(&format!(
                    "<Choice Requires='{}'>{k}<t:n{k}/>{k}</Choice>",
                    patterns[p]
                ));
            }
            if fb {
                s.push_str("<Fallback>3<t:n3/>3</Fallback>");
            }
            s.push_str("</AlternateContent>y</t:r>");
            let part = parse(11, s.as_bytes(), Limits::default()).unwrap();
            for bits in 0..8 {
                let caps: Vec<&str> = ["a:1", "b:2", "c:3"]
                    .into_iter()
                    .enumerate()
                    .filter_map(|(j, c)| (bits & (1 << j) != 0).then_some(c))
                    .collect();
                let result = select(&part, &caps);
                if ids.iter().any(|&id| id >= masks.len()) {
                    let e = result.unwrap_err();
                    assert_eq!(e.kind, Fault::Invalid);
                    assert_eq!(e.part_id, 11);
                    assert_eq!(
                        e.byte,
                        s[..s.find("undef").unwrap()].rfind("Requires").unwrap()
                    );
                    counts[1] += 1;
                } else if let Some(k) = ids
                    .iter()
                    .position(|&id| bits & masks[id] == masks[id])
                    .or(fb.then_some(3))
                {
                    let root = result.unwrap();
                    assert_eq!(root.text, format!("x{k}{k}y"));
                    assert_eq!(root.children.len(), 1);
                    assert_eq!(root.children[0].start.name.local, format!("n{k}"));
                    assert_eq!(
                        root.children[0].start.name.uri.as_deref(),
                        Some("urn:ordinary")
                    );
                    counts[0] += 1;
                } else {
                    assert_eq!(result.unwrap_err().kind, Fault::Unsupported);
                    counts[2] += 1;
                }
            }
        }
    }
    assert_eq!(counts, [862, 2432, 162]);
    println!("3456 cases passed (accepted, invalid, unsupported) = {counts:?}");
    nested_unbound_observation();
}

// Part 3 未照合。未選択枝の入れ子は観測だけに留め、3456 組の判定には含めない。
fn nested_unbound_observation() {
    let s=format!("<r xmlns:m='{MC}' xmlns:a='a:1'><m:AlternateContent><m:Choice Requires='a'><m:AlternateContent><m:Choice Requires='undef'/></m:AlternateContent></m:Choice><m:Fallback/></m:AlternateContent></r>");
    let p = parse(11, s.as_bytes(), Limits::default()).unwrap();
    println!(
        "unbound nested inside unselected branch {:?}",
        select(&p, &[]).map(|_| ()).map_err(|e| e.kind)
    );
    let e = select(&p, &["a:1"]).unwrap_err();
    assert_eq!(e.kind, Fault::Invalid);
    assert_eq!(e.byte, s.rfind("Requires").unwrap());
}
