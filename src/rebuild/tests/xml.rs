//! L1a 独立合成対照。仕様 1.2 の入力、出力位置、数量、停止時の契約。
#![forbid(unsafe_code)]

use rebuild_xml::xml::{parse, Event, Kind, Limit, Limits, Part, Reason, Start, Usage};
use std::rc::Rc;

fn ok(src: &str) -> Part<'_> {
    parse(17, src.as_bytes(), Limits::default()).unwrap()
}

fn start<'a>(part: &'a Part<'a>, index: usize) -> &'a Start<'a> {
    let Event::Start(tag) = &part.events()[index] else {
        panic!()
    };
    tag
}

fn rejects(src: &[u8], kind: Kind) {
    let error = parse(31, src, Limits::default()).unwrap_err();
    assert_eq!(error.part_id, 31);
    assert_eq!(error.kind(), kind);
    assert!(!error.retryable());
    assert!(error.byte <= src.len());
}

#[test]
fn bom_utf8_positions_and_normalization() {
    let src = "\u{feff}<?xml version = '1.0' encoding='uTf-8' standalone='no'?>\r\n<あ 値='x\ty&#x9;'>\r\nあ<空 /></あ>\n";
    let part = ok(src);
    assert_eq!(part.part_id, 17);
    assert_eq!(
        part.usage,
        Usage {
            input_bytes: src.len(),
            depth: 2,
            elements: 2,
            max_attributes: 1,
            value_bytes: 8,
        }
    );
    let [Event::Start(root), Event::Text { byte, value }, Event::Start(child), Event::End { byte: empty, name }, Event::End {
        byte: end,
        name: last,
    }] = part.events()
    else {
        panic!()
    };
    assert_eq!(root.byte, src.find("<あ").unwrap());
    assert_eq!(root.name.local, "あ");
    assert_eq!(root.attributes[0].byte, src.find("値").unwrap());
    assert_eq!(root.attributes[0].value, "x y\t");
    assert_eq!(*byte, src.find("\r\nあ").unwrap());
    assert_eq!(value, "\nあ");
    assert_eq!(child.byte, src.find("<空").unwrap());
    assert_eq!(child.name, *name);
    assert_eq!(*empty, src.find("/>").unwrap());
    assert_eq!(*end, src.find("</あ>").unwrap());
    assert_eq!(root.name, *last);
}

#[test]
fn content_preserves_spaces_references_and_cdata() {
    let src = " <?p?><r a='\r\n\t\r&#xD;&#10;'>&#x1F600; &amp;lt;&lt;&gt;&quot;&apos;&#13;\r<!--x--><![CDATA[&bad;\r\n\t]]><?x y?> </r><!--end-->";
    let part = ok(src);
    let [Event::Start(tag), Event::Text { byte, value }, Event::Text {
        byte: cbyte,
        value: cdata,
    }, Event::Text { value: space, .. }, Event::End { .. }] = part.events()
    else {
        panic!()
    };
    assert_eq!(tag.attributes[0].value, "   \r\n");
    assert_eq!(*byte, src.find("&#x1").unwrap());
    assert_eq!(value, "😀 &lt;<>\"'\r\n");
    assert_eq!(*cbyte, src.find("&bad;").unwrap());
    assert_eq!(cdata, "&bad;\n\t");
    assert_eq!(space, " ");
    assert_eq!(part.usage.value_bytes, 5 + value.len() + cdata.len() + 1);
}

#[test]
fn scope_shadow_and_restore() {
    let src = "<r xmlns='u' xmlns:p='v'><x xmlns='' p:a='z' xmlns:p='w'><p:c/></x><p:d xml:lang='ja'/><end/></r>";
    let part = ok(src);
    assert_eq!(part.namespace(0, ""), Some("u"));
    assert_eq!(part.namespace(2, ""), None);
    assert_eq!(part.namespace(2, "p"), Some("w"));
    assert_eq!(part.namespace(5, "p"), Some("v"));
    assert_eq!(part.namespace(7, ""), Some("u"));
    assert_eq!(part.namespace(7, "missing"), None);
    assert_eq!(start(&part, 1).name.uri, None);
    assert_eq!(start(&part, 1).attributes[0].name.uri.as_deref(), Some("w"));
    assert_eq!(start(&part, 2).name.uri.as_deref(), Some("w"));
    assert_eq!(start(&part, 5).name.uri.as_deref(), Some("v"));
    assert_eq!(start(&part, 7).name.uri.as_deref(), Some("u"));
    assert_eq!(
        part.namespace(5, "xml"),
        Some("http://www.w3.org/XML/1998/namespace")
    );
    assert_eq!(
        start(&part, 5).attributes[0].name.uri.as_deref(),
        part.namespace(5, "xml")
    );
    assert_eq!(part.usage.value_bytes, 6);
    assert_eq!(part.usage.max_attributes, 3);
    assert_eq!(
        start(&part, 0).declarations[1].byte,
        src.find("xmlns:p").unwrap()
    );
}

