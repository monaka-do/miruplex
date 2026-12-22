"""V1: keep raw captures out of tracked records."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from evidence_record import inventory


class EvidenceRecord(unittest.TestCase):
    def test_every_output_has_digest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            raw = root/'target/run'
            (raw/'nested').mkdir(parents=True)
            (raw/'nested/page.png').write_bytes(b'capture')
            (raw/'run.json').write_bytes(b'{}')
            self.assertEqual(inventory(root, raw), {
                'nested/page.png': hashlib.sha256(b'capture').hexdigest(),
                'run.json': hashlib.sha256(b'{}').hexdigest(),
            })
            with self.assertRaises(ValueError):
                inventory(root, root)
            (raw/'external').symlink_to(root)
            with self.assertRaises(ValueError):
                inventory(root, raw)


if __name__ == '__main__':
    unittest.main()
