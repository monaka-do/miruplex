//! W-DRAW-ID-01/0.2. Explicit, synthetic trial only. No package rewriting.
//! §§20.4.2.5, 20.2.2.3: uniqueness in each domain spans all Word stories.
//! r:embed and its owner, never a nonvisual numeric ID, select the picture.
use super::*;
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
enum Domain {
    Frame,
    Picture,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Definition {
    domain: Domain,
    part: u64,
    byte: usize,
    drawing: usize,
    id: u32,
}

impl Definition {
    fn diagnostic(self) -> Error {
        Error {
            part_id: self.part,
            byte: self.byte,
            kind: Fault::Invalid,
        }
    }
}

const MAX_DEFS: usize = 6;
#[derive(Default)]
pub(super) struct DrawingIds {
    seen: BTreeSet<(Domain, u32)>,
    // Only the trial entry point may collect conflicts and continue. The
    // ordinary path fails at the first duplicate and allocates no trace.
    trace: Option<Vec<Definition>>,
    duplicate: Option<Error>,
}

impl DrawingIds {
    pub(super) fn define(&mut self, n: &Node, drawing: &Node, id: u32) -> Checked<()> {
        let domain = match n.name.as_str() {
            "wp:docPr" => Domain::Frame,
            "pic:cNvPr" => Domain::Picture,
            _ => return Err(INVALID),
        };
        self.check(Definition {
            domain,
            part: n.part,
            byte: n.origin("id").1,
            drawing: drawing.byte,
            id,
        })
    }
    fn check(&mut self, def: Definition) -> Checked<()> {
        if !self.seen.insert((def.domain, def.id)) {
            if self.trace.is_none() {
                return Err(def.diagnostic());
            }
            self.duplicate.get_or_insert(def.diagnostic());
        }
        if let Some(trace) = &mut self.trace {
            // One sentinel past the cap. Documents without a conflict remain
            // eligible for strict success regardless of this smaller bound.
            if trace.len() <= MAX_DEFS {
                trace.push(def);
            }
        }
        Ok(())
    }
}

// xml::Attribute.byte points into the original UTF-8 bytes. Comparing the
// decoded value alone would accidentally allow entity spellings or padding.
fn lexical(raw: &[u8], byte: usize, id: u32) -> Checked<(usize, usize)> {
    fn space(c: u8) -> bool {
        matches!(c, b' ' | b'\r' | b'\n' | b'\t')
    }
    let mut rest = raw
        .get(byte..)
        .and_then(|s| s.strip_prefix(b"id"))
        .ok_or(INVALID)?;
    while rest.first().is_some_and(|&c| space(c)) {
        rest = &rest[1..];
    }
    rest = rest.strip_prefix(b"=").ok_or(INVALID)?;
    while rest.first().is_some_and(|&c| space(c)) {
        rest = &rest[1..];
    }
    let (&quote, text) = rest.split_first().ok_or(INVALID)?;
    require(matches!(quote, b'"' | b'\''))?;
    let literal = id.to_string();
    require(text.starts_with(literal.as_bytes()) && text.get(literal.len()) == Some(&quote))?;
    let start = raw.len() - text.len();
    Ok((start, start + literal.len()))
}

// A candidate has a single direct inline drawing per contributing part.
// Cross-check every occurrence against its original XML element, relationship
// owner and retained PNG. Hidden drawings have no such visual witness.
fn visible(doc: &Input, pages: &[Page], def: Definition) -> Checked<()> {
    let (owner, node) = doc
        .roots
        .iter()
        .find(|(_, n)| n.part == def.part)
        .ok_or(INVALID)?;
    let (root, repeat) = match node.name.as_str() {
        "w:document" if owner == &doc.main => (node.one("w:body")?, false),
        "w:hdr" if doc.single(&doc.main, "header")? == owner => (node, true),
        "w:ftr" if doc.single(&doc.main, "footer")? == owner => (node, true),
        _ => return Err(INVALID),
    };
    let drawing = root
        .children
        .iter()
        .filter(|n| n.name == "w:p")
        .flat_map(|p| &p.children)
        .filter(|n| n.name == "w:r")
        .flat_map(|r| &r.children)
        .find(|n| n.name == "w:drawing" && n.byte == def.drawing)
        .ok_or(INVALID)?;
    let inline = drawing.one("wp:inline")?;
    let blip = inline
        .one("a:graphic")?
        .one("a:graphicData")?
        .one("pic:pic")?
        .one("pic:blipFill")?
        .one("a:blip")?;
    let target = doc.image(owner, blip.get("r:embed")?)?;
    let extent = inline.one("wp:extent")?;
    let dimension = |attr| -> Checked<f64> {
        let emu = extent.get(attr)?.parse::<u32>().map_err(|_| INVALID)?;
        Ok(f64::from(emu) / 9525.)
    };
    let (w, h) = (dimension("cx")?, dimension("cy")?);
    let mut total = 0;
    for page in pages {
        let mut count = 0;
        for item in &page.items {
            if item.image.is_some() && item.sources.first() == Some(&def.part) {
                require(
                    !page.hidden
                        && item.image == Some(target)
                        && item.rect[2] == w
                        && item.rect[3] == h
                        && item.origin.get("element") == Some(&(def.part, def.drawing, true))
                        && item.origin.get("embed") == Some(&blip.origin("r:embed"))
                        && item.origin.get("extent") == Some(&(def.part, extent.byte, true)),
                )?;
                count += 1;
            }
        }
        if repeat {
            require(count == 1)?;
        }
        total += count;
    }
    require(total > 0 && (repeat || total == 1))
}

fn changes(defs: &[Definition], files: &Files) -> Checked<Vec<Value>> {
    require(matches!(defs.len(), 4 | 6))?;
    let mut owners = BTreeSet::new();
    for pair in defs.chunks_exact(2) {
        let (a, b) = (pair[0], pair[1]);
        require(
            a.domain == Domain::Frame
                && b.domain == Domain::Picture
                && a.part == b.part
                && a.drawing == b.drawing
                && owners.insert(a.part),
        )?;
    }
    // Reserve all original IDs, even those first encountered later, before
    // allocating any replacement. Reject sharing between the two domains.
    let mut reserved = BTreeMap::new();
    for &d in defs {
        require(
            reserved
                .insert(d.id, d.domain)
                .is_none_or(|other| other == d.domain),
        )?;
    }
    let mut first = BTreeMap::<u32, Definition>::new();
    let mut replay = DrawingIds::default();
    let mut changes = Vec::new();
    for &d in defs {
        let raw = &files
            .values()
            .find(|e| e.id == d.part)
            .ok_or(INVALID)?
            .bytes;
        let (start, end) = lexical(raw, d.byte, d.id)?;
        let id = if let Some(prior) = first.get(&d.id) {
            require(prior.part != d.part)?;
            let new = (1..=MAX_DEFS as u32)
                .find(|i| !reserved.contains_key(i))
                .ok_or(LIMIT)?;
            reserved.insert(new, d.domain);
            let kind = match d.domain {
                Domain::Frame => "docPr",
                Domain::Picture => "cNvPr",
            };
            changes.push(
                json!({"part":d.part,"byte":d.byte,"start":start,"end":end,"kind":kind,
                "old":d.id,"new":new,"prior":prior.part,"priorByte":prior.byte}),
            );
            new
        } else {
            first.insert(d.id, d);
            d.id
        };
        replay.check(Definition { id, ..d })?;
    }
    require((1..=4).contains(&changes.len()))?;
    Ok(changes)
}

fn trial(
    doc: &Input,
    files: &Files,
    pages: &[Page],
    defs: &[Definition],
    diagnosis: Error,
) -> Checked<Value> {
    require(doc.trial_safe && doc.profile == Profile::Transitional && !pages.is_empty())?;
    super::guard::verify(doc, files)?;
    // The only ID-dependent operation is DrawingIds::check. Its input is
    // replayed in full by changes(), on a private value overlay. The tree,
    // graph, resolved bytes, visibility and display items are immutable.
    let changes = changes(defs, files)?;
    for pair in defs.chunks_exact(2) {
        visible(doc, pages, pair[0])?;
    }
    validate("word", pages, files, doc)?;
    Ok(
        json!({"rule":"W-DRAW-ID-01/0.2","part":diagnosis.part_id,"byte":diagnosis.byte,"changes":changes}),
    )
}

pub(super) struct Trial {
    pub(super) details: Value,
    pub(super) original: Error,
}

pub(super) fn project(doc: &Input, files: &Files) -> Checked<(Projection, Option<Trial>)> {
    let mut ids = DrawingIds {
        trace: Some(Vec::new()),
        ..Default::default()
    };
    let result = story::inspect(doc, &mut ids);
    let Some(error) = ids.duplicate else {
        return result.map(|projection| (projection, None));
    };
    // Never publish a prefix. Later errors, including placement, disqualify
    // the entire trial without concealing the original strict diagnosis.
    let Ok(Ok(pages)) = result else {
        return Err(error);
    };
    let details = trial(
        doc,
        files,
        &pages,
        ids.trace.as_deref().ok_or(error)?,
        error,
    )
    .map_err(|_| error)?;
    Ok((
        Ok(pages),
        Some(Trial {
            details,
            original: error,
        }),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn entries(pairs: &[[u32; 2]]) -> (Vec<Definition>, Files) {
        let mut defs = Vec::new();
        let mut files = Files::new();
        for (k, [a, b]) in pairs.iter().enumerate() {
            let part = k as u64 + 1;
            let frame = format!("id='{a}' ");
            defs.push(Definition {
                domain: Domain::Frame,
                part,
                byte: 0,
                drawing: 0,
                id: *a,
            });
            defs.push(Definition {
                domain: Domain::Picture,
                part,
                byte: frame.len(),
                drawing: 0,
                id: *b,
            });
            files.insert(
                k.to_string(),
                Entry {
                    id: part,
                    bytes: format!("{frame}id='{b}'").into_bytes(),
                },
            );
        }
        (defs, files)
    }
    #[test]
    fn raw_id_is_bounded_and_canonical() {
        assert_eq!(lexical(b"  id =\t'4294967295'", 2, u32::MAX), Ok((8, 18)));
        assert_eq!(lexical(b"id=\"0\"", 0, 0), Ok((4, 5)));
        for spelling in ["&#49;", "&#x31;", "+1", " 1", "1 ", "01", "1.0", "１"] {
            assert!(lexical(format!("id='{spelling}'").as_bytes(), 0, 1).is_err());
        }
        assert!(lexical(b"id='1", 0, 1).is_err());
        assert!(lexical(b"id='1'", usize::MAX, 1).is_err());
    }
    #[test]
    fn reserve_every_original_before_assigning() {
        let (defs, files) = entries(&[[1, 0], [1, 0], [2, 0]]);
        let report = changes(&defs, &files).unwrap();
        assert_eq!(
            report
                .iter()
                .map(|v| v["new"].as_u64().unwrap())
                .collect::<Vec<_>>(),
            [3, 4, 5]
        );
        assert!(report.iter().all(|v| v["prior"] == 1));
        assert_eq!(report[2]["byte"], 7);
        assert_eq!(report[2]["start"], 11);
        assert_eq!(report[2]["end"], 12);
    }
    #[test]
    fn mapping_limits_and_domains() {
        for pairs in [
            vec![[1, 0]],
            vec![[1, 0], [2, 3]],
            vec![[1, 0], [0, 0]],
            vec![[1, 0]; 4],
        ] {
            let (d, f) = entries(&pairs);
            assert!(changes(&d, &f).is_err());
        }
        for (pairs, n) in [(vec![[1, 0], [2, 0]], 1), (vec![[1, 0]; 3], 4)] {
            let (mut d, f) = entries(&pairs);
            assert_eq!(changes(&d, &f).unwrap().len(), n);
            d[2].part = 1;
            d[3].part = 1;
            assert!(changes(&d, &f).is_err());
        }
    }
    #[test]
    fn deferred_checks_keep_first_error_and_stop_collecting_after_overflow() {
        let (d, _) = entries(&[[1, 0]; 5]);
        let mut ids = DrawingIds {
            trace: Some(Vec::new()),
            ..Default::default()
        };
        let mut strict = DrawingIds::default();
        assert_eq!(
            d.iter().try_for_each(|def| strict.check(*def)),
            Err(d[2].diagnostic())
        );
        for def in &d {
            ids.check(*def).unwrap();
        }
        assert_eq!(ids.duplicate, Some(d[2].diagnostic()));
        assert_eq!(ids.trace.unwrap().len(), MAX_DEFS + 1);
    }
}
