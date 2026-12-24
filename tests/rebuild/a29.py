"""A29: host diagnostics use the original bytes and never export content."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
import a18_1 as notes
from a18_1 import q, OFFICE
from a28 import pictures
from audit_stops import inputs, pinned
from diagnose import scan, compare
from copy import deepcopy
import re



class Diagnostics(unittest.TestCase):
    def test_siblings(self):
        doc = notes.deck(2, False)
        for i in (1, 2):
            doc[notes.slide(i)] = b'<PRIVATE>'
        raw = q.package(doc)
        result = scan(raw)
        self.assertEqual(len(result['issues']), 2)
        self.assertEqual(len({r['part'] for r in result['issues']}), 2)
        self.assertTrue(result['blocked'])
        self.assertNotIn('PRIVATE', json.dumps(result))

    @classmethod
    def setUpClass(cls):
        cls.corpus = {h[:8]: d for h, d in pinned(inputs()).items()}

    def test_word_and_excel(self):
        for sha, paths in [('b0b9c633', ('word/document.xml', 'word/styles.xml')),
                           ('31dd0f6c', ('xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml'))]:
            doc = q.parts(self.corpus[sha])
            for path in paths:
                doc[path] = b'<PRIVATE>'
            result = scan(q.package(doc))
            self.assertEqual([r['stage'] for r in result['issues']], ['Xml', 'Xml'])
            self.assertEqual({r['part'] for r in result['issues']},
                             {list(doc).index(k)+1 for k in paths})
            self.assertNotIn('PRIVATE', json.dumps(result))

    def test_limit_after_failure(self):
        doc = notes.deck(2, False)
        doc[notes.slide(1)] = b'<PRIVATE>'
        doc[notes.slide(2)] = b'<x>' + b'<y/>' * 4097 + b'</x>'
        doc[notes.THEME] = b'<AFTER>'
        result = scan(q.package(doc))
        self.assertEqual(result['primary']['status'], 'invalid')
        self.assertEqual([r['status'] for r in result['issues']], ['invalid', 'limit'])
        self.assertTrue(result['fatal'])
        self.assertFalse(result['truncated'])

    def test_originals(self):
        self.assertEqual(len(self.corpus), 12)
        for compatible in (False, True):
            for sha, raw in self.corpus.items():
                with self.subTest(sha=sha, compatible=compatible):
                    ordinary = q.run_cli(OFFICE, raw, *(['--compatible'] if compatible else []))
                    report = scan(raw, compatible)
                    if 'stage' in ordinary and 'load' not in ordinary:
                        self.assertEqual(report['load'], 'rejected')
                        for field in ('stage', 'status', 'part', 'byte'):
                            self.assertEqual(report['primary'][field], ordinary[field])
                    else:
                        self.assertEqual(report['load'], ordinary['load'])
                        self.assertIsNone(report['primary'])
                    self.assertNotRegex(json.dumps(report), r'https?:|\.xml|\.rels|PRIVATE|HIDDEN_NOTE')
                    self.assertNotIn('model', report)
                    if sha in ('82420251', '7cf89562', '8042790f') and compatible:
                        self.assertEqual(report['primary']['a0'], 'S04')
                        self.assertTrue(report['fatal'])
                        self.assertEqual(report['visited']['parts'], 0)

    def test_two_charts_and_warnings(self):
        result = scan(self.corpus['6875b104'], True)
        self.assertEqual(result['visited']['charts'], 2)
        self.assertEqual([(r['stage'], r['part'], r['byte']) for r in result['issues']],
                         [('Structure', 21, 2533)])
        mixed = scan(q.package(pictures(True)), True)
        self.assertEqual([(r['rule'], r['part'], r['byte']) for r in mixed['issues']],
                         [('plot-bar', 43, 1114), ('plot-doughnut', 46, 1087)])
        self.assertEqual(mixed['referencesToFailedParts'], [[36, 43], [36, 46]])
        previous = ['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0']
        self.assertEqual(result['warnings'], previous + ['P-BAR-AXIS-01/1.0', 'P-DUP-PPR-01/1.0'])
        self.assertEqual(previous, scan(self.corpus['6cb576b8'], True)['warnings'])

    def test_axes_and_priority(self):
        doc = pictures(True)
        key = 'ppt/charts/chart1.xml'
        doc[key], count = re.subn(rb'<c:(?:axId|crossAx) val="(?=\d)', rb'\g<0>-', doc[key])
        self.assertGreater(count, 1)
        report = scan(q.package(doc), True)
        self.assertEqual(sum(e['rule'] == 'chart-axis' for e in report['issues']), count)
        self.assertEqual(report['issues'][-1]['rule'], 'plot-doughnut')
        doc = pictures(True)
        key = 'ppt/charts/chart2.xml'
        doc[key] = doc[key].replace(b'<c:externalData r:id="', b'<c:externalData r:id="bad')
        raw = q.package(doc)
        report = scan(raw, True)
        self.assertEqual(report['issues'][0]['rule'], 'plot-bar')
        self.assertEqual(report['primary']['status'], 'invalid')
        self.assertEqual(report['primary']['byte'], q.run_cli(OFFICE, raw, '--compatible')['byte'])

    def test_missing_references_are_distinct(self):
        doc = q.parts(self.corpus['6875b104'])
        for i in (1, 2):
            key = f'ppt/charts/chart{i}.xml'
            doc[key], n = re.subn(rb'<c:externalData[^>]*>.*?</c:externalData>', b'', doc[key],
                                  flags=re.DOTALL)
            self.assertEqual(n, 1)
        raw = q.package(doc)
        report = scan(raw, True)
        self.assertEqual(len(report['issues']), 2)
        self.assertEqual(report['primary']['part'], q.run_cli(OFFICE, raw, '--compatible')['part'])
        self.assertEqual([r['contextPart'] for r in report['issues']], [48, 51])
        self.assertEqual(report['referencesToFailedParts'], [[25, 48], [25, 51]])

    def test_ci(self):
        old = dict(version=1, mode='strict', documents={'sha': scan(b'bad')})
        current = deepcopy(old)
        self.assertEqual(compare(old, current)['sha']['added'], [])
        current['documents']['sha']['primary'] = None
        self.assertTrue(compare(old, current)['sha']['primaryChanged'])
        current = deepcopy(old)
        current['documents']['sha']['issues'][0]['byte'] += 1
        self.assertEqual(compare(old, current)['sha']['added'], [0])
        self.assertEqual(compare(old, current)['sha']['notObserved'], 1)
        for key, value in [('version', 2), ('mode', 'compatible'), ('documents', {})]:
            with self.assertRaises(ValueError):
                compare(old, {**current, key: value})
        current['documents']['sha']['truncated'] = True
        with self.assertRaises(ValueError):
            compare(old, current)


    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'PRIVATE.pptx'
            source.write_bytes(self.corpus['6875b104'])
            cmd = [sys.executable, notes.ROOT/'tools/rebuild/diagnose.py', source, '--compatible']
            self.assertIn(b'part 21 +2533', subprocess.check_output(cmd))
            source.write_bytes(q.package(pictures(True)))
            human = subprocess.check_output(cmd)
            self.assertIn(b'plot-bar', human)
            self.assertIn(b'plot-doughnut', human)
            self.assertNotIn(b'PRIVATE', human)
            baseline = Path(folder) / 'before.json'
            result = subprocess.check_output(cmd + ['--json'])
            baseline.write_bytes(result)
            ci = cmd + ['--json', '--baseline', baseline]
            self.assertEqual(subprocess.check_output(ci), subprocess.check_output(ci))
            prior = json.loads(result)
            next(iter(prior['documents'].values()))['issues'].pop()
            baseline.write_text(json.dumps(prior))
            added = subprocess.run(ci, capture_output=True)
            self.assertEqual(added.returncode, 1)
            self.assertEqual(next(iter(json.loads(added.stdout)['diff'].values()))['added'], [1])
            baseline.write_text('{}')
            invalid = subprocess.run(ci, capture_output=True)
            self.assertEqual(invalid.returncode, 2)
            self.assertNotIn(b'PRIVATE', invalid.stderr)


if __name__ == '__main__':
    unittest.main()
