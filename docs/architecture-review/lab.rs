// Standalone experiment. Only compiled-in synthetic fragments, no viewer entry point.
use roxmltree::{Document, Node};
use std::{cell::RefCell, hint::black_box, mem::size_of};

#[derive(Clone, Copy)]
enum Input {
    Word(Option<u32>),
    Excel(Option<u32>),
    Fill(Option<u32>, u32),
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Fact {
    start: u32,
    value: u32,
    source: u32,
}
const DIRECT: u32 = 1;
const DEFAULT: u32 = 2;
const PREVIOUS: u32 = 3;
const PARENT: u32 = 4;
const CLEAR: u32 = 0x1000000;

#[derive(Debug, PartialEq, Eq)]
enum Fail {
    Invalid,
    Unsupported,
    Masked,
    Stale,
    Budget,
}
type R<T> = Result<T, Fail>;

fn resolve(v: Input, next: &mut u32) -> Fact {
    match v {
        Input::Word(span) => {
            let start = *next;
            let value = span.unwrap_or(1);
            *next += value;
            Fact {
                start,
                value,
                source: if span.is_some() { DIRECT } else { DEFAULT },
            }
        }
        Input::Excel(address) => {
            let start = address.unwrap_or(*next);
            let source = if address.is_some() {
                DIRECT
            } else if *next == 0 {
                DEFAULT
            } else {
                PREVIOUS
            };
            *next = start + 1;
            Fact {
                start,
                value: 1,
                source,
            }
        }
        Input::Fill(fill, parent) => Fact {
            start: 0,
            value: fill.unwrap_or(parent),
            source: if fill.is_some() { DIRECT } else { PARENT },
        },
    }
}
fn scalar(n: Node, ns: &str) -> R<u32> {
    if !n.has_tag_name((ns, "srgbClr")) {
        return Err(Fail::Unsupported);
    }
    let s = n.attribute("val").ok_or(Fail::Invalid)?;
    if s.len() != 6 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(Fail::Invalid);
    }
    u32::from_str_radix(s, 16).map_err(|_| Fail::Invalid)
}
fn parse(xml: &str, ns: &str, parent: u32) -> R<Vec<Input>> {
    let doc = Document::parse(xml).map_err(|_| Fail::Invalid)?;
    let root = doc.root_element();
    let presentation = ns.replace("/drawingml/", "/presentationml/");
    let shape = root.has_tag_name((presentation.as_str(), "spPr"));
    if doc
        .descendants()
        .filter(Node::is_element)
        .any(|n| !(shape && n == root) && n.tag_name().namespace() != Some(ns))
    {
        return Err(Fail::Invalid);
    }
    let mut items = Vec::new();
    if root.has_tag_name((ns, "tr")) {
        for c in root.children().filter(Node::is_element) {
            if !c.has_tag_name((ns, "tc")) {
                return Err(Fail::Invalid);
            }
            let mut span = None;
            for n in c.descendants().filter(|n| n.has_tag_name((ns, "gridSpan"))) {
                if span.is_some()
                    || !n.parent_element().is_some_and(|p| {
                        p.has_tag_name((ns, "tcPr")) && p.parent_element() == Some(c)
                    })
                {
                    return Err(Fail::Invalid);
                }
                let v = n
                    .attribute((ns, "val"))
                    .ok_or(Fail::Invalid)?
                    .parse::<u32>()
                    .map_err(|_| Fail::Invalid)?;
                if !(1..=100).contains(&v) {
                    return Err(Fail::Invalid);
                }
                span = Some(v);
            }
            items.push(Input::Word(span))
        }
    } else if root.has_tag_name((ns, "row")) {
        if !matches!(root.attribute("hidden"), None | Some("0" | "false")) {
            return Err(Fail::Masked);
        }
        let mut next = 0;
        for c in root.children().filter(Node::is_element) {
            if !c.has_tag_name((ns, "c"))
                || c.attributes()
                    .any(|a| a.name() == "r" && a.namespace().is_some())
            {
                return Err(Fail::Invalid);
            }
            if c.attribute("s").is_some() {
                return Err(Fail::Masked);
            }
            let addr = if let Some(name) = c.attribute("r") {
                let col = name.strip_suffix('7').ok_or(Fail::Invalid)?;
                if col.is_empty() || col.len() > 3 || !col.bytes().all(|c| c.is_ascii_uppercase()) {
                    return Err(Fail::Invalid);
                }
                Some(
                    col.bytes()
                        .fold(0u32, |a, b| a * 26 + u32::from(b - b'A' + 1))
                        - 1,
                )
            } else {
                None
            };
            let pos = addr.unwrap_or(next);
            if pos >= 16384 {
                return Err(Fail::Invalid);
            }
            if pos < next {
                return Err(Fail::Unsupported);
            } // ascending fixtures only
            next = pos + 1;
            items.push(Input::Excel(addr))
        }
    } else if shape {
        let mut children = root.children().filter(Node::is_element);
        let fill = match children.next() {
            None => None,
            Some(n) if n.has_tag_name((ns, "noFill")) => Some(CLEAR),
            Some(n) if n.has_tag_name((ns, "solidFill")) => {
                Some(scalar(n.first_element_child().ok_or(Fail::Invalid)?, ns)?)
            }
            _ => return Err(Fail::Unsupported),
        };
        if children.next().is_some() {
            return Err(Fail::Invalid);
        }
        items.push(Input::Fill(fill, parent));
    } else {
        return Err(Fail::Unsupported);
    }
    if items.is_empty() || items.len() > 4096 {
        return Err(Fail::Invalid);
    }
    Ok(items)
}

