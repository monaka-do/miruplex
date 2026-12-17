use super::*;

impl Scene {
    pub(super) fn svg(self, w: f64, h: f64) -> Result<String> {
        profile_scope!(svg_write);
        let mut s = format!("<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 {w} {h}\">");
        if !self.paints.defs.is_empty() {
            write!(s, "<defs>{}</defs>", self.paints.defs).map_err(|_| LIMIT)?;
        }
        for (index, i) in self.items.into_iter().enumerate() {
            let extra = self.extras.get(&index).map(String::as_str).unwrap_or("");
            match i {
            Item::Rect(Box2(x,y,w,h),c,l,r)=>write!(s,"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{r}' fill='{c}' stroke='{l}'{extra}/>"),
            Item::Oval(Box2(x,y,w,h),c,l)=>write!(s,"<ellipse cx='{}' cy='{}' rx='{}' ry='{}' fill='{c}' stroke='{l}'{extra}/>",x+w/2.,y+h/2.,w/2.,h/2.),
            Item::Line(x,y,u,v,c)=>write!(s,"<line x1='{x}' y1='{y}' x2='{u}' y2='{v}' stroke='{c}' stroke-width='2'/>"),
            Item::Label(x,y,z,c,t,b)=>write!(s,"<text x='{x}' y='{y}' font-size='{z}' font-weight='{}' fill='{c}'{extra}{}>{}</text>",if b{700}else{400},self.runs.get(&index).map(String::as_str).unwrap_or(""),t.replace('&',"&amp;").replace('<',"&lt;").replace('>',"&gt;")),
            Item::Image(Box2(x,y,w,h),id,opacity,fallback)=>write!(s,"<image data-raster='{fallback}' opacity='{opacity}' x='{x}' y='{y}' width='{w}' height='{h}' preserveAspectRatio='none' data-image='{id}'{extra}/>"),
            Item::Pixels(d,c,a)=>write!(s,"<path d='{d}' fill='{c}' opacity='{a}'/>"),
            Item::Drawing(d,fill,stroke,pen)=>write!(s,"<path d='{d}' fill='{fill}' stroke='{stroke}' stroke-width='{pen}'{extra}/>"),
            Item::Path(d,c)=>write!(s,"<path d='{d}' fill='{c}'{extra}/>"),
            Item::Group(t)=>write!(s,"<g transform='{t}'{extra}>"),
            Item::End=>write!(s,"</g>")
        }.map_err(|_|LIMIT)?;
            if s.len() > 8 << 20 {
                return Err(LIMIT);
            }
        }
        s.push_str("</svg>");
        Ok(s)
    }
}
