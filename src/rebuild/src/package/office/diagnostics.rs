//! A29. Observe the existing reader, never produce a partial Book.
use super::*;

#[cfg(not(target_arch = "wasm32"))]
const CAP: usize = 64;

#[cfg(not(target_arch = "wasm32"))]
#[derive(Default)]
pub(in crate::package) struct Collector {
    issues: Vec<Value>,
    findings: Vec<Value>,
    deck_fatal: bool,
    slides: Option<usize>,
    shapes: Option<usize>,
    slide_attempts: usize,
    shape_attempts: usize,
    layout_attempts: usize,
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
        if self.issues.len() + self.findings.len() >= CAP {
            self.truncated = true;
            if row["severity"] == "fatal" {
                if self.findings.pop().is_some() {
                    self.issues.push(row);
                } else {
                    self.issues[CAP - 1] = row;
                }
            }
        } else {
            self.issues.push(row);
        }
    }
}

impl Stop {
    // A28-25. Non-fatal observations on the original graph, even when
    // a later resource cap prevents an image verdict. No target strings.
    pub(in crate::package) fn jpeg_observation(
        &mut self,
        _phase: &str,
        _id: &str,
        _owner: u64,
        _part: u64,
    ) {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            if let Some(row) = c.findings.iter_mut().find(|row| {
                row["phase"] == _phase && row["part"] == _owner && row["errorPart"] == _part
            }) {
                if let Some(count) = row["relationships"].as_u64() {
                    row["relationships"] = json!(count + 1);
                }
                return;
            }
            if c.findings.len() + c.issues.len() < CAP - 1 {
                let mut row = json!({"phase":_phase,"stage":"Opc","part":_owner,"byte":0,
                    "errorPart":_part,"errorByte":0,"status":"observed","a0":_id,"rule":_phase});
                if _phase == "jpeg-target-reuse" {
                    row["relationships"] = json!(2);
                }
                c.findings.push(row);
            } else {
                c.truncated = true;
            }
        }
    }

    pub(super) fn deck_collecting(&self) -> bool {
        #[cfg(not(target_arch = "wasm32"))]
        return self.collector.is_some();
        #[cfg(target_arch = "wasm32")]
        false
    }

    pub(super) fn deck_inventory(&mut self, _slides: usize, _shapes: Option<usize>) {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            c.slides = Some(_slides);
            c.shapes = _shapes;
        }
    }

    pub(super) fn deck_slide(&mut self) {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            c.slide_attempts += 1;
        }
    }

    pub(super) fn deck_shape(&mut self) {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            c.shape_attempts += 1;
        }
    }

    pub(super) fn deck_layout(&mut self) {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            c.layout_attempts += 1;
        }
    }

    // Keep the reader's own issue and reserve its slot even when the
    // diagnostic walk encounters another, more severe, local failure.
    pub(super) fn deck_error(
        &mut self,
        _phase: &'static str,
        _part: u64,
        _byte: usize,
        _e: Error,
    ) -> bool {
        #[cfg(not(target_arch = "wasm32"))]
        if let Some(c) = &mut self.collector {
            let fatal = matches!(_e.kind, Fault::Limit | Fault::Forbidden);
            let row = json!({"phase":_phase,"part":_part,"byte":_byte,
                "errorPart":_e.part_id,"errorByte":_e.byte,"status":_e.kind.code()});
            if !c.findings.contains(&row) {
                if c.findings.len() + c.issues.len() >= CAP - 1 {
                    c.truncated = true;
                    if fatal {
                        if let Some(last) = c.findings.last_mut() {
                            *last = row;
                        }
                    }
                } else {
                    c.findings.push(row);
                }
            }
            c.deck_fatal |= fatal;
            return !c.truncated && !c.deck_fatal;
        }
        false
    }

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
    let counts = |total: Option<usize>, checked: usize| json!({"total":total,"checked":checked,"unchecked":total.and_then(|n| n.checked_sub(checked))});
    let coverage = json!({"version":1, "slides":counts(c.slides,c.slide_attempts),
        "shapes":counts(c.shapes,c.shape_attempts),"layout":counts(c.slides,c.layout_attempts),
        "rendering":"notRun"});
    let fatal = c.deck_fatal || c.issues.iter().any(|r| r["severity"] == "fatal");
    json!({"version":1,"load":load,"primary":primary,"issues":c.issues,
           "findings":c.findings,"coverage":coverage,
           "referencesToFailedParts":c.dependencies,"warnings":warnings,"blocked":blocked,"fatal":fatal,"truncated":c.truncated,
           "visited":{"parts":c.parts,"charts":c.charts}})
}

#[cfg(all(test, not(target_arch = "wasm32")))]
mod tests {
    use super::*;
    #[test]
    fn a29_deck_fatal_at_shared_cap() {
        for fault in [Fault::Limit, Fault::Forbidden] {
            let mut stop = Stop::default();
            stop.collector = Some(Box::default());
            stop.deck_inventory(1, Some(CAP + 1));
            stop.deck_slide();
            let mut first = None;
            for pos in 0..=CAP {
                stop.deck_shape();
                let error = Error {
                    part_id: 3,
                    byte: pos + 1,
                    kind: if pos == CAP - 1 {
                        fault
                    } else {
                        Fault::Unsupported
                    },
                };
                first.get_or_insert(error);
                if !stop.deck_error("shape", 3, pos, error) {
                    break;
                }
            }
            let mut c = stop.collector.take().unwrap();
            c.add(issue("Structure", first.unwrap(), "read", ""));
            assert!(c.deck_fatal && c.truncated);
            assert_eq!(c.shape_attempts, CAP);
            assert_eq!(c.issues.len() + c.findings.len(), CAP);
            assert_eq!(c.issues[0]["byte"], 1);
            assert_eq!(c.findings.last().unwrap()["status"], fault.code());
        }
    }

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
