//! 合成ZIPだけを扱う試験境界。診断に文書本文や部品名を含めない。
//! 文書経路の部品番号は全工程で ZIP 順。旧部品対照だけは主対象1・レイアウト2・マスター3・テーマ4。
use crate::meaning::{self, Resolved, Stop};
#[cfg(not(target_arch = "wasm32"))]
use crate::meaning::{Fill, Rule};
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

#[cfg(not(target_arch = "wasm32"))]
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

#[cfg(not(target_arch = "wasm32"))]
fn color(fill: Fill) -> Option<String> {
    match fill {
        Fill::None => None,
        Fill::Rgb(rgb) => Some(format!("{rgb:06X}")),
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn origin(source: meaning::Source) -> &'static str {
    match source.part_id {
        1 => "slide",
        2 => "layout",
        3 => "master",
        _ => unreachable!("the package assigns the three shape origins"),
    }
}

// 固定対照が検査する項目の投影。表示出力と試験観測は別に扱う。
#[cfg(not(target_arch = "wasm32"))]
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
            json!({"fill":color(title.fill.value),"source":origin(title.fill.source),"geometry":origin(title.geometry)}),
            json!({}),
        ),
    }
}

fn resolved(bytes: &[u8]) -> Result<Resolved, Value> {
    let p = package::open_detailed(bytes)
        .map_err(|e| stopped(json!({}), "package", code(e.kind), Some(e)))?;
    resolve_package((&p, [1, 2, 3, 4], None))
}

fn resolve_package(
    (p, ids, layout_key): (&package::Package, [u64; 4], Option<&str>),
) -> Result<Resolved, Value> {
    let parse = |e: xml::XmlError| {
        let err = xml_error(e);
        stopped(json!({}), "xml", code(err.kind), Some(err))
    };
    let main = xml::parse(ids[0], &p.content, xml::Limits::default()).map_err(parse)?;
    let other = p
        .layout
        .as_deref()
        .map(|b| xml::parse(ids[1], b, xml::Limits::default()))
        .transpose()
        .map_err(parse)?;
    let master_xml = p
        .master
        .as_deref()
        .map(|bytes| xml::parse(ids[2], bytes, xml::Limits::default()))
        .transpose()
        .map_err(parse)?;
    let theme_xml = p
        .theme
        .as_deref()
        .map(|bytes| xml::parse(ids[3], bytes, xml::Limits::default()))
        .transpose()
        .map_err(parse)?;
    let bad_structure = |e: Error| stopped(json!({"xml":"ok"}), "structure", code(e.kind), Some(e));
    let content = structure::validate(&main, p.profile, p.role, &[]).map_err(bad_structure)?;
    let layout = other
        .as_ref()
        .map(|part| structure::validate(part, p.profile, Role::Layout, &[]))
        .transpose()
        .map_err(bad_structure)?;
    let master = master_xml
        .as_ref()
        .map(|part| structure::validate(part, p.profile, Role::Master, &[]))
        .transpose()
        .map_err(bad_structure)?;
    let theme = theme_xml
        .as_ref()
        .map(|part| structure::validate(part, p.profile, Role::Theme, &[]))
        .transpose()
        .map_err(bad_structure)?;
    meaning::resolve_selected(
        &content,
        layout.as_ref(),
        master.as_ref(),
        theme.as_ref(),
        layout_key,
    )
    .map_err(|stop| {
        let log = json!({"xml":"ok","structure":"ok"});
        match stop {
            Stop::Suppressed => stopped(log, "meaning", "suppressed", None),
            Stop::InvalidReference(e) => stopped(log, "meaning", "invalid-reference", Some(e)),
            Stop::Failure(e) => stopped(log, "meaning", code(e.kind), Some(e)),
        }
    })
}

// 部品試験の内部観測専用。表示用パイプラインからは呼ばない。
#[cfg(not(target_arch = "wasm32"))]
pub fn observe(bytes: &[u8]) -> Value {
    let value = match resolved(bytes) {
        Ok(v) => v,
        Err(e) => return e,
    };
    let (fact, extra) = facts(&value);
    json!({"xml":"ok","structure":"ok","meaning":fact,"observations":extra})
}

// ホスト専用の審査経路。画面には依存元、非表示情報、原文を渡さない。
#[cfg(not(target_arch = "wasm32"))]
pub fn lineage(bytes: &[u8]) -> Value {
    use audit::*;
    let value = match resolved(bytes) {
        Ok(v) => v,
        Err(err) => return err,
    };

    let (fact, mut extra) = facts(&value);
    if let Resolved::PowerPoint(t) = &value {
        extra = json!({"index":at(&t.index),"layout_index":at(&t.layout_index),
            "geometry":trace(t.geometry,&t.geometry_dependencies),
            "x":at(&t.x),"y":at(&t.y),"cx":at(&t.cx),"cy":at(&t.cy),"fill":at(&t.fill)});
    }
    json!({"xml":"ok","structure":"ok","meaning":fact,"observations":extra})
}

fn placed(bytes: &[u8]) -> Result<crate::layout::Scene, Value> {
    place(resolved(bytes)?)
}

