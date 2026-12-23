"""H16 safety, selection, coverage and feedback controls."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from harness import impact as i


class Impact(unittest.TestCase):
    def test_closed_edits(self):
        for key, (path, fn) in i.functions().items():
            source = (i.BASE/path).read_text()
            self.assertIn(fn, source)
            self.assertIsNone(i.change(path, source, source + ' // other'))
        path = 'book/grid.rs'
        source = 'fn columns() {\n if hidden || first > MAX_COL {}\n ((w * 256. + 18.) * 7. / 256.).floor()\n}'
        changed = source.replace('* 7. / 256.', '* 6. / 256.')
        self.assertEqual(i.change(path, source, changed), 'width')
        for bad in (changed.replace('MAX_COL', '0'), changed.replace('hidden', 'shown'),
                    changed.replace('6. / 256.', '6. / 256. + attack()')):
            self.assertIsNone(i.change(path, source, bad))
        self.assertIsNone(i.change('guard.rs', source, changed))

    def test_union(self):
        hits = i.read_map()
        from check_tracking import load
        ledger = load('tracking/cases.yaml')
        with patch('check_tracking.load', return_value=ledger):
            for key in i.functions():
                self.assertTrue(i.plan(key, hits)['rust'])
        word = i.plan('edges', hits)
        self.assertEqual(len(word['cases']), 5)
        self.assertTrue(any('a10_merge_valid' in n for n in word['static']))
        self.assertIn('pptx/office/masterInset', i.plan('inset', hits)['linked'])
        self.assertIn('excel-simple/iso/column-width', i.plan('width', hits)['native'])
        self.assertTrue(i.plan('shadow', hits)['dynamic'])

    def test_coverage_drift(self):
        rows = i.read_map()
        i.validate(rows)
        changed = dict(rows)
        changed.pop(next(iter(changed)))
        with self.assertRaises(ValueError):
            i.validate(changed)
        changed = dict(rows)
        changed[next(iter(changed))] = ['bad']
        with self.assertRaises(ValueError):
            i.validate(changed)

    def test_stage_is_not_content(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.object(i, 'rules', return_value=i.rules()),
              patch.object(i, 'ROOT', Path(tmp)), patch.object(i, 'BASE', Path(tmp))):
            old = b"fn columns() {\n ((w * 256. + 18.) * 7. / 256.).floor()\n}"
            path = Path(tmp)/'book/grid.rs'
            path.parent.mkdir()
            path.write_bytes(old.replace(b'7.', b'8.'))
            tasks = []
            for status in (b' M ', b'M  '):
                with patch('subprocess.check_output', side_effect=[b'head',status+b'book/grid.rs\0',old]):
                    tasks.append(i.snapshot())
            self.assertIsNotNone(tasks[0])
            self.assertEqual(*tasks)

    def test_fallback_integration_feedback(self):
        import verify
        from contextlib import redirect_stdout
        from io import StringIO
        with (tempfile.TemporaryDirectory() as tmp, patch.object(i, 'STATE', Path(tmp)),
              patch.object(verify, 'ROOT', Path(tmp)), patch('sys.argv', ['verify.py', '--impact']),
              patch.dict('os.environ', GITHUB_ACTIONS='false'),
              patch.object(i, 'snapshot', return_value=('head','scale','digest')) as current,
              patch('harness.impact_runner.run', return_value=None),
              patch('subprocess.run', side_effect=subprocess.CalledProcessError(1, 'test')),
              redirect_stdout(StringIO())):
            i.remember(current())
            self.assertEqual(verify.main(), 1)
            self.assertTrue(i.blocked(current()))

    def test_ci_never_selects_or_issues_partial(self):
        import verify
        with (patch('sys.argv', ['verify.py', '--impact']),
              patch.dict('os.environ', GITHUB_ACTIONS='true'),
              patch.object(i, 'snapshot', return_value=('head', 'scale', 'stamp')),
              patch('harness.impact_runner.run') as choose,
              patch.object(verify, 'run_suites', return_value=0) as gate):
            self.assertEqual(verify.main(), 0)
            choose.assert_not_called()
            self.assertTrue(verify.ENGINE_SUITES <= gate.call_args.args[1])

    def test_partial_is_not_integration(self):
        import verify
        with (patch('sys.argv', ['verify.py', '--impact']),
              patch.dict('os.environ', GITHUB_ACTIONS='false'),
              patch.object(i, 'snapshot', return_value=('head', 'scale', 'stamp')),
              patch.object(i, 'blocked', return_value=False),
              patch('harness.impact_runner.run', return_value=0),
              patch.object(i, 'feedback') as feedback,
              patch.object(verify, 'run_suites') as gate):
            self.assertEqual(verify.main(), 0)
            feedback.assert_not_called()
            gate.assert_not_called()
            self.assertNotIn('impact', verify.SUITES)

    def test_feedback(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(i, 'STATE', Path(tmp)):
            task = ('a'*40, 'scale', 'b'*64)
            i.remember(task)
            i.feedback((task[0], 'scale', 'c'*64), 1)
            self.assertFalse(i.blocked(task))
            i.feedback(task, 1)
            self.assertTrue(i.blocked(task))
            self.assertFalse(i.blocked(('c'*40, *task[1:])))

    def test_multiple_files_and_assignment(self):
        sources = {'book/grid.rs': 'fn columns() {\n ((w * 256. + 18.) * 7. / 256.).floor()\n if pos > 4096. {}\n}',
                   'deck/effects.rs': 'fn text_frame() {\n insets[i] = value as f64 / EMU;\n}\nfn offset() {\n 0 => (dist, 0.),\n}'}
        with (tempfile.TemporaryDirectory() as tmp, patch.object(i, 'rules', return_value=i.rules()),
              patch.object(i, 'ROOT', Path(tmp))):
            office = Path(tmp)/'src/rebuild/src/package/office'
            with patch.object(i, 'BASE', office):
                def git(*args):
                    subprocess.run(['git', *args], cwd=tmp, check=True)
                git('init', '-q')
                for name in sources:
                    (office/name).parent.mkdir(parents=True)
                    (office/name).write_text(sources[name])
                git('add', '.')
                git('-c','user.name=T','-c','user.email=t@example.org','commit','-qm','baseline')
                book, slide = office/'book/grid.rs', office/'deck/effects.rs'
                book.write_text(book.read_text().replace('* 7. / 256.', '* 8. / 256.'))
                git('add', '.')
                slide.write_text(slide.read_text().replace('/ EMU;', '/ EMU + 0.;', 1)
                                 .replace('0 => (dist, 0.),','0 => (-dist, 0.),', 1))
                self.assertEqual(i.snapshot()[1], 'inset+shadow+width')
                mixed = i.snapshot()
                git('add', '.')
                self.assertEqual(i.snapshot(), mixed)
                (Path(tmp)/'tracking').mkdir()
                work = Path(tmp)/'tracking/work.yaml'
                work.write_text('[]')
                before = i.snapshot()
                self.assertEqual(before[1], 'inset+shadow+width')
                work.write_text('[{}]')
                self.assertNotEqual(before, i.snapshot())
                book.write_text(book.read_text().replace('4096.', '8192.'))
                self.assertIsNone(i.snapshot())
                book.write_text(subprocess.check_output(["git","show",":src/rebuild/src/package/office/book/grid.rs"],cwd=tmp).decode())
                (Path(tmp)/"other.rs").touch()
                self.assertIsNone(i.snapshot())

    def test_multi_feedback_and_generated_mapping(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(i, 'STATE', Path(tmp)):
            task = ('head', 'inset+width', 'stamp')
            i.remember(task)
            i.feedback(task, 1)
            self.assertTrue(i.blocked(('head','width','other')))
            self.assertTrue(i.blocked(('head','inset+shadow','other')))
            self.assertFalse(i.blocked(('head','shadow','other')))
            hits = i.read_map()
            union = i.combine('inset+width', hits)
            self.assertEqual(union['formats'], ['excel','pptx'])
            for name in ('rust','native'):
                self.assertEqual(union[name], sorted(set(i.plan('width', hits)[name] +
                                                         i.plan('inset', hits)[name])))
            self.assertIn('pptx/office/masterInset', union['bindings']['inset']['specs'])
            self.assertIn('excel-simple/iso/column-width', union['bindings']['width']['specs'])

    def test_format_tier(self):
        path = 'book/grid.rs'
        old = 'fn place() {\n let x = xs[j - 1];\n if pos > 4096. {}\n}'
        key = i.change(path, old, old.replace('let x = xs[j - 1];','let x = xs[j - 1] + 1.;'))
        self.assertEqual(key, 'format_excel_place')
        self.assertIsNone(i.change(path, old, old.replace('4096.', '8192.')))
        self.assertIsNone(i.change(path, old, old.replace('let x = xs[j - 1];','let y = ys[i - 1];')))
        from harness.iteration import commands, plan
        full = plan('format_excel_parse+format_excel_place+inset', i.read_map())
        self.assertEqual(len(full['native']), 56)
        self.assertEqual({r['function'] for k,r in full['bindings'].items() if k.startswith('format_')},
                         {'parse', 'place'})
        steps = commands(['pptx','excel','pptx'])
        self.assertEqual(len(steps), len(set(map(tuple,steps))))
        self.assertEqual(sum(cmd[:2] == ['cargo','test'] for cmd in steps), 1)
        self.assertFalse(any('word_rules' in str(cmd) for cmd in steps))

    def test_zero_tests(self):
        with self.assertRaises(ValueError):
            i.check_tests('test result: ok. 0 passed; 0 failed;', ['unmatched'])


if __name__ == '__main__':
    unittest.main()
