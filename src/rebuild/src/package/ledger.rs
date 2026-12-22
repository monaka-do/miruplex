//! One owner per read. No refunds while the read is alive. Accounting
//! units are admission costs, not measurements of the allocator's heap.
pub(super) struct Ledger {
    cap: u64,
    pub(super) used: u64,
    pub(super) closed: bool,
}

impl Ledger {
    pub(super) fn new(cap: u64) -> Self {
        Self {
            cap,
            used: 0,
            closed: false,
        }
    }

    pub(super) fn charge(&mut self, base: u64, name: u64, rate: u64, size: u64) -> bool {
        if self.closed {
            return false;
        }
        let next = name
            .checked_mul(rate)
            .and_then(|v| base.checked_add(v))
            .and_then(|v| v.checked_add(size))
            .and_then(|v| self.used.checked_add(v));
        match next {
            Some(total) if total <= self.cap => {
                self.used = total;
                true
            }
            _ => false,
        }
    }

    pub(super) fn close(&mut self) -> bool {
        !std::mem::replace(&mut self.closed, true)
    }
}

impl Drop for Ledger {
    fn drop(&mut self) {
        self.close();
    }
}
