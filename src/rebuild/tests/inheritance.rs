//! H2・H3。実際の XML と L2 から値・位置・依存順を照合する部品対照。
use rebuild_xml::{
    meaning::{resolve_chain, Fill, Resolved, Rule, Source, Stop, Title},
    structure, xml, Error, Fault, Profile, Role,
};
use std::fmt::Write;

const PROFILES: [Profile; 2] = [Profile::Strict, Profile::Transitional];
const ROLES: [Role; 4] = [Role::Slide, Role::Layout, Role::Master, Role::Theme];
const OFF: &str = r#"<a:xfrm><a:off x="0" y="-30"/></a:xfrm>"#;
const EXT: &str = r#"<a:xfrm><a:ext cx="91" cy="83"/></a:xfrm>"#;
const RECT: &str = r#"<a:prstGeom prst="rect"/>"#;
const SCHEME: &str = r#"<a:solidFill><a:schemeClr val="accent1"/></a:solidFill>"#;
const DIRECT: &str = r#"<a:solidFill><a:srgbClr val="Ac0012"/></a:solidFill>"#;
const MASTER: &str = "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>";

fn map(slot: &str) -> String {
    format!(
        r#"bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="{slot}" accent2="accent3" accent3="accent1" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink""#
    )
}

fn shape(props: &str, label: &str) -> String {
    format!(
        r#"<p:sp><p:nvSpPr><p:cNvPr id="9" name="表題"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr>{props}</p:spPr><p:txBody><a:bodyPr/><a:p><a:r><a:t>{label}</a:t></a:r></a:p></p:txBody></p:sp>"#
    )
}

