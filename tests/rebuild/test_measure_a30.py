"""A30 diagnostic reservations. Synthetic, not an alternative reader."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
from a30 import Budget, Image, MIB, step


class Reservations(unittest.TestCase):
    def test_smallest_next_row(self):
        # CT-364: one row over the old 512-wide RGBA projection.
        for height in (255,256,257):
            for cap in (MIB//2,4*MIB):
                b = Budget(cap,16*MIB)
                ok = b.reserve(Image(8192,512,height), 'rgba')
                self.assertEqual(ok, 512*height*4<=cap)
                self.assertEqual(b.sent,512*height*4 if ok else 0)

    def test_independent_transfer(self):
        # A28-23 fixed 960x540 display. Code size and surface size differ.
        bg = Image(93536, 960, 540)
        old = Budget(MIB//2, 16*MIB)
        self.assertFalse(old.reserve(bg, 'rgba'))
        self.assertEqual(old.reason, 'transfer')
        self.assertEqual(old.live, 0)
        trial = Budget(2*MIB, 16*MIB)
        self.assertTrue(trial.reserve(bg, 'rgba'))
        self.assertEqual(trial.sent, 2073600)
        self.assertEqual(trial.retained, 2*2073600)
        self.assertTrue(trial.finish_screen())
        self.assertEqual((trial.sent, trial.live, trial.retained), (0, 0, 0))

    def test_no_input_bypass(self):
        for img in [Image(93536,1920,1080), Image(66194,1600,1200),
                    Image(524289,1,1),Image(1,4097,1),Image(1,0,1)]:
            b = Budget(8*MIB, 32*MIB)
            self.assertFalse(b.reserve(img, 'rgba'))
            self.assertTrue(b.closed)
            self.assertFalse(b.finish_screen())
            self.assertEqual(b.completed, 0)

    def test_reuse(self):
        img = Image(131072,512,512)
        for count in (4,5):
            b = Budget(4*MIB,16*MIB)
            for _ in range(count):
                b.reserve(img, 'rgba')
            self.assertEqual(b.finish_screen(),count == 4)
            self.assertEqual(b.pixels,MIB)
            self.assertEqual(b.live,0)
        b = Budget(MIB,16*MIB)
        for _ in range(32):
            self.assertTrue(b.reserve(Image(1,1,1), 'rgba'))
        self.assertFalse(b.reserve(Image(1,1,1), 'rgba'))
        self.assertEqual(b.reason,'placements')

    def test_live_and_document(self):
        b = Budget(4*MIB, 12*MIB)
        for _ in range(4):
            self.assertTrue(b.reserve(Image(1,1024,1024),'rgba'))
            self.assertTrue(b.finish_screen())
        self.assertFalse(b.reserve(Image(1,1,1),'rgba'))
        self.assertEqual((b.reason,b.completed,b.pixels),('document',4,4*MIB))
        # Previous transfers and canvases stay charged across placements.
        b = Budget(2*MIB, 3*MIB)
        self.assertTrue(b.reserve(Image(1,512,512),'rgba'))
        self.assertFalse(b.reserve(Image(1,512,512),'rgba'))
        self.assertEqual((b.reason,b.live,b.retained),('live',0,0))

    def test_png_reservation(self):
        img = Image(1,100,100)
        b = Budget(1024,2*MIB)
        self.assertFalse(b.reserve(img, 'png'))  # Unknown encoder bound.
        b = Budget(1024,2*MIB)
        self.assertTrue(b.reserve(img,'png',1024))
        self.assertFalse(b.reserve(img,'png',1))
        self.assertFalse(b.finish_screen())
        self.assertEqual(b.completed,0)

    def test_late_disposal(self):
        from a30 import Pool
        p = Pool(256*MIB)
        old = p.acquire(32*MIB)
        first = p.acquire(137*MIB)
        self.assertIsNone(p.acquire(122*MIB))
        self.assertTrue(p.disposed(first))
        second = p.acquire(137*MIB)
        self.assertNotEqual(first,second)
        self.assertFalse(p.disposed(first))
        self.assertFalse(p.disposed(True))
        self.assertIsNone(p.acquire(88*MIB))
        self.assertEqual(p.used,169*MIB)
        self.assertTrue(p.disposed(second))
        self.assertTrue(p.disposed(old))
        self.assertEqual(p.used,0)

    def test_uint64(self):
        cap = 2**64-1
        caps = (cap,)*3
        full = step(caps,(0,0,0,0),(0,*caps))
        self.assertEqual(full,(*caps,0))
        self.assertEqual(step(caps,full,(0,0,1,0)),(0,0,cap,1))
        for i in range(4):
            self.assertEqual(step(caps,(0,0,cap,1),(i,1,1,1)),(0,0,cap,1))

    def test_cancel(self):
        b = Budget(MIB,2*MIB)
        self.assertTrue(b.reserve(Image(1,64,64),'rgba'))
        b.abort('cancel')
        self.assertEqual(b.live,0)
        self.assertFalse(b.reserve(Image(1,1,1),'rgba'))
        self.assertEqual(b.reason,'cancel')
        self.assertEqual(b.completed,0)

    def test_boundaries(self):
        for cap in [MIB//2,MIB,2*MIB,4*MIB,8*MIB]:
            for i in range(3):
                for delta in (-1,0,1):
                    inc = [0,0,0]
                    inc[i] = cap+delta
                    s = step((cap,)*3,(0,)*4,(0,*inc))
                    self.assertEqual(s,(*inc,0) if delta<=0 else (0,0,0,1))
        for v in (-1,0.1,True,2**64):
            with self.assertRaises(ValueError):
                step((4,4,4),(0,)*4,(0,v,1,1))


if __name__ == '__main__':
    unittest.main()
