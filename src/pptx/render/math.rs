// OMML → bounded, inert MathML tree. Neither author-supplied markup nor URLs pass through.
use super::*;

fn row(nodes: Vec<Value>) -> Value {
    json!(["mrow", nodes])
}
fn token(tag: &str, value: &str) -> Value {
    json!([tag, value])
}

fn val<'a>(n: N<'a>, key: &str) -> Option<&'a str> {
    child(n, key)?
        .attributes()
        .find(|a| a.name() == "val")
        .map(|a| a.value())
}

pub(super) fn convert(n: N, depth: u8) -> Result<Value> {
    if depth > 32 {
        return Err(LIMIT);
    }
    let tag = n.tag_name().name();
    let part = |name: &str| convert(child(n, name).ok_or(BROKEN)?, depth + 1);
    let nodes = || {
        n.children()
            .filter(|c| c.is_element() && !c.tag_name().name().ends_with("Pr"))
    };
    let list = || {
        nodes()
            .map(|v| convert(v, depth + 1))
            .collect::<Result<Vec<_>>>()
    };
    let op = |s: &str| token("mo", s);
    let props = child(n, &format!("{tag}Pr")).unwrap_or(n);
    Ok(match tag {
        "m" if n.children().any(|c| c.has_tag_name("mr")) => json!(["mtable", list()?]),
        "mr" => json!([
            "mtr",
            list()?
                .into_iter()
                .map(|e| json!(["mtd", [e]]))
                .collect::<Vec<_>>()
        ]),
        "eqArr" => json!([
            "mtable",
            list()?
                .into_iter()
                .map(|e| json!(["mtr", [["mtd", [e]]]]))
                .collect::<Vec<_>>()
        ]),
        "m" | "oMathPara" | "oMath" | "e" | "num" | "den" | "sub" | "sup" | "lim" | "deg"
        | "func" | "fName" | "r" => row(list()?),
        "t" => {
            let s = n.text().unwrap_or("");
            if s.len() > 4096 {
                return Err(LIMIT);
            }
            row(s
                .chars()
                .map(|c| {
                    token(
                        if c.is_numeric() {
                            "mn"
                        } else if c.is_alphabetic() {
                            "mi"
                        } else if c.is_whitespace() {
                            "mtext"
                        } else {
                            "mo"
                        },
                        &c.to_string(),
                    )
                })
                .collect())
        }
        "f" => json!(["mfrac", [part("num")?, part("den")?]]),
        "rad"
            if val(props, "degHide") == Some("1")
                || child(n, "deg").is_none_or(|v| !v.has_children()) =>
        {
            json!(["msqrt", [part("e")?]])
        }
        "rad" => json!(["mroot", [part("e")?, part("deg")?]]),
        "sSub" => json!(["msub", [part("e")?, part("sub")?]]),
        "sSup" => json!(["msup", [part("e")?, part("sup")?]]),
        "sSubSup" => json!(["msubsup", [part("e")?, part("sub")?, part("sup")?]]),
        "sPre" => json!([
            "mmultiscripts",
            [part("e")?, ["mprescripts", []], part("sub")?, part("sup")?]
        ]),
        "limLow" | "limUpp" => json!([
            if tag == "limLow" { "munder" } else { "mover" },
            [part("e")?, part("lim")?]
        ]),
        "nary" => row(vec![
            json!([
                "munderover",
                [
                    op(val(props, "chr").unwrap_or("∫")),
                    part("sub")?,
                    part("sup")?
                ]
            ]),
            part("e")?,
        ]),
        "d" => {
            let mut v = vec![op(val(props, "begChr").unwrap_or("("))];
            for e in list()? {
                if v.len() > 1 {
                    v.push(op(val(props, "sepChr").unwrap_or("|")))
                }
                v.push(e);
            }
            v.push(op(val(props, "endChr").unwrap_or(")")));
            row(v)
        }
        "bar" | "acc" => json!([
            if val(props, "pos") == Some("bot") {
                "munder"
            } else {
                "mover"
            },
            [
                part("e")?,
                op(match val(props, "chr") {
                    Some("⃗") => "→",
                    Some(s) => s,
                    None if tag == "bar" => "¯",
                    None => "^",
                })
            ]
        ]),
        _ => return Err(BAD),
    })
}