fn parts(profile: Profile) -> [String; 4] {
    let (base, ver) = match profile {
        Profile::Strict => ("http://purl.oclc.org/ooxml", ""),
        Profile::Transitional => ("http://schemas.openxmlformats.org", "/2006"),
    };
    let ns = format!(
        r#"xmlns:p="{base}/presentationml{ver}/main" xmlns:a="{base}/drawingml{ver}/main" xmlns:r="{base}/officeDocument{ver}/relationships""#
    );
    let part = |name: &str, shape: String, extra: &str| {
        format!(
            r#"<p:{name} {ns}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{shape}</p:spTree></p:cSld>{extra}</p:{name}>"#
        )
    };
    let list = format!(
        r#"<p:clrMap {}/><p:sldLayoutIdLst><p:sldLayoutId r:id="rel"/></p:sldLayoutIdLst>"#,
        map("accent1")
    );
    let mut colors = String::new();
    for (i, k) in "dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink"
        .split_whitespace()
        .enumerate()
    {
        write!(colors, r#"<a:{k}><a:srgbClr val="{i:06X}"/></a:{k}>"#).unwrap();
    }
    let fonts = r#"<a:latin typeface=""/><a:ea typeface=""/><a:cs typeface=""/>"#;
    let fills = "<a:noFill/>".repeat(3);
    let lines = "<a:ln/>".repeat(3);
    let effects = "<a:effectStyle><a:effectLst/></a:effectStyle>".repeat(3);
    [
        part("sld", shape(OFF, "本文"), ""),
        part(
            "sldLayout",
            shape(EXT, "案内L").replace(r#"type="title""#, r#"type="title" idx="0""#),
            "",
        ),
        part(
            "sldMaster",
            shape(&format!("<a:xfrm/>{RECT}{SCHEME}"), "案内M"),
            &list,
        ),
        format!(
            r#"<a:theme {ns}><a:themeElements><a:clrScheme name="c">{colors}</a:clrScheme>
        <a:fontScheme name="f"><a:majorFont>{fonts}</a:majorFont><a:minorFont>{fonts}</a:minorFont></a:fontScheme>
        <a:fmtScheme name="s"><a:fillStyleLst>{fills}</a:fillStyleLst><a:lnStyleLst>{lines}</a:lnStyleLst>
        <a:effectStyleLst>{effects}</a:effectStyleLst><a:bgFillStyleLst>{fills}</a:bgFillStyleLst></a:fmtScheme>
        </a:themeElements></a:theme>"#
        ),
    ]
}

fn run(profile: Profile, files: &[String]) -> Result<Box<Title>, Stop> {
    let parts: Vec<_> = files
        .iter()
        .enumerate()
        .map(|(i, v)| xml::parse(i as u64 + 1, v.as_bytes(), Default::default()).unwrap())
        .collect();
    let typed: Vec<_> = parts
        .iter()
        .zip(ROLES)
        .map(|(p, role)| structure::validate(p, profile, role, &[]).unwrap())
        .collect();
    let Resolved::PowerPoint(title) =
        resolve_chain(&typed[0], typed.get(1), typed.get(2), typed.get(3))?
    else {
        panic!()
    };
    Ok(title)
}

fn source(files: &[String], part_id: u64, marker: &str, rule: Rule) -> Source {
    Source {
        part_id,
        byte: files[part_id as usize - 1].find(marker).unwrap(),
        rule,
    }
}

#[test]
fn independent_components_and_index_sources() {
    for profile in PROFILES {
        let mut files = parts(profile);
        for centered in [false, true] {
            if centered {
                for s in &mut files[..2] {
                    *s = s.replace("title", "ctrTitle");
                }
            }
            let title = run(profile, &files).unwrap();
            let keys = [
                source(&files, 1, "<p:ph", Rule::Default),
                source(&files, 2, "idx=", Rule::Explicit),
                source(&files, 3, "<p:ph", Rule::Default),
            ];
            assert_eq!(
                (title.index.source, title.layout_index.source),
                (keys[0], keys[1])
            );
            assert_eq!(title.text.value, "本文");
            assert_eq!(
                (title.x.value, title.y.value, title.cx.value, title.cy.value),
                (0, -30, 91, 83)
            );
            for (v, k) in [(&title.x, "x="), (&title.y, "y=")] {
                assert_eq!(v.source, source(&files, 1, k, Rule::Explicit));
                assert!(v.depends_on.is_empty());
            }
            for (v, k) in [(&title.cx, "cx="), (&title.cy, "cy=")] {
                assert_eq!(v.source, source(&files, 2, k, Rule::Inherited));
                assert_eq!(v.depends_on, keys[..2]);
            }
            assert_eq!(title.geometry, source(&files, 3, "prst=", Rule::Inherited));
            assert_eq!(title.geometry_dependencies, keys);
            assert_eq!(
                title.fill.source,
                source(&files, 3, "val=", Rule::Inherited)
            );
            assert_eq!(title.fill.depends_on[..3], keys);
        }
    }
}

#[test]
fn mapping_choices_and_one_lookup() {
    for profile in PROFILES {
        let choices = |slot| {
            [
                String::new(),
                MASTER.to_string(),
                format!(
                    "<p:clrMapOvr><a:overrideClrMapping {}/></p:clrMapOvr>",
                    map(slot)
                ),
            ]
        };
        for (i, s) in choices("accent3").iter().enumerate() {
            for (j, l) in choices("accent2").iter().enumerate() {
                let mut files = parts(profile);
                files[0] = files[0].replace("</p:sld>", &format!("{s}</p:sld>"));
                files[1] = files[1].replace("</p:sldLayout>", &format!("{l}</p:sldLayout>"));
                let fill = run(profile, &files).unwrap().fill;
                let (map_id, color, slot) = [
                    [(3, 4, 1), (3, 4, 1), (2, 5, 2)],
                    [(3, 4, 1); 3],
                    [(1, 6, 3); 3],
                ][i][j];
                assert_eq!(fill.value, Fill::Rgb(color));
                let mut steps = Vec::new();
                for (id, choice) in [(1, i), (2, j)] {
                    steps.push(match choice {
                        0 => source(&files, id, "<p:sld", Rule::Default),
                        1 => source(&files, id, "<a:masterClrMapping", Rule::Explicit),
                        _ => source(&files, id, "<a:overrideClrMapping", Rule::Explicit),
                    });
                    if choice != 0 {
                        break;
                    }
                }
                steps.push(source(&files, map_id, "accent1=", Rule::Explicit));
                steps.push(source(
                    &files,
                    4,
                    &format!("<a:accent{slot}>"),
                    Rule::Explicit,
                ));
                steps.push(source(
                    &files,
                    4,
                    &format!(r#"val="{color:06X}""#),
                    Rule::Explicit,
                ));
                assert_eq!(fill.depends_on[3..], steps);
            }
        }
    }
}

#[test]
fn direct_slots_and_unused_theme() {
    for profile in PROFILES {
        let mut files = parts(profile);
        for (i, slot) in ["dk1", "lt1", "dk2", "lt2"].iter().enumerate() {
            let mut f = files.clone();
            f[2] = f[2].replace(SCHEME, &SCHEME.replace("accent1", slot));
            let fill = run(profile, &f).unwrap().fill;
            assert_eq!(fill.value, Fill::Rgb(i as u32));
            assert_eq!(
                fill.depends_on[3..],
                [
                    source(&f, 4, &format!("<a:{slot}>"), Rule::Explicit),
                    source(&f, 4, &format!(r#"val="{i:06X}""#), Rule::Explicit)
                ]
            );
        }
        assert_eq!(
            run(profile, &files[..3]),
            Err(Stop::Failure(Error {
                kind: Fault::Unsupported,
                part_id: 3,
                byte: files[2].find("val=").unwrap()
            }))
        );
        files[1] = files[1].replace(EXT, &format!("{EXT}{RECT}{DIRECT}"));
        let inherited = run(profile, &files[..3]).unwrap();
        assert_eq!(inherited.fill.value, Fill::Rgb(0xac0012));
        assert_eq!(inherited.fill.depends_on.len(), 2);
        assert_eq!(inherited, run(profile, &files[..2]).unwrap());
        files[0] = files[0].replace(OFF, &format!("{OFF}<a:noFill/>"));
        let fill = run(profile, &files[..3]).unwrap().fill;
        assert_eq!(fill.value, Fill::None);
        assert_eq!(fill.source, source(&files, 1, "<a:noFill", Rule::Explicit));
        assert!(fill.depends_on.is_empty());
    }
}

#[test]
fn unsupported_or_invalid_even_with_local_properties() {
    for profile in PROFILES {
        let mut files = parts(profile);
        files[0] = files[0].replace(
            OFF,
            &format!(
                r#"<a:xfrm><a:off x="1" y="2"/><a:ext cx="7" cy="8"/></a:xfrm>{RECT}{DIRECT}"#
            ),
        );
        let master_shape = shape(&format!("<a:xfrm/>{RECT}{SCHEME}"), "案内M");
        let mut empty = files.clone();
        empty[2] = empty[2].replace(&master_shape, "");
        assert_eq!(
            run(profile, &empty[..3]).unwrap(),
            run(profile, &files[..2]).unwrap()
        );
        let ty = r#"type="title""#;
        for (i, old, new, kind) in [
            (0, ty, "", Fault::Unsupported),
            (1, ty, r#"type="obj""#, Fault::Unsupported),
            (1, ty, r#"type="ctrTitle""#, Fault::Unsupported),
            (2, ty, "", Fault::Invalid),
            (2, ty, r#"type="obj""#, Fault::Invalid),
            (2, ty, r#"type="ctrTitle""#, Fault::Invalid),
            (2, ty, r#"type="title" idx="8""#, Fault::Unsupported),
            (
                2,
                "</p:spTree>",
                &format!("{master_shape}</p:spTree>"),
                Fault::Unsupported,
            ),
            (2, r#"id="9""#, r#"id="1""#, Fault::Invalid),
            (2, r#"r:id="rel""#, r#"r:id="""#, Fault::Invalid),
            (0, DIRECT, "<a:solidFill/>", Fault::Unsupported),
            (
                0,
                DIRECT,
                &SCHEME.replace("accent1", "phClr"),
                Fault::Unsupported,
            ),
            (0, r#"cx="7""#, r#"cx="0""#, Fault::Unsupported),
        ] {
            let mut f = files.clone();
            f[i] = f[i].replace(old, new);
            let Err(Stop::Failure(err)) = run(profile, &f) else {
                panic!("{i} {new}")
            };
            assert_eq!((err.part_id, err.kind), (i as u64 + 1, kind));
        }
        files[0] = files[0].replace("<p:sld ", "<p:sld show='0' ");
        assert_eq!(run(profile, &files), Err(Stop::Suppressed));
    }
}

#[test]
fn role_profile_and_identity() {
    let files = parts(Profile::Strict);
    let parts: Vec<_> = files
        .iter()
        .enumerate()
        .map(|(i, v)| xml::parse(i as u64 + 1, v.as_bytes(), Default::default()).unwrap())
        .collect();
    let mut typed: Vec<_> = parts
        .iter()
        .zip(ROLES)
        .map(|(p, role)| structure::validate(p, Profile::Strict, role, &[]).unwrap())
        .collect();
    let invalid = |r| {
        assert!(matches!(
            r,
            Err(Stop::Failure(Error {
                kind: Fault::Invalid,
                ..
            }))
        ))
    };
    let check =
        |t: &[structure::TypedPart]| resolve_chain(&t[0], Some(&t[1]), Some(&t[2]), Some(&t[3]));
    invalid(resolve_chain(
        &typed[0],
        Some(&typed[1]),
        None,
        Some(&typed[3]),
    ));
    invalid(resolve_chain(&typed[0], None, Some(&typed[2]), None));
    typed.swap(2, 3);
    invalid(check(&typed));
    typed.swap(2, 3);
    typed[3].profile = Profile::Transitional;
    invalid(check(&typed));
    typed[3].profile = Profile::Strict;
    typed[3].part_id = typed[1].part_id;
    invalid(check(&typed));
}

// CT-260. ISO/IEC 29500-1 §§19.3.1.12, 36, 38. Matching placeholders
// share geometry, not the visibility of a different DrawingML object.
fn visibility(profile: Profile) {
    let original = parts(profile);
    for id in [9, 1] {
        let hide = |part: &str| {
            part.replace(
                &format!("id=\"{id}\""),
                &format!("id=\"{id}\" hidden=\"1\""),
            )
        };
        for parent in [1, 2] {
            let mut files = original.clone();
            files[parent] = hide(&files[parent]);
            let title = run(profile, &files).expect("parent hidden must not suppress slide");
            assert_eq!(title.text.value, "本文");
            assert_eq!(title.text.source.part_id, 1);
            assert_eq!((title.cx.value, title.cy.value), (91, 83));
            assert_eq!(title.cx.source.part_id, 2);
            assert_eq!(title.geometry.part_id, 3);
            files[0] = hide(&files[0]);
            assert_eq!(run(profile, &files), Err(Stop::Suppressed));
        }
        let mut files = original.clone();
        files[0] = hide(&files[0]);
        assert_eq!(run(profile, &files), Err(Stop::Suppressed));
    }
}

#[test]
fn ct_260_visibility_strict() {
    visibility(Profile::Strict);
}

#[test]
fn ct_260_visibility_transitional() {
    visibility(Profile::Transitional);
}
