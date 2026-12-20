//! Prototype only. The independent preview ABI requires ooxml-prototype.
mod numbering;
mod parts;
#[cfg(feature = "ooxml-prototype")]
mod preview;
pub use parts::{Conformance, Document, Error, Format, Part, Result, Target};

mod mce;
pub use mce::{walk, Attr, Event, Name};

pub mod schema;
mod stream;

mod job;
pub use job::{Lane, ReadJob, Step, Ticket};

#[cfg(test)]
mod trial;

pub mod excel;
pub mod slides;
pub mod word;

pub mod scene;
pub mod values;
pub mod visibility;
