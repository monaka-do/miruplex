//! H1 / H4。OPC の関係有無・意味上の制約と切り離し、L2 の検査だけを行う。
use rebuild_xml::{structure::validate, xml, Fault, Profile, Role};
use Fault::{Invalid, Unsupported};
use Profile::{Strict, Transitional};
use Role::{Layout, Master, Slide, Theme};

fn namespaces(profile: Profile) -> (String, String, String) {
    let (base, year) = match profile {
        Strict => ("http://purl.oclc.org/ooxml", ""),
        Transitional => ("http://schemas.openxmlformats.org", "/2006"),
    };
    (
        format!("{base}/presentationml{year}/main"),
        format!("{base}/drawingml{year}/main"),
        format!("{base}/officeDocument{year}/relationships"),
    )
}

fn check(profile: Profile, role: Role, input: &str) -> Result<(), Fault> {
    let part = xml::parse(42, input.as_bytes(), xml::Limits::default()).unwrap();
    validate(&part, profile, role, &[])
        .map(|_| ())
        .map_err(|e| {
            assert_eq!(e.part_id, 42);
            assert!(e.byte < input.len());
            e.kind
        })
}

const MAP: &str = "bg1='lt1' tx1='dk1' bg2='lt2' tx2='dk2' accent1='accent2' accent2='accent3' accent3='accent1' accent4='accent4' accent5='accent5' accent6='accent6' hlink='hlink' folHlink='folHlink'";

fn page(profile: Profile, tag: &str, shape: &str, tail: &str) -> String {
    let (p, a, r) = namespaces(profile);
    format!(
        "<{tag} xmlns='{p}' xmlns:d='{a}' xmlns:q='{r}'>
    <cSld><spTree><nvGrpSpPr><cNvPr id='1' name=''/><cNvGrpSpPr/><nvPr/></nvGrpSpPr>
    <grpSpPr/><sp><nvSpPr><cNvPr id='2' name='S'/><cNvSpPr/><nvPr/></nvSpPr>
    <spPr>{shape}</spPr></sp></spTree></cSld>{tail}</{tag}>"
    )
}

#[test]
fn relationship_and_optional_numeric_id_have_distinct_expanded_names() {
    for (profile, other) in [(Strict, Transitional), (Transitional, Strict)] {
        let master = |ids: &str| {
            page(
                profile,
                "sldMaster",
                "",
                &format!("<clrMap {MAP}/><sldLayoutIdLst><sldLayoutId {ids}/></sldLayoutIdLst>"),
            )
        };
        let rel = namespaces(profile).2;
        for (ids, numeric) in [
            ("q:id='rId1'", None),
            ("q:id='rId1' id='2147483648'", Some("2147483648")),
            ("id='4294967295' q:id='rId1'", Some("4294967295")),
        ] {
            let input = master(ids);
            let doc = xml::parse(42, input.as_bytes(), xml::Limits::default()).unwrap();
            let part = validate(&doc, profile, Master, &[]).unwrap();
            let entry = part
                .root
                .child("sldLayoutIdLst")
                .unwrap()
                .child("sldLayoutId")
                .unwrap();
            assert_eq!(entry.attr("id"), numeric);
            assert_eq!(entry.declared_type("id"), Some("p:ST_SlideLayoutId"));
            assert_eq!(entry.attr_ns(None, "id"), numeric);
            assert_eq!(entry.attr_ns(Some(&rel), "id"), Some("rId1"));
            let reference = entry
                .attributes
                .iter()
                .find(|a| a.source.name.uri.is_some())
                .unwrap();
            assert_eq!(reference.xsd_type, "r:ST_RelationshipId");
            assert_eq!(reference.source.byte, input.find("q:id").unwrap());
        }
        for bad in [
            master("id='2147483648'"),
            master("id='2147483647' q:id='rId1'"),
            master("id='4294967296' q:id='rId1'"),
            master("q:id='rId1'").replace(&rel, &namespaces(other).2),
        ] {
            assert_eq!(check(profile, Master, &bad), Err(Invalid));
        }
    }
}

#[test]
fn master_map_required_child_override_exclusive_and_complete() {
    for profile in [Strict, Transitional] {
        let map = format!("<clrMap {MAP}/>");
        let master = page(profile, "sldMaster", "", &map);
        assert_eq!(check(profile, Master, &master), Ok(()));
        assert_eq!(check(profile, Theme, &master), Err(Invalid));
        for bad in [
            master.replace(&map, ""),
            master.replace(&map, &map.repeat(2)),
            master.replace("lt1", "bg1"),
            master.replace("folHlink='folHlink'", ""),
            master
                .replace(&map, "")
                .replace("<cSld>", &format!("{map}<cSld>")),
        ] {
            assert_eq!(check(profile, Master, &bad), Err(Invalid));
        }
        let base = "<d:masterClrMapping/>";
        let own = format!("<d:overrideClrMapping {MAP}/>");
        for (role, tag) in [(Slide, "sld"), (Layout, "sldLayout")] {
            let test = |body: &str| check(profile, role, &page(profile, tag, "", body));
            let wrap = |child: &str| format!("<clrMapOvr>{child}</clrMapOvr>");
            assert_eq!(test(""), Ok(()));
            assert_eq!(test(&wrap(base)), Ok(()));
            assert_eq!(test(&wrap(&own)), Ok(()));
            assert_eq!(test(&map), Err(Invalid));
            for bad in [
                wrap(""),
                wrap(&format!("{base}{own}")),
                wrap(&base.repeat(2)),
                wrap(base).repeat(2),
                wrap(&own.replace("tx1='dk1'", "")),
                wrap(&own.replace("d:", "")),
            ] {
                assert_eq!(test(&bad), Err(Invalid));
            }
        }
    }
}

