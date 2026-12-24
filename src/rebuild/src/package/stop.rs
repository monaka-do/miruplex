//! A7: never export arbitrary part names, relationship URIs, targets or XML.
#[derive(Default)]
pub(super) struct Stop {
    #[cfg(not(target_arch = "wasm32"))]
    pub(super) collector: Option<Box<super::office::diagnostics::Collector>>,
    a0: &'static str,
    rule: &'static str,
    ordinal: u64,
    part: Option<String>,
    relation: Option<&'static str>,
}
impl Stop {
    pub(super) fn set(
        &mut self,
        a0: &'static str,
        rule: &'static str,
        path: &str,
        ordinal: u64,
        kind: Option<&str>,
    ) {
        self.a0 = a0;
        self.rule = rule;
        self.ordinal = ordinal;
        self.locate(path);
        self.relation = kind.and_then(|uri| {
            let (ns, rel) = uri.rsplit_once('/')?;
            if !matches!(ns, super::STRICT | super::TRANS) {
                return None;
            }
            [
                "hyperlink",
                "drawing",
                "custom-properties",
                "footnotes",
                "endnotes",
                "notesSlide",
                "notesMaster",
            ]
            .into_iter()
            .find(|&k| k == rel)
        });
    }
    pub(super) fn locate(&mut self, path: &str) {
        let fixed = matches!(
            path,
            "ZIP"
                | super::MANIFEST
                | "xl/workbook.xml"
                | "xl/styles.xml"
                | "word/_rels/document.xml.rels"
                | "word/_rels/endnotes.xml.rels"
                | "word/_rels/footnotes.xml.rels"
                | "word/_rels/fontTable.xml.rels"
                | "word/footnotes.xml"
                | "word/endnotes.xml"
                | "docProps/custom.xml"
        );
        let numbered = [
            ("xl/worksheets/sheet", ".xml"),
            ("xl/charts/chart", ".xml"),
            ("xl/drawings/vmlDrawing", ".vml"),
            ("xl/drawings/drawing", ".xml"),
            ("xl/worksheets/_rels/sheet", ".xml.rels"),
            ("ppt/slides/_rels/slide", ".xml.rels"),
            ("ppt/notesMasters/notesMaster", ".xml"),
            ("ppt/notesSlides/notesSlide", ".xml"),
        ]
        .iter()
        .any(|(prefix, suffix)| {
            path.strip_prefix(prefix)
                .and_then(|s| s.strip_suffix(suffix))
                .is_some_and(|n| {
                    (1..=4).contains(&n.len()) && n.bytes().all(|b| b.is_ascii_digit())
                })
        });
        self.part = (fixed || numbered).then(|| path.to_owned());
    }
    #[cfg(not(target_arch = "wasm32"))]
    pub(super) fn take_rule(&mut self) -> (&'static str, &'static str) {
        (std::mem::take(&mut self.a0), std::mem::take(&mut self.rule))
    }
    #[cfg(not(target_arch = "wasm32"))]
    pub(super) fn report(self) -> serde_json::Value {
        if self.rule.is_empty() {
            return serde_json::Value::Null;
        }
        serde_json::json!({"a0":self.a0,"rule":self.rule,"part_name":self.part,"relationship":self.relation,"ordinal":(self.ordinal>0).then_some(self.ordinal)})
    }
}
