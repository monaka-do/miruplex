"""H19. Protect identities, independently of the aggregate."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools'))
from harness import read_gate as gate


class Gate(unittest.TestCase):
    def setUp(self):
        self.policy = gate.policy(ROOT)
        self.rows = [dict(sha256=h, load='strict', display='complete', result='ok')
                     if h in self.policy.required else dict(sha256=h,load='rejected',
                     display='unmeasured',result=self.policy.protected.get(h,'structure:unsupported'))
                     for h in sorted(self.policy.inputs)]
        self.by_id = {r['sha256'][:8]:r for r in self.rows}

    def test_ceiling(self):
        self.assertIn(gate.A24,self.policy.required)
        self.assertLessEqual(self.policy.limit,15)
        self.assertEqual(len(self.policy.protected),11)
        self.assertEqual(self.policy.check(self.rows)['new'],[])

    def test_exchange(self):
        for h in self.policy.required:
            with self.subTest(h=h):
                rows=[dict(r,load='rejected',display='unmeasured',result='structure:unsupported')
                      if r['sha256']==h else dict(r,load='strict',display='complete',result='ok')
                      if r['sha256'] not in self.policy.protected else r for r in self.rows]
                with self.assertRaises(ValueError):
                    self.policy.check(rows)

    def test_protected(self):
        for h in self.policy.protected:
            with self.subTest(h=h), self.assertRaises(ValueError):
                self.policy.check([dict(r,load='strict',display='complete',result='ok')
                                   if r['sha256']==h else r for r in self.rows])

    def test_inputs(self):
        for rows in (self.rows[:-1],self.rows+[self.rows[0]],self.rows[:-1]+self.rows[:1],
                     self.rows[:-1]+[dict(self.rows[-1],sha256='0'*64)]):
            with self.assertRaises(ValueError):
                self.policy.check(rows)

    def test_display_and_worker(self):
        for change in (dict(display='partial'),dict(display='failed'),dict(load='compatible'),
                       dict(result='worker:timeout'),dict(result='structure:unsupported')):
            with self.assertRaises(ValueError):
                self.policy.check([dict(r,**change) if r['sha256']==gate.A24 else r for r in self.rows])

    def test_manual_ledger_edits(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/gate.LEDGER
            path.parent.mkdir(parents=True)
            manifest=root/"tests/fixtures/a1/summary.json"
            manifest.parent.mkdir(parents=True)
            manifest.touch()
            path.write_bytes((ROOT/gate.LEDGER).read_bytes())
            def git(*args):
                subprocess.run(['git','-c','user.name=test','-c','user.email=test@example.invalid',*args],
                               cwd=root,check=True,capture_output=True)
            git('init','-q')
            git('add',gate.LEDGER)
            git('commit','-qm','reviewed')
            gate.check_ledger(root)
            for content in (b'[]',path.read_bytes()+b' '):
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    gate.check_ledger(root)
            path.unlink()
            with self.assertRaises(ValueError):
                gate.check_ledger(root)

    def test_review(self):
        p=gate.Gate({'a','b','c'}, {'a'}, {'b':'xml:limit'})
        yes=lambda h:dict(sha256=h,load='strict',display='complete',result='ok')
        rows=[yes('a'),dict(sha256='b',load='rejected',display='unmeasured',result='xml:limit'),yes('c')]
        self.assertEqual(p.check(rows),dict(opened=2,rejected=1,limit=2,new=['c']))
        self.assertEqual(p.limit,2)
        for additions in (['a'],['b'],['c','c'],['x'],[]):
            with self.assertRaises(ValueError):
                p.advance(additions)
        next_gate=p.advance(['c'])
        self.assertEqual(next_gate.limit,1)
        with self.assertRaises(ValueError):
            next_gate.check(rows[:2]+[dict(rows[2],load='rejected',display='unmeasured',result='structure:unsupported')])

if __name__=='__main__':
    unittest.main()
