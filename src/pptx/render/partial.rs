// CT-129. Only explicitly classified unsupported drawings can be omitted.
// Errors from geometry, XML, dependencies, formulas or budgets propagate.
use super::*;

pub(super) struct Mark {
    items: usize,
    defs: usize,
    media: usize,
}

impl Mark {
    pub(super) fn new(r: &Renderer) -> Self {
        Self {
            items: r.scene.items.len(),
            defs: r.scene.paints.defs.len(),
            media: r.media.len(),
        }
    }

    pub(super) fn omit(self, r: &mut Renderer, shape: N) -> Result<()> {
        // Never drop a required component inside an embedded diagram.
        if !matches!(
            shape.document().root_element().tag_name().name(),
            "sld" | "sldLayout" | "sldMaster"
        ) {
            return Err(BAD);
        }
        let scene = &mut r.scene;
        // Keep attempted work charged to the per-slide limits. Paint IDs
        // remain unique even when unused definitions are removed.
        scene.paints.nodes += scene.items.len() - self.items;
        scene.items.truncate(self.items);
        scene.paints.defs.truncate(self.defs);
        r.media.truncate(self.media);
        for map in [&mut scene.extras, &mut scene.runs] {
            // Never traverse preceding siblings on a rejected shape.
            while map.last_key_value().is_some_and(|(&i, _)| i >= self.items) {
                map.pop_last();
            }
        }
        scene.approximate = true;
        scene.record_unsupported(shape);
        Ok(())
    }
}

// Called only after the built-in preset lookup and fallback both failed.
pub(super) fn unknown_preset(prop: N, geom: &str) -> bool {
    !geom.is_empty()
        && geom.len() <= 128
        && geom
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_'))
        && child(prop, "prstGeom").is_some()
        && child(prop, "custGeom").is_none()
}

pub(super) fn check_content(scene: &Scene, start: usize) -> Result<()> {
    // Background decoration and empty wrappers alone cannot replace an
    // unsupported slide. Leave the previous preview visible in that case.
    if !scene.diagnostics.is_empty()
        && !scene.items[start..].iter().any(|item| match item {
            Item::Group(_) | Item::End => false,
            Item::Label(_, _, _, _, t, _) => !t.trim().is_empty(),
            Item::Rect(_, fill, stroke, _)
            | Item::Oval(_, fill, stroke)
            | Item::Drawing(_, fill, stroke, _) => fill != "none" || stroke != "none",
            _ => true,
        })
    {
        return Err(BAD);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    const XF: &str = "<xfrm rot='1800000'><off x='9525' y='0'/><ext cx='95250' cy='95250'/></xfrm>";
    const UNKNOWN: &str = "<prstGeom prst='futurePreset'/><scene3d><camera prst='orthographicFront'/></scene3d><pattFill prst='horz'/>";
    const VALID: &str = "<sp><spPr><xfrm><off x='0' y='0'/><ext cx='95250' cy='95250'/></xfrm><solidFill><srgbClr val='543210'/></solidFill></spPr></sp>";
    const PIE: &str = "<chartSpace><chart><plotArea><ofPieChart><ofPieType val='bar'/><ser><idx val='0'/><order val='0'/><val><numLit><ptCount val='2'/><pt idx='0'><v>1</v></pt><pt idx='1'><v>2</v></pt></numLit></val></ser></ofPieChart></plotArea></chart></chartSpace>";

    fn render(shapes: &str, chart: &str) -> Result<(String, bool, Vec<Value>)> {
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        zip.start_file("chart.xml", FileOptions::default()).unwrap();
        zip.write_all(chart.as_bytes()).unwrap();
        let mut pkg = Package::open(zip.finish().unwrap().into_inner())?;
        let refs = Links::from([(
            "c".into(),
            Link {
                kind: "chart".into(),
                target: Some("chart.xml".into()),
                page: None,
            },
        )]);
        let input = format!(
            "<sld xmlns:r='{}'><spTree>{shapes}</spTree></sld>",
            OFFICE[0]
        );
        let doc = parse(&input)?;
        let parts = inherited::Cache::default().load(&mut pkg, &refs)?;
        slide(
            &mut pkg,
            find(doc.root_element(), "spTree").unwrap(),
            &refs,
            &parts,
            952500,
            952500,
            &mut vec![],
        )
        .map(|r| (r.svg, r.warning, r.diagnostics))
    }

    #[test]
    fn ct129_unknown_preset_rolls_back_only_its_own_items() {
        let shape = format!("<sp><spPr>{XF}{UNKNOWN}</spPr></sp>");
        let after = VALID.replace("543210", "2468AB");
        let (svg, warning, reports) =
            render(&format!("{VALID}<grpSp>{shape}{after}</grpSp>"), "").unwrap();
        assert!(warning);
        assert_eq!(reports.len(), 1);
        assert_eq!(reports[0]["kind"], "shape");
        assert_eq!(reports[0]["group"], true);
        assert!(svg.find("#543210").unwrap() < svg.find("#2468AB").unwrap());
        assert!(!svg.contains("data-depth") && !svg.contains("rotate(") && !svg.contains("<defs>"));
        parse(&svg).unwrap();
        assert_eq!(render(&shape, ""), Err(BAD));
        assert_eq!(
            render(
                &format!("{VALID}{}", shape.replace("95250", "100000000001")),
                ""
            ),
            Err(LIMIT)
        );
        assert_eq!(
            render(
                &format!("{VALID}{}", shape.replace("cx='95250'", "cx='x'")),
                ""
            ),
            Err(BROKEN)
        );
        let invalid = "<custGeom><pathLst><path><moveTo><pt x='bad' y='0'/></moveTo></path></pathLst></custGeom>";
        assert_eq!(
            render(&format!("{VALID}{}", shape.replace(UNKNOWN, invalid)), ""),
            Err(BAD)
        );
    }

    #[test]
    fn ct129_split_pie_requires_complete_data() {
        let frame = format!("<graphicFrame>{XF}<chart r:id='c'/></graphicFrame>");
        let shapes = format!("{frame}{VALID}");
        let (svg, warning, reports) = render(&shapes, PIE).unwrap();
        assert!(warning && !svg.contains("rotate("));
        assert_eq!(reports[0]["kind"], "chart");
        assert_eq!(render(&frame, PIE), Err(BAD));
        assert_eq!(render(&shapes, &PIE.replace(">2<", ">NaN<")), Err(BROKEN));
        assert_eq!(
            render(&shapes, &PIE.replace("idx='1'", "idx='0'")),
            Err(BROKEN)
        );
        assert_eq!(
            render(&shapes.replace("id='c'", "id='missing'"), PIE),
            Err(BROKEN)
        );
        assert_eq!(
            render(&shapes, &PIE.replace("ofPieChart", "unknownChart")),
            Err(BAD)
        );
    }
}
