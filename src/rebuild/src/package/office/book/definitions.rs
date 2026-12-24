//! §18.2.5. Resolve single name operands to their definition, never its value.
use super::*;

#[derive(Default)]
pub(super) struct Definitions(
    BTreeMap<(Option<usize>, String), Origin>,
    BTreeMap<Origin, (usize, Address)>,
);

impl Definitions {
    pub(super) fn add(&mut self, n: &Node, label: &str, tables: &[Table]) -> Checked<()> {
        let name = plain(n.get("name")?)?.to_lowercase();
        let local = n
            .attr("localSheetId")
            .map(uint)
            .transpose()?
            .map(|i| i as usize);
        if let Some(i) = local {
            require(i < tables.len())?;
        }
        // Narrow profile: identifiers bound to an internal absolute cell or range.
        let mut chars = name.chars();
        if !chars.next().is_some_and(|c| c.is_alphabetic() || c == '_')
            || !chars.all(|c| c.is_alphanumeric() || matches!(c, '_' | '.'))
            || name.starts_with("_xlnm.")
            || name.encode_utf16().count() > 255
            || label.contains(['[', ']'])
        {
            return Err(UNSUPPORTED);
        }
        require(!matches!(name.as_str(), "r" | "c") && address(&name).is_err())?;
        if let Some((r, c)) = name.strip_prefix('r').and_then(|v| v.split_once('c')) {
            require(![r, c].iter().all(|v| v.bytes().all(|b| b.is_ascii_digit())))?;
        }
        let (sheet, range) = label.split_once('!').ok_or(UNSUPPORTED)?;
        let sheet = if let Some(quoted) = sheet.strip_prefix('\'') {
            quoted.strip_suffix('\'').ok_or(INVALID)?
        } else {
            sheet
        };
        let table = tables
            .iter()
            .find(|t| {
                t.entry
                    .attr("name")
                    .is_some_and(|s| s.eq_ignore_ascii_case(sheet))
            })
            .ok_or(INVALID)?;
        for endpoint in range.split(':') {
            if !endpoint.starts_with('$') || endpoint.matches('$').count() != 2 {
                return Err(UNSUPPORTED);
            }
        }
        let (first, last) = area(range)?;
        if first == last {
            self.1.insert(explicit(n), (table.position, first));
        }
        require(self.0.insert((local, name), explicit(n)).is_none())
    }

    pub(super) fn cell(&self, origin: Origin) -> Checked<(usize, Address)> {
        self.1.get(&origin).copied().ok_or(UNSUPPORTED)
    }

    pub(super) fn resolve(&self, position: usize, expr: &str) -> Option<Origin> {
        if self.0.is_empty() || expr.encode_utf16().count() > 255 {
            return None;
        }
        let key = expr.to_lowercase();
        self.0
            .get(&(Some(position), key.clone()))
            .or_else(|| self.0.get(&(None, key)))
            .copied()
    }
}
