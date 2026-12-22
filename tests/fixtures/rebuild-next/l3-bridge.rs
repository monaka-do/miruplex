//! 合成ZIPだけを扱う試験境界。診断に文書本文や部品名を含めない。
//! 部品番号は package では ZIP 内の位置、それ以降は主対象1・関連レイアウト2。
use crate::meaning::{self, Fill, Resolved, Rule, Stop};
use crate::{package, structure, xml, Error, Fault, Role};
use serde_json::{json, Value};

fn code(f: Fault) -> &'static str {
    match f {
        Fault::Limit => "limit",
        Fault::Invalid => "invalid",
        Fault::Forbidden => "forbidden",
        Fault::Unsupported => "unsupported",
    }
}

fn xml_error(e: xml::XmlError) -> Error {
    let kind = match e.kind() {
        xml::Kind::Invalid => Fault::Invalid,
        xml::Kind::Forbidden => Fault::Forbidden,
        xml::Kind::Limit => Fault::Limit,
        xml::Kind::Unsupported => Fault::Unsupported,
    };
    Error {
        part_id: e.part_id,
        byte: e.byte,
        kind,
    }
}

fn stopped(mut log: Value, stage: &str, reason: &str, err: Option<Error>) -> Value {
    log[stage] = json!(reason);
    if let Some(e) = err {
        log["diagnostic"] = json!({"part":e.part_id,"byte":e.byte,"retryable":false});
    }
    log
}

fn coordinate(mut col: u32, row: u32) -> String {
    let mut letters = Vec::new();
    while col > 0 {
        col -= 1;
        letters.push(char::from(b'A' + (col % 26) as u8));
        col /= 26;
    }
    let mut address: String = letters.into_iter().rev().collect();
    address.push_str(&row.to_string());
    address
}

fn color(fill: Fill) -> Option<String> {
    match fill {
        Fill::None => None,
        Fill::Rgb(rgb) => Some(format!("{rgb:06X}")),
    }
}

fn origin(rule: Rule) -> &'static str {
    if rule == Rule::Inherited {
        "layout"
    } else {
        "slide"
    }
}

// 固定対照が検査する項目の投影。表示出力と試験観測は別に扱う。
fn facts(resolved: &Resolved) -> (Value, Value) {
    match resolved {
        Resolved::Word(table) => {
            let span = &table.rows[0][0].span;
            let source = if span.source.rule == Rule::Default {
                "default"
            } else {
                "cell"
            };
            (json!({"span":span.value,"source":source}), json!({}))
        }
        Resolved::Excel(cells) => {
            let mut addresses = Vec::new();
            let mut numbers = Vec::new();
            let mut sources = Vec::new();
            let mut previous = None;
            for cell in cells {
                let new_row = previous != Some(cell.row.value);
                previous = Some(cell.row.value);
                if let Some(value) = &cell.number {
                    if new_row {
                        sources.push(match cell.row.source.rule {
                            Rule::Default => "first-row",
                            Rule::Next => "previous-row",
                            _ => "row",
                        });
                    }
                    sources.push(match cell.column.source.rule {
                        Rule::Default => "first-column",
                        Rule::Next => "previous-column",
                        _ => "cell",
                    });
                    addresses.push(coordinate(cell.column.value, cell.row.value));
                    numbers.push(value.value);
                }
            }
            (
                json!({"addresses":addresses,"sources":sources}),
                json!({"numbers":numbers}),
            )
        }
        Resolved::PowerPoint(title) => (
            json!({"fill":color(title.fill.value),"source":origin(title.fill.source.rule),"geometry":origin(title.geometry.rule)}),
            json!({}),
        ),
    }
}

pub fn observe(bytes: &[u8]) -> Value {
    let p = match package::open_detailed(bytes) {
        Err(e) => return stopped(json!({}), "package", code(e.kind), Some(e)),
        Ok(p) => p,
    };
    let (main, other) = match (
        xml::parse(1, &p.content, xml::Limits::default()),
        p.layout
            .as_deref()
            .map(|b| xml::parse(2, b, xml::Limits::default()))
            .transpose(),
    ) {
        (Err(e), _) | (_, Err(e)) => {
            let e = xml_error(e);
            return stopped(json!({}), "xml", code(e.kind), Some(e));
        }
        (Ok(x), Ok(y)) => (x, y),
    };
    let (content, layout) = match (
        structure::validate(&main, p.profile, p.role, &[]),
        other
            .as_ref()
            .map(|part| structure::validate(part, p.profile, Role::Layout, &[]))
            .transpose(),
    ) {
        (Err(e), _) | (_, Err(e)) => {
            return stopped(json!({"xml":"ok"}), "structure", code(e.kind), Some(e))
        }
        (Ok(x), Ok(y)) => (x, y),
    };
    let mut log = json!({"xml":"ok","structure":"ok"});
    let value = match meaning::resolve(&content, layout.as_ref()) {
        Ok(ok) => ok,
        Err(Stop::Suppressed) => return stopped(log, "meaning", "suppressed", None),
        Err(Stop::InvalidReference(e)) => {
            return stopped(log, "meaning", "invalid-reference", Some(e))
        }
        Err(Stop::Failure(e)) => return stopped(log, "meaning", code(e.kind), Some(e)),
    };
    let (fact, extra) = facts(&value);
    log["meaning"] = fact;
    log["observations"] = extra;
    log
}
