//! layers.md 1.2 L2 の合成対照。語彙別の検査器とは独立に前処理を確認する。
use rebuild_xml::mce::select;
use rebuild_xml::xml::{parse, Limits};
use rebuild_xml::{Error, Fault};

const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
const ID: u64 = 57;

fn document(branches: &str) -> String {
    format!("<root xmlns:m='{MC}' xmlns:a='urn:a' xmlns:b='urn:b'>\n<before/>\n<m:AlternateContent>\n{branches}\n</m:AlternateContent>\n<after/></root>")
}

fn failure(input: &str) -> Error {
    let part = parse(ID, input.as_bytes(), Limits::default()).unwrap();
    select(&part, &["urn:a"]).unwrap_err()
}

#[test]
fn first_choice_needs_all_uris_and_preserves_source_order() {
    let input = document(
        "<m:Choice Requires='  a&#x9; b '><both/></m:Choice>
         <m:Choice Requires='a'><first id='1'>あ&amp;<![CDATA[い]]></first><second/></m:Choice>
         <m:Choice Requires='a'><later/></m:Choice>
         <m:Fallback><other/></m:Fallback>",
    );
    let part = parse(ID, input.as_bytes(), Limits::default()).unwrap();
    for (caps, names) in [
        (&["urn:a"][..], &["before", "first", "second", "after"][..]),
        (&["urn:b", "urn:a"], &["before", "both", "after"]),
        (&["urn:b"], &["before", "other", "after"]),
        (&["a"], &["before", "other", "after"]),
    ] {
        let root = select(&part, caps).unwrap();
        let actual: Vec<_> = root.children.iter().map(|e| e.start.name.local).collect();
        assert_eq!(actual, names);
        assert_eq!(root.text, "\n\n\n");
    }
    let root = select(&part, &["urn:a"]).unwrap();
    let first = &root.children[1];
    assert_eq!(first.start.byte, input.find("<first").unwrap());
    assert_eq!(first.start.attributes[0].value, "1");
    assert_eq!(first.text, "あ&い");
    assert_eq!(root.children[2].start.byte, input.find("<second").unwrap());
}

#[test]
fn only_selected_text_is_joined_with_adjacent_text() {
    let input = format!(
        "<t xmlns:m='{MC}' xmlns:a='urn:a'>前<m:AlternateContent>
         <m:Choice Requires='a'> A&#xA;</m:Choice>
         <m:Fallback><![CDATA[ B ]]></m:Fallback>
         </m:AlternateContent>後</t>"
    );
    let part = parse(ID, input.as_bytes(), Limits::default()).unwrap();
    assert_eq!(select(&part, &["urn:a"]).unwrap().text, "前 A\n後");
    assert_eq!(select(&part, &[]).unwrap().text, "前 B 後");
}

#[test]
fn nested_choice_uses_local_binding_and_restores_parent_binding() {
    let input = document(
        "<m:Choice Requires='a' xmlns:a='urn:b'><m:Unknown/></m:Choice>
         <m:Choice Requires='a'>
           <m:AlternateContent xmlns:q='urn:b'>
             <m:Choice Requires='q'><x/></m:Choice>
             <m:Fallback><b:kept/></m:Fallback>
           </m:AlternateContent>
         </m:Choice>
         <m:Fallback><m:Unknown/></m:Fallback>",
    );
    let part = parse(ID, input.as_bytes(), Limits::default()).unwrap();
    let root = select(&part, &["urn:a"]).unwrap();
    assert_eq!(root.children.len(), 3);
    let kept = &root.children[1];
    assert_eq!(kept.start.name.local, "kept");
    assert_eq!(kept.start.name.uri.as_deref(), Some("urn:b"));
    assert_eq!(
        select(&part, &["urn:b"]).unwrap_err().kind,
        Fault::Unsupported
    );
}

