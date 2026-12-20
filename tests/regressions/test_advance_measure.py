"""CT-213. Catch false positives in the oracle while the layout defect is open."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests/rebuild'))
from advance_fidelity import assess, read, E, shadow_ok


class PositionOracle(unittest.TestCase):
    def test_word_anchor_boundary(self):
        key = 'examples/plan.docx'
        refs = read(E/'reference.json')['documents'][key]['visible']
        screens = read(E/'before/observations.json')['pages']
        proof = read(E.parent/'rich/initial/screen.json')['documents'][key]['pages']
        for uid,ref in refs.items():
            page = ref['page']
            row = screens['examples-plan.docx-'+str(page)]['elements'][uid]
            i = row['order']
            entry = proof[page-1]['elements'][i]
            def grade():
                return assess(uid,ref,row,entry,i,None)
            self.assertEqual('横位置' in grade()['visual'],ref['align']!='center')
            line = row['lines'][0]
            line['compressed'] = False
            anchor = {'left':120+ref['firstLine'],'right':696,'center':408}[ref['align']]
            for offset,passes in [(0,True),(-1,True),(1,True),(1.01,False),(-1.01,False)]:
                line['xy'][0] = anchor+offset
                self.assertEqual(grade()['V'],passes,(uid,offset))
            line['xy'][0] = anchor
            line['ink'] = 'rgb(1, 2, 3)'
            self.assertFalse(grade()['V'])
            entry['order'] += 1
            with self.assertRaises(AssertionError):
                grade()

    def test_other_formats(self):
        refs = read(E/'reference.json')['documents']
        uid = '準備状況/E8'
        book = 'examples/tracker.xlsx'
        r = refs[book]['visible'][uid]
        row = read(E/'before/observations.json')['pages']['examples-tracker.xlsx-1']['elements'][uid]
        i = row['order']
        entry = read(E.parent/'rich/initial/screen.json')['documents'][book]['pages'][0]['elements'][i]
        for shift,passes in [(1,True),(1.1,False)]:
            row['box'][2] = entry['box'][2] = r['rect'][2]+shift
            self.assertEqual(assess(uid,r,row,entry,i,None)['S'],passes)
        shape = refs['examples/meeting.pptx']['visible']['1/shape3']
        sample = dict(wire=dict(shadow=[0,2.4147,4.1995,'000000',.35]),
                      filter='drop-shadow(rgba(0, 0, 0, 0.35) 0px 2.4147px 2.09974px)')
        self.assertTrue(shadow_ok(shape,sample))
        bad = deepcopy(sample)
        bad['wire']['shadow'][1] += .02
        self.assertFalse(shadow_ok(shape,bad))
        sample['filter'] = sample['filter'].replace('0.35','0.37')
        self.assertFalse(shadow_ok(shape,sample))
