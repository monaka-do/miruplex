//! P01 projects one selected chart or PNG reference. No rasterization.
use super::{walk, Attr, Conformance, Document, Error, Event, Format, Part, Result, Target};

const SLIDE: &str = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml";
pub(super) const CHART: &str = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml";
const PNG: &str = "image/png";

#[derive(Debug, PartialEq)]
pub enum Draw {
    Chart { part: Part, series: Vec<Vec<f64>> },
    Image { part: Part },
}

pub(super) fn drawing(class: Conformance) -> (&'static str, &'static str) {
    match class {
        Conformance::Strict => (
            "http://purl.oclc.org/ooxml/drawingml/main",
            "http://purl.oclc.org/ooxml/drawingml/chart",
        ),
        Conformance::Transitional => (
            "http://schemas.openxmlformats.org/drawingml/2006/main",
            "http://schemas.openxmlformats.org/drawingml/2006/chart",
        ),
    }
}

fn attr<'a>(attrs: &[Attr<'a>], uri: &str, key: &str) -> Result<&'a str> {
    attrs
        .iter()
        .find(|a| a.name.uri == uri && a.name.local == key && !a.value.is_empty())
        .map(|a| a.value)
        .ok_or(Error::Broken)
}

fn internal(doc: &mut Document, owner: &Part, id: &str, kind: &str, mime: &str) -> Result<Part> {
    match doc.resolve(owner, id, kind, mime)? {
        Target::Internal(p) => Ok(p),
        Target::External => Err(Error::Unsupported),
    }
}

fn xml(doc: &mut Document, part: &Part) -> Result<String> {
    String::from_utf8(doc.bytes(part, crate::package::INPUT)?).map_err(|_| Error::Broken)
}

impl Document {
    /// Slide order is the order of direct sldId children in the main part.
    pub fn slide_draw(&mut self, index: usize) -> Result<Draw> {
        if self.format() != Format::PowerPoint {
            return Err(Error::Unsupported);
        }
        self.inspect_main(super::schema::Reader::Tree)?;
        let class = self.conformance();
        let p = self.format().namespace(class);
        let r = class.relationships();
        let (a, c) = drawing(class);
        let mut pos = 0;
        let mut id = None;
        walk(self.main_xml(), &[p, r], |e| {
            if let Event::Start { name, attrs, .. } = e {
                if name.local == "sldId" {
                    if pos == index {
                        id = Some(attr(&attrs, r, "id")?.to_owned());
                    }
                    pos += 1;
                }
            }
            Ok(())
        })?;
        let main = self.main().clone();
        let slide = internal(self, &main, &id.ok_or(Error::Broken)?, "slide", SLIDE)?;
        let mut stack = vec![Node::Root];
        let mut selected = None;
        let mut shapes = 0;
        let mut containers = 0;
        walk(&xml(self, &slide)?, &[p, r, a, c], |e| {
            match e {
                Event::Start { name, attrs, .. } => {
                    use Node::*;
                    let uri = name.uri;
                    let node = match (stack.last(), name.local) {
                        (Some(Root), "sld") if uri == p => Slide,
                        (Some(Slide), "cSld") if uri == p => Content,
                        (Some(Content), "spTree") if uri == p => {
                            containers += 1;
                            Tree
                        }
                        (Some(Tree), "graphicFrame") if uri == p => {
                            shapes += 1;
                            Frame
                        }
                        (Some(Frame), "graphic") if uri == a => Graphic,
                        (Some(Graphic), "graphicData")
                            if uri == a && attr(&attrs, "", "uri")? == c =>
                        {
                            Data
                        }
                        (Some(Tree), "pic") if uri == p => {
                            shapes += 1;
                            Picture
                        }
                        (Some(Picture), "blipFill") if uri == p => Fill,
                        (Some(Data), "chart") if uri == c => {
                            if selected
                                .replace((true, attr(&attrs, r, "id")?.to_owned()))
                                .is_some()
                            {
                                return Err(Error::Broken);
                            }
                            Other
                        }
                        (Some(Fill), "blip") if uri == a => {
                            if selected
                                .replace((false, attr(&attrs, r, "embed")?.to_owned()))
                                .is_some()
                            {
                                return Err(Error::Broken);
                            }
                            Other
                        }
                        (Some(Tree), "sp" | "cxnSp" | "grpSp") if uri == p => {
                            return Err(Error::Unsupported)
                        }
                        _ => Other,
                    };
                    stack.push(node);
                }
                Event::End { .. } => {
                    stack.pop();
                }
                _ => {}
            }
            Ok(())
        })?;
        if containers != 1 || shapes != 1 {
            return Err(Error::Broken);
        }
        let (chart, id) = selected.ok_or(Error::Broken)?;
        self.resolve_draw(&slide, chart, &id)
    }

