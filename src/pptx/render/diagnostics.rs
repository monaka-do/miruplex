// CT-133. Never include XML names, object names, URLs or raw attributes in
// omission reports. The extra slot is a truncation marker, not a shape.
use super::*;

const MAX_DETAILS: usize = 16;

// CT-137. Only fixed reason codes and numerical IDs cross the WASM
// boundary. Reserve a bounded sample per reason so common shadows cannot
// hide a later fallback. Scope IDs to the originating OOXML part.
#[derive(Default)]
pub(super) struct Quality {
    current: (&'static str, Option<u32>),
    samples: BTreeMap<&'static str, Vec<(&'static str, Option<u32>)>>,
}

impl Scene {
    pub(super) fn locate(&mut self, n: N) {
        let part = match n.document().root_element().tag_name().name() {
            "sld" => "slide",
            "sldMaster" => "master",
            "sldLayout" => "layout",
            _ => "other",
        };
        let id = n
            .children()
            .find_map(|v| child(v, "cNvPr"))
            .and_then(|v| attr(v, "id").parse().ok());
        self.quality.current = (part, id);
    }
    pub(super) fn note(&mut self, reason: &'static str) {
        self.approximate = true;
        let q = &mut self.quality;
        let sample = q.samples.entry(reason).or_default();
        if sample.len() <= MAX_DETAILS && !sample.contains(&q.current) {
            sample.push(q.current);
        }
    }
    pub(super) fn reasons(&self) -> Value {
        json!(self.quality.samples)
    }

    pub(super) fn record_unsupported(&mut self, shape: N) {
        if self.diagnostics.len() >= MAX_DETAILS {
            if self.diagnostics.len() == MAX_DETAILS {
                self.diagnostics.push(Value::Null);
            }
            return;
        }
        let kind = match shape.tag_name().name() {
            "sp" => "shape",
            "pic" => "picture",
            "cxnSp" => "connector",
            "grpSp" => "group",
            "graphicFrame" if find(shape, "chart").is_some() => "chart",
            "graphicFrame" if find(shape, "tbl").is_some() => "table",
            "graphicFrame" if find(shape, "relIds").is_some() => "diagram",
            "graphicFrame" => "frame",
            _ => "other",
        };
        let part = match shape.document().root_element().tag_name().name() {
            "sldLayout" => "layout",
            "sldMaster" => "master",
            "sld" => "slide",
            _ => "other",
        };
        let id = shape
            .children()
            .find_map(|n| child(n, "cNvPr"))
            .and_then(|n| attr(n, "id").parse::<u32>().ok());
        let group = shape.ancestors().skip(1).any(|n| n.has_tag_name("grpSp"));
        let position = child(shape, "spPr")
            .or_else(|| child(shape, "grpSpPr"))
            .unwrap_or(shape);
        let origin = child(position, "xfrm")
            .and_then(|n| child(n, "off"))
            .and_then(|n| {
                Some([
                    number(n, "x").ok()?.round() as i32,
                    number(n, "y").ok()?.round() as i32,
                ])
            });
        self.diagnostics
            .push(json!({"kind":kind,"part":part,"id":id,"group":group,"origin":origin}));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ct133_diagnostics_contain_only_codes_and_bounded_numbers() {
        let doc = parse(
            "<sldLayout><grpSp>
             <graphicFrame><nvGraphicFramePr><cNvPr id='42' name='private'/></nvGraphicFramePr>
             <xfrm><off x='-9525' y='19050'/></xfrm><graphic><graphicData><chart/></graphicData></graphic>
             </graphicFrame><sp><nvSpPr><cNvPr id='private'/></nvSpPr>
             <spPr><xfrm><off x='0' y='100000000001'/></xfrm></spPr></sp></grpSp></sldLayout>",
        ).unwrap();
        let root = doc.root_element();
        let mut scene = Scene::default();
        scene.record_unsupported(find(root, "graphicFrame").unwrap());
        assert_eq!(
            scene.diagnostics[0],
            json!({"kind":"chart","id":42,"origin":[-1,2],
            "part":"layout","group":true})
        );
        let shape = find(root, "sp").unwrap();
        scene.record_unsupported(shape);
        assert_eq!(
            scene.diagnostics[1],
            json!({"kind":"shape","id":null,"origin":null,
            "part":"layout","group":true})
        );
        for _ in 0..100 {
            scene.record_unsupported(shape);
        }
        assert_eq!(scene.diagnostics.len(), MAX_DETAILS + 1);
        assert_eq!(scene.diagnostics.last(), Some(&Value::Null));
    }
}

#[test]
fn ct137_quality_is_scoped_deduplicated_and_bounded() {
    let mut scene = Scene::default();
    for i in 0..100 {
        scene.quality.current = ("slide", Some(i));
        scene.note("shadow");
        scene.note("shadow");
    }
    scene.note("fallbackPattern");
    scene.quality.current = ("layout", Some(99));
    scene.note("fallbackPattern");
    assert_eq!(
        scene.reasons()["shadow"].as_array().unwrap().len(),
        MAX_DETAILS + 1
    );
    assert_eq!(
        scene.reasons()["fallbackPattern"],
        json!([["slide", 99], ["layout", 99]])
    );
    assert!(scene.diagnostics.is_empty());
}
