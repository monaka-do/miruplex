use super::*;

impl Scene {
    pub(super) fn run_style(&self, styles: &[N]) -> Value {
        let attr_of = |key: &str| styles.iter().find_map(|v| v.attribute(key)).unwrap_or("");
        let sub = |key: &str| styles.iter().find_map(|v| child(*v, key));
        let integer = |key: &str| {
            attr_of(key)
                .parse::<i32>()
                .unwrap_or(0)
                .clamp(-100000, 100000)
        };
        let face = |key: &str| {
            sub(key)
                .map(|n| attr(n, "typeface"))
                .unwrap_or("")
                .chars()
                .take(80)
                .collect::<String>()
        };
        let line = sub("ln").filter(|v| child(*v, "noFill").is_none());
        let mark = sub("highlight");
        let color = |v: N| {
            child(v, "srgbClr")
                .and_then(|n| hex(attr(n, "val")))
                .or_else(|| {
                    self.colors
                        .get(attr(child(v, "schemeClr")?, "val"))
                        .cloned()
                })
        };
        let mut v = json!({
            "italic":matches!(attr_of("i"),"1"|"true"),
            "u":match attr_of("u"){"dbl"=>2,"wavy"|"wavyHeavy"|"wavyDbl"=>3,"dotted"|"dottedHeavy"=>4,"dash"|"dashHeavy"=>5,"none"|""=>0,_=>1},
            "strike":match attr_of("strike"){"sngStrike"=>1,"dblStrike"=>2,_=>0},
            "rise":integer("baseline") as f64/100000.,
            "spacing":integer("spc").clamp(-4000,4000) as f64/75.,
            "caps":match attr_of("cap"){"all"=>1,"small"=>2,_=>0},
            "latin":face("latin"),"ea":face("ea")
        });
        if let Some(hl) = mark.and_then(color) {
            v["mark"] = json!(hl);
        }
        if let Some(ln) = line {
            if let Some(c) = child(ln, "solidFill").and_then(color) {
                v["outline"] = json!(c);
                v["weight"] = json!(number(ln, "w").unwrap_or(1.).clamp(0., 168.));
            }
        }
        if let Some(a) = sub("solidFill")
            .and_then(|v| find(v, "alpha"))
            .and_then(|v| attr(v, "val").parse::<u32>().ok())
        {
            v["opacity"] = json!(a.min(100000) as f64 / 100000.);
        }
        v
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct50_decorations_are_numeric_and_untrusted_text_is_escaped() {
        let doc=parse(r#"<sp><txBody><p><r><rPr u="dbl" strike="sngStrike"><ln w="12700"><solidFill><srgbClr val="C00000"/></solidFill></ln><highlight><srgbClr val="FFEE00"/></highlight><latin typeface="x' &amp; &lt;"/></rPr><t>&lt;script&gt;</t></r></p></txBody></sp>"#).unwrap();
        let mut scene = Scene::default();
        scene
            .text(
                child(doc.root_element(), "txBody").unwrap(),
                Box2(0., 0., 600., 100.),
                24.,
                &[],
            )
            .unwrap();
        let svg = scene.svg(600., 100.).unwrap();
        let output = parse(&svg).unwrap();
        let text = child(output.root_element(), "text").unwrap();
        let run: Value = serde_json::from_str(attr(text, "data-run")).unwrap();
        assert_eq!(run["u"], 2);
        assert_eq!(run["strike"], 1);
        assert_eq!(run["mark"], "#FFEE00");
        assert_eq!(run["weight"], 4. / 3.);
        assert_eq!(text.text(), Some("<script>"));
    }
    #[test]
    fn ct113_link_style_and_safe_destination() {
        let xml = format!(
            r#"<txBody xmlns:r="{}"><p>
            <r><rPr><hlinkClick r:id="a" action="ppaction://hlinksldjump"/></rPr><t>Go</t></r>
            <r><rPr u="none"><solidFill><srgbClr val="ABCDEF"/></solidFill><hlinkClick r:id="a" action="bad"/></rPr><t>Plain</t></r>
            <r><rPr><hlinkClick r:id="b" action="ppaction://hlinksldjump"/></rPr><t>Outside</t></r>
            </p></txBody>"#,
            OFFICE[0]
        );
        let doc = parse(&xml).unwrap();
        let mut scene = Scene::default();
        scene.colors.insert("hlink".into(), "#135792".into());
        let refs = Links::from([
            (
                "a".into(),
                Link {
                    kind: "slide".into(),
                    target: Some("slides/slide9.xml".into()),
                    page: Some(3),
                },
            ),
            (
                "b".into(),
                Link {
                    kind: "hyperlink".into(),
                    target: None,
                    page: None,
                },
            ),
        ]);
        scene
            .text_with_links(
                doc.root_element(),
                Box2(0., 0., 600., 100.),
                24.,
                &[],
                Some((&refs, &mut Vec::new())),
            )
            .unwrap();
        let svg = scene.svg(600., 100.).unwrap();
        assert!(!svg.contains("ppaction") && !svg.contains("slide9.xml"));
        let doc = parse(&svg).unwrap();
        let mut runs = doc
            .root_element()
            .children()
            .filter(|n| n.has_tag_name("text"));
        for (page, fill, underline) in [("3", "#135792", 1), ("", "#ABCDEF", 0), ("", "#135792", 1)]
        {
            let node = runs.next().unwrap();
            assert_eq!(attr(node, "data-slide"), page);
            assert_eq!(attr(node, "fill"), fill);
            let data: Value = serde_json::from_str(attr(node, "data-run")).unwrap();
            assert_eq!(data["u"], underline);
        }
    }

    #[test]
    fn ct116_picture_bullet_embeds_only_shared_media_id() {
        let xml = format!(
            r#"<txBody xmlns:r="{}">
            <p><pPr indent="-190500"><buSzPts val="1200"/><buBlip><blip r:embed="id"/></buBlip></pPr>
            <r><t/></r><r><t>one</t></r><r><t>two</t></r></p>
            <p><pPr><buBlip><blip r:embed="id"/></buBlip></pPr><r><t>three</t></r></p>
            <p><pPr><buBlip><blip r:embed="blank"/></buBlip></pPr><r><t/></r></p>
            </txBody>"#,
            OFFICE[0]
        );
        let doc = parse(&xml).unwrap();
        let image = |name: &str| Link {
            kind: "image".into(),
            target: Some(name.into()),
            page: None,
        };
        let mut refs = Links::from([
            ("id".into(), image("media/photo.png")),
            ("blank".into(), image("media/unused.png")),
        ]);
        let mut media = vec!["media/photo.png".to_owned()];
        let render = |refs: &Links, media: &mut Vec<String>| {
            let mut scene = Scene::default();
            scene.text_with_links(
                doc.root_element(),
                Box2(0., 0., 400., 200.),
                24.,
                &[],
                Some((refs, media)),
            )?;
            scene.svg(400., 200.)
        };
        let svg = render(&refs, &mut media).unwrap();
        assert_eq!(media, ["media/photo.png"]);
        assert_eq!(svg.matches(r#""markerImage":0"#).count(), 2);
        assert!(svg.contains(r#""markerSize":16.0"#) && svg.contains(r#""markerOffset":-20.0"#));
        assert!(!svg.contains("photo.png"));
        refs.get_mut("id").unwrap().kind = "slide".into();
        assert_eq!(render(&refs, &mut media), Err(BROKEN));
        assert_eq!(media_id(&mut vec![String::new(); 512], "other"), Err(LIMIT));
    }

    #[test]
    fn ct51_math_fraction_and_invalid_input() {
        let doc =
            parse("<oMath><f><num><r><t>x</t></r></num><den><r><t>2</t></r></den></f></oMath>")
                .unwrap();
        let tree = math::convert(doc.root_element(), 0).unwrap();
        assert_eq!(tree[1][0][0], "mfrac");
        assert_eq!(
            math::convert(parse("<oMath><script/></oMath>").unwrap().root_element(), 0),
            Err(BAD)
        );
        assert_eq!(
            math::convert(parse("<f><num/></f>").unwrap().root_element(), 0),
            Err(BROKEN)
        );
    }
}
