//! Bounded worksheet presentation. No style text from the document is used as CSS.
use super::{index, one, Coordinates, Error, Node, Point, Rect, Result, Saved, VisibleCell};
use serde_json::{json, Value};
use std::collections::BTreeMap;

#[derive(Default, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Font {
    color: Option<u32>,
    points: Option<u16>, // tenths of a point
    bold: bool,
    italic: bool,
}

#[derive(Default, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Border {
    edges: [Option<u32>; 4],
    logical: bool,
}

#[derive(Default, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Cell {
    font: Font,
    fill: Option<u32>,
    border: Border,
    direction: Option<&'static str>,
    horizontal: Option<&'static str>,
    vertical: Option<&'static str>,
    wrap: Option<bool>,
}

fn rgb(n: Node<'_, '_>, tag: &str) -> Result<Option<u32>> {
    let Some(color) = one(n, tag)? else {
        return Ok(None);
    };
    // Theme, indexed, and tinted colors need a palette resolver.
    let Some(raw) = color.attribute("rgb") else {
        return Ok(None);
    };
    if color.has_attribute("tint") {
        return Ok(None);
    }
    if raw.len() != 8 || !raw.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(Error::Broken);
    }
    Ok(Some(
        u32::from_str_radix(&raw[2..], 16).map_err(|_| Error::Broken)?,
    ))
}

fn flag(raw: Option<&str>, default: bool) -> Result<bool> {
    match raw {
        None => Ok(default),
        Some("1" | "true") => Ok(true),
        Some("0" | "false") => Ok(false),
        _ => Err(Error::Broken),
    }
}

fn positive(raw: &str) -> Result<f64> {
    raw.parse::<f64>()
        .ok()
        .filter(|n| n.is_finite() && *n > 0.)
        .ok_or(Error::Broken)
}

fn entries<T>(
    root: Node<'_, '_>,
    table: &str,
    tag: &str,
    parse: impl Fn(Node<'_, '_>) -> Result<T>,
) -> Result<Vec<T>> {
    let mut values = Vec::new();
    if let Some(list) = one(root, table)? {
        for item in list.children().filter(Node::is_element) {
            if !item.has_tag_name(tag) {
                return Err(Error::Unsupported);
            }
            if values.len() >= 65536 {
                return Err(Error::Limit);
            }
            values.push(parse(item)?);
        }
    }
    Ok(values)
}

pub(super) struct Catalog {
    fonts: Vec<Font>,
    fills: Vec<Option<u32>>,
    borders: Vec<Border>,
}

impl Catalog {
    pub(super) fn read(root: Node<'_, '_>) -> Result<Self> {
        let fonts = entries(root, "fonts", "font", |n| {
            let points = one(n, "sz")?
                .map(|s| positive(s.attribute("val").ok_or(Error::Broken)?))
                .transpose()?;
            Ok(Font {
                color: rgb(n, "color")?,
                points: points.map(|p| (10. * p).round().clamp(60., 720.) as u16),
                italic: one(n, "i")?
                    .map(|i| flag(i.attribute("val"), true))
                    .transpose()?
                    .unwrap_or(false),
                bold: one(n, "b")?
                    .map(|b| flag(b.attribute("val"), true))
                    .transpose()?
                    .unwrap_or(false),
            })
        })?;
        let fills = entries(root, "fills", "fill", |n| match one(n, "patternFill")? {
            Some(p) if p.attribute("patternType") == Some("solid") => rgb(p, "fgColor"),
            _ => Ok(None),
        })?;
        let borders = entries(root, "borders", "border", |n| {
            // §18.8.16/37: start/end depend on cell direction. Transitional
            // CT_Border also permits physical left/right. Do not guess priority.
            let logical = one(n, "start")?.is_some() || one(n, "end")?.is_some();
            let physical = one(n, "left")?.is_some() || one(n, "right")?.is_some();
            if physical
                && (logical
                    || root.tag_name().namespace()
                        == Some(super::Format::Excel.namespace(super::Conformance::Strict)))
            {
                return Err(Error::Unsupported);
            }
            let names = if logical {
                ["top", "end", "bottom", "start"]
            } else {
                ["top", "right", "bottom", "left"]
            };
            let mut edges = [None; 4];
            for (edge, name) in edges.iter_mut().zip(names) {
                if let Some(side) = one(n, name)? {
                    if side.attribute("style") == Some("thin") {
                        *edge = Some(rgb(side, "color")?.unwrap_or(0));
                    }
                }
            }
            Ok(Border { edges, logical })
        })?;
        Ok(Self {
            fonts,
            fills,
            borders,
        })
    }

