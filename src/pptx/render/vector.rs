// Reconstruct primitives only. Never splice source markup into the slide.
use super::*;
const SVG: &str = "http://www.w3.org/2000/svg";
fn check(n: N, keys: &[&str]) -> Result<()> {
    if n.tag_name().namespace() != Some(SVG)
        || n.attributes()
            .any(|a| a.namespace().is_some() || !keys.contains(&a.name()))
    {
        return Err(BAD);
    }
    Ok(())
}
fn scalar(v: &str) -> Result<f64> {
    let n = v.parse::<u32>().map_err(|_| BAD)?;
    if n > 1000000 {
        return Err(LIMIT);
    }
    Ok(n as f64)
}
fn positive(v: &str) -> Result<f64> {
    let x = scalar(v)?;
    if x == 0. {
        return Err(BAD);
    }
    Ok(x)
}
fn paint(n: N) -> Result<String> {
    let c = n.attribute("fill").unwrap_or("black");
    match c {
        "white" => Ok("#ffffff".into()),
        "black" => Ok("#000000".into()),
        _ => {
            let v = c.strip_prefix('#').ok_or(BAD)?;
            if v.len() == 3 && v.is_ascii() {
                hex(&v.chars().flat_map(|x| [x, x]).collect::<String>()).ok_or(BAD)
            } else {
                hex(v).ok_or(BAD)
            }
        }
    }
}
impl Scene {
    pub(super) fn vector(&mut self, xml: &str, Box2(x, y, w, h): Box2) -> Result<()> {
        let doc = parse(xml)?;
        let root = doc.root_element();
        check(root, &["viewBox"])?;
        if !root.has_tag_name("svg") || root.descendants().count() > 512 {
            return Err(BAD);
        }
        let parts = attr(root, "viewBox")
            .split_ascii_whitespace()
            .collect::<Vec<_>>();
        let ["0", "0", a, b] = parts.as_slice() else {
            return Err(BAD);
        };
        let (vw, vh) = (positive(a)?, positive(b)?);
        let scale = (w / vw).min(h / vh);
        if scale <= 0. {
            return Err(BAD);
        }
        self.push(Item::Group(format!(
            "translate({} {}) scale({scale} {scale})",
            x + (w - scale * vw) / 2.,
            y + (h - scale * vh) / 2.
        )))?;
        let start = self.items.len();
        for n in root.children() {
            if n.is_comment() || n.is_text() && n.text().unwrap_or("").trim().is_empty() {
                continue;
            }
            let pos = |k| scalar(n.attribute(k).unwrap_or("0"));
            let fill = paint(n)?;
            let none = "none".to_owned();
            match n.tag_name().name() {
                "rect" if !n.has_children() => {
                    check(n, &["x", "y", "width", "height", "fill"])?;
                    let (l, t, r, d) = (
                        pos("x")?,
                        pos("y")?,
                        positive(attr(n, "width"))?,
                        positive(attr(n, "height"))?,
                    );
                    if l + r > vw || t + d > vh {
                        return Err(BAD);
                    }
                    self.push(Item::Rect(Box2(l, t, r, d), fill, none, 0.))?;
                }
                "circle" if !n.has_children() => {
                    check(n, &["cx", "cy", "r", "fill"])?;
                    let (cx, cy, r) = (pos("cx")?, pos("cy")?, positive(attr(n, "r"))?);
                    if cx < r || cy < r || cx + r > vw || cy + r > vh {
                        return Err(BAD);
                    }
                    self.push(Item::Oval(Box2(cx - r, cy - r, 2. * r, 2. * r), fill, none))?;
                }
                "text" => {
                    check(n, &["x", "y", "font-size", "fill", "text-anchor"])?;
                    let t = n.text().ok_or(BAD)?;
                    let (tx, ty, size) = (pos("x")?, pos("y")?, positive(attr(n, "font-size"))?);
                    if n.children().count() != 1
                        || t.trim().is_empty()
                        || t.len() > 1024
                        || tx > vw
                        || ty > vh
                        || size > vh
                    {
                        return Err(BAD);
                    }
                    match n.attribute("text-anchor") {
                        None | Some("start") => (),
                        Some("middle") => {
                            self.runs
                                .insert(self.items.len(), " text-anchor='middle'".into());
                        }
                        _ => return Err(BAD),
                    }
                    self.push(Item::Label(tx, ty, size, fill, t.into(), false))?;
                }
                _ => return Err(BAD),
            }
        }
        if self.items.len() == start {
            return Err(BAD);
        }
        self.approximate = true;
        self.push(Item::End)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ct57_rebuild_or_reject() {
        let draw = |body: &str| {
            let mut s = Scene::default();
            s.vector(
                &format!("<svg xmlns='{SVG}' viewBox='0 0 40 30'>{body}</svg>"),
                Box2(0., 0., 40., 30.),
            )?;
            s.svg(40., 30.)
        };
        let out=draw("<rect width='40' height='30' fill='#eef'/><circle cx='20' cy='15' r='10'/><text x='20' y='16' text-anchor='middle' font-size='7' fill='white'>&lt;SVG&gt;</text>").unwrap();
        for value in ["#eeeeff", "<ellipse", "text-anchor='middle'", "&lt;SVG&gt;"] {
            assert!(out.contains(value))
        }
        for item in [
            "",
            "<script/>",
            "<image href='https://example.org'/>",
            "<rect width='1' height='1' onclick='x'/>",
            "<circle r='1' fill='url(#id)'/>",
            "<rect xmlns='urn:test' width='1' height='1'/>",
            "<text font-size='1'>ok<script/></text>",
        ] {
            assert!(
                draw(&format!("<rect width='2' height='2'/>{item}")).is_err() || item.is_empty()
            );
        }
        assert!(draw("").is_err());
    }
}
