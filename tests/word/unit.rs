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
    let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
    let mut put = |name: &str, xml: String| {
        zip.start_file(name, FileOptions::default()).unwrap();
        zip.write_all(xml.as_bytes()).unwrap();
    };
    let mut types = format!(
        r#"<Types xmlns="{PKG}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="{MIME}.document.main+xml"/>"#
    );
    if let Some((kind, contents)) = part {
        types.push_str(&format!(
            r#"<Override PartName="/word/{kind}.xml" ContentType="{MIME}.{kind}+xml"/>"#
        ));
        put(
            "word/_rels/document.xml.rels",
            format!(
                r#"<Relationships xmlns="{PKG}/relationships"><Relationship Id="r2" Type="{REL}/{kind}" Target="{kind}.xml"/></Relationships>"#
            ),
        );
        put(
            &format!("word/{kind}.xml"),
            format!(r#"<w:{kind} xmlns:w="{NS}">{contents}</w:{kind}>"#),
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
    assert_eq!(values, ["3. 確認", "4. 承認"]);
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
