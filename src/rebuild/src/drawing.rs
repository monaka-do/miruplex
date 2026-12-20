//! L5 の Worker 側。合成試作の等倍ページと固定フォント専用。
//! 出力は未検証の候補。Viewer が構文・世代・表示権限を別途照合する。
//! L4 の Scene に原文位置はないので、エラーの部品と位置は 0 とする。

use crate::layout::{Command, Origin, Rect, Request, Scene};
use crate::meaning::Fill;
use crate::{Error, Fault};
use std::fmt::{self, Write};
use xmlparser::XmlCharExt;

const MAX_BYTES: usize = 1 << 20;
// L4 の EMU 上限 (2^53 / 9525) を含む。Viewer と共有する試作の範囲。
const MAX_COORD: f64 = 1e12;
const INVALID: Error = error(Fault::Invalid);
const LIMIT: Error = error(Fault::Limit);
const UNSUPPORTED: Error = error(Fault::Unsupported);

const fn error(kind: Fault) -> Error {
    Error {
        part_id: 0,
        byte: 0,
        kind,
    }
}

/// エスケープと閉じタグを含めた UTF-8 長を先に検査し、一度だけ予約する。
/// 途中までの候補を呼出元へ公開しない。全体予算の管理は別境界。
pub fn render(scene: &Scene) -> Result<String, Error> {
    let request = Request::default();
    check_rect(scene.viewport)?;
    if scene.viewport != request.viewport
        || scene.font_generation != request.font_generation
        || !scene.resources.is_empty()
    {
        return Err(UNSUPPORTED);
    }
    let mut count = Output {
        remaining: MAX_BYTES,
        buffer: None,
    };
    encode(scene, &mut count)?;
    let size = MAX_BYTES - count.remaining;
    let mut svg = String::new();
    svg.try_reserve_exact(size).map_err(|_| LIMIT)?;
    encode(
        scene,
        &mut Output {
            remaining: size,
            buffer: Some(&mut svg),
        },
    )?;
    Ok(svg)
}

struct Output<'a> {
    remaining: usize,
    buffer: Option<&'a mut String>,
}

impl Write for Output<'_> {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        self.remaining = self.remaining.checked_sub(s.len()).ok_or(fmt::Error)?;
        if let Some(buf) = &mut self.buffer {
            buf.push_str(s);
        }
        Ok(())
    }
}

fn check_rect(r: Rect) -> Result<(), Error> {
    if ![r.x, r.y, r.width, r.height]
        .iter()
        .all(|v| v.abs() <= MAX_COORD)
        || r.width <= 0.
        || r.height <= 0.
    {
        return Err(INVALID);
    }
    // 小数点以下4桁に丸めた時に 0 になる正の幅・高さは描けない。
    if r.width < 0.00005 || r.height < 0.00005 {
        return Err(UNSUPPORTED);
    }
    Ok(())
}

fn check_command(cmd: &Command, page: Rect) -> Result<(), Error> {
    let b = cmd.bounds;
    let c = cmd.clip;
    check_rect(b)?;
    check_rect(c)?;
    // L4 は左右端から幅を求めている。逆算時には引き算の丸め分だけ許容。
    let axis = |start: f64, size: f64, pos: f64, length: f64, max: f64| {
        let end = start + size;
        let tolerance = f64::EPSILON * size.max(max);
        pos == start.max(0.)
            && end > pos
            && pos < max
            && pos + length <= max + f64::EPSILON * max
            && (length - (end.min(max) - pos)).abs() <= tolerance
    };
    let text_in_range = cmd.text_x.abs() <= MAX_COORD && cmd.baseline.abs() <= MAX_COORD;
    if !axis(b.x, b.width, c.x, c.width, page.width)
        || !axis(b.y, b.height, c.y, c.height, page.height)
        || !text_in_range
        || !cmd.font_size.is_finite()
        || cmd.font_size <= 0.
        || matches!(cmd.fill, Fill::Rgb(rgb) if rgb > 0xffffff)
        || u32::try_from(cmd.order).is_err()
    {
        return Err(INVALID);
    }
    if cmd.font_size != 16. {
        return Err(UNSUPPORTED);
    }
    if !cmd.text.is_empty()
        && (cmd.text_x < b.x
            || cmd.text_x >= b.x + b.width
            || cmd.baseline <= b.y
            || cmd.baseline >= b.y + b.height)
    {
        return Err(INVALID);
    }
    match cmd.origin {
        Origin::Word { row, column, span }
            if row == 0 || column == 0 || span == 0 || (column - 1).checked_add(span).is_none() =>
        {
            Err(INVALID)
        }
        Origin::Excel { row, column }
            if !(1..=1_048_576).contains(&row) || !(1..=16_384).contains(&column) =>
        {
            Err(INVALID)
        }
        Origin::PowerPoint { cx, cy, .. } if cx <= 0 || cy <= 0 => Err(INVALID),
        _ => Ok(()),
    }
}