    pub(super) fn resolve_draw(&mut self, slide: &Part, chart: bool, id: &str) -> Result<Draw> {
        Ok(self.resolve_painted(slide, chart, id)?.0)
    }

    pub(super) fn resolve_painted(
        &mut self,
        slide: &Part,
        chart: bool,
        id: &str,
    ) -> Result<(Draw, Option<serde_json::Value>)> {
        let class = self.conformance();
        let p = self.format().namespace(class);
        let r = class.relationships();
        let (a, c) = drawing(class);
        if chart {
            let part = internal(self, slide, id, "chart", CHART)?;
            let chart_xml = xml(self, &part)?;
            let series = read_chart(&chart_xml, &[p, r, a, c], c)?;
            let plot = super::scene::paint::columns(&chart_xml, a, c, &series);
            Ok((Draw::Chart { part, series }, plot))
        } else {
            let part = internal(self, slide, id, "image", PNG)?;
            check_png(&self.bytes(&part, crate::package::INPUT)?)?;
            Ok((Draw::Image { part }, None))
        }
    }
}

// Validate chunk framing and CRC before issuing an image reference.
// Pixel decoding remains the responsibility of the image renderer.
pub(super) fn check_png(data: &[u8]) -> Result<()> {
    let mut bytes = data
        .strip_prefix(b"\x89PNG\r\n\x1a\n")
        .ok_or(Error::Broken)?;
    let mut header = false;
    let mut pixels = false;
    while bytes.len() >= 12 {
        let n = u32::from_be_bytes(bytes[..4].try_into().unwrap()) as usize;
        if n > bytes.len() - 12 {
            return Err(Error::Broken);
        }
        let mut crc = flate2::Crc::new();
        crc.update(&bytes[4..8 + n]);
        if crc.sum().to_be_bytes() != bytes[8 + n..12 + n] {
            return Err(Error::Broken);
        }
        match &bytes[4..8] {
            b"IHDR" if !header && n == 13 && bytes[8..12] != [0; 4] && bytes[12..16] != [0; 4] => {
                header = true
            }
            b"IHDR" => return Err(Error::Broken),
            _ if !header => return Err(Error::Broken),
            b"IDAT" => pixels |= n > 0,
            b"IEND" if pixels && n == 0 && bytes.len() == 12 => return Ok(()),
            b"IEND" => return Err(Error::Broken),
            _ => {}
        }
        bytes = &bytes[12 + n..];
    }
    Err(Error::Broken)
}

enum Node {
    Root,
    Slide,
    Content,
    Tree,
    Frame,
    Graphic,
    Data,
    Picture,
    Fill,
    Other,
}

