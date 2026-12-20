//! ISO/IEC 29500-1 §17.10. Each slot inherits independently. A missing first
//! or even story is blank when that variant is enabled and has no predecessor.
use super::*;
use crate::ooxml::Part;

#[derive(Default)]
struct Section {
    refs: [[Option<String>; 3]; 2],
    title: Option<bool>,
    restart: Option<Option<u32>>,
    breaks: Vec<usize>,
}

#[derive(Default)]
pub(super) struct Plan {
    current: Section,
    sections: Vec<(Section, usize)>,
    pages: usize,
}

pub(super) fn flag(class: Conformance, raw: Option<&str>) -> Result<bool> {
    match raw {
        None | Some("true" | "1") => Ok(true),
        Some("false" | "0") => Ok(false),
        Some("on" | "off") if class == Conformance::Transitional => Ok(raw == Some("on")),
        _ => Err(Error::Broken),
    }
}

impl Plan {
    pub(super) fn reference(&mut self, kind: &str, variant: &str, id: &str) -> Result<()> {
        let slot = match variant {
            "default" => 0,
            "first" => 1,
            "even" => 2,
            _ => return Err(Error::Broken),
        };
        if self.current.refs[usize::from(kind == "footer")][slot]
            .replace(id.into())
            .is_some()
        {
            return Err(Error::Broken);
        }
        Ok(())
    }
    pub(super) fn title(&mut self, v: bool) -> Result<()> {
        self.current
            .title
            .replace(v)
            .map_or(Ok(()), |_| Err(Error::Broken))
    }
    pub(super) fn restart(&mut self, v: Option<u32>) -> Result<()> {
        self.current
            .restart
            .replace(v)
            .map_or(Ok(()), |_| Err(Error::Broken))
    }
    fn advance(&mut self) -> Result<()> {
        self.pages += 1;
        if self.pages >= 128 {
            return Err(Error::Limit);
        }
        Ok(())
    }
    pub(super) fn page(&mut self, at: usize) -> Result<()> {
        self.advance()?;
        self.current.breaks.push(at);
        Ok(())
    }
    /// §17.3.1.23. Do not insert a blank page at the beginning of a section.
    pub(super) fn before_paragraph(&mut self, at: usize) -> Result<()> {
        let start = self
            .current
            .breaks
            .last()
            .copied()
            .or_else(|| self.sections.last().map(|s| s.1))
            .unwrap_or(0);
        if at > start {
            self.page(at)?;
        }
        Ok(())
    }
    pub(super) fn section(&mut self, at: usize) -> Result<()> {
        self.advance()?;
        self.sections.push((std::mem::take(&mut self.current), at));
        Ok(())
    }

    fn select(mut self, even: bool) -> Vec<(usize, [Option<String>; 2])> {
        let mut refs: [[Option<String>; 3]; 2] = Default::default();
        let mut start = 0;
        let mut number = 1u64;
        self.sections.push((self.current, 0));
        let mut out = Vec::new();
        for (section, next) in self.sections {
            for (old, new) in refs
                .iter_mut()
                .flatten()
                .zip(section.refs.into_iter().flatten())
            {
                if new.is_some() {
                    *old = new;
                }
            }
            if let Some(Some(n)) = section.restart {
                number = u64::from(n);
            }
            for (i, at) in std::iter::once(start).chain(section.breaks).enumerate() {
                let slot = if i == 0 && section.title == Some(true) {
                    1
                } else if even && number % 2 == 0 {
                    2
                } else {
                    0
                };
                out.push((at, [refs[0][slot].clone(), refs[1][slot].clone()]));
                number += 1;
            }
            start = next;
        }
        out
    }
}

fn even_and_odd(doc: &mut Document) -> Result<bool> {
    const SETTINGS: &str =
        "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml";
    let Some(part) = doc.optional_part(&doc.main().clone(), "settings", SETTINGS)? else {
        return if doc.has_content_type(SETTINGS) {
            Err(Error::Broken)
        } else {
            Ok(false)
        };
    };
    let bytes = doc.bytes(&part, 1 << 20)?;
    let checked = CheckedXml::parse(std::str::from_utf8(&bytes).map_err(|_| Error::Broken)?)?;
    let class = doc.conformance();
    let ns = Format::Word.namespace(class);
    if !checked.root().has_tag_name((ns, "settings")) {
        return Err(Error::Broken);
    }
    let mut result = None;
    let mut depth = 0;
    checked.walk(&[ns, class.relationships()], |event| {
        match event {
            Event::Start { name, attrs, .. } => {
                if name.uri == ns && name.local == "evenAndOddHeaders" {
                    if depth != 1
                        || result.is_some()
                        || attrs
                            .iter()
                            .any(|a| a.name.uri != ns || a.name.local != "val")
                    {
                        return Err(Error::Broken);
                    }
                    result = Some(flag(class, attrs.first().map(|a| a.value))?);
                }
                depth += 1;
            }
            Event::End { .. } => depth -= 1,
            _ => {}
        }
        Ok(())
    })?;
    Ok(result.unwrap_or(false))
}

