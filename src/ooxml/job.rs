//! One cooperative slot. The reservation covers the candidate part buffer;
//! decoder state and the fixed scratch buffers are separate from that quota.
use super::{Document, Error, Part, Result};
use flate2::{Crc, Decompress, FlushDecompress, Status};
use std::{cell::Cell, io::Read, rc::Rc};
use zip::{read::ZipFile, CompressionMethod};

const CHUNK: usize = 16 * 1024;

#[derive(Debug, Clone)]
pub struct Ticket {
    generation: u64,
    id: Rc<()>,
}

pub struct Lane {
    generation: Cell<u64>,
    limit: usize,
    reserved: Cell<Option<usize>>,
    returns: Cell<u64>,
}

impl Lane {
    pub fn new(limit: usize) -> Self {
        Self {
            generation: Cell::new(0),
            limit,
            reserved: Cell::new(None),
            returns: Cell::new(0),
        }
    }
    pub fn invalidate(&self) -> Result<()> {
        self.generation
            .set(self.generation.get().checked_add(1).ok_or(Error::Limit)?);
        Ok(())
    }
    pub fn reserved(&self) -> Option<usize> {
        self.reserved.get()
    }
    pub fn returns(&self) -> u64 {
        self.returns.get()
    }

    pub fn start<'a>(&'a self, doc: &'a mut Document, part: &Part) -> Result<ReadJob<'a>> {
        if self.reserved.get().is_some() {
            return Err(Error::Limit);
        }
        let (file, used, total) = doc.raw_member(part)?;
        let size = usize::try_from(file.size()).map_err(|_| Error::Limit)?;
        if size > self.limit {
            return Err(Error::Limit);
        }
        let deflate = match file.compression() {
            CompressionMethod::Stored => false,
            CompressionMethod::Deflated => true,
            _ => return Err(Error::Unsupported),
        };
        self.reserved.set(Some(size));
        let mut data = Vec::new();
        if data.try_reserve_exact(size).is_err() {
            self.release();
            return Err(Error::Limit);
        }
        Ok(ReadJob {
            lane: self,
            ticket: Ticket {
                generation: self.generation.get(),
                id: Rc::new(()),
            },
            cancelled: false,
            reader: Some(Reader {
                file,
                used,
                total,
                data,
                crc: Crc::new(),
                decoder: deflate.then(|| Decompress::new(false)),
                input: vec![0; CHUNK],
                start: 0,
                end: 0,
                consumed: 0,
                ready: false,
            }),
        })
    }

    fn release(&self) {
        if self.reserved.take().is_some() {
            self.returns.set(self.returns.get() + 1);
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Step {
    Pending(usize),
    Ready,
    Cancelled,
}

pub struct ReadJob<'a> {
    lane: &'a Lane,
    ticket: Ticket,
    cancelled: bool,
    reader: Option<Reader<'a>>,
}

impl ReadJob<'_> {
    pub fn ticket(&self) -> Ticket {
        self.ticket.clone()
    }
    fn matches(&self, t: &Ticket) -> bool {
        self.reader.is_some()
            && Rc::ptr_eq(&t.id, &self.ticket.id)
            && t.generation == self.ticket.generation
    }
    fn stale(&self) -> bool {
        self.cancelled || self.ticket.generation != self.lane.generation.get()
    }

    pub fn cancel(&mut self, t: &Ticket) -> bool {
        if !self.matches(t) {
            return false;
        }
        self.cancelled = true;
        true
    }

    pub fn step(&mut self, t: &Ticket) -> Result<Step> {
        if !self.matches(t) {
            return Err(Error::Broken);
        }
        if self.stale() {
            self.finish();
            return Ok(Step::Cancelled);
        }
        let result = self.reader.as_mut().ok_or(Error::Broken)?.advance();
        if result.is_err() {
            self.finish();
        }
        result
    }

    /// Only release bytes after a final check. The caller owns the returned
    /// allocation and must account for it before accepting another candidate.
    pub fn publish(&mut self, t: &Ticket) -> Option<Vec<u8>> {
        if !self.matches(t) {
            return None;
        }
        if self.stale() {
            self.finish();
            return None;
        }
        let reader = self.reader.as_mut()?;
        if !reader.ready {
            return None;
        }
        let data = std::mem::take(&mut reader.data);
        self.finish();
        Some(data)
    }

    fn finish(&mut self) {
        if self.reader.take().is_some() {
            self.lane.release();
        }
    }
}
impl Drop for ReadJob<'_> {
    fn drop(&mut self) {
        self.finish();
    }
}

struct Reader<'a> {
    file: ZipFile<'a>,
    used: &'a mut u64,
    total: u64,
    data: Vec<u8>,
    crc: Crc,
    decoder: Option<Decompress>,
    input: Vec<u8>,
    start: usize,
    end: usize,
    consumed: u64,
    ready: bool,
}

