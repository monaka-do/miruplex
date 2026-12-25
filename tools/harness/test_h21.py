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


class FidelityPolicy(unittest.TestCase):
    def test_registration(self):
        self.assertIn('fidelity',h21.POLICIES)

    def test_geometry_and_missing(self):
        from harness.h21_fidelity import item
        shape = dict(id=2, edgeDrift=3, shadow=[[3,10,0]])
        ref = dict(shadow=[[]])
        item(shape,ref,2)
        for delta in (dict(id=3),dict(edgeDrift=4),dict(edgeDrift=float('nan')),
                      dict(shadow=[]),dict(shadow=[[4,0,0]]),dict(shadow=[[0,-11,0]])):
            with self.assertRaises(ValueError):
                item(dict(shape,**delta),ref,2)

    def test_width_is_informative(self):
        from harness.h21_fidelity import item
        text = dict(id=3,centerDrift=10,widthDelta=[120])
        ref = dict(lines=[dict(em=16)])
        item(text,ref,3)
        for delta in (dict(centerDrift=11),dict(widthDelta=[]),dict(widthDelta=[float('inf')])):
            with self.assertRaises(ValueError):
                item(dict(text,**delta),ref,3)

    def test_separate_from_office(self):
        self.assertFalse(h21.FILES['office'] & h21.FILES['fidelity'])
        self.assertIn('web/rebuild/view.ts', h21.FILES['fidelity'])

    def test_archive_integrity(self):
        from harness.h21_fidelity import check, PDF, INPUT
        pages = [dict(items=[{}]) for _ in range(4)]
        png = hashlib.sha256(b'test').hexdigest()
        row = dict(items=[{}], pixelCounts=[1], mobile=[dict(id=2,edgeDrift=0,shadow=[])],png=png)
        screens = {f'{visit}-{n}':copy.deepcopy(row) for n in range(1,5) for visit in ['initial','repeat']}
        data = dict(input=INPUT,mobilePDF=PDF,strict='package:invalid',viewport=[1200,800],dpr=1,
                    wasm='1'*64,screens=screens)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in list(screens)+['restored-'+str(n) for n in range(1,5)]:
                (folder/(name+'.png')).write_bytes(b'test')
            def run(candidate):
                (folder/'report.json').write_text(json.dumps(candidate))
                return check(folder,pages,data['wasm'])
            self.assertEqual(run(data),4)
            for field in ('input','mobilePDF','strict','viewport','wasm','dpr'):
                with self.assertRaises(ValueError):
                    run(dict(data,**{field:None}))
            for field,value in [('pixelCounts',[0]),('items',[]),('png','stale'),('mobile',[])]:
                bad = copy.deepcopy(data)
                bad['screens']['initial-1'][field] = value
                with self.assertRaises(ValueError):
                    run(bad)

class OrderPin(unittest.TestCase):
    def test_a21_pinned_versions(self):
        from harness.h21_office import office, ORDER
        root = Path(__file__).resolve().parents[2]
        data = dict(kind='office',case=ORDER,authority='A21/Order',reason='unchanged order')
        raw = (root/'tests/rebuild/a21.py').read_bytes()
        with tempfile.TemporaryDirectory() as tmp, patch('subprocess.run'), \
                patch('subprocess.check_output',return_value=b'[[],[]]'):
            folder = Path(tmp)
            path = folder/'tests/rebuild/a21.py'
            path.parent.mkdir(parents=True)
            with patch('harness.h21_office.registry',return_value={}):
                current = b"result = compatible(doc)\n        self.assertEqual((result['load'], result['stage'], result['status'], result['pages']),\n                         ('compatible', 'Layout', 'unsupported', []))"
                placed = b"result = compatible(doc)\n        self.assertEqual((result['load'], result['status']), ('compatible', 'compatible'))\n        self.assertEqual([len(p['items']) for p in result['pages']], [3, 13, 6, 24, 17, 2])\n        self.assertEqual(sum('chart' in i for i in result['pages'][2]['items']), 2)"
                self.assertEqual(raw.count(placed), 1)
                layout = raw.replace(placed, current)
                previous = layout.replace(current, b'self.assertEqual(stop(compatible(doc)), (29,1217))')
                variants = [previous.replace(b'(29,1217)', f'({part},{offset})'.encode())
                            for part, offset in ((21,1467),(21,2476),(21,2533),(21,8429),(29,1217))]
                for variant in [*variants, layout, raw]:
                    path.write_bytes(variant)
                    with self.assertRaisesRegex(ValueError,'strict'):
                        office(folder,data,[])
                    path.write_bytes(variant.replace(b'P-NOTES-ORDER-01',b'P-NOTES-ORDER-02'))
                    with self.assertRaisesRegex(ValueError,'approval scope'):
                        office(folder,data,[])
