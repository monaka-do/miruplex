//! Host-only MS-OI29500 v20260818 probes. No decisions about admission.
//! Report only observed predicates. One violation wins across the whole workbook.
use super::*;
use serde_json::json;

#[derive(Default)]
struct Checks(BTreeMap<&'static str, (&'static str, bool)>);

impl Checks {
    fn observe(&mut self, rule: &'static str, attr: &'static str, valid: bool) {
        self.0.entry(rule).or_insert((attr, true)).1 &= valid;
    }

    fn worksheet(&mut self, root: &Node) {
        for n in &root.children {
            match n.name.as_str() {
                "x:cols" => {
                    for col in n.children.iter().filter(|v| v.name == "x:col") {
                        if let Some(w) = col.attr("width") {
                            self.observe(
                                "column-width",
                                "width",
                                number(w).is_ok_and(|x| (0.0..=255.).contains(&x)),
                            );
                        }
                    }
                }
                "x:pageMargins" => {
                    self.observe(
                        "page-margin",
                        "left",
                        n.get("left")
                            .and_then(number)
                            .is_ok_and(|x| (0.0..49.).contains(&x)),
                    );
                }
                "x:sheetFormatPr" => {
                    self.observe(
                        "sheet-format",
                        "baseColWidth",
                        uint(n.attr("baseColWidth").unwrap_or("8")).is_ok_and(|x| x <= 255),
                    );
                }
                "x:sheetViews" => {
                    for pane in n
                        .children
                        .iter()
                        .filter(|v| v.name == "x:sheetView")
                        .flat_map(|v| &v.children)
                        .filter(|p| p.name == "x:pane")
                    {
                        if pane.attr("state").unwrap_or("split") != "split" {
                            self.observe(
                                "frozen-pane",
                                "topLeftCell",
                                pane.get("topLeftCell").and_then(address).is_ok(),
                            );
                        }
                    }
                }
                "x:sheetData" => self.rows(n),
                _ => {}
            }
        }
    }

    fn rows(&mut self, data: &Node) {
        let mut previous = 0u32;
        for row in data.children.iter().filter(|r| r.name == "x:row") {
            let r = row
                .attr("r")
                .map_or(previous.saturating_add(1), |v| uint(v).unwrap_or(0));
            self.observe(
                "row-index",
                "row/@r",
                (1..=MAX_ROW).contains(&r) && r >= previous,
            );
            previous = r;
            let mut col = 0u32;
            for cell in row.children.iter().filter(|c| c.name == "x:c") {
                col = cell
                    .attr("r")
                    .map_or(col.saturating_add(1), |s| column(s, r).unwrap_or(0));
                self.observe("cell-address", "c/@r", (1..=MAX_COL).contains(&col));
                if cell.attr("t") == Some("b") {
                    if let Some(v) = cell.child("x:v") {
                        self.observe("cell-value", "v", matches!(v.text.as_str(), "0" | "1"));
                    }
                }
            }
        }
    }
}

pub(in crate::package::office) fn inspect(doc: &Input, main: &Node) -> Value {
    let mut checks = Checks::default();
    for list in main.children.iter().filter(|n| n.name == "x:sheets") {
        for sheet in list.children.iter().filter(|n| n.name == "x:sheet") {
            checks.observe(
                "sheet-name",
                "name",
                sheet
                    .get("name")
                    .is_ok_and(|s| !s.is_empty() && s.encode_utf16().count() <= 31),
            );
            checks.observe(
                "sheet-id",
                "sheetId",
                sheet
                    .get("sheetId")
                    .and_then(uint)
                    .is_ok_and(|id| (1..=65534).contains(&id)),
            );
        }
    }
    for root in doc.roots.values().filter(|n| n.name == "x:worksheet") {
        checks.worksheet(root);
    }
    checks
        .0
        .into_iter()
        .map(|(rule, (attribute, valid))| {
            (
                rule.to_owned(),
                json!({"attribute": attribute, "valid": valid}),
            )
        })
        .collect::<serde_json::Map<_, _>>()
        .into()
}