#[test]
fn unbound_prefix_after_unsupported_uri_or_after_accepted_choice_is_invalid() {
    for branches in [
        "<m:Choice Requires='b unbound'/><m:Fallback/>",
        "<m:Choice Requires='a'><accepted/></m:Choice><m:Choice Requires='unbound'/>",
    ] {
        let input = document(branches);
        assert_eq!(
            failure(&input),
            Error {
                part_id: ID,
                kind: Fault::Invalid,
                byte: input.rfind("Requires").unwrap()
            }
        );
    }
}

#[test]
fn no_supported_choice_or_fallback_stops_before_output() {
    let input = document("<m:Choice Requires='b'><unknown/></m:Choice>");
    assert_eq!(failure(&input).kind, Fault::Unsupported);
    let part = parse(ID, input.as_bytes(), Limits::default()).unwrap();
    assert!(select(&part, &["urn:b"]).is_ok());
}

#[test]
fn malformed_branch_headers_are_invalid() {
    for branches in [
        "",
        "text<m:Choice Requires='a'/>",
        "<m:Choice/>",
        "<m:Choice Requires=' &#xA; '/>",
        "<m:Choice m:Requires='a'/>",
        "<m:Choice Requires='a&#xA0;b'/>",
        "<m:Fallback/>",
        "<m:Fallback/><m:Choice Requires='a'/>",
        "<m:Choice Requires='a'/><m:Fallback/><m:Fallback/>",
        "<m:Choice Requires='a'/><m:Fallback/><m:Choice Requires='a'/>",
        "<Choice Requires='a'/>",
    ] {
        assert_eq!(failure(&document(branches)).kind, Fault::Invalid);
    }
    for name in ["Choice", "Fallback"] {
        let input = format!("<r xmlns:m='{MC}'><m:{name}/></r>");
        assert_eq!(failure(&input).kind, Fault::Invalid);
    }
}

#[test]
fn unresolved_mce_instructions_are_unsupported() {
    for attr in ["Ignorable", "MustUnderstand", "ProcessContent"] {
        let input = format!("<r xmlns:m='{MC}' xmlns:a='urn:a' m:{attr}='a'/>");
        assert_eq!(
            failure(&input),
            Error {
                part_id: ID,
                kind: Fault::Unsupported,
                byte: input.find("m:").unwrap()
            }
        );
    }
    let input = document("<m:Choice Requires='a' m:Ignorable='a'/>");
    assert_eq!(failure(&input).kind, Fault::Unsupported);
    let root = format!("<m:AlternateContent xmlns:m='{MC}'/>");
    assert_eq!(failure(&root).kind, Fault::Unsupported);
}

#[test]
fn same_local_names_in_other_namespaces_are_left_for_type_checking() {
    let input =
        "<root xmlns:m='urn:not-mce'><m:AlternateContent><m:Choice/></m:AlternateContent></root>";
    let part = parse(ID, input.as_bytes(), Limits::default()).unwrap();
    let root = select(&part, &[]).unwrap();
    assert_eq!(
        root.children[0].start.name.uri.as_deref(),
        Some("urn:not-mce")
    );
    assert_eq!(root.children[0].children[0].start.name.local, "Choice");
}

#[test]
fn even_unselected_content_must_be_well_formed() {
    let input = document("<m:Choice Requires='a'/><m:Fallback><bad></m:Fallback>");
    assert!(parse(ID, input.as_bytes(), Limits::default()).is_err());
}

#[test]
fn independent_depth_limit_includes_discarded_elements_and_recovers() {
    for depth in [127, 128, 129, 128] {
        let nested = format!("{}{}", "<x>".repeat(depth - 3), "</x>".repeat(depth - 3));
        let input = document(&format!(
            "<m:Choice Requires='b'>{nested}</m:Choice><m:Fallback/>"
        ));
        let part = parse(
            ID,
            input.as_bytes(),
            Limits {
                depth: 129,
                ..Limits::default()
            },
        )
        .unwrap();
        let result = select(&part, &[]);
        if depth > 128 {
            assert_eq!(
                result.unwrap_err(),
                Error {
                    part_id: ID,
                    kind: Fault::Limit,
                    byte: input.rfind("<x>").unwrap()
                }
            );
        } else {
            assert_eq!(result.unwrap().children.len(), 2);
        }
    }
}
