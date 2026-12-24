import copy
import tempfile
from pathlib import Path
import hashlib
import json
from unittest.mock import patch
import unittest
from harness import h21


class StopPolicy(unittest.TestCase):
    def test_stop(self):
        old = dict(part=21, byte=1467, stage='Structure', status='unsupported')
        new = dict(old, byte=2476)
        row = dict(primary=old, issues=[old], load='rejected', warnings=['a'],
                   fatal=False, truncated=False)
        before = {str(i): {} for i in range(11)}
        before[h21.PIN] = row
        measured = dict(before, **{h21.PIN: dict(row, primary=new, issues=[new])})
        self.assertTrue(h21.move(before, measured, new))
        for key, value in [('warnings', []), ('load', 'strict'), ('truncated', True),
                           ('fatal', True), ('issues', []), ('other', 0), ('next', 2477), ('tag', 1467)]:
            bad = copy.deepcopy(measured)
            claim = new
            if key == 'other':
                bad['1']['load'] = 'rejected'
            elif key in ('next', 'tag'):
                claim = dict(new, byte=value)
            else:
                bad[h21.PIN][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                h21.move(before, bad, claim)

    def test_independent_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = h21.PREFIX+'case.json'
            path = root/name
            path.parent.mkdir(parents=True)
            path.write_text('{"kind":"stop"}')
            row = dict(task=dict(id='case', files=[name]), baseline={}, stage='done',
                       reviewer='qa', dev='dev', executed=['rebuild'], inputs='candidate',
                       submitted={name: hashlib.sha256(path.read_bytes()).hexdigest()})
            with self.assertRaises(ValueError):
                h21.request(root, row, [name,'tools/work.py'])
            with self.assertRaises(ValueError):
                h21.publish(root,row,'dev','self')
            with patch('subprocess.check_output',return_value=b''), patch('subprocess.run'):
                h21.publish(root,row,'qa','passed')
                self.assertEqual(json.loads(path.read_text())['review']['inputs'],'candidate')
                with self.assertRaises(ValueError):
                    h21.publish(root,row,'qa','stale')
