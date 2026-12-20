//! L2 (layers.md 1.2、CT-161・164)。ECMA-376 第5版 XSD の部分検査。
//! 対象は schema.py の ROOTS・ELEMENTS・CHILDREN と属性宣言。
//! 未生成の子、REQUIRED_ONLY の任意属性、
//! 外部宣言 xml:space は未対応。Strict の3既定値を含む型は到達しない。
//! 生成表の型名は w=WML, x=SML, p=PML, a=DML, s=sharedTypes, r=relationships。
//! L1a の合成入力と MCE の深さ制限内でのみ使用する。

use crate::xml::{Attribute, Name, Part, Start};
use crate::{mce, schema, Element, Error, Fault, Profile, Role};

#[derive(Debug)]
pub struct TypedPart<'p, 'a> {
    pub part_id: u64,
    pub profile: Profile,
    pub role: Role,
    pub root: Node<'p, 'a>,
}

#[derive(Debug)]
pub struct Node<'p, 'a> {
    pub start: &'p Start<'a>,
    pub xsd_type: &'static str,
    pub children: Vec<Self>,
    pub text: String,
    pub attributes: Vec<TypedAttribute<'p, 'a>>,
    declarations: &'static [Attr],
}

#[derive(Debug)]
pub struct TypedAttribute<'p, 'a> {
    pub source: &'p Attribute<'a>,
    pub xsd_type: &'static str,
    /// 型検査済み字句。元の XML 属性値は source に保持。
    pub value: &'p str,
    /// 生成表の名前空間キー。原文の接頭辞は問わない。
    namespace: Str,
}

impl<'p> Node<'p, '_> {
    /// 生成時に同じ親の下で局所名と展開名・型の対応が一意であることを確認。
    pub fn child(&self, local: &str) -> Option<&Self> {
        self.children.iter().find(|c| c.start.name.local == local)
    }

    /// 通常の局所名検索は既存の w: 属性を含み、関係属性 r:id は除く。
    pub fn attr(&self, local: &str) -> Option<&'p str> {
        self.attributes
            .iter()
            .find(|a| a.namespace != "r" && a.source.name.local == local)
            .map(|a| a.value)
    }

    /// 関係属性などを展開名で指定する。通常の無修飾属性には None を使う。
    pub fn attr_ns(&self, uri: Option<&str>, local: &str) -> Option<&'p str> {
        self.attributes
            .iter()
            .find(|a| a.source.name.uri.as_deref() == uri && a.source.name.local == local)
            .map(|a| a.value)
    }

    /// 省略された属性の宣言型も照会できる。明示値への既定適用は L3 に委ねる。
    pub fn declared_type(&self, local: &str) -> Option<&'static str> {
        self.declarations
            .iter()
            .find(|a| a.0 != "r" && a.1 == local)
            .map(|a| a.2)
    }

    pub fn default_value(&self, local: &str) -> Option<&'static str> {
        self.declarations
            .iter()
            .find(|a| a.0 != "r" && a.1 == local)
            .and_then(|a| a.4)
    }
}

type Str = &'static str;
// schema.rs の生成表。文字を許すか、対象外の名前、属性、初期状態を先頭とする DFA。
pub(crate) enum Content {
    Empty,
    Elements,
    Text,
}
pub(crate) struct Rule(
    pub Content,
    pub Str,
    pub &'static [Attr],
    pub &'static [State],
);
pub(crate) struct State(pub bool, pub &'static [Step]);
pub(crate) struct Step(pub Str, pub Str, pub Str, pub usize);
#[derive(Debug)]
pub(crate) struct Attr(
    pub Str,
    pub Str,
    pub Str,
    pub bool,
    pub Option<Str>,
    pub Scalar,
);

#[derive(Debug)]
pub(crate) enum Scalar {
    StringValue,
    StringList,
    Enum(Str, bool),
    Hex(usize),
    Boolean,
    Integer,
    Double,
    Range(i128, i128),
    Measure(i128, i128, bool),
}

fn digits(v: &str) -> bool {
    !v.is_empty() && v.bytes().all(|b| b.is_ascii_digit())
}

fn measure(v: &str, signed: bool) -> bool {
    let v = if signed {
        v.strip_prefix('-').unwrap_or(v)
    } else {
        v
    };
    ["mm", "cm", "in", "pt", "pc", "pi"].iter().any(|unit| {
        v.strip_suffix(unit)
            .is_some_and(|n| match n.split_once('.') {
                Some((a, b)) => digits(a) && digits(b),
                None => digits(n),
            })
    })
}

impl Scalar {
    fn check<'p>(&self, input: &'p str) -> Option<&'p str> {
        use Scalar::*;
        // XML 1.0 の空白だけを処理。列挙 token は全て単語1個。
        let v = input.trim_matches([' ', '\r', '\n', '\t']);
        let valid = match self {
            StringValue => return Some(input),
            // ST_CellSpans は任意の文字列のリスト。字句を保持し分割は利用側。
            StringList => true,
            Boolean => matches!(v, "true" | "false" | "1" | "0"),
            Enum(values, token) => {
                let key = if *token { v } else { input };
                return values.split(' ').any(|s| s == key).then_some(key);
            }
            Integer => digits(v.strip_prefix(['-', '+']).unwrap_or(v)),
            Range(lo, hi) => v.parse::<i128>().is_ok_and(|n| *lo <= n && n <= *hi),
            Measure(lo, hi, signed) => {
                v.parse::<i128>().is_ok_and(|n| *lo <= n && n <= *hi) || measure(input, *signed)
            }
            Double => {
                matches!(v, "NaN" | "INF" | "-INF")
                    || (v.bytes().all(|b| b"0123456789+-.Ee".contains(&b))
                        && v.parse::<f64>().is_ok())
            }
            Hex(size) => v.len() == *size && v.bytes().all(|b| b.is_ascii_hexdigit()),
        };
        valid.then_some(v)
    }
}