    // §18.8.45: apply each property group independently of the number format.
    pub(super) fn resolve(&self, xf: Node<'_, '_>, parent: Option<Cell>) -> Result<Cell> {
        fn select<T: Copy + Default>(
            xf: Node<'_, '_>,
            key: &str,
            apply: &str,
            table: &[T],
            inherited: Option<T>,
        ) -> Result<T> {
            let explicit = xf.attribute(key);
            if !flag(
                xf.attribute(apply),
                explicit.is_some() || inherited.is_none(),
            )? {
                return Ok(inherited.unwrap_or_default());
            }
            if table.is_empty() && explicit.is_none() {
                return Ok(T::default());
            }
            table
                .get(index(explicit.unwrap_or("0"))?)
                .copied()
                .ok_or(Error::Broken)
        }
        let mut cell = Cell {
            font: select(
                xf,
                "fontId",
                "applyFont",
                &self.fonts,
                parent.map(|p| p.font),
            )?,
            fill: select(
                xf,
                "fillId",
                "applyFill",
                &self.fills,
                parent.map(|p| p.fill),
            )?,
            border: select(
                xf,
                "borderId",
                "applyBorder",
                &self.borders,
                parent.map(|p| p.border),
            )?,
            ..parent.unwrap_or_default()
        };
        let align = one(xf, "alignment")?;
        // Keep omission distinct from an explicit disable. A disabled group
        // inherits the parent as a whole, even with a local alignment element.
        let wrap = align
            .and_then(|a| a.attribute("wrapText"))
            .map(|raw| flag(Some(raw), false))
            .transpose()?;
        if flag(xf.attribute("applyAlignment"), align.is_some())? {
            cell.wrap = wrap;
            cell.direction = match align.and_then(|a| a.attribute("readingOrder")) {
                None => None,
                Some("0") => Some("auto"),
                Some("1") => Some("ltr"),
                Some("2") => Some("rtl"),
                _ => return Err(Error::Unsupported),
            };
            cell.horizontal = match align.and_then(|a| a.attribute("horizontal")) {
                Some("left") => Some("left"),
                Some("center") => Some("center"),
                Some("right") => Some("right"),
                _ => None,
            };
            cell.vertical = match align.and_then(|a| a.attribute("vertical")) {
                Some("top") => Some("top"),
                Some("center") => Some("middle"),
                Some("bottom") => Some("bottom"),
                _ => None,
            };
        }
        Ok(cell)
    }
}

#[derive(Default)]
pub(super) struct Sheet {
    widths: Vec<u32>,
    heights: Vec<u32>,
    hide_grid: bool,
    rtl: bool,
    custom: bool,
    pub(super) cells: BTreeMap<Point, Cell>,
}

