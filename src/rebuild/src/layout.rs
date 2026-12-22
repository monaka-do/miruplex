//! L4 合成部品 (layers.md 1.2)。ページ原点の CSS px、等倍、平行移動のみ。
//! 連続する表・シートと固定ページの単一矩形表題に限定。セル・図形を
//! 可視判定の単位とし、部分交差は枠と文字を一緒に clip する。
//! 改ページ、文字ごとの計測、折り返し、自動調整、回転、図形の重なりは
//! 対象外。固定のローカルフォントを用い、文書資源を要求しない。
//! 各上限はこの呼出し内だけ。全体予約・取消・画面での再照合は別境界。

use crate::meaning::{ExcelCell, Fill, Resolved, Source, Table, Title};
use crate::{Error, Fault};
use std::io::{Cursor, Write};

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

const PAGE: Rect = Rect {
    x: 0.,
    y: 0.,
    width: 960.,
    height: 720.,
};

// 幅の再加算で隣接する枠に文字が漏れないよう、判定までは両端を保持する。
#[derive(Clone, Copy, PartialEq)]
struct Edges {
    left: f64,
    top: f64,
    right: f64,
    bottom: f64,
}

impl From<Rect> for Edges {
    fn from(r: Rect) -> Self {
        Self {
            left: r.x,
            top: r.y,
            right: r.x + r.width,
            bottom: r.y + r.height,
        }
    }
}

impl Edges {
    fn valid(self) -> bool {
        self.left.is_finite()
            && self.top.is_finite()
            && self.right.is_finite()
            && self.bottom.is_finite()
            && self.right > self.left
            && self.bottom > self.top
    }

    fn intersect(self, other: Self) -> Option<Self> {
        let result = Self {
            left: self.left.max(other.left),
            top: self.top.max(other.top),
            right: self.right.min(other.right),
            bottom: self.bottom.min(other.bottom),
        };
        result.valid().then_some(result)
    }

    fn rect(self) -> Rect {
        // bounds / clip 自体を次の表示要求に使っても隣の枠を含めない。
        // 正の有限幅の再加算が端を越える場合だけ、直前の表現可能値を使う。
        fn length(start: f64, end: f64) -> f64 {
            let distance = end - start;
            if start + distance > end {
                f64::from_bits(distance.to_bits() - 1)
            } else {
                distance
            }
        }
        Rect {
            x: self.left,
            y: self.top,
            width: length(self.left, self.right),
            height: length(self.top, self.bottom),
        }
    }
}

#[derive(Debug, Clone, Copy)]
pub struct Metrics {
    pub generation: u64,
    pub font_size: f64,
    /// 縦中央から基準線までの距離。下が正。
    pub baseline_offset: f64,
}

#[derive(Debug, Clone, Copy)]
pub struct Request {
    pub viewport: Rect,
    pub font_generation: u64,
    pub metrics: Metrics,
    /// 枠外の走査を含むセル・図形数と Word の参照列数の合計。
    pub max_steps: usize,
    pub max_commands: usize,
    pub max_text_bytes: usize,
}

