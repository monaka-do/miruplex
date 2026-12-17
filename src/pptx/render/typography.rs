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