impl Sheet {
    pub(super) fn measure(&mut self, root: Node<'_, '_>, Rect((x, y), (u, v)): Rect) -> Result<()> {
        if u - x > 50 || v - y > 200 {
            return Err(Error::Limit);
        }
        if let Some(views) = one(root, "sheetViews")? {
            let view = super::required(views, "sheetView")?;
            self.rtl = flag(view.attribute("rightToLeft"), false)?;
            self.hide_grid = !flag(view.attribute("showGridLines"), true)?;
        }
        // §18.3.1.13: approximate the Normal font maximum digit width by
        // seven CSS px (Calibri 11 at 96 dpi). Row heights are in points.
        let width =
            |w: &str| -> Result<u32> { Ok((positive(w)? * 7.).round().clamp(8., 1024.) as u32) };
        let height = |h: &str| -> Result<u32> {
            Ok((positive(h)? * 4. / 3.).round().clamp(4., 550.) as u32)
        };
        let defaults = one(root, "sheetFormatPr")?;
        let w = defaults
            .and_then(|f| f.attribute("defaultColWidth"))
            .map(width)
            .transpose()?;
        let h = defaults
            .and_then(|f| f.attribute("defaultRowHeight"))
            .map(height)
            .transpose()?;
        self.custom = w.is_some() || h.is_some() || self.hide_grid || self.rtl;
        self.widths = vec![w.unwrap_or(64); (u - x) as usize];
        self.heights = vec![h.unwrap_or(20); (v - y) as usize];
        let coord = |n: Node<'_, '_>, key: &str| {
            n.attribute(key)
                .and_then(|s| s.parse::<u32>().ok())
                .ok_or(Error::Broken)
        };
        let mut prev = 0;
        for cols in root.children().filter(|n| n.has_tag_name("cols")) {
            for col in cols.children().filter(Node::is_element) {
                let (min, max) = (coord(col, "min")?, coord(col, "max")?);
                if !col.has_tag_name("col") || min <= prev || min > max || max > 16384 {
                    return Err(Error::Unsupported);
                }
                prev = max;
                if let Some(raw) = col.attribute("width") {
                    let pixels = width(raw)?;
                    for i in (min - 1).max(x)..max.min(u) {
                        self.widths[(i - x) as usize] = pixels;
                        self.custom = true;
                    }
                }
            }
        }
        let mut coordinates = Coordinates::default();
        for row in super::required(root, "sheetData")?
            .children()
            .filter(Node::is_element)
        {
            let r = coordinates.start_row(row.attribute("r"))?;
            if let Some(raw) = row.attribute("ht") {
                if y < r && r <= v {
                    self.heights[(r - y - 1) as usize] = height(raw)?;
                    self.custom = true;
                }
            }
        }
        Ok(())
    }

    pub(super) fn layout(self, cells: &[VisibleCell]) -> Option<Value> {
        // A plain sheet normally needs no layout. Booleans still need the
        // General alignment rule (§18.18.40) even on an unstyled sheet.
        if !self.custom
            && self.cells.is_empty()
            && !cells
                .iter()
                .any(|c| matches!(c.value.as_ref().map(|v| &v.saved), Some(Saved::Boolean(_))))
        {
            return None;
        }
        let mut palette = BTreeMap::new();
        let mut styles = Vec::new();
        let mut refs = Vec::new();
        for cell in cells {
            let mut paint = self.cells.get(&cell.origin).copied().unwrap_or_default();
            if paint.horizontal.is_none() {
                paint.horizontal = Some(match cell.value.as_ref().map(|v| &v.saved) {
                    Some(Saved::Number(_)) => "right",
                    Some(Saved::Boolean(_) | Saved::Error(_)) => "center",
                    _ => "left",
                });
            }
            let id=palette.entry(paint).or_insert_with(||{
                let id=styles.len();
                styles.push(json!({"fg":paint.font.color,"bg":paint.fill,"bold":paint.font.bold,
                    "italic":paint.font.italic,"wrap":paint.wrap,
                    "size":paint.font.points,"edges":paint.border.edges,"logical":paint.border.logical,"dir":paint.direction,"align":paint.horizontal,"valign":paint.vertical.unwrap_or("bottom")}));
                id
            });
            refs.push(*id);
        }
        Some(
            json!({"widths":self.widths,"heights":self.heights,"grid":!self.hide_grid,"rtl":self.rtl,"styles":styles,"refs":refs}),
        )
    }
}
