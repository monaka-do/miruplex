"""Self-tests use local synthetic inputs. They are not credited as engine tests."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import subprocess
import sys
import unittest
from harness import semantics as audit


class EvidenceTest(unittest.TestCase):
    def test_no_credit_for_missing_or_incomplete_test(self):
        rows = dict(W01={'test':'rust:case,tests/ooxml/meaning.py:197'},W02={'test':'-'})
        with self.assertRaises(ValueError):
            audit.measure(rows,{'rust:case','tests/ooxml/meaning.py:196'})
        self.assertEqual(audit.measure(rows,{'rust:case','tests/ooxml/meaning.py:197'}),['W01'])

    def test_not_just_any_assertion_or_any_suite(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'checks.log').write_text('test ooxml::parts::tests::wrong ... ok\n')
            with self.assertRaises(ValueError):
                audit.executed(root)
            (root/'checks.log').write_text('+ python tools/prototype_checks.py\n'
                'test ooxml::parts::tests::right ... ok\ntest ooxml::job::tests::wrong ... ignored\n'
                'test ooxml::parts::tests::dup ... ok\ntest ooxml::scene::tests::dup ... ok\nOOXML executed\n')
            self.assertEqual(audit.executed(root),{'rust:right'})

    def test_stale_review(self):
        before=dict(inputs={'reader':'sha1'},rules={'W01':'old'})
        for now in (dict(before,inputs={'reader':'sha2'}),dict(before,rules={}),
                    dict(before,rules={'W01':'other'}),dict(before,rules={'W01':'old','P02':'new'})):
            with self.assertRaises(ValueError):
                audit.check_snapshot(now,before)

    def test_executed_branch_only(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'sitecustomize.py').write_text(audit.MONITOR)
            path = root/'tests/ooxml/example.py'
            path.parent.mkdir(parents=True)
            path.write_text("x = False\nif x:\n    assert False\nassert not x\n")
            subprocess.run([sys.executable,str(path)],check=True,cwd=root,env=dict(os.environ,PYTHONPATH=temp))
            hits = [s for f in root.glob('*.hits') for s in json.loads(f.read_text())]
            self.assertIn('tests/ooxml/example.py:4',hits)
            self.assertNotIn('tests/ooxml/example.py:3',hits)

    def test_counterexample_is_not_success(self):
        records = {'slide':{'kind':3,'items':[1]},'CT-176':{'kind':3,'items':['dedicated']}}
        with self.assertRaisesRegex(ValueError,'CT-176'):
            audit.validate_probes(records,{})
        records['CT-176']={'error':'broken'}
        with self.assertRaisesRegex(ValueError,'CT-176'):
            audit.validate_probes(records,{'P39':dict(note='CT-176',impl='full',axis='V')})

    def test_incomplete_or_wrong_browser_observation(self):
        from unittest.mock import patch
        import copy
        red = json.loads((audit.ROOT/'tests/fixtures/semantic-fix/red/result.json').read_text())
        fail = set('over hidden duplicate unmatched invisible opacity wrong-slide wrong-layout wrong-master wrong-theme'.split())
        run = {}
        for key,record in red['runs']['390'].items():
            bad = key.split('-',2)[2] in fail
            run[key]=dict(source=record['source'],ok=not bad,error='unsupported' if bad else None)
            if not bad:
                run[key]['observed']=audit.expected_output(key)
        with patch.object(Path,'iterdir',return_value=[]):
            def check(data):
                audit.validate_matrix(dict(assets={},runs={'390':data,'1100':data}))
            check(run)
            for name in ['pptx-strict-normal','docx-trans-expand','xlsx-strict-omitted']:
                for k,v in [('observed',['incorrect']),('source','old'),('ok',False)]:
                    bad=copy.deepcopy(run)
                    bad[name][k]=v
                    with self.assertRaises(ValueError):
                        check(bad)
            run.pop('pptx-strict-duplicate')
            with self.assertRaises(ValueError):
                check(run)

    def test_no_blanket_claim(self):
        rows = audit.read_rows()
        with self.assertRaises(ValueError):
            audit.claim(rows,{'W44','P60','X53'},['W44','P60','X53'])
        with self.assertRaises(ValueError):
            audit.claim(rows,set(),['C01'])
        with self.assertRaises(ValueError):
            audit.claim(rows,set(),[])
        audit.claim(rows,{'C01'},['C01'])

    def test_count_shared_once(self):
        rows = audit.read_rows()
        totals = audit.summary(rows,set())
        self.assertEqual(totals['all']['all']['total'],len(rows))
        self.assertEqual(totals['all']['meaning']['total']+totals['all']['S']['total'],len(rows))
        self.assertEqual(totals['all']['meaning']['verified'],0)

    def test_catalog(self):
        self.assertIn('W42',audit.read_rows())


if __name__=='__main__':
    unittest.main()
