//! Pure wire conversion shared by the single-use and session ABIs.
use rebuild_xml::package::{LoadError, Stage};
use serde_json::Value;

pub(super) const OUTPUT_LIMIT: usize = 1 << 20;

pub(super) fn rejected(e: LoadError) -> (Value, u32) {
    let stage = match e.stage {
        Stage::Zip | Stage::Opc => "package",
        Stage::Xml => "xml",
        _ => "structure",
    };
    (serde_json::json!({(stage):e.error.kind.code()}), 0)
}

pub(super) fn bounded(value: Value) -> String {
    let mut result = value.to_string();
    if result.len() > OUTPUT_LIMIT {
        result = serde_json::json!({"drawing":"limit"}).to_string();
    }
    result
}

// Only fixed rule IDs cross the boundary. No offsets, notices or document data
// from the host-side diagnostic become part of the browser's warning.
pub(super) fn pptx_section(mut value: serde_json::Value) -> (serde_json::Value, u32) {
    use serde_json::json;
    const MASTER: &str = "P-MASTER-OVERRIDE-01/1.0";
    const ORDER: &str = "P-NOTES-ORDER-01/1.0";
    if value.get("kind").is_none() {
        return (value, 0); // suppressed, invalid position or layout stop
    }
    if value["kind"] != "pptx" {
        return (json!({"structure":"unsupported"}), 0);
    }
    let Some(detail) = value.get("compatibility") else {
        return (value, 1);
    };
    const AXIS: &str = "P-BAR-AXIS-01/1.0";
    const PPR: &str = "P-DUP-PPR-01/1.0";
    const LINE: &str = "P-LINE-PROFILE-01/1.0";
    const INSET: &str = "P-CHEVRON-INSET-01/1.0";
    const BULLET: &str = "P-BULLET-SIZE-01/1.0";
    let rejected = || (json!({"structure":"unsupported"}), 0);
    let more = match detail.get("additional") {
        None => &[][..],
        Some(serde_json::Value::Array(a)) if (1..=9).contains(&a.len()) => a.as_slice(),
        _ => return rejected(),
    };
    let mut rules = Vec::new();
    let mut allowed = [
        MASTER,
        ORDER,
        AXIS,
        PPR,
        BULLET,
        INSET,
        "P-WEB-OFF-01/1.0",
        "P-JPG-MIME-01/1.0",
        LINE,
        "P-PNG-STREAM-01/1.0",
    ]
    .into_iter();
    for (i, event) in std::iter::once(detail).chain(more).enumerate() {
        let Some(rule) = event["rule"].as_str() else {
            return rejected();
        };
        if (i > 0 && event.get("additional").is_some()) || !allowed.any(|v| v == rule) {
            return rejected();
        }
        rules.push(rule);
    }
    value["compatibility"] = json!(rules);
    (value, 3)
}
