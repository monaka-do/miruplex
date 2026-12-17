#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum PreviewError {
    LimitExceeded,
    BrokenRequiredPart,
    InvalidPackage,
    UnsupportedDrawing,
    UnsupportedDocument,
    EmptyPresentation,
    InvalidSlideIndex,
    ExternalResource,
    NoDocument,
}

impl PreviewError {
    /// Stable error codes consumed by the JavaScript worker.
    pub(crate) fn code(self) -> &'static str {
        match self {
            Self::LimitExceeded => "LimitExceeded",
            Self::BrokenRequiredPart => "BrokenRequiredPart",
            Self::InvalidPackage => "InvalidPackage",
            Self::UnsupportedDrawing => "UnsupportedDrawing",
            Self::UnsupportedDocument => "UnsupportedDocument",
            Self::EmptyPresentation => "EmptyPresentation",
            Self::InvalidSlideIndex => "InvalidSlideIndex",
            Self::ExternalResource => "ExternalResource",
            Self::NoDocument => "NoDocument",
        }
    }
}