#[test]
fn expanded_names_and_distinct_attributes() {
    let src = "<p:r a='1' p:a='2' q:a='3' xmlns='u' xmlns:p='u' xmlns:q='v'/>";
    let part = ok(src);
    let tag = start(&part, 0);
    assert_eq!(tag.name, start(&ok("<alt:r xmlns:alt='u'/>"), 0).name);
    assert_eq!(tag.attributes.len(), 3);
    for (a, uri) in tag.attributes.iter().zip([None, Some("u"), Some("v")]) {
        assert_eq!(a.name.local, "a");
        assert_eq!(a.name.uri.as_deref(), uri);
    }
    assert_eq!(part.usage.max_attributes, 6);
}

#[test]
fn uri_storage_and_declaration_counting() {
    let uri = "y".repeat(8192);
    let src = format!(
        "<p:r xmlns:p='{uri}' xmlns:q='{uri}'>{}</p:r>",
        "<q:c p:x=''/>".repeat(256)
    );
    let part = ok(&src);
    assert_eq!(part.usage.value_bytes, uri.len() * 2);
    let shared = start(&part, 0).name.uri.as_ref().unwrap();
    for i in 0..256 {
        let child = start(&part, 2 * i + 1);
        assert!(Rc::ptr_eq(shared, child.name.uri.as_ref().unwrap()));
        assert!(Rc::ptr_eq(
            shared,
            child.attributes[0].name.uri.as_ref().unwrap()
        ));
    }
}

#[test]
fn namespaces_and_matching_qnames() {
    ok("<xmlns xmlns:xml='http://www.w3.org/XML/1998/namespace' xml:lang='en'/>");
    for src in [
        "<r xmlns='a' xmlns='a'/>",
        "<r xmlns:p='a' xmlns:p='b'/>",
        "<r a='a' a='b'/>",
        "<r xmlns:p='a' xmlns:q='&#97;' p:x='' q:x=''/>",
        "<p:r/>",
        "<r p:x=''/>",
        "<r><x xmlns:p='a'/><p:y/></r>",
        "<xmlns:r/>",
        "<r xmlns:xmlns='x'/>",
        "<r xmlns:xml='other'/>",
        "<r xmlns='http://www.w3.org/XML/1998/namespace'/>",
        "<r xmlns:p='http://www.w3.org/XML/1998/namespace'/>",
        "<r xmlns='http://www.w3.org/2000/xmlns/'/>",
        "<r xmlns:p='http://www.w3.org/2000/xmlns/'/>",
        "<r xmlns:p=''/>",
        "<p:r xmlns:p='a' xmlns:q='a'></q:r>",
        "<:r/>",
        "<r :a=''/>",
        "<r:/>",
        "<a:b:c/>",
        "<a:1/>",
        "<?a:b?><r/>",
    ] {
        rejects(src.as_bytes(), Kind::Invalid);
    }
}

#[test]
fn invalid_references_and_characters() {
    for token in [
        "&#0;",
        "&#xD800;",
        "&#1114112;",
        "&#xFFFFFFFF;",
        "&#99999999999;",
        "&#xFFFF;",
        "&#xFFFE;",
        "&#x;",
        "&#X41;",
        "&#x+41;",
        "&#+65;",
        "&#9",
        "&unknown;",
        "&",
        "\0",
        "\u{b}",
        "\u{ffff}",
    ] {
        rejects(format!("<r>{token}</r>").as_bytes(), Kind::Invalid);
        rejects(format!("<r a='{token}'/>").as_bytes(), Kind::Invalid);
    }
    ok("<r>&#x10ffff;&#x000000000000000009;&#xFFFD;</r>");
}

