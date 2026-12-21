"""Mutations for the release gate itself. Only synthetic evidence."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rebuild'))
import check_candidate as gate


class GateTest(unittest.TestCase):
    def test_browser_font_identity(self):
        from candidate_browser import browser_font

        def probe(fonts):
            session = Mock()
            session.send.return_value = dict(root=dict(nodeId=1), nodeId=2, fonts=fonts)
            return browser_font(Mock(), session)

        # Chromium 138 on CI (run 50717866676) decorates the family name.
        regular = dict(familyName='Liberation Sans', postScriptName='LiberationSans',
                       isCustomFont=False, glyphCount=9)
        decorated = dict(regular, familyName='Liberation Sans (Fontations)')
        for font in (regular, decorated):
            self.assertEqual(probe([font]), font)
        for fonts in ([], [regular, decorated], [dict(regular, familyName='Arial')],
                      [dict(regular, familyName='Liberation Sans (other)')],
                      [dict(regular, postScriptName='LiberationSans-Bold')],
                      [dict(decorated, postScriptName='ArialMT')],
                      [dict(decorated, isCustomFont=True)], [dict(regular, glyphCount=0)],
                      [{k:v for k,v in regular.items() if k != 'postScriptName'}]):
            with self.subTest(fonts=fonts), self.assertRaises(AssertionError):
                probe(fonts)

    def test_measurement_platforms(self):
        from advance_fidelity import comparable
        local = dict(browser='156.0.8078.79',font={'familyName':'A'})
        runner = dict(browser='138.0.7204.23',font={'familyName':'B'})
        unknown = dict(browser='0.0',font={})
        self.assertTrue(comparable(local, local, False))
        self.assertTrue(comparable(runner, runner, True))
        self.assertFalse(comparable(local, runner, True))
        for old,new,ci in [(runner,local,False),(local,runner,False),(local,local,True),
                           (unknown,runner,True),(local,unknown,True),(local,unknown,False),
                           (local,dict(local,font={}),False),(runner,dict(runner,font={}),True)]:
            with self.assertRaises(AssertionError):
                comparable(old,new,ci)

    def test_artifact_chain_and_missing_group(self):
        site = {'wasm.wasm':'build'}
        groups = {'vertical':dict(total=34,displayed=18,responses=1),
                  'inheritance':dict(total=70,displayed=44,responses=1)}
        report = dict(wasm='build',groups=groups)
        gate.check_output('build',site,report)
        for build, assets, result in [
            ('old',site,report), ('build',{'wasm.wasm':'old'},report),
            ('build',site,dict(report,wasm='old'))]:
            with self.assertRaises(AssertionError):
                gate.check_output(build,assets,result)
        for key in ['total','displayed','responses']:
            with patch.dict(groups['inheritance'],{key:0}),self.assertRaises(AssertionError):
                gate.check_output('build',site,report)

    def test_xsd_missing_or_altered(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                gate.check_xsd(Path(d))
            first=next(iter(json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text())))
            file=Path(d)/first
            file.parent.mkdir()
            file.write_text('wrong')
            with self.assertRaises(AssertionError):
                gate.check_xsd(Path(d))

    def test_pinned_expectations(self):
        gate.validate_pins()
        with TemporaryDirectory() as d:
            pin=Path(d)/'pins.json'
            data=json.loads(gate.PIN.read_text())
            data['evidence/rc0/controls.json']='0'*64
            pin.write_text(json.dumps(data))
            with patch.object(gate,'PIN',pin), self.assertRaises(AssertionError):
                gate.validate_pins()

    def test_screen_identity(self):
        command=dict(order=0,text='item',fill=None,bounds=[1,2,3,4],clip=[1,2,3,4])
        row=dict(order=0,text='item',fill='none',box=[1,2,3,4],frame=[1,2,3,4])
        src={k:dict(sha256=k,drawing='ok',commands=[command]) for k in 'ab'}
        dst={k:dict(sha256=k,observed=dict(rows=[row])) for k in 'ab'}
        gate.correlate(src,dst)
        with self.assertRaises(AssertionError):
            gate.correlate(src,dict(a=dst['b'],b=dst['a']))
        row['box'][0]+=1
        with self.assertRaises(AssertionError):
            gate.correlate(src,dst)

    def test_clean_fixture_build(self):
        # The checkout does not contain a previous site or target/rc0.
        with TemporaryDirectory() as folder:
            root = Path(folder)
            site = root/'target/rebuild-next/site'
            proof = root/'result.json'
            xsd = root/'xsd'
            browser = root/'target/rebuild-next/candidate-browser.json'
            def launch(*cmd, capture=False):
                if cmd[0]=='sh':
                    site.mkdir(parents=True)
                    for asset in ['view.js','worker.js','wasm.wasm','index.html']:
                        (site/asset).write_text('new')
                    output=root/'build/wasm32-unknown-unknown/release/examples/wasm.wasm'
                    output.parent.mkdir(parents=True)
                    output.write_text('new')
                if 'controls.py' in str(cmd) or 'truth.py' in str(cmd):
                    self.assertTrue((root/'target/rc0').is_dir())
                    self.assertEqual((site/'wasm.wasm').read_text(), 'new')
                    return (gate.RC/(Path(cmd[2]).stem+'.json')).read_bytes()
                if 'candidate_browser.py' in str(cmd):
                    raise StopIteration('reached browser')
            (root/'target').mkdir()
            from contextlib import ExitStack
            with ExitStack() as ctx:
                for name,val in dict(ROOT=root,SITE=site,CARGO=root/'build',
                        validate_pins=lambda: None,schemas=lambda w:xsd,
                        native=lambda *args: None,invoke=launch).items():
                    ctx.enter_context(patch.object(gate,name,val))
                with self.assertRaisesRegex(StopIteration,'reached browser'):
                    gate.verify_candidate(proof,root)
                self.assertFalse(proof.exists())
                self.assertFalse(browser.exists())

    def test_document_and_element_sets(self):
        truth=json.loads((ROOT/'evidence/rc0/truth.json').read_text())
        self.assertEqual(len({r['sha256'] for r in truth}),10)
        self.assertEqual(len(truth),10)
        self.assertEqual(sum(r['load']=='strict' for r in truth),8)
        self.assertEqual(sum(r['load']=='reject' for r in truth),2)
        self.assertEqual(sum(len(r['visible']) for r in truth),577)
        for item in truth:
            self.assertEqual(item['N'],len(item['visible']))


if __name__=='__main__':
    unittest.main()
