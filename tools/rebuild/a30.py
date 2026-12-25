"""A30 isolated image reservations. No decoding, files or product entry points."""
from dataclasses import dataclass

MIB = 1 << 20
MAX = (1 << 64) - 1


def _natural(row, length):
    if len(row) != length or any(type(x) is not int or not 0 <= x <= MAX for x in row):
        raise ValueError('invalid ledger input')


def step(caps, state, event):
    """Reserve, retire scratch, release screen or abort; preflight before add."""
    _natural(caps, 3)
    _natural(state, 4)
    _natural(event, 4)
    sent, live, pixels, closed = state
    op, tx, memory, work = event
    if (op > 3 or closed > 1 or (closed and (sent or live))
            or any(v > c for v,c in zip(state[:3],caps))):
        raise ValueError('invalid operation or state')
    stop = (0,0,pixels,1)
    if closed or op == 3:
        return stop
    if op == 2:
        return (0,0,pixels,0)
    if op == 1:
        return (sent,0,pixels,0)
    if any(v > cap - used for v,cap,used in zip(event[1:],caps,state[:3])):
        return stop
    return (sent+tx,live+memory,pixels+work,0)


@dataclass(frozen=True)
class Image:
    encoded: int
    width: int
    height: int


class Budget:
    """One synchronous document trial, binary transfer. Caps never grow with input.

    The original encoded input has a separate fixed pool. Extra live bytes
    reserve decoded RGBA, optional encoding scratch, payload and display.
    Every placement costs work even when the same source is reused.
    """
    def __init__(self, transfer, live):
        self.caps = (transfer,live,4*MIB)
        _natural(self.caps,3)
        self.state = (0,0,0,0)
        self.reason = None
        self.count = self.encoded = self.area = self.completed = self.peak = 0

    sent = property(lambda b: b.state[0])
    live = property(lambda b: b.state[1])
    retained = property(lambda b: b.live)
    pixels = property(lambda b: b.state[2])
    closed = property(lambda b: bool(b.state[3]))

    def abort(self, reason):
        if not self.closed:
            self.reason = reason
            self.state = step(self.caps,self.state,(3,0,0,0))
            self.count = self.encoded = self.area = 0
        return False

    def reserve(self, img, codec, png_bound=None):
        if self.closed:
            return False
        if not isinstance(img,Image):
            return self.abort('header')
        w,h,n = img.width,img.height,img.encoded
        if any(type(v) is not int or not 1 <= v <= 4096 for v in (w,h)):
            return self.abort('edge')
        if self.count >= 32:
            return self.abort('placements')
        if type(n) is not int or not 1 <= n <= MIB//2 - self.encoded:
            return self.abort('source')
        px = w*h
        if px > MIB-self.area:
            return self.abort('area')
        plane = 4*px
        if codec == 'rgba':
            tx, scratch = plane,plane
        elif codec == 'png' and type(png_bound) is int and 0 < png_bound <= MAX:
            # Trusted external preallocation bound only. A Blob's observed
            # length cannot be used to authorize the encoding that produced it.
            tx, scratch = png_bound,2*plane
        else:
            return self.abort('unknown-bound')
        retained = self.live + tx + plane
        extra = tx + plane + scratch
        for need,used,cap,label in zip((tx,extra,px),self.state[:3],self.caps,
                                       ('transfer','live','document')):
            if need > cap-used:
                return self.abort(label)
        reserved = step(self.caps,self.state,(0,tx,extra,px))
        self.peak = max(self.peak,reserved[1])
        # Atomic bookkeeping transition. No allocation or callback between
        # retiring scratch and carrying forward all remaining live surfaces.
        clear = step(self.caps,reserved,(1,0,0,0))
        self.state = step(self.caps,clear,(0,0,retained,0))
        self.count += 1
        self.encoded += n
        self.area += px
        return True

    def finish_screen(self):
        if self.closed or not self.count:
            return False
        self.completed += 1
        self.count = self.encoded = self.area = 0
        self.state = step(self.caps,self.state,(2,0,0,0))
        return True


class Pool:
    """One coordinator. Exclusive live-byte leases, old display included.

    An id is never recycled. Release only after disposal acknowledgement;
    a cancellation request alone does not release a lease.
    """
    def __init__(self, capacity):
        _natural((capacity,),1)
        self.capacity = capacity
        self._serial = 0
        self._active = {}

    @property
    def used(self):
        return sum(self._active.values())

    def acquire(self, size):
        _natural((size,),1)
        if not size or size > self.capacity-self.used or self._serial == MAX:
            return None
        self._serial += 1
        self._active[self._serial] = size
        return self._serial

    def disposed(self, token):
        return type(token) is int and self._active.pop(token,None) is not None
