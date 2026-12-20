//! docs/rebuild/layers.md 1.2 共通契約。既定ファイル名や連番に依存しない対照。
use rebuild_xml::{package::open, Fault, Profile, Role};
use std::io::{Cursor, Write};
use zip::{write::FileOptions, CompressionMethod, ZipWriter};

type Files<'a> = Vec<(&'a str, String)>;
const R: &str = "http://purl.oclc.org/ooxml/officeDocument/relationships";
const RP: &str = "http://schemas.openxmlformats.org/package/2006/relationships";
const ROOT: &str = "_rels/.rels";
const TYPES: &str = "[Content_Types].xml";

fn zip(files: &Files, method: CompressionMethod) -> Vec<u8> {
    let mut z = ZipWriter::new(Cursor::new(Vec::new()));
    for (path, body) in files {
        z.start_file(*path, FileOptions::default().compression_method(method))
            .unwrap();
        z.write_all(body.as_bytes()).unwrap();
    }
    z.finish().unwrap().into_inner()
}

fn pack(files: &Files) -> Vec<u8> {
    zip(files, CompressionMethod::Deflated)
}

fn rels(rows: &[(&str, &str, &str)]) -> String {
    let mut s = format!(r#"<r:Relationships xmlns:r="{RP}">"#);
    for (id, kind, target) in rows {
        s.push_str(&format!(
            r#"<r:Relationship Type="{R}/{kind}" Id="{id}" Target="{target}"/>"#
        ));
    }
    s + "</r:Relationships>"
}

fn document<'a>(parts: &[(&'a str, &str, &str)]) -> Files<'a> {
    let mut manifest = r#"<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default ContentType="application/vnd.openxmlformats-package.relationships+xml" Extension="rels"/>"#.to_owned();
    let mut files = vec![(ROOT, rels(&[("same", "officeDocument", parts[0].0)]))];
    for &(path, kind, content) in parts {
        manifest.push_str(&format!(r#"<Override ContentType="application/vnd.openxmlformats-officedocument.{kind}+xml" PartName="/{path}"/>"#));
        files.push((path, content.to_owned()));
    }
    files.push((TYPES, manifest + "</Types>"));
    files
}

fn word() -> Files<'static> {
    document(&[(
        "custom.xml",
        "wordprocessingml.document.main",
        r#"<document xmlns="http://purl.oclc.org/ooxml/wordprocessingml/main"/>"#,
    )])
}

fn excel() -> Files<'static> {
    let book = format!(
        r#"<workbook xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main" xmlns:x="{R}">
    <sheets><sheet sheetId="3" x:id="same" name="x"/></sheets></workbook>"#
    );
    let mut files = document(&[
        ("a/b.xml", "spreadsheetml.sheet.main", &book),
        ("c.xml", "spreadsheetml.worksheet", "<worksheet/>"),
    ]);
    files.push((
        "a/_rels/b.xml.rels",
        rels(&[("same", "worksheet", "../c.xml")]),
    ));
    files
}