fn read_chart(xml: &str, uris: &[&str], c: &str) -> Result<Vec<Vec<f64>>> {
    #[derive(Clone, Copy)]
    enum State {
        Root,
        Space,
        Chart,
        Plot,
        Kind,
        Series,
        Val,
        Ref,
        Numbers,
        Point,
        Value,
        Other,
    }
    use State::*;
    let mut stack = vec![Root];
    let mut charts = 0;
    let mut plots = 0;
    let mut kinds = 0;
    let mut series = Vec::new();
    let mut values = Vec::new();
    let mut count = None;
    let mut text = String::new();
    let mut points = 0;
    let mut source = None;
    walk(xml, uris, |event| {
        match event {
            Event::Start { name, attrs, .. } => {
                let node = if name.uri != c {
                    Other
                } else {
                    match (stack.last(), name.local) {
                        (Some(Root), "chartSpace") => Space,
                        (Some(Space), "chart") => {
                            charts += 1;
                            Chart
                        }
                        (Some(Chart), "plotArea") => {
                            plots += 1;
                            Plot
                        }
                        (Some(Plot), "barChart" | "lineChart") => {
                            kinds += 1;
                            Kind
                        }
                        (Some(Plot), s) if s.ends_with("Chart") => return Err(Error::Unsupported),
                        (Some(Kind), "ser") => Series,
                        (Some(Series), "val") if source.is_none() => Val,
                        (Some(Val), "numRef") if matches!(source, Some(Val)) => Ref,
                        (Some(Val), "numLit") if matches!(source, Some(Val)) => Numbers,
                        (Some(Ref), "numCache") if matches!(source, Some(Ref)) => Numbers,
                        (Some(Series), "val")
                        | (Some(Val | Ref), "numRef" | "numLit" | "numCache") => {
                            return Err(Error::Broken)
                        }
                        (Some(Numbers), "ptCount") => {
                            if count.is_some() {
                                return Err(Error::Broken);
                            }
                            count = Some(
                                attr(&attrs, "", "val")?
                                    .parse::<usize>()
                                    .map_err(|_| Error::Broken)?,
                            );
                            Other
                        }
                        (Some(Numbers), "pt") => {
                            if attr(&attrs, "", "idx")?.parse::<usize>().ok() != Some(points) {
                                return Err(Error::Broken);
                            }
                            points += 1;
                            Point
                        }
                        (Some(Point), "v") => {
                            text.clear();
                            Value
                        }
                        _ => Other,
                    }
                };
                if matches!(node, Val | Ref | Numbers) {
                    source = Some(node);
                }
                if matches!(stack.last(), Some(Value)) {
                    return Err(Error::Broken);
                }
                stack.push(node);
            }
            Event::Text { value, .. } if matches!(stack.last(), Some(Value)) => {
                text.push_str(value)
            }
            Event::End { .. } => match stack.pop() {
                Some(Value) => {
                    let v = text.trim().parse::<f64>().map_err(|_| Error::Broken)?;
                    if !v.is_finite() {
                        return Err(Error::Broken);
                    }
                    values.push(v);
                }
                Some(Point) if points != values.len() => return Err(Error::Broken),
                Some(Series) => {
                    if !matches!(source.take(), Some(Numbers))
                        || values.is_empty()
                        || count.take() != Some(values.len())
                    {
                        return Err(Error::Broken);
                    }
                    points = 0;
                    series.push(std::mem::take(&mut values));
                }
                _ => {}
            },
            _ => {}
        }
        Ok(())
    })?;
    if (charts, plots, kinds) != (1, 1, 1) || series.is_empty() {
        return Err(Error::Broken);
    }
    Ok(series)
}

