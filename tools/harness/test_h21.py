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


class OfficePolicy(unittest.TestCase):
    def test_axes(self):
        self.assertEqual(set(h21.AXES), {'iso','office','fidelity','observation','safety'})
        self.assertIn('office', h21.POLICIES)

    def test_office_scope(self):
        from harness.h21_office import registry, match, office
        root = Path(__file__).resolve().parents[2]
        reg = registry(root)
        k = 'pptx/office/defaultSize'
        r = dict(reg[k], result='pass', observed='960x720px')
        match(reg,k,'2.1.1110',r)
        for field,value in [('axis','iso'), ('inputs',[]), ('path','word'), ('rule','size'),
                            ('subject','other'), ('expected','x'), ('observed','x'), ('result','gap')]:
            with self.assertRaises(ValueError):
                match(reg,k,'2.1.1110',dict(r,**{field:value}))
        for authority in ['guess','LibreOffice','MS-OI29500/2.1.1108','A21/Order']:
            with self.assertRaises(ValueError):
                office(root,dict(kind='office',case=k,authority=authority,reason='x'),[])

    def test_order_cannot_skip_strict(self):
        from harness.h21_office import office, ORDER
        root = Path(__file__).resolve().parents[2]
        data = dict(kind='office',case=ORDER,authority='A21/Order',reason='same conditions')
        with self.assertRaisesRegex(ValueError,'rotation'):
            office(root,data,['deck/rotation.rs'])
        with patch('subprocess.run'), patch('subprocess.check_output',return_value=b'[[],[]]'):
            with self.assertRaisesRegex(ValueError,'strict'):
                office(root,data,[])