#[test]
fn well_formed_whole_document_only() {
    for src in [
        "",
        "  ",
        "<!--alone-->",
        "outside<r/>",
        "<a>",
        "<a></b>",
        "<a/><b/>",
        "<a><b/></a>tail",
        "<a/><!--",
        "<a/><",
        "<r>]]></r>",
        "<r a='<'/>",
        "<r a='1'b='2'/>",
        "<r/ >",
        "<1/>",
        "<r><!--bad--x--></r>",
        "<!--x---><r/>",
        "<![CDATA[a]]><r/>",
        "<r><![CDATA[</r>",
        "<r><?a!?></r>",
        "<r/><?XML?>",
        "<?xml?><r/>",
        " <?xml version='1.0'?><r/>",
        "<?xml version='1.0'encoding='UTF-8'?><r/>",
        "<?xml encoding='UTF-8'?><r/>",
        "<?xml version='1.0' standalone='1'?><r/>",
        "<?xml version='1.0' encoding='1'?><r/>",
        "<?xml version='1.0' standalone='no' encoding='UTF-8'?><r/>",
    ] {
        rejects(src.as_bytes(), Kind::Invalid);
    }
    ok("<?xml-stylesheet href='x'?><r><!--x--><?xml-test?><![CDATA[]]></r>");
    let src = "<r>secret</r>tail";
    let error = parse(19, src.as_bytes(), Limits::default()).unwrap_err();
    assert_eq!(error.byte, src.find("tail").unwrap());
    assert!(!format!("{error:?}").contains("secret"));
    assert_eq!(ok("<new/>").events().len(), 2);
}

#[test]
fn dtd_is_forbidden_only_as_markup() {
    for src in [
        "<!DOCTYPE r><r/>",
        "<!DOCTYPE r [<!ENTITY a 'x'>]><r>&a;</r>",
        "<!DOCTYPE r SYSTEM 'urn:test'><r/>",
    ] {
        rejects(src.as_bytes(), Kind::Forbidden);
    }
    ok("<!--<!DOCTYPE r>--><r><![CDATA[<!DOCTYPE r>]]></r>");
}

#[test]
fn unsupported_and_invalid_encodings_are_distinct() {
    for src in [
        b"\xFF\xFE<\x00".as_slice(),
        b"\xFE\xFF\x00<",
        b"<?xml version='1.1'?><r/>",
        b"<?xml version='1.0' encoding='UTF-16'?><r/>",
        b"<?xml version='1.0' encoding='ISO-8859-1'?><r>\xFF</r>",
    ] {
        rejects(src, Kind::Unsupported);
    }
    for src in [b"<r>\xF0</r>".as_slice(), b"\xEF\xBB\xBF<r/>\xFF", b"\xFF"] {
        rejects(src, Kind::Invalid);
    }
}

#[test]
fn all_five_boundaries_and_immediate_reuse() {
    let src = "<a xmlns='u' x='1'><b/>あ<![CDATA[x]]></a>";
    let exact = Limits {
        input_bytes: src.len(),
        depth: 2,
        elements: 2,
        attributes_per_element: 2,
        value_bytes: 6,
    };
    for limit in [
        Limit::InputBytes,
        Limit::Depth,
        Limit::Elements,
        Limit::Attributes,
        Limit::ValueBytes,
    ] {
        for delta in [-1isize, 0, 1] {
            let mut limits = exact;
            let field = match limit {
                Limit::InputBytes => &mut limits.input_bytes,
                Limit::Depth => &mut limits.depth,
                Limit::Elements => &mut limits.elements,
                Limit::Attributes => &mut limits.attributes_per_element,
                Limit::ValueBytes => &mut limits.value_bytes,
            };
            *field = field.checked_add_signed(delta).unwrap();
            let result = parse(1, src.as_bytes(), limits);
            if delta < 0 {
                let error = result.unwrap_err();
                assert_eq!(error.kind(), Kind::Limit);
                assert_eq!(error.reason, Reason::Limit(limit));
                let next = parse(2, b"<c/>", limits).unwrap();
                assert_eq!(next.part_id, 2);
                assert_eq!(next.usage.value_bytes, 0);
                assert_eq!(next.events().len(), 2);
                assert_eq!(next.namespace(0, ""), None);
            } else {
                assert_eq!(result.unwrap().usage.value_bytes, 6);
            }
        }
    }
}