pub(in crate::ooxml) struct Layout {
    pub(in crate::ooxml) body: (Report, Headers),
    pub(in crate::ooxml) stories: Vec<(&'static str, Report, Headers)>,
    pub(in crate::ooxml) pages: Vec<(usize, [Option<usize>; 2])>,
    pub(in crate::ooxml) media: Vec<serde_json::Value>,
}

fn read_part(
    doc: &mut Document,
    part: &Part,
    kind: &str,
    pool: &mut media::Media,
    remaining: &mut usize,
) -> Result<Parsed> {
    let bytes = doc.bytes(part, 1 << 20)?;
    let xml = std::str::from_utf8(&bytes).map_err(|_| Error::Broken)?;
    let root = if kind == "header" { "hdr" } else { "ftr" };
    let mut parsed = parse(
        xml,
        doc.conformance(),
        Visibility::load(doc)?,
        Some(root),
        remaining,
    )?;
    parsed.omissions.check(doc, part)?;
    bind_pictures(doc, part, pool, &mut parsed)?;
    Ok(parsed)
}

fn bind_pictures(
    doc: &mut Document,
    part: &Part,
    pool: &mut media::Media,
    parsed: &mut Parsed,
) -> Result<()> {
    for placement in parsed.styles.iter_mut().flat_map(|s| &mut s.pictures) {
        placement.1 = pool.add(doc, part, &parsed.pictures[placement.1])?;
    }
    Ok(())
}

pub(in crate::ooxml) fn page_flow(doc: &mut Document) -> Result<Layout> {
    // Charge the body and each distinct header/footer before filling added columns.
    let mut remaining = MAX_GRID_AREA;
    let mut main = main_story(doc, &mut remaining)?;
    let has_refs =
        main.omissions.notes.remove(&(0, "header")) | main.omissions.notes.remove(&(0, "footer"));
    let even = has_refs && even_and_odd(doc)?;
    let mut pool = media::Media::default();
    bind_pictures(doc, &doc.main().clone(), &mut pool, &mut main)?;
    let mut stories = Vec::new();
    let mut parts = Vec::new();
    let mut pages = Vec::new();
    let mut blocks = main.blocks.len();
    for (start, ids) in main.plan.select(even) {
        let mut selected = [None; 2];
        for (i, id) in ids.into_iter().enumerate() {
            let Some(id) = id else {
                continue;
            };
            let (kind, mime) = if i == 0 {
                ("header", HEADER)
            } else {
                ("footer", FOOTER)
            };
            let Target::Internal(part) = doc.resolve(&doc.main().clone(), &id, kind, mime)? else {
                return Err(Error::Unsupported);
            };
            let index = if let Some(index) = parts.iter().position(|p| *p == part) {
                index
            } else {
                if parts.len() >= 32 {
                    return Err(Error::Limit);
                }
                let parsed = read_part(doc, &part, kind, &mut pool, &mut remaining)?;
                blocks += parsed.blocks.len();
                if blocks > 10000 {
                    return Err(Error::Limit);
                }
                if !parsed.omissions.notes.is_empty() {
                    main.omissions.note(0, kind)?;
                }
                parts.push(part);
                stories.push((kind, (parsed.blocks, vec![], parsed.styles), parsed.headers));
                stories.len() - 1
            };
            selected[i] = Some(index);
        }
        pages.push((start, selected));
    }
    if pages.len() == 1 && stories.is_empty() && pool.items.is_empty() {
        pages.clear();
    }
    Ok(Layout {
        body: (
            (
                main.blocks,
                main.omissions.notes.into_iter().collect(),
                main.styles,
            ),
            main.headers,
        ),
        stories,
        pages,
        media: pool.items,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn hf_plan_inherit_and_reenable() {
        let mut p = Plan::default();
        p.reference("header", "first", "A").unwrap();
        p.reference("footer", "even", "B").unwrap();
        p.reference("header", "default", "C").unwrap();
        p.section(1).unwrap();
        p.title(true).unwrap();
        p.restart(Some(1)).unwrap();
        p.page(2).unwrap();
        assert_eq!(
            p.select(true),
            vec![
                (0, [Some("C".into()), None]),
                (1, [Some("A".into()), None]),
                (2, [None, Some("B".into())])
            ]
        );
    }
    #[test]
    fn hf_plan_blanks_and_duplicates() {
        let mut p = Plan::default();
        p.reference("header", "default", "A").unwrap();
        assert_eq!(p.reference("header", "default", "B"), Err(Error::Broken));
        p.title(true).unwrap();
        p.page(1).unwrap();
        assert_eq!(p.select(true), vec![(0, [None, None]), (1, [None, None])]);
    }
}
