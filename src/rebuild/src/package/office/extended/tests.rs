//! A9: invoke the same MCE and auxiliary pipeline as the office loader.
use super::*;

fn read(kind: &str, element: &str, body: &str) -> Result<(), LoadError> {
    let w = uri(Profile::Transitional, "w");
    let declarations = format!(
        r#"xmlns:w="{w}" xmlns:m="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:x="http://schemas.microsoft.com/office/word/2012/wordml" xmlns:y="http://schemas.microsoft.com/office/word/2020/wordml/sdtdatahash" xmlns:q="http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing""#
    );
    let mut doc = Input {
        profile: Profile::Transitional,
        trial_safe: true,
        roots: BTreeMap::new(),
        links: BTreeMap::new(),
        main: "doc.xml".into(),
        types: BTreeMap::from([
            (
                "doc.xml".into(),
                format!("{MIME}wordprocessingml.document.main+xml"),
            ),
            (
                "aux.xml".into(),
                format!("{MIME}wordprocessingml.{kind}+xml"),
            ),
        ]),
    };
    let part = |id, value: String| Entry {
        id,
        bytes: value.into_bytes(),
    };
    let files = Files::from([
        (
            "doc.xml".into(),
            part(
                1,
                format!(r#"<w:document xmlns:w="{w}">{body}<w:body/></w:document>"#),
            ),
        ),
        (
            "aux.xml".into(),
            part(2, element.replace("DECL", &declarations)),
        ),
    ]);
    parse(&mut doc, &files)?;
    assert!(
        !doc.trial_safe,
        "new vocabulary must not extend the ID trial"
    );
    Ok(())
}

#[test]
fn a9_unused_font_declarations() {
    let closed = r#"<w:fonts DECL m:Ignorable="x y"/>"#;
    read("fontTable", closed, "").unwrap();
    read("styles", r#"<w:styles DECL m:Ignorable="x"/>"#, "").unwrap();
    assert!(read(
        "styles",
        r#"<w:styles DECL m:Ignorable="x"><x:unknown/></w:styles>"#,
        ""
    )
    .is_err());
    for invalid in [
        closed.replace("x y", "unknown"),
        closed.replace("x y", "w"),
        closed.replace("x y", ""),
        closed.replace("/>", r#" y:flag="1"/>"#),
        closed.replace("/>", "><x:flag/></w:fonts>"),
        closed.replace("/>", r#" m:MustUnderstand="x"/>"#),
        closed.replace("/>", "><w:unknown/></w:fonts>"),
    ] {
        assert!(read("fontTable", &invalid, "").is_err(), "{invalid}");
    }
}

#[test]
fn a9_numbering_no_restart() {
    let value = r#"<w:numbering DECL m:Ignorable="x q"><w:abstractNum w:abstractNumId="1" x:restartNumberingAfterBreak="0"><w:multiLevelType w:val="hybridMultilevel"/><w:lvl w:ilvl="0" w:tentative="1"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="*"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num></w:numbering>"#;
    read("numbering", value, "").unwrap();
    for invalid in [
        value.replace("x q", "q"),
        value.replace(r#"m:Ignorable="x q""#, ""),
        value.replace(
            "<w:abstractNum ",
            r#"<w:abstractNum xmlns:x="urn:changed" "#,
        ),
        value.replace(
            "</w:abstractNum>",
            r#"<w:lvl w:ilvl="00"/></w:abstractNum>"#,
        ),
        value.replace(
            "</w:numbering>",
            r#"<w:num w:numId="01"><w:abstractNumId w:val="1"/></w:num></w:numbering>"#,
        ),
        value.replace("x q", "x bad"),
        value.replace("x:restartNumberingAfterBreak", "x:unknown"),
        value.replace(
            "x:restartNumberingAfterBreak",
            "q:restartNumberingAfterBreak",
        ),
        value.replace(r#"Break="0""#, r#"Break="1""#),
        value
            .replace("w:abstractNum w:abstractNumId", "w:num w:abstractNumId")
            .replace("</w:abstractNum>", "</w:num>"),
        value.replace(r#"abstractNumId="1""#, r#"abstractNumId="3""#),
        value.replace("w:tentative=\"1\"", "w:tentative=\"-1\""),
        value.replace("w:ilvl=\"0\"", "w:ilvl=\"9\""),
        value.replace("w:startOverride", "w:unknown"),
        value.replace("w:numId=\"1\"", "w:numId=\"z\""),
        value.replace("</w:num>", "<w:abstractNumId w:val=\"1\"/></w:num>"),
        value.replace("</w:numbering>", "<w:unknown/></w:numbering>"),
    ] {
        assert!(read("numbering", &invalid, "").is_err(), "{invalid}");
    }
}

#[test]
fn a9_settings_false_and_background() {
    let value = r#"<w:settings DECL m:Ignorable="x q"><w:displayBackgroundShape/><w:defaultTabStop w:val="720"/><w:evenAndOddHeaders w:val="false"/><w:compat><w:compatSetting w:val="15" w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word"/></w:compat></w:settings>"#;
    read("settings", value, "").unwrap();
    read(
        "settings",
        r#"<w:settings DECL><w:evenAndOddHeaders w:val="0"/></w:settings>"#,
        "",
    )
    .unwrap();
    assert!(read("settings", value, r#"<w:background w:color="888888"/>"#).is_err());
    for invalid in [
        value.replace("x q", "x unknown"),
        value.replace("false", "true"),
        value.replace("false", "00"),
        value.replace("w:val=\"false\"", ""),
        value.replace("w:val=\"false\"", "val=\"false\""),
        value.replace("w:val=\"false\"", "w:val=\"false\" w:bad=\"1\""),
        value.replace(
            "</w:settings>",
            "<w:evenAndOddHeaders w:val=\"0\"/></w:settings>",
        ),
        value.replace("</w:settings>", "<w:updateFields/></w:settings>"),
        value.replace("</w:settings>", "<w:unknown/></w:settings>"),
        value.replace(
            "w:displayBackgroundShape/>",
            "w:displayBackgroundShape><w:compat/></w:displayBackgroundShape>",
        ),
    ] {
        assert!(read("settings", &invalid, "").is_err(), "{invalid}");
    }
}
