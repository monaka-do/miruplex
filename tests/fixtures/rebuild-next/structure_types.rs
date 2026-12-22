//! L2 1.2。型、位置、宣言、明示値、出力順を公開 API から独立検査する。
#![forbid(unsafe_code)]
use rebuild_xml::{structure, xml, Fault, Profile, Role};

fn main() {
    for (profile, base, suffix) in [
        (Profile::Strict, "http://purl.oclc.org/ooxml", "main"),
        (
            Profile::Transitional,
            "http://schemas.openxmlformats.org",
            "2006/main",
        ),
    ] {
        let w = format!("{base}/wordprocessingml/{suffix}");
        let s = format!("{base}/spreadsheetml/{suffix}");
        let p = format!("{base}/presentationml/{suffix}");
        let xml = format!(
            r#"<worksheet xmlns="{s}"><sheetData><row r=" +003 "><c r="A0"/><c t="n"><v>文&amp;<![CDATA[0]]></v></c></row><row/></sheetData></worksheet>"#
        );
        let part = xml::parse(41, xml.as_bytes(), xml::Limits::default()).unwrap();
        let typed = structure::validate(&part, profile, Role::Worksheet, &[]).unwrap();
        assert_eq!(
            (typed.part_id, typed.profile, typed.role),
            (41, profile, Role::Worksheet)
        );
        assert_eq!(typed.root.xsd_type, "x:CT_Worksheet");
        let rows = &typed.root.child("sheetData").unwrap().children;
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].declared_type("r"), Some("xsd:unsignedInt"));
        assert_eq!(rows[0].attr("r"), Some("+003"));
        assert_eq!(rows[0].attributes[0].source.value, " +003 ");
        assert_eq!(rows[1].start.byte, xml.find("<row/>").unwrap());
        assert_eq!(rows[1].attr("r"), None);
        assert_eq!(rows[1].default_value("r"), None);
        let cells = &rows[0].children;
        assert_eq!(cells.len(), 2);
        for cell in cells {
            assert_eq!(cell.xsd_type, "x:CT_Cell");
            assert_eq!(cell.declared_type("r"), Some("x:ST_CellRef"));
            assert_eq!(cell.declared_type("t"), Some("x:ST_CellType"));
            assert_eq!(cell.default_value("t"), Some("n"));
        }
        assert_eq!(cells[0].attr("r"), Some("A0"));
        assert_eq!(cells[0].attr("t"), None);
        assert_eq!(cells[1].attr("t"), Some("n"));
        assert_eq!(
            cells[1].attributes[0].source.byte,
            xml.find("t=\"n\"").unwrap()
        );
        let value = cells[1].child("v").unwrap();
        assert_eq!(value.xsd_type, "s:ST_Xstring");
        assert_eq!(value.text, "文&0");

        let xml = format!(
            r#"<w:document xmlns:w="{w}"><w:body><w:tbl><w:tblPr/><w:tblGrid/><w:tr><w:tc><w:tcPr><w:gridSpan w:val="-1"/></w:tcPr><w:p/></w:tc></w:tr></w:tbl></w:body></w:document>"#
        );
        let part = xml::parse(42, xml.as_bytes(), xml::Limits::default()).unwrap();
        let typed = structure::validate(&part, profile, Role::Document, &[]).unwrap();
        let span = ["body", "tbl", "tr", "tc", "tcPr", "gridSpan"]
            .into_iter()
            .fold(&typed.root, |node, local| node.child(local).unwrap());
        assert_eq!(span.xsd_type, "w:CT_DecimalNumber");
        assert_eq!(span.attributes[0].xsd_type, "w:ST_DecimalNumber");
        assert_eq!(
            span.attributes[0].source.name.uri.as_deref(),
            Some(w.as_str())
        );
        assert_eq!(span.attr("val"), Some("-1"));
        assert_eq!(span.default_value("val"), None);

        let common = r#"<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name="group"/><p:cNvGrpSpPr/><p:nvPr><p:ph/></p:nvPr></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>"#;
        for (role, tag, ty, wrong) in [
            (Role::Slide, "sld", "p:CT_Slide", Role::Layout),
            (Role::Layout, "sldLayout", "p:CT_SlideLayout", Role::Slide),
        ] {
            let xml = format!(r#"<!--文--><p:{tag} xmlns:p="{p}">{common}</p:{tag}>"#);
            let part = xml::parse(43, xml.as_bytes(), xml::Limits::default()).unwrap();
            let typed = structure::validate(&part, profile, role, &[]).unwrap();
            assert_eq!(typed.root.xsd_type, ty);
            assert_eq!(typed.root.attr("show"), None);
            assert_eq!(
                typed.root.default_value("show"),
                (role == Role::Slide).then_some("true")
            );
            let ph = ["cSld", "spTree", "nvGrpSpPr", "nvPr", "ph"]
                .into_iter()
                .fold(&typed.root, |node, local| node.child(local).unwrap());
            assert!(ph.attributes.is_empty());
            assert_eq!(ph.default_value("idx"), Some("0"));
            assert_eq!(ph.default_value("type"), Some("obj"));
            let err = structure::validate(&part, profile, wrong, &[]).unwrap_err();
            assert_eq!(
                (err.part_id, err.kind, err.byte),
                (43, Fault::Invalid, xml.find("<p:").unwrap())
            );
        }
    }
    println!("typed API: Strict + Transitional, all 4 roles OK");
}