fn ppt() -> Files<'static> {
    let ns = format!(r#"xmlns="http://purl.oclc.org/ooxml/presentationml/main" xmlns:x="{R}""#);
    let slides = format!(
        r#"<presentation {ns}>
        <sldMasterIdLst><sldMasterId id="2147483648" x:id="same"/></sldMasterIdLst>
        <sldIdLst><sldId id="257" x:id="other"/></sldIdLst>
        <sldSz cx="9144000" cy="6858000"/><notesSz cx="6858000" cy="9144000"/></presentation>"#
    );
    let master = format!(
        r#"<sldMaster {ns}>
        <cSld><spTree><nvGrpSpPr><cNvPr id="1" name=""/><cNvGrpSpPr/><nvPr/></nvGrpSpPr><grpSpPr/></spTree></cSld>
        <clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
        <sldLayoutIdLst><sldLayoutId id="2147483649" x:id="same"/></sldLayoutIdLst></sldMaster>"#
    );
    let mut files = document(&[
        ("p.xml", "presentationml.presentation.main", &slides),
        ("q/m.xml", "presentationml.slideMaster", &master),
        ("q/l.xml", "presentationml.slideLayout", "<sldLayout/>"),
        ("s.xml", "presentationml.slide", "<sld/>"),
    ]);
    files.extend([
        (
            "_rels/p.xml.rels",
            rels(&[
                ("other", "slide", "/s.xml"),
                ("same", "slideMaster", "q/m.xml"),
            ]),
        ),
        (
            "_rels/s.xml.rels",
            rels(&[("same", "slideLayout", "q/l.xml")]),
        ),
        (
            "q/_rels/l.xml.rels",
            rels(&[("same", "slideMaster", "m.xml")]),
        ),
        (
            "q/_rels/m.xml.rels",
            rels(&[("same", "slideLayout", "l.xml")]),
        ),
    ]);
    files
}

fn set_profile(files: &mut Files, profile: Profile) {
    if profile == Profile::Transitional {
        for (_, xml) in files {
            for kind in [
                "officeDocument",
                "spreadsheetml",
                "presentationml",
                "wordprocessingml",
                "drawingml",
            ] {
                *xml = xml.replace(
                    &format!("http://purl.oclc.org/ooxml/{kind}/"),
                    &format!("http://schemas.openxmlformats.org/{kind}/2006/"),
                );
            }
        }
    }
}

fn change(files: &mut Files, path: &str, old: &str, new: &str) {
    let body = &mut files.iter_mut().find(|f| f.0 == path).unwrap().1;
    assert!(body.contains(old), "{path} {old}");
    *body = body.replacen(old, new, 1);
}

fn reject(base: &Files, cases: &[(&str, &str, &str)]) {
    for &(path, old, new) in cases {
        let mut files = base.clone();
        change(&mut files, path, old, new);
        assert!(open(&pack(&files)).is_err(), "{path} {old} -> {new}");
    }
}

#[test]
fn profiles_roles_source_scoped_ids_and_legal_round_trip() {
    for method in [CompressionMethod::Stored, CompressionMethod::Deflated] {
        for profile in [Profile::Transitional, Profile::Strict] {
            for (mut files, role) in [
                (excel(), Role::Worksheet),
                (word(), Role::Document),
                (ppt(), Role::Slide),
            ] {
                set_profile(&mut files, profile);
                let p = open(&zip(&files, method)).unwrap();
                assert_eq!((p.profile, p.role), (profile, role));
                assert!(p.theme.is_none());
                assert_eq!(p.master.is_some(), role == Role::Slide);
                match role {
                    Role::Slide => {
                        assert_eq!(p.content, b"<sld/>");
                        assert_eq!(p.layout.unwrap(), b"<sldLayout/>");
                    }
                    Role::Worksheet => assert_eq!(p.content, b"<worksheet/>"),
                    Role::Document => assert_eq!(p.content, files[1].1.as_bytes()),
                    _ => unreachable!(),
                }
            }
        }
    }
}

#[test]
fn missing_each_required_part_or_edge() {
    for files in [ppt(), excel(), word()] {
        for i in 0..files.len() {
            let mut missing = files.clone();
            let (path, _) = missing.remove(i);
            assert!(open(&pack(&missing)).is_err(), "{path}");
        }
    }
    let mut files = ppt();
    let master_only = rels(&[("same", "slideMaster", "q/m.xml")]);
    let slide_only = rels(&[("other", "slide", "/s.xml")]);
    for sole in [master_only, slide_only] {
        files
            .iter_mut()
            .find(|f| f.0 == "_rels/p.xml.rels")
            .unwrap()
            .1 = sole;
        assert!(open(&pack(&files)).is_err());
    }
}

