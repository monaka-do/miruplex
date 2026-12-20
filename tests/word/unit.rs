//! Synthetic packages only. Check the reader's output before the Worker can filter it.
use crate::{error::PreviewError, reader, Response};
use serde_json::Value;
use std::io::{Cursor, Write};
use zip::{write::FileOptions, ZipWriter};

const NS: &str = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const REL: &str = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const PKG: &str = "http://schemas.openxmlformats.org/package/2006";
const MIME: &str = "application/vnd.openxmlformats-officedocument.wordprocessingml";

fn docx(body: &str, part: Option<(&str, &str)>) -> Vec<u8> {
    package(body, part.as_slice())
}

fn package(body: &str, parts: &[(&str, &str)]) -> Vec<u8> {
    let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
    let mut put = |name: &str, xml: String| {
        zip.start_file(name, FileOptions::default()).unwrap();
        zip.write_all(xml.as_bytes()).unwrap();
    };
    let mut types = format!(
        r#"<Types xmlns="{PKG}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="{MIME}.document.main+xml"/>"#
    );
    let mut relations = String::new();
    for &(kind, contents) in parts {
        types.push_str(&format!(
            r#"<Override PartName="/word/{kind}.xml" ContentType="{MIME}.{kind}+xml"/>"#
        ));
        relations.push_str(&format!(
            r#"<Relationship Id="r-{kind}" Type="{REL}/{kind}" Target="{kind}.xml"/>"#
        ));
        put(
            &format!("word/{kind}.xml"),
            format!(r#"<w:{kind} xmlns:w="{NS}">{contents}</w:{kind}>"#),
        );
    }
    if !parts.is_empty() {
        put(
            "word/_rels/document.xml.rels",
            format!(r#"<Relationships xmlns="{PKG}/relationships">{relations}</Relationships>"#),
        );
    }
    put("[Content_Types].xml", types + "</Types>");
    put(
        "_rels/.rels",
        format!(
            r#"<Relationships xmlns="{PKG}/relationships"><Relationship Id="r1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>"#
        ),
    );
    put(
        "word/document.xml",
        format!(r#"<w:document xmlns:w="{NS}"><w:body>{body}</w:body></w:document>"#),
    );
    zip.finish().unwrap().into_inner()
}

fn read(body: &str, part: Option<(&str, &str)>) -> Value {
    let reply = reader::read(docx(body, part)).unwrap();
    assert!(!reply.to_string().contains("SECRET"));
    reply
}

fn text(p: &Value) -> String {
    p["runs"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["text"].as_str().unwrap())
        .collect()
}

#[test]
fn ct_156_direct_hidden() {
    let data = read(
        r#"<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>SECRET</w:t></w:r>
        <w:r><w:rPr><w:vanish w:val="off"/></w:rPr><w:t>公開</w:t></w:r></w:p>"#,
        None,
    );
    assert_eq!(text(&data["blocks"][0]), "公開");
}

#[test]
fn ct_157_inherited_hidden() {
    let styles = r#"<w:style w:type="character" w:styleId="Hidden"><w:rPr><w:vanish/></w:rPr></w:style>
        <w:style w:type="character" w:styleId="Child"><w:basedOn w:val="Hidden"/></w:style>"#;
    let data = read(
        r#"<w:p><w:r><w:t>公開</w:t></w:r><w:r><w:rPr><w:rStyle w:val="Child"/></w:rPr>
        <w:t>SECRET</w:t></w:r></w:p>"#,
        Some(("styles", styles)),
    );
    assert_eq!(text(&data["blocks"][0]), "公開");
}

#[test]
fn ct_157_nearest_explicit_style() {
    for (flag, want) in [(1, "OK"), (0, "OKMASK")] {
        let styles = format!(
            r#"<w:style w:type="character" w:styleId="A"><w:rPr><w:vanish/></w:rPr></w:style>
        <w:style w:type="character" w:styleId="B"><w:basedOn w:val="A"/><w:rPr><w:vanish w:val="{flag}"/></w:rPr></w:style>"#
        );
        let result = read(
            r#"<w:p><w:r><w:t>OK</w:t></w:r><w:r><w:rPr><w:rStyle w:val="B"/></w:rPr><w:t>MASK</w:t></w:r></w:p>"#,
            Some(("styles", &styles)),
        );
        assert_eq!(text(&result["blocks"][0]), want);
    }
}

#[test]
fn ct_158_final_revision() {
    let data = read(
        r#"<w:p><w:r><w:t>期限</w:t></w:r>
        <w:del w:id="1" w:author="A"><w:r><w:delText>SECRET</w:delText></w:r></w:del>
        <w:ins w:id="2" w:author="A"><w:r><w:t>明日</w:t></w:r></w:ins></w:p>"#,
        None,
    );
    assert_eq!(text(&data["blocks"][0]), "期限明日");
}

#[test]
fn ct_159_numbered_paragraphs() {
    let numbering = r#"<w:abstractNum w:abstractNumId="5"><w:lvl w:ilvl="0"><w:start w:val="3"/>
        <w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
        <w:num w:numId="2"><w:abstractNumId w:val="5"/></w:num>"#;
    let paragraph = |s| {
        format!(
            r#"<w:p><w:pPr><w:numPr><w:numId w:val="2"/></w:numPr></w:pPr><w:r><w:t>{s}</w:t></w:r></w:p>"#
        )
    };
    let body = paragraph("確認") + &paragraph("承認");
    let data = read(&body, Some(("numbering", numbering)));
    let values: Vec<_> = data["blocks"]
        .as_array()
        .unwrap()
        .iter()
        .map(text)
        .collect();
    assert_eq!(values, ["3.\t確認", "4.\t承認"]);
    for (kind, sep) in [("tab", "\t"), ("space", " "), ("nothing", "")] {
        let nums = numbering.replace(
            "<w:lvlText",
            &format!(r#"<w:suff w:val="{kind}"/><w:lvlText"#),
        );
        let data = read(&body, Some(("numbering", &nums)));
        assert_eq!(text(&data["blocks"][1]), format!("4.{sep}承認"));
    }
}

#[test]
fn ct_160_spanned_header() {
    let data = read(
        r#"<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>
        <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p/></w:tc>
        <w:tc><w:p><w:r><w:t>金額</w:t></w:r></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p/></w:tc><w:tc><w:p/></w:tc>
        <w:tc><w:p><w:r><w:t>50円</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"#,
        None,
    );
    let rows = &data["blocks"][0]["rows"];
    assert_eq!(rows[0][0]["span"], 2);
    assert_eq!(text(&rows[0][1]["paragraphs"][0]), "金額");
    assert_eq!(text(&rows[1][2]["paragraphs"][0]), "50円");
}

#[test]
fn ct_161_ambiguous_alternate_is_rejected() {
    let package = docx(
        r#"<w:p><w:r><w:rPr>
        <mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:x="urn:unknown">
        <mc:Choice Requires="x"><x:prop/></mc:Choice><mc:Fallback><w:vanish/></mc:Fallback>
        </mc:AlternateContent></w:rPr><w:t>SECRET</w:t></w:r></w:p>"#,
        None,
    );
    assert_eq!(
        reader::read(package),
        Err(PreviewError::UnsupportedDocument)
    );
}

#[test]
fn ct_162_deleted_row() {
    let data = read(
        r#"<w:tbl><w:tr><w:trPr><w:del w:id="1" w:author="X"/></w:trPr>
        <w:tc><w:p><w:r><w:t>SECRET</w:t></w:r></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:r><w:t>公開</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"#,
        None,
    );
    let rows = data["blocks"][0]["rows"].as_array().unwrap();
    assert_eq!(rows.len(), 1);
    assert_eq!(text(&rows[0][0]["paragraphs"][0]), "公開");
}

#[test]
fn ct_163_field_instruction() {
    let data = read(
        r#"<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>
        <w:r><w:t>SECRET</w:t></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>
        <w:r><w:t>結果</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>"#,
        None,
    );
    assert_eq!(text(&data["blocks"][0]), "結果");
    assert_eq!(
        data["omissions"],
        serde_json::json!([{"block":1, "kind":"field"}])
    );
}

#[test]
fn ct_164_cached_controls() {
    let wrap = |xml: &str| {
        format!(
            r#"<w:sdt><w:sdtPr><w:alias w:val="SECRET"/><w:showingPlcHdr/></w:sdtPr>
        <w:sdtContent>{xml}</w:sdtContent></w:sdt>"#
        )
    };
    let line =
        wrap("<w:r><w:t>確認</w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr><w:t>SECRET</w:t></w:r>");
    let paragraphs = wrap(&format!("<w:p/><w:p>{line}</w:p>"));
    let cell = wrap("<w:tc><w:p><w:r><w:t>東</w:t></w:r></w:p></w:tc>");
    let body = format!(
        "{paragraphs}<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>
        <w:tr>{cell}<w:tc><w:p/></w:tc></w:tr></w:tbl>"
    );
    let result = read(&body, None);
    assert_eq!(text(&result["blocks"][1]), "確認");
    let row = &result["blocks"][2]["rows"][0];
    assert_eq!(row.as_array().unwrap().len(), 2);
    assert_eq!(text(&row[0]["paragraphs"][0]), "東");
    for bad in [
        body.replace("<w:gridCol/>", "<w:gridCol/><w:gridCol/>"),
        body.replace("<w:showingPlcHdr/>", "<w:dataBinding/>"),
        body.replace("<w:sdtContent>", "<w:sdtContent/><w:sdtContent>"),
        body.replace("<w:showingPlcHdr/>", "<w:rPr><w:vanish/></w:rPr>"),
    ] {
        assert!(reader::read(docx(&bad, None)).is_err());
    }
}

#[test]
fn ct_165_style_bullet_requires_matching_level() {
    let body = r#"<w:p><w:pPr><w:pStyle w:val="Sub"/></w:pPr><w:r><w:t>一覧</w:t></w:r></w:p>
        <w:p><w:pPr><w:pStyle w:val="List"/></w:pPr><w:r><w:t>東</w:t></w:r></w:p>"#;
    let styles = r#"<w:style w:type="paragraph" w:styleId="Sub"><w:pPr><w:numPr>
        <w:ilvl w:val="1"/></w:numPr></w:pPr></w:style>
        <w:style w:type="paragraph" w:styleId="List"><w:pPr><w:numPr>
        <w:numId w:val="7"/></w:numPr></w:pPr></w:style>"#;
    let nums = r#"<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0">
        <w:numFmt w:val="bullet"/><w:pStyle w:val="List"/><w:lvlText w:val="&#xF0B7;"/>
        <w:rPr><w:rFonts w:ascii="Symbol"/></w:rPr></w:lvl></w:abstractNum>
        <w:num w:numId="7"><w:abstractNumId w:val="0"/></w:num>"#;
    let parse = |xml: &str| reader::read(package(body, &[("styles", styles), ("numbering", xml)]));
    let result = parse(nums).unwrap();
    assert_eq!(text(&result["blocks"][0]), "一覧");
    assert_eq!(text(&result["blocks"][1]), "•\t東");
    for bad in [
        nums.replace("Symbol", "Other"),
        nums.replace("List", "Other"),
        nums.replace("</w:num>", r#"<w:lvlOverride w:ilvl="0"/></w:num>"#),
        nums.replace(
            "</w:abstractNum>",
            r#"<w:lvl w:ilvl="1"><w:pStyle w:val="List"/></w:lvl></w:abstractNum>"#,
        ),
    ] {
        assert_eq!(parse(&bad), Err(PreviewError::UnsupportedDocument));
    }
}

#[test]
fn response_limit_includes_json_quotes() {
    const LIMIT: usize = 4 << 20;
    let mut out = Vec::new();
    let mut text = "x".repeat(LIMIT - 2);
    serde_json::to_writer(Response(&mut out), &text).unwrap();
    assert_eq!(out.len(), LIMIT);
    out.clear();
    text.push('x');
    let error = serde_json::to_writer(Response(&mut out), &text).unwrap_err();
    assert_eq!(error.io_error_kind(), Some(std::io::ErrorKind::WriteZero));
    assert!(out.len() <= LIMIT);
}
