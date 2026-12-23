//! MS-OI29500 §2.1.1127(a). Layout-only document restrictions.
//! The slide has different sentinel semantics. Never use this diagnostic for admission.
use super::*;
use serde_json::json;

pub(in crate::package::office) fn inspect(doc: &Input) -> Value {
    let mut violations = Vec::new();
    for layout in doc.roots.values().filter(|n| n.name == "p:sldLayout") {
        let Some(tree) = layout.child("p:cSld").and_then(|n| n.child("p:spTree")) else {
            continue;
        };
        let mut seen = BTreeSet::new();
        for shape in tree.children.iter().filter(|sp| sp.name == "p:sp") {
            let Ok(Some(ph)) = placeholder(shape) else {
                continue;
            };
            let Ok(id) = index(ph).and_then(|v| u32::try_from(v).map_err(|_| INVALID)) else {
                // Malformed idx belongs to the structure checker, not this rule.
                continue;
            };
            if id == u32::MAX {
                violations.push(json!({"kind": "reserved", "origin": ph.origin("idx")}));
            }
            if !seen.insert(id) {
                violations.push(json!({"kind": "duplicate", "origin": ph.origin("idx")}));
            }
        }
    }
    json!({"layout-idx": {"clause": "2.1.1127.a", "violations": violations}})
}
