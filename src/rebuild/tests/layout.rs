//! L4 の独立入力は L3 形式で組む。XML、既存製品、画像には依存しない。
use rebuild_xml::{
    layout::{place, Origin, Rect, Request},
    meaning::{ExcelCell, Fill, Resolved, Rule, Source, Table, Title, Value, WordCell},
    Error, Fault,
};

const SRC: Source = Source {
    part_id: 3,
    byte: 27,
    rule: Rule::Explicit,
};

fn v<T>(value: T) -> Value<T> {
    Value {
        value,
        source: SRC,
        depends_on: vec![],
    }
}

fn area(x: f64, y: f64, width: f64, height: f64) -> Rect {
    Rect {
        x,
        y,
        width,
        height,
    }
}

fn window(viewport: Rect) -> Request {
    Request {
        viewport,
        ..Request::default()
    }
}

fn cell(span: u32, text: &str) -> WordCell {
    WordCell {
        span: v(span),
        text: v(text.to_owned()),
    }
}

fn word(widths: &[u32], rows: Vec<Vec<WordCell>>) -> Resolved {
    Resolved::Word(Table {
        widths: widths.iter().copied().map(v).collect(),
        rows,
    })
}

fn excel(column: u32, row: u32, number: Option<f64>) -> ExcelCell {
    ExcelCell {
        row: v(row),
        column: v(column),
        hidden: v(false),
        numeric_type: SRC,
        number: number.map(v),
    }
}

fn title(x: i64) -> Title {
    Title {
        show: v(true),
        index: v(3),
        layout_index: v(3),
        geometry: SRC,
        geometry_dependencies: vec![],
        text: v("Caption".to_owned()),
        fill: v(Fill::Rgb(0x71af32)),
        x: v(x),
        y: v(457200),
        cx: v(3657600),
        cy: v(914400),
    }
}

#[test]
fn merged_columns_keep_position_and_order_in_partial_requests() {
    // CT-160。先頭セルの原点は範囲外。2行目は結合なし。
    let doc = word(
        &[600, 900, 1200],
        vec![
            vec![cell(2, "a"), cell(1, "b")],
            vec![cell(1, "c"), cell(1, "d"), cell(1, "e")],
        ],
    );
    let full = place(&doc, Request::default()).unwrap();
    assert_eq!(full.commands.len(), 5);
    let b = &full.commands[1];
    assert_eq!(
        b.origin,
        Origin::Word {
            row: 1,
            column: 3,
            span: 1
        }
    );
    assert_eq!(b.bounds, area(100., 0., 80., 32.));
    assert_eq!((b.text_x, b.baseline, b.font_size), (104., 21., 16.));
    assert_eq!(full.commands[4].text_x, b.text_x);

    let part = place(&doc, window(area(60., 1., 80., 42.))).unwrap();
    assert_eq!(part.commands.len(), 4);
    for (cmd, (index, clip)) in part.commands.iter().zip([
        (0, area(60., 1., 40., 31.)),
        (1, area(100., 1., 40., 31.)),
        (3, area(60., 32., 40., 11.)),
        (4, area(100., 32., 40., 11.)),
    ]) {
        let original = &full.commands[index];
        assert_eq!(cmd.order, index);
        assert_eq!(cmd.origin, original.origin);
        assert_eq!(cmd.bounds, original.bounds);
        assert_eq!(
            (cmd.text_x, cmd.baseline),
            (original.text_x, original.baseline)
        );
        assert_eq!(cmd.text, original.text);
        assert_eq!(cmd.clip, clip);
    }
    let right = place(&doc, window(area(100., 0., 80., 64.))).unwrap();
    assert_eq!(right.commands.len(), 2);
    assert_eq!(right.commands[0], full.commands[1]);
    assert_eq!(right.commands[1], full.commands[4]);
}

