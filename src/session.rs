//! The active document owns the expansion budget and resources for the
//! most recent render. The WASM ABI only owns the input/output byte buffers.
use crate::{
    error::PreviewError::{NoDocument, UnsupportedDocument},
    opc::OfficeDocument,
    package::{Package, Result},
    pptx,
};
use serde_json::Value;

pub(crate) enum RenderTarget {
    Slide(usize),
}

enum Document {
    Presentation(pptx::Deck),
}

#[derive(Default)]
pub(crate) struct Session(Option<Document>);

impl Session {
    // Resolve the OPC package once. Each reader still checks its own
    // namespace and root element before the session becomes usable.
    pub(crate) fn open(&mut self, input: Vec<u8>, prior: u32) -> Result<Value> {
        self.0 = None;
        let mut pkg = Package::resume(input, prior)?;
        let office = OfficeDocument::read(&mut pkg)?;
        let doc = match office.content_type(&office.main) {
            Some(pptx::MAIN) => Document::Presentation(pptx::Deck::open(pkg, office)?),
            _ => return Err(UnsupportedDocument),
        };
        let info = match &doc {
            Document::Presentation(deck) => deck.info(),
        };
        self.0 = Some(doc);
        Ok(info)
    }

    // Stable ABI tags, independent of enum order and of open_deck's JSON.
    pub(crate) fn kind(&self) -> u32 {
        match &self.0 {
            None => 0,
            Some(Document::Presentation(_)) => 1,
        }
    }

    pub(crate) fn expanded_bytes(&self) -> u32 {
        match &self.0 {
            Some(Document::Presentation(deck)) => deck.expanded_bytes(),
            None => 0,
        }
    }

    pub(crate) fn render(&mut self, target: RenderTarget) -> Result<Value> {
        match (self.0.as_mut().ok_or(NoDocument)?, target) {
            (Document::Presentation(deck), RenderTarget::Slide(index)) => deck.inspect(index),
        }
    }

    pub(crate) fn resource(&mut self, id: usize) -> Result<Vec<u8>> {
        match self.0.as_mut().ok_or(NoDocument)? {
            Document::Presentation(deck) => deck.resource(id),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn failed_open_does_not_install_a_document() {
        let mut session = Session::default();
        assert!(session.open(vec![], 0).is_err());
        assert_eq!(session.render(RenderTarget::Slide(0)), Err(NoDocument));
        assert_eq!(session.resource(0), Err(NoDocument));
        assert_eq!(session.expanded_bytes(), 0);
        assert_eq!(session.kind(), 0);
    }
}
