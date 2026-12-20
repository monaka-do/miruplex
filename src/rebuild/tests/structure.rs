//! L2 / CT-161・164。独立した合成断片で構造だけを検査。
use rebuild_xml::{structure::validate, xml, Fault, Profile, Role};
use Profile::{Strict, Transitional};
use Role::{Document, Layout, Slide, Worksheet};

fn uri(profile: Profile, name: &str) -> String {
    match profile {
        Strict => format!("http://purl.oclc.org/ooxml/{name}/main"),
        Transitional => format!("http://schemas.openxmlformats.org/{name}/2006/main"),
    }
}

fn result(profile: Profile, role: Role, input: &str) -> Result<(), Fault> {
    let doc = xml::parse(31, input.as_bytes(), xml::Limits::default()).unwrap();
    validate(&doc, profile, role, &[]).map(|_| ()).map_err(|e| {
        assert_eq!(e.part_id, 31);
        assert!(e.byte < input.len());
        e.kind
    })
}

fn table(profile: Profile, contents: &str) -> String {
    format!(
        r#"<document xmlns="{0}" xmlns:k="{0}"><body><tbl>{contents}</tbl></body></document>"#,
        uri(profile, "wordprocessingml")
    )
}

#[test]
fn table_order_occurrences_and_qualified_attributes() {
    for profile in [Strict, Transitional] {
        let check = |body: &str| result(profile, Document, &table(profile, body));
        assert_eq!(check("<tblPr/><tblGrid/><tr><tc/><tc/></tr>"), Ok(()));
        for body in [
            "<tblGrid/><tblPr/>",
            "<tblPr/>",
            "<tblPr/><tblGrid/><tblGrid/>",
            "<tblPr/><tblGrid/><tr><tc><tcPr><gridSpan val='1'/></tcPr></tc></tr>",
            "<tblPr/><tblGrid/><tr><tc><tcPr><gridSpan/></tcPr></tc></tr>",
            "<tblPr/><tblGrid/><tr><tc><p/><tcPr/></tc></tr>",
        ] {
            assert_eq!(check(body), Err(Fault::Invalid));
        }
        assert_eq!(check("<tblPr/><tblGrid/><tr><tc><tcPr><gridSpan k:val='+10000000000000000000000000000000000000000'/></tcPr></tc></tr>"),Ok(()));
        for (value, ok) in [
            (" 1pt ", false),
            ("1pt", true),
            ("-1pt", false),
            (" 1 ", true),
            ("18446744073709551615", true),
            ("18446744073709551616", false),
        ] {
            assert_eq!(
                check(&format!(
                    "<tblPr/><tblGrid><gridCol k:w='{value}'/></tblGrid>"
                ))
                .is_ok(),
                ok
            );
        }
        assert_eq!(
            check("<tblPr/><tblGrid/><tr><tc><p><r><t xml:space='preserve'/></r></p></tc></tr>"),
            Err(Fault::Unsupported)
        );
    }
}

fn sheet(profile: Profile, body: &str) -> String {
    format!(
        r#"<worksheet xmlns="{}"><sheetData>{body}</sheetData></worksheet>"#,
        uri(profile, "spreadsheetml")
    )
}

#[test]
fn omitted_values_do_not_replace_explicit_values() {
    for profile in [Strict, Transitional] {
        let input = sheet(
            profile,
            "<row r=' -0 '><c r='A0'/><c s='0' t='n'><v> 0 </v></c></row>",
        );
        let doc = xml::parse(65, input.as_bytes(), xml::Limits::default()).unwrap();
        let part = validate(&doc, profile, Worksheet, &[]).unwrap();
        let row = part.root.child("sheetData").unwrap().child("row").unwrap();
        assert_eq!(row.attr("r"), Some("-0"));
        assert_eq!(row.attributes[0].source.value, " -0 ");
        assert_eq!(row.attributes[0].source.byte, input.find("r='").unwrap());
        assert_eq!(row.children.len(), 2);
        let c = &row.children[0];
        assert_eq!(c.start.byte, input.find("<c ").unwrap());
        assert_eq!(c.xsd_type, "x:CT_Cell");
        assert_eq!(c.attr("r"), Some("A0"));
        assert_eq!(c.attr("s"), None);
        assert_eq!(c.declared_type("s"), Some("xsd:unsignedInt"));
        assert_eq!(c.default_value("s"), Some("0"));
        assert_eq!(c.default_value("t"), Some("n"));
        assert_eq!(row.children[1].attr("s"), Some("0"));
        assert_eq!(row.children[1].attr("t"), Some("n"));
        assert_eq!(row.children[1].child("v").unwrap().text, " 0 ");
    }
}

