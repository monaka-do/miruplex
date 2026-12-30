//! Slide-local parent ranges. Prefix items are the background and layout labels.
//! Never expose the borrowed XML or these indices through Page / section JSON.
use super::*;

#[derive(Clone, Copy)]
pub(super) enum Kind {
    Single,
    Rows,
    Other,
}

struct Group {
    index: u32,
    end: u16,
    kind: Kind,
}
pub(super) struct Projection<'a> {
    shapes: &'a [Node],
    prefix: usize,
    groups: Vec<Group>,
}
impl<'a> Projection<'a> {
    pub(super) fn new(shapes: &'a [Node], prefix: usize) -> Self {
        Self {
            shapes,
            prefix,
            groups: Vec::new(),
        }
    }
    fn next(&self) -> usize {
        self.groups
            .last()
            .map_or(self.prefix, |g| usize::from(g.end))
    }
    fn reserve(&mut self, count: usize) -> Checked<()> {
        self.groups.try_reserve_exact(count).map_err(|_| LIMIT)
    }
    pub(super) fn record(
        &mut self,
        index: usize,
        start: usize,
        end: usize,
        kind: Kind,
    ) -> Checked<()> {
        require(start == self.next() && start < end && index < self.shapes.len())?;
        if end > 4096 {
            return Err(LIMIT);
        }
        if self.groups.is_empty() {
            self.reserve(self.shapes.len().min(4096))?;
        }
        require(self.groups.len() < self.groups.capacity())?;
        self.groups.push(Group {
            index: u32::try_from(index).map_err(|_| LIMIT)?,
            end: end as u16,
            kind,
        });
        Ok(())
    }
    pub(super) fn check(&self, owner: u64, items: &[Item]) -> Checked<()> {
        require(self.next() == items.len() && self.prefix <= items.len())?;
        let mut start = self.prefix;
        let mut previous = None;
        for group in &self.groups {
            let end = usize::from(group.end);
            let sp = self.shapes.get(group.index as usize).ok_or(INVALID)?;
            require(previous.is_none_or(|n| n < group.index) && sp.part == owner && start < end)?;
            let children = items.get(start..end).ok_or(INVALID)?;
            if sp.name == "p:sp" {
                require(
                    children
                        .iter()
                        .all(|child| child.origin.get("element") == Some(&element(sp))),
                )?;
                match group.kind {
                    Kind::Single => require(children.len() == 1)?,
                    Kind::Rows => check_rows(sp.one("p:txBody")?, children)?,
                    Kind::Other => return Err(INVALID),
                }
            } else {
                // Tables, charts and pictures delimit ranges only. Their original
                // validators (including per-cell provenance) remain authoritative.
                require(
                    matches!(group.kind, Kind::Other)
                        && matches!(sp.name.as_str(), "p:pic" | "p:graphicFrame"),
                )?;
            }
            previous = Some(group.index);
            start = end;
        }
        Ok(())
    }
}

// Read roles in XML order, independently of the count and spacing of emitted rows.
// Both list renderers record the first text source; only foreground records textN.
fn check_rows(body: &Node, children: &[Item]) -> Checked<()> {
    let mut rows = children.iter();
    for para in body.children.iter().filter(|p| p.name == "a:p") {
        if let Some(mark) = para.child("a:pPr").and_then(|p| p.child("a:buChar")) {
            let row = rows.next().ok_or(INVALID)?;
            require(
                row.origin.get("text") == Some(&mark.origin("char"))
                    && row.text == mark.get("char")?,
            )?;
        }
        let row = rows.next().ok_or(INVALID)?;
        let mut rest = row.text.as_str();
        // Only foreground::rows emits multiple runs (up to nine). Keep the
        // single-run list contract, which has no numbered text origins.
        const KEYS: [&str; 9] = [
            "text0", "text1", "text2", "text3", "text4", "text5", "text6", "text7", "text8",
        ];
        let mut count = 0;
        let mut end = 0;
        for run in para.children.iter().filter(|r| r.name == "a:r") {
            let text = run.one("a:t")?;
            if count == 0 {
                require(row.origin.get("text") == Some(&element(text)))?;
            }
            if !row.runs.is_empty() {
                let key = *KEYS.get(count).ok_or(INVALID)?;
                end += text.text.chars().count();
                require(
                    row.origin.get(key) == Some(&element(text))
                        && row.runs.get(count).is_some_and(|style| style.end == end),
                )?;
            }
            rest = rest.strip_prefix(&text.text).ok_or(INVALID)?;
            count += 1;
        }
        require(count > 0 && row.runs.len() == if count == 1 { 0 } else { count })?;
        require(rest.is_empty())?;
    }
    require(rows.next().is_none())
}

#[cfg(test)]
mod tests;