const SLOTS: [&str; 12] = [
    "dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
    "hlink", "folHlink",
];
const STYLES: [(&str, &str); 4] = [
    ("fillStyleLst", "<noFill/>"),
    ("lnStyleLst", "<ln/>"),
    ("effectStyleLst", "<effectStyle><effectLst/></effectStyle>"),
    ("bgFillStyleLst", "<noFill/>"),
];

fn theme(profile: Profile) -> String {
    let a = namespaces(profile).1;
    let colors = SLOTS
        .map(|n| format!("<{n}><srgbClr val='10A0ff'/></{n}>"))
        .concat();
    let fonts = "<latin typeface='Demo'/><ea typeface=''/><cs typeface=''/>";
    let styles = STYLES
        .map(|(n, item)| format!("<{n}>{}</{n}>", item.repeat(3)))
        .concat();
    format!("<theme xmlns='{a}'><themeElements><clrScheme name='c'>{colors}</clrScheme>
        <fontScheme name='f'><majorFont>{fonts}</majorFont><minorFont>{fonts}</minorFont></fontScheme>
        <fmtScheme>{styles}</fmtScheme></themeElements></theme>")
}

#[test]
fn theme_sequence_slots_fonts_and_four_style_minima() {
    for (profile, other) in [(Strict, Transitional), (Transitional, Strict)] {
        let input = theme(profile);
        let test = |text: &str| check(profile, Theme, text);
        assert_eq!(test(&input), Ok(()));
        assert_eq!(check(other, Theme, &input), Err(Invalid));
        assert_eq!(check(profile, Master, &input), Err(Invalid));
        for (n, item) in STYLES {
            let list = |count| format!("<{n}>{}</{n}>", item.repeat(count));
            assert_eq!(
                test(&input.replace(&list(3), &list(2))),
                Err(Invalid),
                "{n}"
            );
            assert_eq!(test(&input.replace(&list(3), &list(4))), Ok(()), "{n}");
        }
        for bad in [
            input
                .replace("dk1", "tmp")
                .replace("lt1", "dk1")
                .replace("tmp", "lt1"),
            input.replace("name='c'", ""),
            input.replace("name='f'", ""),
            input.replace("10A0ff", "10A0fg"),
            input.replacen("<srgbClr val='10A0ff'/>", "", 1),
            input.replacen("typeface='Demo'", "", 1),
            input.replacen("<cs typeface=''/>", "", 1),
            input.replacen("<effectLst/>", "", 1),
            input.replace("<themeElements>", "<themeElements xmlns='urn:other'>"),
        ] {
            assert_eq!(test(&bad), Err(Invalid));
        }
    }
}

#[test]
fn theme_additions_do_not_enable_unimplemented_shape_or_theme_features() {
    for profile in [Strict, Transitional] {
        let test = |shape: &str| check(profile, Slide, &page(profile, "sld", shape, ""));
        let scheme = "<d:solidFill><d:schemeClr val='accent1'/></d:solidFill>";
        assert_eq!(test(scheme), Ok(()));
        assert_eq!(test(&scheme.replace("accent1", "accent7")), Err(Invalid));
        assert_eq!(
            test(&scheme.replace("/>", "/><d:srgbClr val='123456'/>")),
            Err(Invalid)
        );
        for shape in [
            "<d:ln/>",
            "<d:effectLst/>",
            "<d:solidFill><d:schemeClr val='accent1'><d:tint val='0'/></d:schemeClr></d:solidFill>",
        ] {
            assert_eq!(test(shape), Err(Unsupported));
        }
        let t = theme(profile);
        for (from, to) in [
            ("<ln/>", "<ln w='0'/>"),
            ("<ln/>", "<ln><noFill/></ln>"),
            ("<noFill/>", "<solidFill/>"),
            ("<latin ", "<latin charset='1' "),
            ("<srgbClr val='10A0ff'/>", "<schemeClr val='accent1'/>"),
            ("<effectLst/>", "<effectLst><blur/></effectLst>"),
        ] {
            assert_eq!(
                check(profile, Theme, &t.replacen(from, to, 1)),
                Err(Unsupported),
                "{to}"
            );
        }
    }
}