#[test]
fn reversed_ids_role_type_or_target_and_broken_return() {
    let mut files = ppt();
    change(&mut files, "p.xml", "x:id=\"same\"", "x:id=\"other\"");
    change(
        &mut files,
        "p.xml",
        "257\" x:id=\"other\"",
        "257\" x:id=\"same\"",
    );
    assert!(open(&pack(&files)).is_err());
    reject(
        &ppt(),
        &[
            ("_rels/p.xml.rels", "/s.xml", "q/l.xml"),
            ("_rels/p.xml.rels", "/slide\"", "/slideLayout\""),
            ("_rels/s.xml.rels", "q/l.xml", "q/m.xml"),
            ("_rels/s.xml.rels", "/slideLayout", "/slideMaster"),
            ("q/_rels/m.xml.rels", "l.xml", "../s.xml"),
            ("q/_rels/l.xml.rels", "m.xml", "l.xml"),
            ("q/m.xml", "x:id=\"same\"", "x:id=\"other\""),
            (TYPES, "presentationml.slideLayout", "presentationml.slide"),
        ],
    );
}

#[test]
fn duplicate_and_unknown_links_or_parts() {
    let mut files = ppt();
    files.push(("q/L.xml", "<extra/>".into()));
    assert_eq!(open(&pack(&files)).unwrap_err(), Fault::Invalid);
    files.pop();
    files.push(("q/l.xml", "<extra/>".into()));
    assert_eq!(open(&pack(&files)).unwrap_err(), Fault::Invalid);
    let extra = format!(
        r#"<r:Relationship Type="{R}/slideLayout" Id="second" Target="q/l.xml"/></r:Relationships>"#
    );
    reject(
        &ppt(),
        &[
            ("_rels/p.xml.rels", "Id=\"same\"", "Id=\"other\""),
            ("_rels/s.xml.rels", "</r:Relationships>", &extra),
            ("q/m.xml", "<cSld>", "<cSld><unknown/></cSld><cSld>"),
            (TYPES, "/q/l.xml", "/q/m.xml"),
            (TYPES, "</Types>", "<Other/></Types>"),
        ],
    );
}