#[test]
fn worksheet_boundaries_and_profile_specific_enumerations() {
    for profile in [Strict, Transitional] {
        let check = |body: &str| result(profile, Worksheet, &sheet(profile, body));
        assert_eq!(
            check("<row r='4294967295' outlineLevel='255' hidden=' 0 '/>"),
            Ok(())
        );
        for body in [
            "<row r='4294967296'/>",
            "<row r='-1'/>",
            "<row outlineLevel='256'/>",
            "<row hidden='off'/>",
            "<row><c t=' n '/></row>",
            "<row><c><v/><v/></c></row>",
            "<row xmlns='urn:foreign'/>",
            "<row><c/>oops</row>",
            "<row ht='1e'/>",
        ] {
            assert_eq!(check(body), Err(Fault::Invalid), "{body}");
        }
        assert_eq!(check("<row><c t='d'/></row>").is_ok(), profile == Strict);
        assert_eq!(check("<row><c><f/></c></row>"), Err(Fault::Unsupported));
    }
}

fn presentation(profile: Profile, tag: &str, shape: &str) -> String {
    format!(
        r#"<{tag} xmlns="{}" xmlns:d="{}"><cSld><spTree>
      <nvGrpSpPr><cNvPr id="1" name="G"/><cNvGrpSpPr/><nvPr/></nvGrpSpPr>
      <grpSpPr/><sp><nvSpPr><cNvPr id="2" name="S"/><cNvSpPr/><nvPr><ph idx="4" type="ctrTitle"/></nvPr></nvSpPr>
      <spPr>{shape}</spPr></sp></spTree></cSld></{tag}>"#,
        uri(profile, "presentationml"),
        uri(profile, "drawingml")
    )
}

#[test]
fn presentation_roles_and_vocabulary_mixing() {
    for (profile, other) in [(Strict, Transitional), (Transitional, Strict)] {
        for (tag, role, wrong) in [("sld", Slide, Layout), ("sldLayout", Layout, Slide)] {
            let input = presentation(profile, tag, "<d:solidFill/>");
            assert_eq!(result(profile, role, &input), Ok(()));
            assert_eq!(result(profile, wrong, &input), Err(Fault::Invalid));
            assert_eq!(result(other, role, &input), Err(Fault::Invalid));
            let mixed = input.replace(&uri(profile, "drawingml"), &uri(other, "drawingml"));
            assert_eq!(result(profile, role, &mixed), Err(Fault::Invalid));
            for bad in [
                input.replace("ctrTitle", "invented"),
                input.replace("idx=\"4\"", "idx=\"-1\""),
                input.replace("name=\"G\"", ""),
            ] {
                assert_eq!(result(profile, role, &bad), Err(Fault::Invalid));
            }
        }
    }
}

#[test]
fn drawing_choices_ranges_and_empty_content() {
    for profile in [Strict, Transitional] {
        let check = |shape: &str| result(profile, Slide, &presentation(profile, "sld", shape));
        for shape in ["<d:xfrm><d:off x='-27273042329600' y='27273042316900'/><d:ext cx='0' cy='27273042316900'/></d:xfrm>",
            "<d:xfrm><d:off x='-1.5mm' y=' +1 '/></d:xfrm>", "<d:noFill/>", "<d:solidFill> </d:solidFill>",
            "<d:prstGeom prst=' rect '/><d:solidFill><d:srgbClr val='aaBB99'/></d:solidFill>"]{
            assert_eq!(check(shape),Ok(()),"{shape}");
        }
        for shape in [
            "<d:noFill> </d:noFill>",
            "<d:xfrm><d:off x=' 1cm ' y='1'/></d:xfrm>",
            "<d:xfrm><d:off x='-27273042329601' y='0'/></d:xfrm>",
            "<d:xfrm><d:ext cx='1' cy='27273042316901'/></d:xfrm>",
            "<d:noFill/><d:solidFill/>",
            "<d:solidFill><d:srgbClr val='CC000'/></d:solidFill>",
            "<d:prstGeom prst='unknown'/>",
            "<d:prstGeom prst='rect'/><d:xfrm/>",
        ] {
            assert_eq!(check(shape), Err(Fault::Invalid), "{shape}");
        }
    }
}

#[test]
fn only_selected_mce_branch_is_type_checked() {
    let sheet = sheet(
        Strict,
        r#"<m:AlternateContent xmlns:m="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:f="urn:feature">
      <m:Choice Requires="f"><row r="oops"/></m:Choice><m:Fallback><row r="2"/></m:Fallback>
      </m:AlternateContent>"#,
    );
    let doc = xml::parse(1, sheet.as_bytes(), xml::Limits::default()).unwrap();
    let part = validate(&doc, Strict, Worksheet, &[]).unwrap();
    let rows = &part.root.child("sheetData").unwrap().children;
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0].attr("r"), Some("2"));
    let err = validate(&doc, Strict, Worksheet, &["urn:feature"]).unwrap_err();
    assert_eq!(err.kind, Fault::Invalid);
    assert_eq!(err.byte, sheet.find("r=\"oops\"").unwrap());
}