impl Reader<'_> {
    fn advance(&mut self) -> Result<Step> {
        if self.ready {
            return Ok(Step::Ready);
        }
        if self.start == self.end {
            self.start = 0;
            self.end = self.file.read(&mut self.input).map_err(|_| Error::Broken)?;
        }
        let input = &self.input[self.start..self.end];
        let left = self
            .file
            .size()
            .checked_sub(self.data.len() as u64)
            .ok_or(Error::Broken)?;
        let cap = left
            .min(self.total.checked_sub(*self.used).ok_or(Error::Limit)?)
            .min(CHUNK as u64) as usize;
        let mut buf = [0; CHUNK];
        let (read, written, status) = if let Some(dec) = &mut self.decoder {
            let (i, o) = (dec.total_in(), dec.total_out());
            let result = dec.decompress(input, &mut buf[..cap], FlushDecompress::None);
            (
                (dec.total_in() - i) as usize,
                (dec.total_out() - o) as usize,
                result
                    .map(|s| s == Status::StreamEnd)
                    .map_err(|_| Error::Broken),
            )
        } else {
            let n = input.len().min(cap);
            buf[..n].copy_from_slice(&input[..n]);
            (
                n,
                n,
                Ok(self.consumed + n as u64 == self.file.compressed_size()),
            )
        };
        *self.used = self.used.checked_add(written as u64).ok_or(Error::Limit)?;
        self.start += read;
        self.consumed += read as u64;
        self.crc.update(&buf[..written]);
        self.data.extend_from_slice(&buf[..written]);
        if status? {
            if self.consumed != self.file.compressed_size()
                || self.data.len() as u64 != self.file.size()
                || self.crc.sum() != self.file.crc32()
            {
                return Err(Error::Broken);
            }
            self.ready = true;
            Ok(Step::Ready)
        } else if read == 0 && written == 0 {
            Err(Error::Broken)
        } else {
            Ok(Step::Pending(self.data.len()))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ooxml::{Conformance, Format, Target};
    use std::io::{Cursor, Write};
    use zip::{write::FileOptions, ZipWriter};

    const BOTH: [Conformance; 2] = [Conformance::Strict, Conformance::Transitional];
    const MIB: usize = 1 << 20;

    fn fixture(
        class: Conformance,
        method: CompressionMethod,
        payload: &[u8],
        damage: Option<usize>,
    ) -> (Document, Part) {
        let mut zip = ZipWriter::new(Cursor::new(Vec::new()));
        let ns = class.relationships();
        let main = Format::Excel;
        let rels = |kind: &str, target: &str| {
            format!("<Relationships xmlns='{}'><Relationship Id='r1' Type='{ns}/{kind}' Target='{target}'/></Relationships>",crate::opc::REL)
        };
        for (name,xml) in [
            ("[Content_Types].xml",format!("<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'><Override PartName='/book.xml' ContentType='{}'/><Default Extension='png' ContentType='image/png'/></Types>",main.mime())),
            ("_rels/.rels",rels("officeDocument","book.xml")),
            ("book.xml",format!("<workbook xmlns='{}'/>",main.namespace(class))),
            ("_rels/book.xml.rels",rels("image","payload.png")),
        ] {
            zip.start_file(name,FileOptions::default()).unwrap();
            zip.write_all(xml.as_bytes()).unwrap();
        }
        zip.start_file(
            "payload.png",
            FileOptions::default().compression_method(method),
        )
        .unwrap();
        zip.write_all(payload).unwrap();
        let mut data = zip.finish().unwrap().into_inner();
        if let Some(offset) = damage {
            let header = data.windows(4).rposition(|s| s == b"PK\x01\x02").unwrap();
            data[header + offset] ^= 1;
        }
        let mut doc = Document::open(data).unwrap();
        let root = doc.main().clone();
        let Target::Internal(part) = doc.resolve(&root, "r1", "image", "image/png").unwrap() else {
            panic!()
        };
        (doc, part)
    }

    fn complete(job: &mut ReadJob<'_>, ticket: &Ticket) -> Result<Step> {
        let mut prev = 0;
        loop {
            match job.step(ticket)? {
                Step::Pending(n) => {
                    assert!(n >= prev && n - prev <= CHUNK);
                    prev = n;
                }
                end => return Ok(end),
            }
        }
    }

    #[test]
    fn c04_cancel_three_mib_replay_eight_mib() {
        let data = vec![42; 8 * MIB];
        for class in BOTH {
            let (mut doc, part) = fixture(class, CompressionMethod::Deflated, &data, None);
            let before = doc.expanded_bytes();
            let lane = Lane::new(data.len());
            let mut job = lane.start(&mut doc, &part).unwrap();
            let old = job.ticket();
            for i in 1..=3 * MIB / CHUNK {
                assert_eq!(job.step(&old), Ok(Step::Pending(i * CHUNK)));
            }
            assert_eq!(job.publish(&old), None);
            assert!(job.cancel(&old));
            assert_eq!(lane.reserved(), Some(data.len()));
            assert_eq!(job.step(&old), Ok(Step::Cancelled));
            assert_eq!(job.publish(&old), None);
            drop(job);
            assert_eq!(lane.returns(), 1);
            assert_eq!(doc.expanded_bytes() - before, 3 * MIB as u64);
            let mut next = lane.start(&mut doc, &part).unwrap();
            let t = next.ticket();
            assert_eq!(next.step(&old), Err(Error::Broken));
            assert!(!next.cancel(&old));
            assert_eq!(complete(&mut next, &t), Ok(Step::Ready));
            assert_eq!(next.publish(&old), None);
            assert_eq!(lane.returns(), 1);
            assert_eq!(next.publish(&t).as_ref(), Some(&data));
            assert_eq!(next.publish(&t), None);
            drop(next);
            assert_eq!(doc.expanded_bytes() - before, 11 * MIB as u64);
            assert_eq!((lane.reserved(), lane.returns()), (None, 2));
        }
    }

    #[test]
    fn c04_generation_change_and_cancel_after_crc() {
        for class in BOTH {
            let (mut doc, part) = fixture(class, CompressionMethod::Deflated, b"data", None);
            let (mut other, target) = fixture(class, CompressionMethod::Stored, b"next", None);
            let lane = Lane::new(4);
            for cancel in [true, false] {
                let mut job = lane.start(&mut doc, &part).unwrap();
                let t = job.ticket();
                assert_eq!(complete(&mut job, &t), Ok(Step::Ready));
                if cancel {
                    assert!(job.cancel(&t));
                } else {
                    lane.invalidate().unwrap();
                }
                assert!(lane.start(&mut other, &target).is_err());
                assert_eq!(job.publish(&t), None);
                assert_eq!(lane.reserved(), None);
            }
            let mut job = lane.start(&mut other, &target).unwrap();
            let t = job.ticket();
            assert_eq!(complete(&mut job, &t), Ok(Step::Ready));
            assert_eq!(job.publish(&t).unwrap(), b"next");
            assert_eq!(lane.returns(), 3);
        }
    }

    #[test]
    fn c04_stored_deflated_chunk_boundaries() {
        for class in BOTH {
            for method in [CompressionMethod::Stored, CompressionMethod::Deflated] {
                for size in [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, CHUNK * 3] {
                    // Deterministic, poorly compressible bytes cross input and output boundaries.
                    let mut state = 73u32;
                    let bytes: Vec<_> = (0..size)
                        .map(|_| {
                            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                            (state >> 24) as u8
                        })
                        .collect();
                    let (mut doc, part) = fixture(class, method, &bytes, None);
                    let before = doc.expanded_bytes();
                    let lane = Lane::new(size);
                    let mut job = lane.start(&mut doc, &part).unwrap();
                    let t = job.ticket();
                    assert_eq!(complete(&mut job, &t), Ok(Step::Ready), "{method:?} {size}");
                    assert!(job.publish(&t).is_some_and(|data| data == bytes));
                    drop(job);
                    assert_eq!(doc.expanded_bytes() - before, size as u64);
                    assert_eq!((lane.reserved(), lane.returns()), (None, 1));
                }
            }
        }
    }

    #[test]
    fn c04_crc_and_size_fail_closed() {
        for class in BOTH {
            for method in [CompressionMethod::Stored, CompressionMethod::Deflated] {
                for offset in [16, 24] {
                    let (mut doc, part) = fixture(class, method, b"abcd", Some(offset));
                    let before = doc.expanded_bytes();
                    let lane = Lane::new(5);
                    let mut job = lane.start(&mut doc, &part).unwrap();
                    let t = job.ticket();
                    assert_eq!(complete(&mut job, &t), Err(Error::Broken));
                    assert_eq!(job.publish(&t), None);
                    drop(job);
                    assert_eq!(doc.expanded_bytes() - before, 4);
                    assert_eq!((lane.reserved(), lane.returns()), (None, 1));
                }
            }
        }
    }

    #[test]
    fn c04_reservation_bounds_and_drop() {
        for class in BOTH {
            let (mut doc, part) = fixture(class, CompressionMethod::Deflated, b"abcd", None);
            let before = doc.expanded_bytes();
            let small = Lane::new(3);
            assert!(matches!(small.start(&mut doc, &part), Err(Error::Limit)));
            assert_eq!(doc.expanded_bytes(), before);
            assert_eq!((small.reserved(), small.returns()), (None, 0));
            for limit in [4, 5] {
                let lane = Lane::new(limit);
                drop(lane.start(&mut doc, &part).unwrap());
                assert_eq!((lane.reserved(), lane.returns()), (None, 1));
            }
        }
    }
}