#[test]
fn touching_fractional_edge_does_not_reveal_adjacent_text() {
    // 82/15 + (323/15 - 82/15) は f64 で 323/15 より大きくなる。
    let doc = word(
        &[82, 241, 900],
        vec![vec![cell(1, ""), cell(1, "X"), cell(1, "Y")]],
    );
    let scene = place(&doc, window(area(323. / 15., 0., 100., 32.))).unwrap();
    assert_eq!(scene.commands.len(), 1);
    assert_eq!(scene.commands[0].text, "Y");
    assert_eq!(scene.commands[0].order, 2);

    // 左右を幅に戻した値を、そのまま次回の表示要求として使う。
    let full = place(&doc, Request::default()).unwrap();
    let part = place(&doc, window(full.commands[1].bounds)).unwrap();
    assert_eq!(part.commands.len(), 1);
    assert_eq!(part.commands[0], full.commands[1]);
}

#[test]
fn sparse_cells_keep_zero_and_skip_hidden_and_offscreen_items() {
    let mut hidden = excel(2, 9, Some(222.));
    hidden.hidden.value = true;
    let sheet = Resolved::Excel(vec![
        excel(3, 7, None),
        excel(4, 7, Some(0.)),
        excel(1, 8, Some(9.)),
        hidden,
        excel(16384, 1048576, Some(-1.25)),
    ]);
    let scene = place(&sheet, Request::default()).unwrap();
    let commands = &scene.commands;
    assert_eq!(
        commands.iter().map(|c| c.text.as_str()).collect::<Vec<_>>(),
        ["", "0", "9"]
    );
    assert_eq!(commands[1].origin, Origin::Excel { row: 7, column: 4 });
    assert_eq!(commands[1].bounds, area(240., 144., 80., 24.));
    assert_eq!(commands[2].bounds, area(0., 168., 80., 24.));
    let part = place(&sheet, window(commands[1].bounds)).unwrap();
    assert_eq!(part.commands, commands[1..2]);
    let far = area(16383. * 80., 1048575. * 24., 80., 24.);
    let part = place(&sheet, window(far)).unwrap();
    assert_eq!(part.commands.len(), 1);
    assert_eq!(part.commands[0].text, "-1.25");
    assert_eq!(part.commands[0].bounds, far);
}

#[test]
fn title_has_exact_emu_origin_and_page_clip() {
    // CT-170。ページ右辺で接触・部分交差する対照。
    let doc = |t| Resolved::PowerPoint(Box::new(t));
    let scene = place(&doc(title(914400)), Request::default()).unwrap();
    assert!(scene.resources.is_empty());
    assert_eq!(scene.commands.len(), 1);
    let cmd = &scene.commands[0];
    assert_eq!(cmd.bounds, area(96., 48., 384., 96.));
    assert_eq!(cmd.clip, cmd.bounds);
    assert_eq!(
        cmd.origin,
        Origin::PowerPoint {
            x: 914400,
            y: 457200,
            cx: 3657600,
            cy: 914400
        }
    );
    assert_eq!(cmd.fill, Fill::Rgb(0x71af32));
    assert_eq!(cmd.text, "Caption");
    let req = window(area(-200., 0., 1600., 720.));
    assert!(place(&doc(title(960 * 9525)), req)
        .unwrap()
        .commands
        .is_empty());
    // 1 EMU の交差を丸め誤差として除去してはいけない。
    let sliver = place(&doc(title(960 * 9525 - 1)), req).unwrap();
    assert_eq!(sliver.commands.len(), 1);
    assert!((sliver.commands[0].clip.width * 9525. - 1.).abs() < 1e-8);
    let mut t = title(900 * 9525);
    t.fill = v(Fill::None);
    let scene = place(&doc(t), req).unwrap();
    let cmd = &scene.commands[0];
    assert_eq!(cmd.fill, Fill::None);
    assert_eq!(cmd.bounds, area(900., 48., 384., 96.));
    assert_eq!(cmd.clip, area(900., 48., 60., 96.));
    let mut hidden = title(9525);
    hidden.show.value = false;
    assert!(place(&doc(hidden), req).unwrap().commands.is_empty());
}