fn encode(scene: &Scene, out: &mut Output<'_>) -> Result<(), Error> {
    out.write_str(r#"<svg xmlns="http://www.w3.org/2000/svg" width="960.0000" height="720.0000" viewBox="0.0000 0.0000 960.0000 720.0000">"#).map_err(|_| LIMIT)?;
    let mut previous = None;
    for cmd in &scene.commands {
        if previous.is_some_and(|order| order >= cmd.order) {
            return Err(INVALID);
        }
        previous = Some(cmd.order);
        check_command(cmd, scene.viewport)?;
        if cmd.text.len() > out.remaining {
            return Err(LIMIT);
        }
        item_start(out, cmd).map_err(|_| LIMIT)?;
        if !cmd.text.is_empty() {
            escaped(out, &cmd.text)?;
            out.write_str("</text>").map_err(|_| LIMIT)?;
        }
        out.write_str("</svg>").map_err(|_| LIMIT)?;
    }
    out.write_str("</svg>").map_err(|_| LIMIT)
}

fn item_start(out: &mut Output<'_>, cmd: &Command) -> fmt::Result {
    let Rect {
        x,
        y,
        width,
        height,
    } = cmd.clip;
    write!(
        out,
        r#"<svg x="{x:.4}" y="{y:.4}" width="{width:.4}" height="{height:.4}" viewBox="{x:.4} {y:.4} {width:.4} {height:.4}" overflow="hidden" data-order="{}" "#,
        cmd.order
    )?;
    match cmd.origin {
        Origin::Word { row, column, span } => write!(
            out,
            r#"data-kind="word" data-row="{row}" data-column="{column}" data-span="{span}">"#
        )?,
        Origin::Excel { row, column } => write!(
            out,
            r#"data-kind="excel" data-row="{row}" data-column="{column}">"#
        )?,
        Origin::PowerPoint { .. } => out.write_str(r#"data-kind="pptx">"#)?,
    }
    let b = cmd.bounds;
    write!(
        out,
        r#"<rect x="{:.4}" y="{:.4}" width="{:.4}" height="{:.4}" fill=""#,
        b.x, b.y, b.width, b.height
    )?;
    let color = match cmd.fill {
        Fill::None => {
            out.write_str("none")?;
            "#000000"
        }
        Fill::Rgb(rgb) => {
            write!(out, "#{rgb:06X}")?;
            // 試作の文字色。背景の輝度近似で白黒を選ぶ。
            let light = 299 * (rgb >> 16) + 587 * ((rgb >> 8) & 255) + 114 * (rgb & 255);
            if light >= 128000 {
                "#000000"
            } else {
                "#FFFFFF"
            }
        }
    };
    out.write_str("\"/>")?;
    if !cmd.text.is_empty() {
        write!(
            out,
            r#"<text x="{:.4}" y="{:.4}" font-size="16.0000" font-family="Liberation Sans" fill="{color}" xml:space="preserve">"#,
            cmd.text_x, cmd.baseline
        )?;
    }
    Ok(())
}

fn escaped(out: &mut Output<'_>, text: &str) -> Result<(), Error> {
    let mut start = 0;
    for (i, ch) in text.char_indices() {
        let entity = match ch {
            '&' => "&amp;",
            '<' => "&lt;",
            '>' => "&gt;",
            '\r' => "&#13;",
            _ if !ch.is_xml_char() => return Err(INVALID),
            _ => continue,
        };
        out.write_str(&text[start..i]).map_err(|_| LIMIT)?;
        out.write_str(entity).map_err(|_| LIMIT)?;
        start = i + ch.len_utf8();
    }
    out.write_str(&text[start..]).map_err(|_| LIMIT)
}
