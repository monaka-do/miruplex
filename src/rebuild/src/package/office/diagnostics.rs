//! A29. Observe the existing reader, never produce a partial Book.
use super::*;

#[cfg(not(target_arch = "wasm32"))]
const CAP: usize = 64;

#[cfg(not(target_arch = "wasm32"))]
#[derive(Default)]
pub(in crate::package) struct Collector {
    issues: Vec<Value>,
    truncated: bool,
    parts: usize,
    charts: usize,
    context: u64,
    dependencies: Vec<(u64, u64)>,
    warnings: Vec<Value>,
}

#[cfg(not(target_arch = "wasm32"))]
fn issue(stage: &str, e: Error, rule: &str, a0: &str) -> Value {
    let severity = match e.kind {
        Fault::Limit | Fault::Forbidden => "fatal",
        Fault::Invalid => "error",
        _ => "unsupported",
    };
    json!({"severity":severity,"stage":stage,"status":e.kind.code(),
           "part":e.part_id,"byte":e.byte,"rule":rule,"a0":(!a0.is_empty()).then_some(a0)})
}

#[cfg(not(target_arch = "wasm32"))]
impl Collector {
    fn add(&mut self, row: Value) {
        if self.issues.iter().any(|r| r == &row) {
            return;
        }
        if self.issues.len() == CAP {
            self.truncated = true;
            if row["severity"] == "fatal" {
                self.issues[CAP - 1] = row;
            }
        } else {
            self.issues.push(row);
        }
    }
}

impl Stop {
    #[cfg(not(target_arch = "wasm32"))]
    pub(super) fn dependencies(&mut self, doc: &Input, files: &Files) {
        if let Some(c) = &mut self.collector {
            let failed: BTreeSet<_> = c
                .issues
                .iter()
                .filter_map(|r| r["contextPart"].as_u64().or_else(|| r["part"].as_u64()))
                .collect();
            let mut edges = BTreeSet::new();
            for (owner, links) in &doc.links {
                let Some(source) = files.get(owner) else {
                    continue;
                };
                for target in links.values().filter_map(|link| files.get(&link.path)) {
                    if failed.contains(&target.id) && edges.insert((source.id, target.id)) {
                        if edges.len() > CAP {
                            c.truncated = true;
                            return;
                        }
                        c.dependencies.push((source.id, target.id));
                    }
                }
            }
        }
    }
    #[cfg(not(target_arch = "wasm32"))]
    pub(super) fn warn(&mut self, rule: &'static str) {
        if let Some(c) = &mut self.collector {
            c.warnings.push(json!(rule));
        }
    }

    pub(super) fn visited(&mut self, _chart: bool, _part: impl FnOnce() -> u64) {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            c.context = _part();
            if _chart {
                c.charts += 1;
            } else {
                c.parts += 1;
            }
        }
    }

    /// True only for the host collector and a recoverable local failure.
    pub(super) fn observe(&mut self, _stage: Stage, _error: Error, _rule: &'static str) -> bool {
        self.observe_reason(_stage, _error, _rule, None)
    }

    pub(super) fn observe_reason(
        &mut self,
        _stage: Stage,
        _error: Error,
        _rule: &'static str,
        _reason: Option<&'static str>,
    ) -> bool {
        #[cfg(not(target_arch = "wasm32"))]
        if self.collector.is_some() {
            let (a0, detail) = self.take_rule();
            let mut row = issue(
                &format!("{_stage:?}"),
                _error,
                if detail.is_empty() { _rule } else { detail },
                a0,
            );
            if let Some(c) = &mut self.collector {
                if let Some(reason) = _reason {
                    row["reason"] = json!(reason);
                }
                if _error.part_id == 0 && c.context != 0 {
                    row["contextPart"] = json!(c.context);
                }
                c.add(row);
            }
            return !matches!(_error.kind, Fault::Limit | Fault::Forbidden);
        }
        false
    }
}

#[cfg(not(target_arch = "wasm32"))]
pub fn collect_diagnostics(bytes: &[u8], compatible: bool) -> Value {
    let mut stop = Stop::default();
    stop.collector = Some(Box::default());
    let mode = if compatible {
        Mode::Compatible
    } else {
        Mode::Strict
    };
    let result = read_record(bytes, mode, &mut Default::default(), &mut stop, None);
    let mut c = stop.collector.take().expect("diagnostic mode");
    let mut warnings = std::mem::take(&mut c.warnings);
    let mut blocked = Vec::new();
    let mut primary = Value::Null;
    let load = match result {
        Err(failure) => {
            let (a0, rule) = stop.take_rule();
            let stage = format!("{:?}", failure.stage);
            let e = failure.error;
            primary = c
                .issues
                .iter()
                .find(|r| {
                    r["stage"] == stage
                        && r["status"] == e.kind.code()
                        && r["part"] == e.part_id
                        && r["byte"] == e.byte
                })
                .cloned()
                .unwrap_or_else(|| {
                    issue(&stage, e, if rule.is_empty() { "read" } else { rule }, a0)
                });
            c.add(primary.clone());
            blocked.push("projection");
            blocked.push("rendering");
            "rejected"
        }
        Ok(book) => {
            if let Err(e) = book.pages {
                c.add(issue("Layout", e, "placement", ""));
                blocked.push("rendering");
            }
            if let Some(detail) = book.compatibility() {
                warnings.clear();
                warnings.push(detail["rule"].clone());
                if let Some(more) = detail["additional"].as_array() {
                    warnings.extend(more.iter().map(|v| v["rule"].clone()));
                }
                "compatible"
            } else {
                "strict"
            }
        }
    };
    let fatal = c.issues.iter().any(|r| r["severity"] == "fatal");
    json!({"version":1,"load":load,"primary":primary,"issues":c.issues,
           "referencesToFailedParts":c.dependencies,"warnings":warnings,"blocked":blocked,"fatal":fatal,"truncated":c.truncated,
           "visited":{"parts":c.parts,"charts":c.charts}})
}

#[cfg(all(test, not(target_arch = "wasm32")))]
mod tests {
    use super::*;
    #[test]
    fn a29_cap_deduplicates_and_preserves_fatal() {
        let mut c = Collector::default();
        for part in 1..=CAP {
            let row = issue(
                "Xml",
                Error {
                    part_id: part as u64,
                    ..INVALID
                },
                "part",
                "",
            );
            c.add(row.clone());
            c.add(row);
        }
        assert_eq!(c.issues.len(), CAP);
        assert!(!c.truncated);
        c.add(issue("Xml", INVALID, "part", ""));
        assert!(c.truncated);
        c.add(issue("Xml", LIMIT, "part", ""));
        assert_eq!(c.issues.len(), CAP);
        assert_eq!(c.issues[CAP - 1]["severity"], "fatal");
    }
}
