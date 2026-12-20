//! L5 Worker の合成試験。Viewer の実表示・取消・履歴とは分ける。
use rebuild_xml::{
    drawing::render,
    layout::{Command, Origin, Rect, Request, Scene},
    meaning::Fill,
    xml::{self, Event},
    Error, Fault,
};

fn command(order: usize, text: &str) -> Command {
    let bounds = Rect {
        x: 4.25,
        y: 0.,
        width: 90.,
        height: 32.,
    };
    Command {
        order,
        origin: Origin::Word {
            row: 3,
            column: 2,
            span: 4,
        },
        bounds,
        clip: bounds,
        text_x: 8.25,
        baseline: 21.,
        font_size: 16.,
        text: text.into(),
        fill: Fill::None,
    }
}

fn scene(commands: Vec<Command>) -> Scene {
    Scene {
        viewport: Request::default().viewport,
        font_generation: 0,
        commands,
        resources: vec![],
    }
}

fn failure(s: &Scene, kind: Fault) {
    let result = render(s);
    assert!(result.is_err());
    assert_eq!(
        result.err(),
        Some(Error {
            part_id: 0,
            byte: 0,
            kind
        })
    );
}

#[test]
fn word_wire_format_and_text_round_trip() {
    let text = " あ\t\r\n'\"</text><image href='x'/>&amp;]]>👋 ";
    let svg = render(&scene(vec![command(0, text)])).unwrap();
    let expected = concat!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="960.0000" height="720.0000" viewBox="0.0000 0.0000 960.0000 720.0000">"#,
        r#"<svg x="4.2500" y="0.0000" width="90.0000" height="32.0000" viewBox="4.2500 0.0000 90.0000 32.0000" overflow="hidden" data-order="0" data-kind="word" data-row="3" data-column="2" data-span="4">"#,
        r#"<rect x="4.2500" y="0.0000" width="90.0000" height="32.0000" fill="none"/>"#,
        r##"<text x="8.2500" y="21.0000" font-size="16.0000" font-family="Liberation Sans" fill="#000000" xml:space="preserve">"##,
        " あ\t&#13;\n'\"&lt;/text&gt;&lt;image href='x'/&gt;&amp;amp;]]&gt;👋 </text></svg></svg>"
    );
    assert_eq!(svg, expected);
    let parsed = xml::parse(7, svg.as_bytes(), xml::Limits::default()).unwrap();
    assert_eq!(parsed.usage.elements, 4);
    let recovered: String = parsed
        .events()
        .iter()
        .filter_map(|event| match event {
            Event::Text { value, .. } => Some(value.as_str()),
            _ => None,
        })
        .collect();
    assert_eq!(recovered, text);
}

#[test]
fn excel_keeps_zeros_empty_cells_repeated_text_and_order_gaps() {
    let mut cells = vec![command(1, "0"), command(4, ""), command(5, "0")];
    for (index, cell) in cells.iter_mut().enumerate() {
        cell.origin = Origin::Excel {
            row: 12,
            column: index as u32 + 1,
        };
    }
    let svg = render(&scene(cells)).unwrap();
    assert_eq!(svg.matches(">0</text>").count(), 2);
    assert_eq!(svg.matches("<text ").count(), 2);
    assert_eq!(svg.matches("<rect ").count(), 3);
    let mut previous = 0;
    for (order, column) in [(1, 1), (4, 2), (5, 3)] {
        let pattern = format!(
            r#"data-order="{order}" data-kind="excel" data-row="12" data-column="{column}""#
        );
        let position = svg.find(&pattern).unwrap();
        assert!(previous < position);
        previous = position;
    }
    for order in [3, 4] {
        failure(
            &scene(vec![command(4, "first"), command(order, "second")]),
            Fault::Invalid,
        );
    }
}

