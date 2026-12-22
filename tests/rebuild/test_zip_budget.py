"""A11 synthetic boundaries. Run after building the native office example."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import runpy
import sys
import unittest
from zipfile import ZIP_DEFLATED, ZipFile
from section_limits import pack

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
from bench_zip import generate
from load_summary import OFFICE, summarize

SAMPLES = runpy.run_path(str(ROOT/'tests/fixtures/rc0/truth.py'))['inputs']
SLIDES = SAMPLES['examples/meeting.pptx']


def observe(data):
    return summarize([data])['documents'][0]


def bulk(count, width, total):
    q, r = divmod(total, count)
    return pack({f'p{i}.xml'.rjust(width, 'z'): b' ' * (q + int(i < r))
                 for i in range(count)}, ZIP_DEFLATED)


class ZipBudgetTests(unittest.TestCase):
    def test_legacy_archive(self):
        # CT-231 still applies to archive::load. Crossing into OPC does
        # not imply that these deliberately incomplete packages are valid.
        for n, stage in [(48, 'OPC'), (49, 'ZIP')]:
            data = bulk(n, 12, n)
            result = json.loads(subprocess.check_output([OFFICE.with_name('load')], input=data))
            self.assertEqual(result['stage'], stage)
            if n == 49:
                self.assertEqual(result['status'], 'limit')

    def test_real_layout_pairs(self):
        for n in [48, 50, 128, 234]:
            with self.subTest(n=n):
                self.assertEqual(observe(generate(SLIDES, n, 'layouts'))['reason'], 'strict')

    def test_ceiling(self):
        self.assertEqual(observe(bulk(512, 12, 512))['stage'], 'Opc')
        self.assertEqual(observe(bulk(513, 12, 513))['rule'], 'entry-count')

    def test_archive_cost(self):
        # Same count and payload. Only name storage changes. Neither archive
        # supplies a manifest, so successful admission must proceed to OPC.
        self.assertEqual(observe(bulk(400, 12, 24 << 20))['stage'], 'Opc')
        self.assertEqual(observe(bulk(400, 192, 24 << 20))['rule'], 'archive-cost')
        exact = (25 << 20) - 400 * (2048 + 192 * 8)
        self.assertEqual(observe(bulk(400, 192, exact))['stage'], 'Opc')
        self.assertEqual(observe(bulk(400, 192, exact + 1))['rule'], 'archive-cost')

    def test_relationship_bytes(self):
        with ZipFile(BytesIO(generate(SLIDES, 128, 'layouts'))) as archive:
            parts = {n: archive.read(n) for n in archive.namelist()}
        rels = [n for n in parts if n.endswith('.rels')]
        left = 24 * 65536 - sum(len(parts[n]) for n in rels)
        for path in rels:
            k = min(left, 65536 - len(parts[path]))
            parts[path] += b' ' * k
            left -= k
        self.assertEqual(left, 0)
        self.assertEqual(observe(pack(parts, ZIP_DEFLATED))['reason'], 'strict')
        parts[next(n for n in rels if len(parts[n]) < 65536)] += b' '
        self.assertEqual(observe(pack(parts, ZIP_DEFLATED))['rule'], 'relationship-bytes')

    def test_graph_cost(self):
        self.assertEqual(observe(generate(SLIDES, 128, 'links'))['rule'], 'relationship-edges')


if __name__ == '__main__':
    unittest.main()
