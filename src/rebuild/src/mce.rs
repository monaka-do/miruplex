//! L2 前処理 (layers.md 1.2)。合成部品内の AlternateContent 選択に限定。
//! Part 3 本文は未照合。その他の MCE 指示は適合を仮定せず停止する。

use crate::xml::{Event, Part, Start};
use crate::{Element, Error, Fault};

const MC: &str = "http://schemas.openxmlformats.org/markup-compatibility/2006";
const MAX_DEPTH: usize = 128;

type Checked<T> = Result<T, (Fault, usize)>;

#[derive(Default)]
struct Alternate {
    choice_seen: bool,
    fallback_seen: bool,
    selected: bool,
}

// 入力の各開始タグに対応。選択した枝だけを出力木の親に直接展開する。
enum Frame {
    Element,
    Alternate(Alternate),
    Selected,
    Skip,
}

fn no_attributes(start: &Start<'_>) -> Checked<()> {
    if let Some(extra) = start.attributes.first() {
        return Err((Fault::Unsupported, extra.byte));
    }
    Ok(())
}

fn requires(
    part: &Part<'_>,
    index: usize,
    choice: &Start<'_>,
    capabilities: &[&str],
) -> Checked<bool> {
    let required = choice
        .attributes
        .iter()
        .find(|a| a.name.uri.is_none() && a.name.local == "Requires")
        .ok_or((Fault::Invalid, choice.byte))?;
    let mut found = false;
    let mut supported = true;
    for prefix in required.value.split_ascii_whitespace() {
        found = true;
        let uri = part
            .namespace(index, prefix)
            .ok_or((Fault::Invalid, required.byte))?;
        // 先頭が未対応でも、残りの未束縛接頭辞を検出する。
        supported &= capabilities.contains(&uri);
    }
    if !found {
        return Err((Fault::Invalid, required.byte));
    }
    if let Some(extra) = choice.attributes.iter().find(|a| a.byte != required.byte) {
        return Err((Fault::Unsupported, extra.byte));
    }
    Ok(supported)
}

impl Alternate {
    fn branch(
        &mut self,
        part: &Part<'_>,
        index: usize,
        start: &Start<'_>,
        capabilities: &[&str],
    ) -> Checked<Frame> {
        if self.fallback_seen || start.name.uri.as_deref() != Some(MC) {
            return Err((Fault::Invalid, start.byte));
        }
        let supported = match start.name.local {
            "Choice" => {
                self.choice_seen = true;
                // 採用済みでも後続 Choice 自身の Requires は解決する。
                requires(part, index, start, capabilities)?
            }
            "Fallback" if self.choice_seen => {
                no_attributes(start)?;
                self.fallback_seen = true;
                true
            }
            _ => return Err((Fault::Invalid, start.byte)),
        };
        if supported && !self.selected {
            self.selected = true;
            Ok(Frame::Selected)
        } else {
            Ok(Frame::Skip)
        }
    }
}

/// 語彙別の型検査前に、対応 URI 集合で選んだ内容だけを返す。
/// 混合内容の型は試作範囲外。直接の文字データは要素ごとに順に連結する。
pub fn select<'p, 'a>(part: &'p Part<'a>, capabilities: &[&str]) -> Result<Element<'p, 'a>, Error> {
    tree(part, capabilities).map_err(|(kind, byte)| Error {
        part_id: part.part_id,
        byte,
        kind,
    })
}

fn tree<'p, 'a>(part: &'p Part<'a>, capabilities: &[&str]) -> Checked<Element<'p, 'a>> {
    let mut frames = Vec::new();
    let mut elements: Vec<Element<'p, 'a>> = Vec::new();
    for (index, event) in part.events().iter().enumerate() {
        match event {
            Event::Start(start) => {
                // L1 が大きい上限で作った入力も、木の破棄を含め安全な深さに制限。
                if frames.len() == MAX_DEPTH {
                    return Err((Fault::Limit, start.byte));
                }
                let frame = match frames.last_mut() {
                    Some(Frame::Skip) => Frame::Skip,
                    Some(Frame::Alternate(state)) => {
                        state.branch(part, index, start, capabilities)?
                    }
                    _ if start.name.uri.as_deref() == Some(MC) => match start.name.local {
                        "AlternateContent" if !elements.is_empty() => {
                            no_attributes(start)?;
                            Frame::Alternate(Alternate::default())
                        }
                        "Choice" | "Fallback" => return Err((Fault::Invalid, start.byte)),
                        _ => return Err((Fault::Unsupported, start.byte)),
                    },
                    _ => {
                        if let Some(attr) = start
                            .attributes
                            .iter()
                            .find(|a| a.name.uri.as_deref() == Some(MC))
                        {
                            return Err((Fault::Unsupported, attr.byte));
                        }
                        elements.push(Element {
                            start,
                            children: Vec::new(),
                            text: String::new(),
                        });
                        Frame::Element
                    }
                };
                frames.push(frame);
            }
            Event::Text { value, byte } => match frames.last() {
                Some(Frame::Skip) => {}
                Some(Frame::Alternate(_)) => {
                    if !value.bytes().all(|b| b.is_ascii_whitespace()) {
                        return Err((Fault::Invalid, *byte));
                    }
                }
                _ => {
                    let element = elements.last_mut().ok_or((Fault::Invalid, *byte))?;
                    element.text.push_str(value);
                }
            },
            Event::End { byte, .. } => match frames.pop().ok_or((Fault::Invalid, *byte))? {
                Frame::Element => {
                    let child = elements.pop().ok_or((Fault::Invalid, *byte))?;
                    if let Some(parent) = elements.last_mut() {
                        parent.children.push(child);
                    } else {
                        // L1 は根を一つに限定し、末尾まで検査している。
                        return Ok(child);
                    }
                }
                Frame::Alternate(state) => {
                    if !state.choice_seen {
                        return Err((Fault::Invalid, *byte));
                    }
                    if !state.selected {
                        return Err((Fault::Unsupported, *byte));
                    }
                }
                Frame::Selected | Frame::Skip => {}
            },
        }
    }
    Err((Fault::Invalid, 0))
}