enum Plan {
    Scan,
    Blocks(Vec<u32>),
    All(Vec<Fact>),
    Direct,
}
impl Plan {
    fn bytes(mode: u32, n: usize) -> usize {
        match mode {
            2 => n.div_ceil(64) * size_of::<u32>(),
            3 => n * size_of::<Fact>(),
            _ => 0,
        }
    }
    fn make(mode: u32, data: &[Input], budget: usize) -> R<Self> {
        if Self::bytes(mode, data.len()) > budget {
            return Err(Fail::Budget);
        }
        let mut x = 0;
        Ok(match mode {
            1 => Self::Scan,
            2 => {
                let mut index = Vec::with_capacity(data.len().div_ceil(64));
                for (i, &v) in data.iter().enumerate() {
                    if i % 64 == 0 {
                        index.push(x)
                    }
                    resolve(v, &mut x);
                }
                Self::Blocks(index)
            }
            3 => Self::All(data.iter().map(|&v| resolve(v, &mut x)).collect()),
            4 if matches!(data.first(), Some(Input::Fill(..))) => Self::Direct,
            _ => return Err(Fail::Unsupported),
        })
    }
    fn at(&self, data: &[Input], i: usize) -> Fact {
        let (first, mut cursor) = match self {
            Self::Scan => (0, 0),
            Self::Blocks(start) => (i / 64 * 64, start[i / 64]),
            Self::All(v) => return v[i],
            Self::Direct => return resolve(data[i], &mut 0),
        };
        for &v in &data[first..i] {
            resolve(v, &mut cursor);
        }
        resolve(data[i], &mut cursor)
    }
}
fn ask(
    data: &[Input],
    i: usize,
    generation: u32,
    current: u32,
    budget: usize,
    mode: u32,
) -> R<Fact> {
    if i >= data.len() {
        return Err(Fail::Invalid);
    }
    let f = Plan::make(mode, data, budget)?.at(data, i);
    if generation != current {
        return Err(Fail::Stale);
    }
    Ok(f)
}
#[no_mangle]
pub extern "C" fn witness() -> u32 {
    let result = resolve(Input::Fill(None, 0xff0000), &mut 0);
    (result.source << 24) | result.value
}
#[no_mangle]
pub extern "C" fn controls() -> u32 {
    let mut count = 0;
    for base in [
        "http://schemas.openxmlformats.org",
        "http://purl.oclc.org/ooxml",
    ] {
        let uri = |kind: &str| {
            format!(
                "{base}/{kind}/{}main",
                if base.contains("purl") { "" } else { "2006/" }
            )
        };
        let (w, x, a) = (
            uri("wordprocessingml"),
            uri("spreadsheetml"),
            uri("drawingml"),
        );
        let word = |body: &str| {
            parse(
                &format!(
                    r#"<w:tr xmlns:w="{w}"><w:tc><w:tcPr>{body}</w:tcPr><w:p/></w:tc><w:tc><w:p/></w:tc></w:tr>"#
                ),
                &w,
                0,
            )
        };
        let row = |cells: &str| parse(&format!(r#"<row xmlns="{x}" r="7">{cells}</row>"#), &x, 0);
        let p = uri("presentationml");
        let fill = |body: &str, parent: u32| {
            parse(
                &format!(r#"<p:spPr xmlns:p="{p}" xmlns:a="{a}">{body}</p:spPr>"#),
                &a,
                parent,
            )
        };
        let red = r#"<a:solidFill><a:srgbClr val="FF0000"/></a:solidFill>"#;
        let mut check = |data: Vec<Input>, i: usize, start, value, source| {
            for mode in 1..=if matches!(data[0], Input::Fill(..)) {
                4
            } else {
                3
            } {
                assert_eq!(
                    ask(&data, i, 1, 1, 1024, mode),
                    Ok(Fact {
                        start,
                        value,
                        source
                    })
                );
            }
            count += 1
        };
        check(word("").unwrap(), 0, 0, 1, 2);
        check(word(r#"<w:gridSpan w:val="1"/>"#).unwrap(), 0, 0, 1, 1);
        check(word(r#"<w:gridSpan w:val="2"/>"#).unwrap(), 1, 2, 1, 2);
        check(row("<c/>").unwrap(), 0, 0, 1, 2);
        check(row(r#"<c r="C7"/><c/>"#).unwrap(), 1, 3, 1, 3);
        check(row(r#"<c r="C7"/><c r="D7"/>"#).unwrap(), 1, 3, 1, 1);
        check(fill("", 0xff0000).unwrap(), 0, 0, 0xff0000, 4);
        check(fill("", 0x0000ff).unwrap(), 0, 0, 0x0000ff, 4);
        check(fill(red, 0xff0000).unwrap(), 0, 0, 0xff0000, 1);
        check(fill(red, 0x0000ff).unwrap(), 0, 0, 0xff0000, 1);
        check(fill("<a:noFill/>", 0xff0000).unwrap(), 0, 0, 0x1000000, 1);
        assert_eq!(
            word(r#"<w:gridSpan w:val="0"/>"#).err(),
            Some(Fail::Invalid)
        );
        assert_eq!(row(r#"<c xmlns="urn:other"/>"#).err(), Some(Fail::Invalid));
        assert_eq!(row(r#"<c r="XFD7"/><c/>"#).err(), Some(Fail::Invalid));
        assert_eq!(
            row(r#"<c s="1"><v>72523</v></c>"#).err(),
            Some(Fail::Masked)
        );
        assert_eq!(
            parse(
                &format!(r#"<row xmlns="{x}" r="7" hidden="1"><c/></row>"#),
                &x,
                0
            )
            .err(),
            Some(Fail::Masked)
        );
        assert_eq!(fill("<a:gradFill/>", 0).err(), Some(Fail::Unsupported));
        assert_eq!(ask(&word("").unwrap(), 0, 1, 2, 1024, 2), Err(Fail::Stale));
        assert_eq!(ask(&word("").unwrap(), 0, 2, 2, 0, 2), Err(Fail::Budget));
        count += 8;
    }
    count
}

thread_local! {static INPUT: RefCell<Vec<Input>>=const {RefCell::new(Vec::new())};}
#[no_mangle]
pub extern "C" fn init(form: u32, n: usize) {
    assert!(matches!(n, 128 | 4096));
    INPUT.with(|d| {
        *d.borrow_mut() = (0..n as u32)
            .map(|i| match form {
                1 => Input::Word(if i % 7 == 0 { Some(2) } else { None }),
                2 => Input::Excel(if i % 17 == 0 { Some(i + i / 17) } else { None }),
                3 => Input::Fill(
                    match i % 3 {
                        0 => None,
                        1 => Some(0xff0000),
                        _ => Some(CLEAR),
                    },
                    0x0000ff,
                ),
                _ => unreachable!(),
            })
            .collect();
    });
}
#[no_mangle]
pub extern "C" fn held(mode: u32, n: usize) -> usize {
    assert!(n <= 4096);
    Plan::bytes(mode, n)
}
#[no_mangle]
pub extern "C" fn verify(mode: u32) -> u32 {
    INPUT.with_borrow(|d| {
        let plan = Plan::make(mode, d, 1 << 20).unwrap();
        for i in 0..d.len() {
            let k = i as u32;
            let expected = match d[0] {
                Input::Word(_) => Fact {
                    start: k + k.div_ceil(7),
                    value: if k % 7 == 0 { 2 } else { 1 },
                    source: if k % 7 == 0 { 1 } else { 2 },
                },
                Input::Excel(_) => Fact {
                    start: k + k / 17,
                    value: 1,
                    source: if k % 17 == 0 { 1 } else { 3 },
                },
                Input::Fill(..) => Fact {
                    start: 0,
                    value: [0x0000ff, 0xff0000, 0x1000000][i % 3],
                    source: if k % 3 == 0 { 4 } else { 1 },
                },
            };
            assert_eq!(plan.at(d, i), expected);
        }
        d.len() as u32
    })
}
// Hash all answers so the calculation remains observable without timing JSON transfer.
#[no_mangle]
pub extern "C" fn trial(mode: u32, requests: usize, budget: usize) -> u32 {
    INPUT.with_borrow(|d| {
        let plan = match Plan::make(mode, d, budget) {
            Ok(p) => p,
            Err(Fail::Budget) => return 0,
            _ => unreachable!(),
        };
        let mut hash = 1u32;
        for j in 0..requests {
            let pos = (97 * j + d.len() - 1) % d.len();
            let f = plan.at(d, black_box(pos));
            for v in [f.start, f.value, f.source] {
                hash = hash.wrapping_mul(16777619) ^ v
            }
        }
        hash | 1
    })
}