#[test]
fn hidden_sheet_extensions_and_namespace_rebinding() {
    reject(
        &excel(),
        &[
            ("a/b.xml", "sheetId", r#"state="hidden" sheetId"#),
            ("a/b.xml", "sheetId", r#"state="veryHidden" sheetId"#),
            ("a/b.xml", "sheetId", r#"xmlns:x="urn:wrong" sheetId"#),
            ("a/b.xml", "x:id", "id"),
            ("a/b.xml", "same", "other"),
            ("a/b.xml", "</sheets>", "<sheet sheetId=\"2\"/></sheets>"),
            ("a/b.xml", "</workbook>", "<extLst/></workbook>"),
            ("a/b.xml", "<sheets>", "<sheets xmlns=\"urn:other\">"),
            ("a/_rels/b.xml.rels", "/worksheet", "/sheet"),
            ("a/_rels/b.xml.rels", RP, "urn:other"),
            (TYPES, "2006/content-types", "2007/content-types"),
            (TYPES, "<Types", "<!DOCTYPE Types><Types"),
            (
                ROOT,
                R,
                "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
            ),
        ],
    );
}

#[test]
fn external_alias_and_escape() {
    reject(
        &word(),
        &[
            (ROOT, "Target=", r#"TargetMode="External" Target="#),
            (
                ROOT,
                "Target=",
                r#"xml:base="https://example.invalid/" Target="#,
            ),
            (ROOT, "custom.xml", "//custom.xml"),
            (ROOT, "custom.xml", "../custom.xml"),
        ],
    );
    for path in [
        "../a.xml",
        "/a.xml",
        "a//a.xml",
        "a\\a.xml",
        "a%2fb.xml",
        "a.xml#f.xml",
        "http://example.invalid/a.xml",
    ] {
        let mut files = word();
        change(&mut files, ROOT, "custom.xml", path);
        change(&mut files, TYPES, "custom.xml", path);
        files[1].0 = path;
        assert!(open(&pack(&files)).is_err(), "{path}");
    }
}

#[test]
fn metadata_errors_retain_opaque_id_and_offset() {
    use rebuild_xml::package::open_detailed;
    for (path, before, after, kind) in [
        (
            TYPES,
            "<Types",
            "  <!DOCTYPE Types><Types",
            Fault::Forbidden,
        ),
        (
            ROOT,
            "Target=",
            r#"TargetMode="External" Target="#,
            Fault::Forbidden,
        ),
        (
            ROOT,
            "custom.xml",
            "https://example.invalid/custom.xml",
            Fault::Forbidden,
        ),
        ("a/b.xml", "</sheets>", "</bad>", Fault::Invalid),
    ] {
        let mut files = if path == "a/b.xml" { excel() } else { word() };
        change(&mut files, path, before, after);
        let err = open_detailed(&pack(&files)).unwrap_err();
        assert_eq!(err.kind, kind);
        let index = files.iter().position(|f| f.0 == path).unwrap();
        assert_eq!(err.part_id, index as u64 + 1);
        let xml = &files[index].1;
        let token = match kind {
            Fault::Invalid => "</bad>",
            Fault::Forbidden if path == TYPES => "<!DOCTYPE",
            _ => "<r:Relationship ",
        };
        assert_eq!(err.byte, xml.find(token).unwrap());
    }
    assert_eq!(open_detailed(&[]).unwrap_err().part_id, 0);
}

#[test]
fn header_agreement_bounds_and_crc() {
    for method in [CompressionMethod::Stored, CompressionMethod::Deflated] {
        let good = zip(&word(), method);
        let end = good.len() - 22;
        let c = u32::from_le_bytes(good[end + 16..end + 20].try_into().unwrap()) as usize;
        for offsets in [
            vec![30],         // 局所名
            vec![c + 46],     // 中央名
            vec![14, c + 16], // CRC を同時に偽る
            vec![22, c + 24], // 展開後長を同時に偽る
            vec![18, c + 20], // 圧縮長を同時に偽る
            vec![6, c + 8],   // 暗号化
            vec![c + 42],     // 局所開始位置
            vec![end + 16],   // 中央開始位置
            vec![end + 12],   // 中央長
        ] {
            let mut corrupt = good.clone();
            for &offset in &offsets {
                corrupt[offset] ^= 1;
            }
            assert!(open(&corrupt).is_err(), "{offsets:?}");
        }
        assert!(open(&good[..good.len() - 1]).is_err());
        assert!(open(&good).is_ok());
    }
}

#[test]
fn limits_and_recovery() {
    for n in [(1 << 20) - 1, 1 << 20, (1 << 20) + 1] {
        let err = open(&vec![0; n]).unwrap_err();
        assert_eq!(
            err,
            if n > 1 << 20 {
                Fault::Limit
            } else {
                Fault::Invalid
            }
        );
    }
    let mut files = word();
    for n in [11u16, 12, 13] {
        let mut bytes = pack(&files);
        let end = bytes.len() - 22;
        bytes[end + 8..end + 10].copy_from_slice(&n.to_le_bytes());
        bytes[end + 10..end + 12].copy_from_slice(&n.to_le_bytes());
        assert_eq!(
            open(&bytes).unwrap_err(),
            if n > 12 { Fault::Limit } else { Fault::Invalid }
        );
    }
    let per_file = 256 << 10;
    for n in [per_file - 1, per_file, per_file + 1] {
        files[1].1 = "x".repeat(n);
        if n <= per_file {
            assert_eq!(open(&pack(&files)).unwrap().content.len(), n);
        } else {
            assert_eq!(open(&pack(&files)).unwrap_err(), Fault::Limit);
        }
        // 本文以外の制御 XML へ到達する前に ZIP 全体で展開後長を検査。
        let mut many = vec![
            ("p.xml", String::new()),
            ("q.xml", String::new()),
            ("r.xml", String::new()),
        ];
        many[0].1 = "x".repeat(per_file);
        many[1].1 = "x".repeat(per_file);
        many[2].1 = "x".repeat(n.min(per_file));
        if n > per_file {
            many.push(("x.xml", "x".to_owned()));
        }
        assert_eq!(
            open(&pack(&many)).unwrap_err(),
            if n <= per_file {
                Fault::Invalid
            } else {
                Fault::Limit
            }
        );
    }
    let mut files = word();
    let old = files[0].1.clone();
    for n in [65535, 65536, 65537] {
        files[0].1 = old.clone() + &" ".repeat(n - old.len());
        let result = open(&pack(&files));
        if n <= 65536 {
            assert!(result.is_ok());
        } else {
            assert_eq!(result.unwrap_err(), Fault::Limit);
        }
    }
    assert!(open(&pack(&word())).is_ok());
}

#[test]
fn name_boundary_and_control_xml_limits() {
    for n in [191, 192, 193] {
        let name = "x".repeat(n - 4) + ".xml";
        let files = document(&[(&name, "wordprocessingml.document.main", "<document/>")]);
        let result = open(&pack(&files));
        if n > 192 {
            assert_eq!(result.unwrap_err(), Fault::Limit);
        } else {
            assert!(result.is_ok());
        }
    }
    // 制御 XML の不正構造は、L1 上限を通過してから OPC により拒否される。
    for (bound, kind) in [(12, "depth"), (128, "count"), (24, "attributes")] {
        for n in [bound - 1, bound, bound + 1] {
            let mut files = word();
            files[0].1 = match kind {
                "depth" => "<p>".repeat(n) + &"</p>".repeat(n),
                "count" => "<p>".to_owned() + &"<q/>".repeat(n - 1) + "</p>",
                _ => {
                    use std::fmt::Write as _;
                    let mut xml = String::from("<p ");
                    for i in 0..n {
                        write!(xml, "a{i}='1' ").unwrap();
                    }
                    xml + "/>"
                }
            };
            let err = open(&pack(&files)).unwrap_err();
            assert_eq!(err == Fault::Limit, n > bound, "{kind} {n}");
        }
        assert!(open(&pack(&word())).is_ok());
    }
}

// H1: 旧空 Master 限定の対照を同じ入力で検査。<sp/> は構造違反として
// L2 で拒否し、bg1="dk1" は許可して原文を変更せず渡す。
#[test]
fn master_drawing_and_color_map_are_validated_by_structure() {
    use rebuild_xml::{structure, xml};
    for profile in [Profile::Strict, Profile::Transitional] {
        for (old, new, valid) in [
            ("</spTree>", "<sp/></spTree>", false),
            ("bg1=\"lt1\"", "bg1=\"dk1\"", true),
            ("bg1=\"lt1\"", "", false),
        ] {
            let mut files = ppt();
            change(&mut files, "q/m.xml", old, new);
            set_profile(&mut files, profile);
            let raw = open(&pack(&files)).unwrap().master.unwrap();
            assert_eq!(
                raw,
                files
                    .iter()
                    .find(|f| f.0 == "q/m.xml")
                    .unwrap()
                    .1
                    .as_bytes()
            );
            let part = xml::parse(3, &raw, xml::Limits::default()).unwrap();
            let result = structure::validate(&part, profile, Role::Master, &[]);
            if valid {
                result.unwrap();
            } else {
                assert_eq!(result.unwrap_err().kind, Fault::Invalid);
            }
        }
    }
}

const MASTER_RELS: &str = "q/_rels/m.xml.rels";
const THEME: &str = "custom/t.xml";

fn themed() -> Files<'static> {
    let mut files = ppt();
    // Theme XML の中身は L2 側で検査。Presentation の Slide と同じ ID を別所有者で使う。
    files.push((
        THEME,
        r#"<theme xmlns="http://purl.oclc.org/ooxml/drawingml/main"/>"#.to_owned(),
    ));
    change(
        &mut files,
        TYPES,
        "</Types>",
        r#"<Override ContentType="application/vnd.openxmlformats-officedocument.theme+xml" PartName="/custom/t.xml"/></Types>"#,
    );
    let links = files.iter_mut().find(|f| f.0 == MASTER_RELS).unwrap();
    links.1 = rels(&[
        ("other", "theme", "../custom/t.xml"),
        ("same", "slideLayout", "l.xml"),
    ]);
    files
}

#[test]
fn optional_master_and_layout_numbers_never_replace_explicit_relationships() {
    for profile in [Profile::Strict, Profile::Transitional] {
        let mut base = themed();
        set_profile(&mut base, profile);
        for &(path, old) in &[("p.xml", "2147483648"), ("q/m.xml", "2147483649")] {
            for number in [
                "2147483648",
                "4294967295",
                " +02147483649 ",
                "&#xD;&#x9;+02147483648&#xA;",
            ] {
                let mut files = base.clone();
                change(&mut files, path, old, number);
                open(&pack(&files)).unwrap();
            }
            reject(
                &base,
                &[
                    (path, old, "2147483647"),
                    (path, old, "4294967296"),
                    (path, old, "1.5"),
                    (path, old, "+4294967296"),
                    (path, old, "21 47483649"),
                    (path, old, "&#xa0;2147483649"),
                    (path, old, "++2147483649"),
                    (path, old, "-2147483649"),
                    (path, old, ""),
                ],
            );
        }
        let mut slide = base.clone();
        change(&mut slide, "p.xml", r#"id="257""#, r#"id=" +00256 ""#);
        open(&pack(&slide)).unwrap();
        reject(
            &slide,
            &[
                ("p.xml", "+00256", "+00255"),
                ("p.xml", "+00256", "2147483648"),
            ],
        );
        change(&mut base, "p.xml", r#"id="2147483648" "#, "");
        change(&mut base, "q/m.xml", r#"id="2147483649" "#, "");
        open(&pack(&base)).unwrap();
        reject(
            &base,
            &[
                ("p.xml", r#"id="257" "#, ""),
                ("p.xml", r#"x:id="other""#, ""),
                ("p.xml", r#"x:id="same""#, ""),
                ("q/m.xml", r#"x:id="same""#, ""),
                ("q/m.xml", r#"x:id="same""#, r#"id="2147483648""#),
                ("q/m.xml", r#"x:id="same""#, r#"x:id="other""#),
                ("q/m.xml", "x:id", r#"xmlns:x="urn:other" x:id"#),
                (
                    "q/m.xml",
                    "</sldLayoutIdLst>",
                    r#"<sldLayoutId x:id="same"/></sldLayoutIdLst>"#,
                ),
            ],
        );
    }
}

#[test]
fn implicit_theme_has_one_owner_and_exact_type_even_when_unused() {
    for profile in [Profile::Strict, Profile::Transitional] {
        let mut base = themed();
        set_profile(&mut base, profile);
        for path in ["../custom/t.xml", "/custom/t.xml"] {
            let mut files = base.clone();
            change(
                &mut files,
                MASTER_RELS,
                r#"Target="../custom/t.xml""#,
                &format!(r#"TargetMode="Internal" Target="{path}""#),
            );
            let p = open(&pack(&files)).unwrap();
            assert_eq!(p.profile, profile);
            assert_eq!(
                p.theme.unwrap(),
                files.iter().find(|f| f.0 == THEME).unwrap().1.as_bytes()
            );
        }
        reject(
            &base,
            &[
                (TYPES, "theme+xml", "themeOverride+xml"),
                (TYPES, "presentationml.slideMaster+xml", "theme+xml"),
                (TYPES, "/custom/t.xml", "/other.xml"),
                (MASTER_RELS, "/theme\"", "/themeOverride\""),
                (MASTER_RELS, "/relationships/theme", "/other/theme"),
                (MASTER_RELS, "Id=\"other\"", "Id=\"same\""),
                (MASTER_RELS, "../custom/t.xml", "l.xml"),
                (MASTER_RELS, "../custom/t.xml", "../custom/absent.xml"),
                (MASTER_RELS, "../custom/t.xml", "../s.xml"),
                (MASTER_RELS, "../custom/t.xml", "m.xml"),
                (MASTER_RELS, "/theme\"", "/slideLayout\""),
            ],
        );
        let mut missing = base.clone();
        missing.retain(|f| f.0 != THEME);
        assert_eq!(open(&pack(&missing)).unwrap_err(), Fault::Invalid);
        let mut duplicate = base.clone();
        duplicate.push(("custom/T.xml", "<theme/>".into()));
        assert_eq!(open(&pack(&duplicate)).unwrap_err(), Fault::Invalid);
        let mut orphan = base.clone();
        orphan.iter_mut().find(|f| f.0 == MASTER_RELS).unwrap().1 =
            rels(&[("same", "slideLayout", "l.xml")]);
        set_profile(&mut orphan, profile);
        assert_eq!(open(&pack(&orphan)).unwrap_err(), Fault::Unsupported);
        let extra = format!(
            r#"<r:Relationship Type="{R}/theme" Id="third" Target="/custom/t.xml"/></r:Relationships>"#
        );
        for (source, mut files, expected) in [
            (MASTER_RELS, base.clone(), Fault::Invalid),
            ("_rels/p.xml.rels", base.clone(), Fault::Unsupported),
            ("_rels/p.xml.rels", orphan, Fault::Unsupported),
            ("_rels/s.xml.rels", base.clone(), Fault::Invalid),
            ("q/_rels/l.xml.rels", base.clone(), Fault::Invalid),
        ] {
            change(&mut files, source, "</r:Relationships>", &extra);
            set_profile(&mut files, profile);
            assert_eq!(open(&pack(&files)).unwrap_err(), expected, "{source}");
        }
    }
}

#[test]
fn theme_link_rejects_external_paths_and_preserves_location() {
    use rebuild_xml::package::open_detailed;
    for profile in [Profile::Strict, Profile::Transitional] {
        let mut base = themed();
        set_profile(&mut base, profile);
        for target in [
            r#"TargetMode="External" Target="../custom/t.xml""#,
            r#"Target="https://example.invalid/t.xml""#,
            r#"Target="//example.invalid/t.xml""#,
            r#"Target="..\custom\t.xml""#,
        ] {
            let mut files = base.clone();
            change(
                &mut files,
                MASTER_RELS,
                r#"Target="../custom/t.xml""#,
                target,
            );
            let err = open_detailed(&pack(&files)).unwrap_err();
            let i = files.iter().position(|f| f.0 == MASTER_RELS).unwrap();
            assert_eq!(err.kind, Fault::Forbidden);
            assert_eq!(err.part_id, i as u64 + 1);
            assert_eq!(err.byte, files[i].1.find("<r:Relationship ").unwrap());
        }
        reject(
            &base,
            &[
                (MASTER_RELS, "../custom/t.xml", "../../custom/t.xml"),
                (MASTER_RELS, "../custom/t.xml", "../custom%2ft.xml"),
                (MASTER_RELS, "../custom/t.xml", "../custom/t.xml#fragment"),
                (MASTER_RELS, "../custom/t.xml", "../custom/t.xml?query"),
                (MASTER_RELS, "Target=", r#"TargetMode="Unknown" Target="#),
            ],
        );
        open(&pack(&base)).unwrap();
    }
}
