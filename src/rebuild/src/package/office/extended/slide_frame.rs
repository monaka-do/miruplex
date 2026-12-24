//! §§19.3.1.21, 19.3.1.53. Bind a checked plot to one untransformed slide
//! frame, then consume it in shape-tree order (including suppressed frames).
use super::*;

#[derive(Default)]
pub(in crate::package::office) struct Plots {
    frames: BTreeMap<(u64, usize), Item>,
    pictures: bool,
}

impl Plots {
    pub(in crate::package::office) fn new(pictures: bool) -> Self {
        Self {
            pictures,
            ..Self::default()
        }
    }
    pub(in crate::package::office) fn is_empty(&self) -> bool {
        self.frames.is_empty()
    }

    pub(in crate::package::office) fn take(&mut self, frame: &Node) -> Checked<Item> {
        self.frames
            .remove(&(frame.part, frame.byte))
            .ok_or_else(|| frame.err(Fault::Unsupported))
    }

    pub(super) fn bind(
        &mut self,
        frame: &Node,
        chart: &Node,
        plot: &Node,
    ) -> Checked<Option<&'static str>> {
        if self.frames.len() >= 32 {
            return Err(frame.err(Fault::Limit));
        }
        frame.check("p:graphicFrame", &[])?;
        order(frame, "!p:nvGraphicFramePr !p:xfrm !a:graphic")?;
        let nv = frame.one("p:nvGraphicFramePr")?;
        nv.check(&nv.name, &[])?;
        order(nv, "!p:cNvPr !p:cNvGraphicFramePr !p:nvPr")?;
        let props = nv.one("p:cNvPr")?;
        props.leaf(&props.name, &["id", "name", "descr", "hidden"])?;
        sheets::uint(props.get("id")?)?;
        props.get("name")?;
        sheets::flag(props, "hidden", false)?;
        for node in &nv.children[1..] {
            node.leaf(&node.name, &[])?;
        }
        let graphic = frame.one("a:graphic")?;
        graphic.check(&graphic.name, &[])?;
        order(graphic, "!a:graphicData")?;
        graphic
            .one("a:graphicData")?
            .check("a:graphicData", &["uri"])?;
        let xf = frame.one("p:xfrm")?;
        xf.check(&xf.name, &[])?;
        order(xf, "!a:off !a:ext")?;
        let off = xf.one("a:off")?;
        off.leaf(&off.name, &["x", "y"])?;
        let ext = xf.one("a:ext")?;
        ext.leaf(&ext.name, &["cx", "cy"])?;
        let px =
            |n: &Node, k: &str| -> Checked<f64> { Ok(f64::from(sheets::uint(n.get(k)?)?) / 9525.) };
        let rect = [px(off, "x")?, px(off, "y")?, px(ext, "cx")?, px(ext, "cy")?];
        if rect[2] < 240. || rect[3] < 160. {
            return Err(UNSUPPORTED);
        }
        if ppt_charts::extra_axis(plot)? {
            return Ok(Some("extra-axis-reference"));
        }
        let data = ppt_charts::series(chart, plot, rect[2])?;
        // Same no-mixing contract as spreadsheet layers: the image path
        // appends overlays and cannot preserve the slide's drawing order.
        if self.pictures {
            return Ok(Some("mixed-picture-chart"));
        }
        let item = Item {
            chart: Some(data),
            rect,
            px: 1.,
            ink: "000000".into(),
            insets: Some([0.; 4]),
            sources: vec![frame.part, chart.part],
            origin: BTreeMap::from([
                ("element".into(), (frame.part, frame.byte, true)),
                ("plot".into(), (plot.part, plot.byte, true)),
            ]),
            ..Item::default()
        };
        require(self.frames.insert((frame.part, frame.byte), item).is_none())?;
        Ok(None)
    }
}
