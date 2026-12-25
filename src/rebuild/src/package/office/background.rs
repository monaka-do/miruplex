//! A28. Admission is distinct from rendering. A candidate is never a drawable image.
use super::*;

// The two PNGs are reduced serially. Conservatively include both full
// encoded output capacities even while decoding, and count the IDAT copy.
// Input stays charged to the archive. Codec state has a separate budget.
const LINE: usize = 1 + 1920 * 3;
const SCAN: usize = LINE * 1080;
const OUT: usize = 960 * 540;
const LIVE: usize = OUT * 5 + 2 * LINE + 1 + 3 * media::BYTES;
const _: () = assert!(LIVE <= 4 << 20 && OUT + 2 * 1920 <= 1 << 20);

fn admit(count: usize, scan: usize, bytes: usize) -> Checked<()> {
    if count > 2 || scan != count * SCAN || bytes < LIVE {
        return Err(LIMIT);
    }
    Ok(())
}

#[derive(Default)]
pub(super) struct Reservation {
    parts: BTreeSet<u64>,
    expanded: usize,
}

impl Reservation {
    pub(super) fn reserve(
        &mut self,
        doc: &Input,
        mime: &str,
        id: u64,
        data: &[u8],
        compatible: bool,
    ) -> Checked<(u32, u32)> {
        let error = match media::bounds(mime, data) {
            Ok(size) => return Ok(size),
            Err(e) => e,
        };
        if error.kind != Fault::Limit
            || !compatible
            || doc.profile != Profile::Transitional
            || expected(&doc.types[&doc.main]) != Ok("p:presentation")
            || mime != "image/png"
            || data.len() > media::BYTES
            || data.get(16..29) != Some(&[0, 0, 7, 128, 0, 0, 4, 56, 8, 2, 0, 0, 0])
        {
            return Err(error);
        }
        // The caller also charges all source pixels against DocumentPixels.
        // Reserve both entire scans before the first zlib call (including read-ahead).
        self.expanded = self.expanded.checked_add(SCAN).ok_or(LIMIT)?;
        if self.expanded > 2 * SCAN || !self.parts.insert(id) {
            return Err(LIMIT);
        }
        Ok((1920, 1080))
    }

    pub(super) fn contains(&self, id: u64) -> bool {
        self.parts.contains(&id)
    }

    // Only reserve the special decoder for a bare slide. Check this before
    // entering compatibility repair, even if the final tree might omit a
    // hidden shape or an MCE branch. Reuse the bounded parse in extended.
    pub(super) fn preflight<'a>(
        &self,
        doc: &Input,
        files: &'a Files,
    ) -> Checked<BTreeMap<String, crate::xml::Part<'a>>> {
        let mut parsed = BTreeMap::new();
        if self.parts.is_empty() {
            return Ok(parsed);
        }
        for &id in &self.parts {
            let limit = Error {
                part_id: id,
                ..LIMIT
            };
            let mut owners = doc.links.iter().filter(|(_, rels)| {
                rels.values()
                    .any(|link| files.get(&link.path).is_some_and(|e| e.id == id))
            });
            let (owner, _) = owners.next().ok_or(limit)?;
            if owners.next().is_some()
                || parsed.contains_key(owner)
                || doc
                    .types
                    .get(owner)
                    .is_none_or(|ty| expected(ty) != Ok("p:sld"))
            {
                return Err(limit);
            }
            let part =
                document::parse_limited(files.get(owner).ok_or(limit)?, 4096).map_err(|_| limit)?;
            let mut background = false;
            for event in part.events() {
                if let crate::xml::Event::Start(n) = event {
                    match n.name.local {
                        "bg" if n.name.uri.as_deref() == Some(uri(doc.profile, "p")) => {
                            background = true
                        }
                        "sp" | "pic" | "grpSp" | "graphicFrame" | "cxnSp" | "contentPart"
                        | "AlternateContent" => return Err(limit),
                        _ => (),
                    }
                }
            }
            if !background {
                return Err(limit);
            }
            parsed.insert(owner.clone(), part);
        }
        Ok(parsed)
    }

    pub(super) fn owners(&self, doc: &Input, files: &Files) -> Checked<()> {
        if self.parts.is_empty() {
            return Ok(());
        }
        let mut eligible = BTreeSet::new();
        for path in doc.links.keys() {
            for (key, target) in doc.related(path, "image") {
                let id = files.get(target).ok_or(INVALID)?.id;
                if !self.parts.contains(&id) {
                    continue;
                }
                let root = doc.root(path)?;
                if !detailed_presentation(doc.root(&doc.main)?)
                    || root.name != "p:sld"
                    || !eligible.insert(id)
                    || deck::background_reference(root)? != Some(key)
                    || root.one("p:cSld")?.one("p:spTree")?.children.len() != 2
                {
                    return Err(Error {
                        part_id: id,
                        ..LIMIT
                    });
                }
            }
        }
        if let Some(&id) = self.parts.difference(&eligible).next() {
            return Err(Error {
                part_id: id,
                ..LIMIT
            });
        }
        Ok(())
    }

    pub(super) fn project(
        &self,
        pages: &Projection,
        files: &mut Files,
    ) -> Checked<BTreeMap<String, Vec<u8>>> {
        let mut originals = BTreeMap::new();
        if self.parts.is_empty() {
            return Ok(originals);
        }
        admit(self.parts.len(), self.expanded, 4 << 20)?;
        let mut charged = BTreeSet::new();
        for page in pages.as_ref().map_err(|e| *e)? {
            for item in &page.items {
                let Some(id) = item.image.filter(|n| self.parts.contains(n)) else {
                    continue;
                };
                if page.hidden
                    || page.items.len() != 1
                    || page.size != Some([960., 540.])
                    || item.rect != [0., 0., 960., 540.]
                    || page.background.is_some()
                    || !charged.insert(id)
                {
                    return Err(Error {
                        part_id: id,
                        ..LIMIT
                    });
                }
                let entry = files.values().find(|e| e.id == id).ok_or(INVALID)?;
                media::Screen::default().add(entry.bytes.len(), 960, 540)?;
            }
        }
        require(charged == self.parts)?;
        for (path, entry) in files.iter_mut().filter(|(_, e)| charged.contains(&e.id)) {
            let bytes = media::stream_bg::reduce(&entry.bytes).map_err(|e| Error {
                part_id: entry.id,
                ..e
            })?;
            originals.insert(path.clone(), std::mem::replace(&mut entry.bytes, bytes));
        }
        Ok(originals)
    }
}

#[cfg(test)]
#[test]
fn preflight_before_inflation() {
    assert!(admit(2, 2 * SCAN, LIVE).is_ok());
    for (n, bytes, live) in [
        (2, LINE, LIVE),
        (2, 2 * SCAN - 1, LIVE),
        (2, 2 * SCAN, LIVE - 1),
        (3, 3 * SCAN, LIVE),
    ] {
        let mut calls = 0;
        let r = admit(n, bytes, live).map(|_| calls += 1);
        assert!(r.is_err() && calls == 0);
    }
}