#[test]
fn pptx_partial_clip_does_not_move_text_or_rect() {
    let mut title = command(0, "Title");
    title.origin = Origin::PowerPoint {
        x: -9525,
        y: 0,
        cx: 952500,
        cy: 304800,
    };
    title.bounds.x = -1.;
    title.bounds.width = 100.;
    title.clip.x = 0.;
    title.clip.width = 99.;
    title.text_x = 3.;
    title.fill = Fill::Rgb(0x02af);
    let mut s = scene(vec![title]);
    let svg = render(&s).unwrap();
    assert!(svg.contains(r#"viewBox="0.0000 0.0000 99.0000 32.0000" overflow="hidden" data-order="0" data-kind="pptx">"#));
    assert!(svg.contains(r##"<rect x="-1.0000" y="0.0000" width="100.0000" height="32.0000" fill="#0002AF"/><text x="3.0000" y="21.0000""##));
    assert!(svg.contains(r##"fill="#FFFFFF" xml:space="preserve">Title</text>"##));
    s.commands[0].fill = Fill::Rgb(0xffffff);
    assert!(render(&s)
        .unwrap()
        .contains(r##"fill="#000000" xml:space"##));
    s.commands[0].fill = Fill::Rgb(0x1000000);
    failure(&s, Fault::Invalid);
}

#[test]
fn rejects_missing_resources_changed_metrics_and_invalid_viewport() {
    let mut s = scene(vec![]);
    let blank = render(&s).unwrap();
    assert!(blank.ends_with("></svg>"));
    s.resources.push(42);
    failure(&s, Fault::Unsupported);
    s.resources.clear();
    s.font_generation = 1;
    failure(&s, Fault::Unsupported);
    s.font_generation = 0;
    s.viewport.width += 1.;
    failure(&s, Fault::Unsupported);
    s.viewport.width = f64::NAN;
    failure(&s, Fault::Invalid);
    let mut c = command(0, "X");
    c.font_size = 15.;
    failure(&scene(vec![c]), Fault::Unsupported);
    assert_eq!(render(&scene(vec![])).unwrap(), blank);
}

#[test]
fn invalid_final_command_never_returns_a_prefix() {
    let bad: &[fn(&mut Command)] = &[
        |c| c.clip.width = f64::NEG_INFINITY,
        |c| c.clip.y = f64::NAN,
        |c| c.clip.x = -1.,
        |c| c.clip.height = 0.,
        |c| c.clip.width += 0.001,
        |c| c.bounds.y = f64::INFINITY,
        |c| c.bounds.width = f64::MAX,
        |c| c.bounds.height = -3.,
        |c| c.text_x = f64::NAN,
        |c| c.baseline = f64::INFINITY,
        |c| c.font_size = f64::NAN,
        |c| c.text.push('\0'),
        |c| c.text.push('\u{fffe}'),
        |c| c.origin = Origin::Excel { row: 0, column: 1 },
        |c| {
            c.origin = Origin::Excel {
                row: 1,
                column: 16_385,
            }
        },
        |c| {
            c.origin = Origin::Word {
                row: 1,
                column: 0,
                span: 1,
            }
        },
        |c| {
            c.origin = Origin::Word {
                row: 1,
                column: u32::MAX,
                span: 2,
            }
        },
    ];
    for modify in bad {
        let mut c = command(1, "end");
        modify(&mut c);
        failure(&scene(vec![command(0, "private"), c]), Fault::Invalid);
    }
    let next = render(&scene(vec![command(0, "ok")])).unwrap();
    assert!(!next.contains("private"));
}

#[test]
fn positive_intersection_must_survive_decimal_rounding() {
    let mut c = command(0, "");
    c.bounds.x = -10.;
    c.bounds.width = 10.000049;
    c.clip.x = 0.;
    c.clip.width = 0.000049;
    let mut s = scene(vec![c]);
    failure(&s, Fault::Unsupported);
    s.commands[0].bounds.width = 10.00005;
    s.commands[0].clip.width = 0.00005;
    assert!(render(&s).unwrap().contains(r#"width="0.0001""#));
}

#[test]
fn utf8_limit_includes_escaped_entities_and_last_closing_tag() {
    const MAX: usize = 1 << 20;
    let mut s = scene(vec![command(0, "あ"), command(1, "x")]);
    let overhead = render(&s).unwrap().len() - 1;
    let room = MAX - overhead - 1;
    s.commands[1].text = "&".repeat(room / 5) + &"x".repeat(room % 5);
    assert_eq!(render(&s).unwrap().len(), MAX - 1);
    s.commands[1].text.push('x');
    assert_eq!(render(&s).unwrap().len(), MAX);
    s.commands[1].text.push('x');
    failure(&s, Fault::Limit);
    s.commands[1].text.clear();
    assert!(render(&s).unwrap().ends_with("</svg></svg>"));
}