fn place(value: Resolved) -> Result<crate::layout::Scene, Value> {
    crate::layout::place(&value, crate::layout::Request::default()).map_err(|e| {
        stopped(
            json!({"xml":"ok","structure":"ok"}),
            "layout",
            code(e.kind),
            Some(e),
        )
    })
}

#[cfg(not(target_arch = "wasm32"))]
pub fn placements(bytes: &[u8]) -> Value {
    let scene = match placed(bytes) {
        Ok(scene) => scene,
        Err(e) => return e,
    };
    describe(&scene)
}

#[cfg(not(target_arch = "wasm32"))]
fn describe(scene: &crate::layout::Scene) -> Value {
    use crate::layout::{Origin, Rect};
    let rect = |r: &Rect| [r.x, r.y, r.width, r.height];
    let mut trace = Vec::new();
    let mut positions = Vec::new();
    let mut projection = json!({});
    for item in &scene.commands {
        let origin = match item.origin {
            Origin::Word { row, column, span } => {
                if trace.is_empty() {
                    projection["leftWidth"] = json!(span);
                }
                if trace.len() == 1 {
                    projection["rightColumn"] = json!(column);
                }
                json!({"row":row,"column":column,"span":span})
            }
            Origin::Excel { row, column } => {
                if !item.text.is_empty() {
                    positions.push([column, row]);
                }
                json!({"row":row,"column":column})
            }
            Origin::PowerPoint { x, y, cx, cy } => {
                projection = json!({"boxEmu":[x,y,cx,cy]});
                projection.clone()
            }
        };
        trace.push(
            json!({"order":item.order,"origin":origin,"bounds":rect(&item.bounds),
            "clip":rect(&item.clip),"text":item.text,"fill":color(item.fill)}),
        );
    }
    if !positions.is_empty() {
        projection["positions"] = json!(positions);
    }
    if trace.is_empty() {
        projection = json!({"empty":true});
    }
    json!({"xml":"ok","structure":"ok","layout":projection,"observations":{"commands":trace,"resources":scene.resources}})
}

/// Worker 専用の接続。中間の観測記録や未選択の内容は渡さない。
pub fn render_zip(bytes: &[u8]) -> Result<String, Value> {
    draw(placed(bytes)?)
}

/// R2 で検証した部品だけを受け取る。失敗時に旧入口へ再投入しない。
pub fn render_loaded(document: &package::Document) -> Result<String, Value> {
    draw(place(resolve_package(document.projection())?)?)
}

fn draw(scene: crate::layout::Scene) -> Result<String, Value> {
    crate::drawing::render(&scene).map_err(|e| stopped(json!({}), "drawing", code(e.kind), Some(e)))
}

#[cfg(not(target_arch = "wasm32"))]
mod audit {
    use super::*;
    use meaning::Source;
    fn source(s: Source) -> Value {
        let rule = match s.rule {
            Rule::Explicit => "explicit",
            Rule::Default => "default",
            Rule::Next => "next",
            Rule::Inherited => "inherited",
        };
        json!({"part":s.part_id,"byte":s.byte,"rule":rule})
    }
    pub(super) fn trace(s: Source, deps: &[Source]) -> Value {
        let mut record = source(s);
        record["dependencies"] = Value::Array(deps.iter().copied().map(source).collect());
        record
    }
    pub(super) fn at<T>(v: &meaning::Value<T>) -> Value {
        trace(v.source, &v.depends_on)
    }
}

/// ホスト対照専用。同じ投影からの意味・出所・配置と描画成功を照合する。
#[cfg(not(target_arch = "wasm32"))]
pub fn origins(document: &package::Document) -> Result<Value, Value> {
    use audit::*;
    let projection = document.projection();
    let value = resolve_package(projection)?;
    let sources = match &value {
        Resolved::Word(table) => {
            let cells = table
                .rows
                .iter()
                .flatten()
                .map(|cell| json!({"text":at(&cell.text), "span":at(&cell.span)}))
                .collect::<Vec<_>>();
            json!({"widths":table.widths.iter().map(at).collect::<Vec<_>>(), "cells":cells})
        }
        Resolved::Excel(cells) => Value::Array(
            cells
                .iter()
                .map(|cell| {
                    json!({"column":at(&cell.column), "row":at(&cell.row),
                "number":cell.number.as_ref().map(at)})
                })
                .collect(),
        ),
        Resolved::PowerPoint(t) => json!({
            "index":at(&t.index), "layout_index":at(&t.layout_index),
            "geometry":trace(t.geometry,&t.geometry_dependencies), "text":at(&t.text),
            "x":at(&t.x), "y":at(&t.y), "cx":at(&t.cx), "cy":at(&t.cy), "fill":at(&t.fill)
        }),
    };
    let scene = place(value)?;
    let observed = describe(&scene);
    draw(scene)?;
    Ok(json!({
        "parts":projection.1, "layoutKey":projection.2, "sources":sources,
        "commands":observed["observations"]["commands"], "drawing":"ok"
    }))
}