impl Default for Request {
    fn default() -> Self {
        Self {
            viewport: PAGE,
            font_generation: 0,
            metrics: Metrics {
                generation: 0,
                font_size: 16.,
                baseline_offset: 5.,
            },
            max_steps: 65536,
            max_commands: 4096,
            max_text_bytes: 256 * 1024,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Origin {
    Word { row: u32, column: u32, span: u32 },
    Excel { row: u32, column: u32 },
    PowerPoint { x: i64, y: i64, cx: i64, cy: i64 },
}

#[derive(Debug, PartialEq)]
pub struct Command {
    /// 枠外を省く前の順序。0始まり。行・列は1始まり。
    pub order: usize,
    pub origin: Origin,
    pub bounds: Rect,
    pub clip: Rect,
    pub text_x: f64,
    pub baseline: f64,
    pub font_size: f64,
    pub text: String,
    pub fill: Fill,
}

#[derive(Debug, PartialEq)]
pub struct Scene {
    pub viewport: Rect,
    pub font_generation: u64,
    pub commands: Vec<Command>,
    pub resources: Vec<u64>,
}

fn error(src: Source, kind: Fault) -> Error {
    Error {
        part_id: src.part_id,
        byte: src.byte,
        kind,
    }
}

pub fn place(input: &Resolved, request: Request) -> Result<Scene, Error> {
    let m = request.metrics;
    // 表示要求側の異常には原文位置がない。
    if !Edges::from(request.viewport).valid()
        || !m.font_size.is_finite()
        || m.font_size <= 0.
        || !m.baseline_offset.is_finite()
    {
        return Err(Error {
            part_id: 0,
            byte: 0,
            kind: Fault::Invalid,
        });
    }
    if request.font_generation != m.generation {
        return Err(Error {
            part_id: 0,
            byte: 0,
            kind: Fault::Unsupported,
        });
    }
    let mut builder = Builder {
        request,
        commands: Vec::new(),
        order: 0,
    };
    match input {
        Resolved::Word(table) => builder.word(table)?,
        Resolved::Excel(cells) => builder.excel(cells)?,
        Resolved::PowerPoint(title) => builder.title(title)?,
    }
    Ok(Scene {
        viewport: request.viewport,
        font_generation: request.font_generation,
        commands: builder.commands,
        resources: Vec::new(),
    })
}

// 失敗時は作成途中の命令を呼出側へ返さない。
struct Builder {
    request: Request,
    commands: Vec<Command>,
    order: usize,
}

impl Builder {
    fn charge(&mut self, n: usize, source: Source) -> Result<(), Error> {
        self.request.max_steps = self
            .request
            .max_steps
            .checked_sub(n)
            .ok_or_else(|| error(source, Fault::Limit))?;
        Ok(())
    }

    fn emit(
        &mut self,
        origin: Origin,
        frame: Edges,
        text: &str,
        source: Source,
        fill: Fill,
    ) -> Result<(), Error> {
        let order = self.order;
        self.order = order
            .checked_add(1)
            .ok_or_else(|| error(source, Fault::Limit))?;
        if !frame.valid() {
            return Err(error(source, Fault::Invalid));
        }
        let mut clip = frame.intersect(self.request.viewport.into());
        if matches!(origin, Origin::PowerPoint { .. }) {
            clip = clip.and_then(|c| c.intersect(PAGE.into()));
        }
        let Some(clip) = clip else {
            return Ok(());
        };
        let bounds = frame.rect();
        // 前回の枠にぴったり合わせた要求では、再減算による縮みを避ける。
        let clip = if clip == Edges::from(bounds) {
            bounds
        } else {
            clip.rect()
        };
        let req = &mut self.request;
        if self.commands.len() >= req.max_commands {
            return Err(error(source, Fault::Limit));
        }
        req.max_text_bytes = req
            .max_text_bytes
            .checked_sub(text.len())
            .ok_or_else(|| error(source, Fault::Limit))?;
        let text_x = bounds.x + 4.;
        let baseline = bounds.y + bounds.height / 2. + req.metrics.baseline_offset;
        if !text.is_empty()
            && (text.contains(['\r', '\n', '\t'])
                || req.metrics.font_size > bounds.height
                || text_x >= frame.right
                || baseline <= bounds.y
                || baseline >= frame.bottom)
        {
            return Err(error(source, Fault::Unsupported));
        }
        self.commands
            .try_reserve(1)
            .map_err(|_| error(source, Fault::Limit))?;
        let mut owned = String::new();
        owned
            .try_reserve_exact(text.len())
            .map_err(|_| error(source, Fault::Limit))?;
        owned.push_str(text);
        self.commands.push(Command {
            order,
            origin,
            bounds,
            clip,
            text_x,
            baseline,
            font_size: req.metrics.font_size,
            text: owned,
            fill,
        });
        Ok(())
    }

    // CT-160。各行を先頭から走査し、列の境界を twips のまま積算する。
    fn word(&mut self, table: &Table) -> Result<(), Error> {
        for (index, cells) in table.rows.iter().enumerate() {
            let mut used = 0u32;
            let mut twips = 0u32;
            for cell in cells {
                let src = cell.span.source;
                let span = cell.span.value;
                if span == 0 {
                    return Err(error(src, Fault::Invalid));
                }
                let end = used
                    .checked_add(span)
                    .ok_or_else(|| error(src, Fault::Limit))?;
                let widths = table
                    .widths
                    .get(used as usize..end as usize)
                    .ok_or_else(|| error(src, Fault::Unsupported))?;
                self.charge(1, src)?;
                self.charge(widths.len(), src)?;
                let x = f64::from(twips) / 15.;
                for width in widths {
                    if width.value == 0 {
                        return Err(error(width.source, Fault::Unsupported));
                    }
                    twips = twips
                        .checked_add(width.value)
                        .ok_or_else(|| error(width.source, Fault::Limit))?;
                }
                let row = u32::try_from(index)
                    .ok()
                    .and_then(|v| v.checked_add(1))
                    .ok_or_else(|| error(src, Fault::Limit))?;
                self.emit(
                    Origin::Word {
                        row,
                        column: used + 1,
                        span,
                    },
                    Edges {
                        left: x,
                        top: f64::from(row - 1) * 32.,
                        right: f64::from(twips) / 15.,
                        bottom: f64::from(row) * 32.,
                    },
                    &cell.text.value,
                    cell.text.source,
                    Fill::None,
                )?;
                used = end;
            }
        }
        Ok(())
    }

    // 疎な番地を直接使用。空セルも枠を持ち、保存値0と区別する。
    fn excel(&mut self, cells: &[ExcelCell]) -> Result<(), Error> {
        for cell in cells {
            self.charge(1, cell.row.source)?;
            if cell.hidden.value {
                continue;
            }
            let (row, column) = (cell.row.value, cell.column.value);
            if !(1..=1_048_576).contains(&row) {
                return Err(error(cell.row.source, Fault::Invalid));
            }
            if !(1..=16_384).contains(&column) {
                return Err(error(cell.column.source, Fault::Invalid));
            }
            // f64 の十進表記を一時ヒープ割当なしで作る。表示書式は対象外。
            let mut buffer = [0; 328];
            let (text, source) = if let Some(n) = &cell.number {
                if !n.value.is_finite() {
                    return Err(error(n.source, Fault::Invalid));
                }
                let mut out = Cursor::new(&mut buffer[..]);
                let value = if n.value == 0.0 { 0.0 } else { n.value };
                write!(out, "{value}").map_err(|_| error(n.source, Fault::Limit))?;
                let len = out.position() as usize;
                (
                    std::str::from_utf8(&buffer[..len])
                        .map_err(|_| error(n.source, Fault::Invalid))?,
                    n.source,
                )
            } else {
                ("", cell.column.source)
            };
            self.emit(
                Origin::Excel { row, column },
                Rect {
                    x: f64::from(column - 1) * 80.,
                    y: f64::from(row - 1) * 24.,
                    width: 80.,
                    height: 24.,
                }
                .into(),
                text,
                source,
                Fill::None,
            )?;
        }
        Ok(())
    }

    // CT-170 のうち単一の矩形。ページ外の内容は表示要求を広げても返さない。
    fn title(&mut self, title: &Title) -> Result<(), Error> {
        self.charge(1, title.geometry)?;
        if !title.show.value {
            return Ok(());
        }
        let (x, y, cx, cy) = (title.x.value, title.y.value, title.cx.value, title.cy.value);
        if matches!(title.fill.value, Fill::Rgb(rgb) if rgb > 0xffffff) {
            return Err(error(title.fill.source, Fault::Invalid));
        }
        let (left, right) = axis(x, cx, title.cx.source)?;
        let (top, bottom) = axis(y, cy, title.cy.source)?;
        self.emit(
            Origin::PowerPoint { x, y, cx, cy },
            Edges {
                left,
                top,
                right,
                bottom,
            },
            &title.text.value,
            title.text.source,
            title.fill.value,
        )
    }
}

fn axis(start: i64, length: i64, source: Source) -> Result<(f64, f64), Error> {
    if length <= 0 {
        return Err(error(source, Fault::Unsupported));
    }
    let end = start
        .checked_add(length)
        .ok_or_else(|| error(source, Fault::Limit))?;
    // 整数での演算結果を正確に f64 に移せる範囲に限る。
    if [start, length, end]
        .iter()
        .any(|n| n.unsigned_abs() > (1 << 53))
    {
        return Err(error(source, Fault::Unsupported));
    }
    Ok((start as f64 / 9525., end as f64 / 9525.))
}