fn matches_name(profile: Profile, name: &Name<'_>, ns: Str, local: Str) -> bool {
    name.local == local
        && name.uri.as_deref()
            == match ns {
                "" => None,
                "xml" => Some("http://www.w3.org/XML/1998/namespace"),
                _ => Some(schema::uri(profile, ns)),
            }
}

fn unknown(profile: Profile, name: &Name<'_>, excluded: Str, attr: bool) -> Fault {
    if excluded
        .split_ascii_whitespace()
        .filter_map(|s| s.split_once(':'))
        .any(|(ns, local)| {
            matches!(ns, "xml" | "") == attr && matches_name(profile, name, ns, local)
        })
    {
        Fault::Unsupported
    } else {
        Fault::Invalid
    }
}

fn check_node<'p, 'a>(
    element: Element<'p, 'a>,
    profile: Profile,
    xsd_type: Str,
) -> Result<Node<'p, 'a>, (Fault, usize)> {
    let Rule(content, excluded, declarations, states) = schema::rule(profile, xsd_type);
    let Element {
        start,
        text,
        children,
    } = element;
    let accepts_text = match content {
        Content::Empty => text.is_empty(),
        Content::Elements => text.bytes().all(|b| b.is_ascii_whitespace()),
        Content::Text => true,
    };
    if !accepts_text {
        return Err((Fault::Invalid, start.byte));
    }
    let mut attributes = Vec::with_capacity(start.attributes.len());
    for source in &start.attributes {
        let Some(decl) = declarations
            .iter()
            .find(|a| matches_name(profile, &source.name, a.0, a.1))
        else {
            return Err((unknown(profile, &source.name, excluded, true), source.byte));
        };
        let value = decl
            .5
            .check(&source.value)
            .ok_or((Fault::Invalid, source.byte))?;
        attributes.push(TypedAttribute {
            source,
            xsd_type: decl.2,
            namespace: decl.0,
            value,
        });
    }
    if declarations.iter().any(|a| {
        a.3 && !attributes
            .iter()
            .any(|b| b.namespace == a.0 && b.source.name.local == a.1)
    }) {
        return Err((Fault::Invalid, start.byte));
    }
    let mut state = &states[0];
    let mut checked = Vec::with_capacity(children.len());
    for child in children {
        let name = &child.start.name;
        let Some(step) = state
            .1
            .iter()
            .find(|s| matches_name(profile, name, s.0, s.1))
        else {
            return Err((unknown(profile, name, excluded, false), child.start.byte));
        };
        checked.push(check_node(child, profile, step.2)?);
        state = &states[step.3];
    }
    if !state.0 {
        return Err((Fault::Invalid, start.byte));
    }
    Ok(Node {
        start,
        xsd_type,
        children: checked,
        attributes,
        declarations,
        text,
    })
}

pub fn validate<'p, 'a>(
    part: &'p Part<'a>,
    profile: Profile,
    role: Role,
    capabilities: &[&str],
) -> Result<TypedPart<'p, 'a>, Error> {
    let element = mce::select(part, capabilities)?;
    selected(part.part_id, element, profile, role)
}

pub(crate) fn selected<'p, 'a>(
    part_id: u64,
    element: Element<'p, 'a>,
    profile: Profile,
    role: Role,
) -> Result<TypedPart<'p, 'a>, Error> {
    let (ns, local, ty) = schema::root(profile, role);
    if !matches_name(profile, &element.start.name, ns, local) {
        return Err(Error {
            part_id,
            byte: element.start.byte,
            kind: Fault::Invalid,
        });
    }
    let root = check_node(element, profile, ty).map_err(|(kind, byte)| Error {
        part_id,
        byte,
        kind,
    })?;
    Ok(TypedPart {
        part_id,
        role,
        profile,
        root,
    })
}