#[test]
fn nonfinite_inputs_out_of_range_and_unhandled_layout_stop() {
    let doc = word(&[750], vec![vec![cell(1, "a")]]);
    for bad in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let mut request = Request::default();
        request.metrics.baseline_offset = bad;
        for r in [
            request,
            window(area(bad, 0., 10., 10.)),
            window(area(0., 0., 10., bad)),
        ] {
            assert_eq!(place(&doc, r).unwrap_err().kind, Fault::Invalid);
        }
        let sheet = Resolved::Excel(vec![excel(1, 1, Some(9.)), excel(2, 1, Some(bad))]);
        assert_eq!(
            place(&sheet, Request::default()).unwrap_err(),
            Error {
                part_id: 3,
                byte: 27,
                kind: Fault::Invalid
            }
        );
    }
    for (doc, kind) in [
        (word(&[400], vec![vec![cell(2, "x")]]), Fault::Unsupported),
        (
            word(&[400], vec![vec![cell(1, "x\ny")]]),
            Fault::Unsupported,
        ),
        (word(&[u32::MAX, 1], vec![vec![cell(2, "x")]]), Fault::Limit),
        (
            Resolved::PowerPoint(Box::new(title(i64::MAX))),
            Fault::Limit,
        ),
    ] {
        assert_eq!(place(&doc, Request::default()).unwrap_err().kind, kind);
    }
}

#[test]
fn stale_font_metrics_never_reach_a_new_scene() {
    let doc = word(&[1200], vec![vec![cell(1, "abc")]]);
    let mut req = Request {
        font_generation: 9,
        ..Request::default()
    };
    assert_eq!(place(&doc, req).unwrap_err().kind, Fault::Unsupported);
    req.metrics.generation = 9;
    req.metrics.baseline_offset = 3.;
    let scene = place(&doc, req).unwrap();
    assert_eq!(scene.font_generation, 9);
    assert_eq!(scene.commands[0].baseline, 19.);
}

#[test]
fn work_commands_and_utf8_bytes_are_bounded_and_reset() {
    let doc = word(&[900, 900], vec![vec![cell(1, "a"), cell(1, "字")]]);
    let exact = Request {
        max_steps: 4,
        max_commands: 2,
        max_text_bytes: 4,
        ..Request::default()
    };
    for short in [
        Request {
            max_steps: 3,
            ..exact
        },
        Request {
            max_commands: 1,
            ..exact
        },
        Request {
            max_text_bytes: 3,
            ..exact
        },
    ] {
        assert_eq!(place(&doc, short).unwrap_err().kind, Fault::Limit);
        assert_eq!(place(&doc, exact).unwrap().commands.len(), 2);
    }
    let above = Request {
        max_steps: 5,
        max_commands: 3,
        max_text_bytes: 5,
        ..exact
    };
    assert_eq!(place(&doc, above).unwrap(), place(&doc, exact).unwrap());
    let outside = Request {
        max_commands: 0,
        max_text_bytes: 0,
        viewport: area(120., 0., 1., 1.),
        ..exact
    };
    assert!(place(&doc, outside).unwrap().commands.is_empty());
    assert_eq!(
        place(
            &doc,
            Request {
                max_steps: 3,
                ..outside
            }
        )
        .unwrap_err()
        .kind,
        Fault::Limit
    );
}

#[test]
fn signed_zero_display() {
    let sheet = Resolved::Excel(vec![
        excel(1, 1, Some(-0.)),
        excel(2, 1, Some(0.)),
        excel(3, 1, Some(-0.125)),
    ]);
    let scene = place(&sheet, Request::default()).unwrap();
    assert_eq!(
        scene
            .commands
            .iter()
            .map(|c| c.text.as_str())
            .collect::<Vec<_>>(),
        ["0", "0", "-0.125"]
    );
}
