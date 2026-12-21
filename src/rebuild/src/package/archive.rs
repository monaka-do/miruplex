//! 読込に成功した場合に限り、部品の出所・内容と検査済みの投影を一括で渡す。
use super::relationships::Graph;
use super::*;

pub(super) const EXPANDED: Budget = Budget {
    input: INPUT,
    entries: 48,
    part: 512 << 10,
    total: 2 << 20,
    allow_binary: true,
    extended: false,
};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stage {
    Zip,
    Opc,
    Xml,
    Mce,
    Xsd,
    Structure,
}
#[derive(Debug)]
pub struct LoadError {
    pub stage: Stage,
    pub error: Error,
}

pub struct Document {
    files: Files,
    graph: Graph,
    projection: document::Projection,
}

impl Document {
    pub(crate) fn projection(&self) -> (&Package, [u64; 4], Option<&str>) {
        let p = &self.projection;
        (&p.package, p.ids, p.layout_key.as_deref())
    }

    #[cfg(not(target_arch = "wasm32"))]
    pub fn selected_layout(&self) -> Option<&[u8]> {
        self.projection.package.layout.as_deref()
    }

    pub fn main_id(&self) -> u64 {
        self.files[&self.graph.main].id
    }

    #[cfg(not(target_arch = "wasm32"))]
    pub fn parts(&self) -> impl Iterator<Item = (&str, u64, &[u8])> {
        self.files
            .iter()
            .map(|(path, entry)| (path.as_str(), entry.id, entry.bytes.as_slice()))
    }

    #[cfg(not(target_arch = "wasm32"))]
    pub fn relationships(&self) -> impl Iterator<Item = (&str, &str, &str, &str)> {
        self.graph.links.iter().flat_map(|(owner, links)| {
            links.iter().map(move |(id, link)| {
                (
                    owner.as_str(),
                    id.as_str(),
                    link.kind.as_str(),
                    link.path.as_str(),
                )
            })
        })
    }
}

pub fn load(bytes: &[u8]) -> Result<Document, LoadError> {
    let at = |stage| move |error| LoadError { stage, error };
    let files = unpack_with(bytes, EXPANDED).map_err(at(Stage::Zip))?;
    let graph = relationships::parse(&files).map_err(at(Stage::Opc))?;
    let mut stage = Stage::Structure;
    let projection = document::validate(&files, &graph, &mut stage).map_err(at(stage))?;
    Ok(Document {
        files,
        graph,
        projection,
    })
}