#[cfg(test)]
pub(super) const SAMPLE_PNG: &[u8] = &[
    137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 1, 0, 0, 0, 1, 8, 0, 0,
    0, 0, 58, 126, 155, 85, 0, 0, 0, 10, 73, 68, 65, 84, 120, 156, 99, 96, 0, 0, 0, 2, 0, 1, 72,
    175, 164, 113, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130,
];

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    const BOTH: [Conformance; 2] = [Conformance::Transitional, Conformance::Strict];

    fn fixture(
        class: Conformance,
        requires: &str,
        reference: &str,
        image: &str,
        value: &str,
    ) -> Document {
        let (a, c) = drawing(class);
        let p = Format::PowerPoint.namespace(class);
        let r = class.relationships();
        let rels = |links: &str| {
            format!(
                "<Relationships xmlns='{}'>{links}</Relationships>",
                crate::opc::REL
            )
        };
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let mut put = |name: &str, data: String| {
            zip.start_file(name, FileOptions::default()).unwrap();
            zip.write_all(data.as_bytes()).unwrap();
        };
        put("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/ppt/p.xml' ContentType='{}'/><Override PartName='/ppt/s.xml' ContentType='{SLIDE}'/><Override PartName='/ppt/c.xml' ContentType='{CHART}'/><Default Extension='png' ContentType='{PNG}'/></Types>",Format::PowerPoint.mime()));
        put(
            "_rels/.rels",
            rels(&format!(
                "<Relationship Id='r1' Type='{r}/officeDocument' Target='ppt/p.xml'/>"
            )),
        );
        put("ppt/p.xml",format!("<presentation xmlns='{p}' xmlns:r='{r}'><sldIdLst><sldId id='256' r:id='r1'/></sldIdLst><notesSz cx='1' cy='1'/></presentation>"));
        put(
            "ppt/_rels/p.xml.rels",
            rels(&format!(
                "<Relationship Id='r1' Type='{r}/slide' Target='s.xml'/>"
            )),
        );
        put("ppt/_rels/s.xml.rels",rels(&format!("<Relationship Id='r1' Type='{r}/chart' Target='c.xml'/><Relationship Id='truncated' Type='{r}/image' Target='truncated.png'/><Relationship Id='img' Type='{r}/image' Target='i.png'/><Relationship Id='external' Type='{r}/chart' TargetMode='External' Target='https://example.invalid/chart'/>")));
        put("ppt/s.xml",format!("<sld xmlns='{p}' xmlns:c='{c}' xmlns:a='{a}' xmlns:r='{r}' xmlns:mc='http://schemas.openxmlformats.org/markup-compatibility/2006' xmlns:u='urn:unsupported'>
            <cSld><spTree><mc:AlternateContent>
            <mc:Choice Requires='{requires}'><graphicFrame><a:graphic><a:graphicData uri='{c}'><c:chart r:id='{reference}'/></a:graphicData></a:graphic></graphicFrame></mc:Choice>
            <mc:Fallback><pic><blipFill><a:blip r:embed='{image}'/></blipFill></pic></mc:Fallback>
            </mc:AlternateContent><extLst><c:chart r:id='missing'/></extLst></spTree></cSld></sld>"));
        let ser = |n: &str| {
            format!("<ser><val><numLit><ptCount val='1'/><pt idx='0'><v>{n}</v></pt></numLit></val></ser>")
        };
        put("ppt/c.xml",format!("<chartSpace xmlns='{c}'><chart><plotArea><barChart>{}{}<extLst><ser/></extLst></barChart></plotArea></chart><extLst><chart><plotArea/></chart></extLst></chartSpace>",ser(value),ser("-2.5")));
        zip.start_file("ppt/i.png", FileOptions::default()).unwrap();
        zip.write_all(SAMPLE_PNG).unwrap();
        zip.start_file("ppt/truncated.png", FileOptions::default())
            .unwrap();
        zip.write_all(b"\x89PNG\r\n\x1a\n").unwrap();
        Document::open(zip.finish().unwrap().into_inner()).unwrap()
    }

    #[test]
    fn p01_ok_chart_or_image_once() {
        for class in BOTH {
            for image in ["img", "missing"] {
                let mut doc = fixture(class, "c", "r1", image, "12");
                let Draw::Chart { part, series } = doc.slide_draw(0).unwrap() else {
                    panic!()
                };
                assert_eq!(part.name(), "ppt/c.xml");
                assert_eq!(series, vec![vec![12.], vec![-2.5]]);
            }
            let mut doc = fixture(class, "u", "missing", "img", "bad");
            let Draw::Image { part } = doc.slide_draw(0).unwrap() else {
                panic!()
            };
            assert_eq!(part.name(), "ppt/i.png");
        }
    }

    #[test]
    fn p01_reject_split_numeric_sources_and_truncated_png() {
        for class in BOTH {
            let c = drawing(class).1;
            for (open, split, close) in [
                ("<numLit>", "</numLit></val><val><numLit>", "</numLit>"),
                ("<numLit>", "</numLit><numLit>", "</numLit>"),
                (
                    "<numLit>",
                    "</numLit><numRef><numCache>",
                    "</numCache></numRef>",
                ),
                (
                    "<numRef><numCache>",
                    "</numCache><numCache>",
                    "</numCache></numRef>",
                ),
                (
                    "<numRef><numCache>",
                    "</numCache></numRef><numRef><numCache>",
                    "</numCache></numRef>",
                ),
            ] {
                let xml=format!("<chartSpace xmlns='{c}'><chart><plotArea><lineChart><ser><val>{open}<ptCount val='1'/>{split}<pt idx='0'><v>4</v></pt>{close}</val></ser></lineChart></plotArea></chart></chartSpace>");
                assert_eq!(read_chart(&xml, &[c], c), Err(Error::Broken));
                assert_eq!(
                    read_chart(
                        &xml.replace(split, "").replace(
                            close,
                            if open == "<numLit>" {
                                "</numLit>"
                            } else {
                                close
                            }
                        ),
                        &[c],
                        c
                    ),
                    Ok(vec![vec![4.]])
                );
            }
            assert_eq!(
                fixture(class, "u", "r1", "truncated", "1").slide_draw(0),
                Err(Error::Broken)
            );
        }
    }

    #[test]
    fn p01_reject_selected_branch_without_substitution() {
        for class in BOTH {
            for id in ["missing", "img", "external", ""] {
                assert!(fixture(class, "c", id, "img", "1").slide_draw(0).is_err());
            }
            for value in ["NaN", "", "invalid"] {
                assert!(fixture(class, "c", "r1", "img", value)
                    .slide_draw(0)
                    .is_err());
            }
            assert!(fixture(class, "u", "r1", "missing", "1")
                .slide_draw(0)
                .is_err());
            assert!(fixture(class, "c", "r1", "img", "1").slide_draw(1).is_err());
        }
    }
}
