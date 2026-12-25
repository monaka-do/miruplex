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
from a2811 import SHAPE, numbered
from audit_stops import inputs, pinned
from diagnose import scan, compare
from copy import deepcopy
import re


class PresentationAudit(unittest.TestCase):
    def audit(self, doc, slides, shapes, layout):
        result = scan(q.package(doc))
        self.assertNotRegex(json.dumps(result), r'https?:|\.xml|\.rels|STALE_CACHE|PRIVATE|123456')
        self.assertNotIn('model', result)
        self.assertNotIn('pages', result)
        coverage = result['coverage']
        self.assertEqual(coverage['rendering'], 'notRun')
        for name, (total, checked) in zip(('slides', 'shapes', 'layout'), (slides, shapes, layout)):
            self.assertEqual(coverage[name], dict(total=total, checked=checked,
                                                  unchecked=None if total is None else total-checked))
        return result

    def locations(self, doc, result, phase, ids):
        expected = []
        for i in ids:
            path = notes.slide(i)
            token = b'<p:sld ' if phase == 'layout' else b'<p:sp>'
            expected.extend((phase, list(doc).index(path)+1, m.start(), 'unsupported')
                            for m in re.finditer(token, doc[path]))
        self.assertEqual([(r['phase'], r['part'], r['byte'], r['status'])
                          for r in result['findings']], expected)

    def test_local_failures(self):
        doc = numbered(2)
        for i in (1, 2):
            path = notes.slide(i)
            doc[path] = doc[path].replace(b'slidenum', b'datetimeFigureOut')
        report = self.audit(doc, (2, 2), (2, 2), (2, 0))
        self.assertEqual(len(report['findings']), 2)
        self.locations(doc, report, 'shape', (1, 2))
        self.assertEqual(report['issues'], [report['primary']])
        self.assertEqual(report['primary']['byte'], doc[notes.slide(1)].index(b'<a:fld '))
        for r, i in zip(report['findings'], (1, 2)):
            self.assertEqual(r['errorByte'], doc[notes.slide(i)].index(b'<a:fld '))
            self.assertEqual(r['errorPart'], r['part'])
        self.assertEqual(report['load'], 'rejected')

    def test_order_and_cache(self):
        doc = numbered(2)
        for i in (1, 2):
            path = notes.slide(i)
            doc[path] = doc[path].replace(b'slidenum', b'datetimeFigureOut')
        original = scan(q.package(doc))
        path = notes.slide(1)
        doc[path] = doc[path].replace(b'STALE_CACHE', b'OTHER_CACHE')
        self.assertEqual(scan(q.package(doc)), original)
        first, second = re.findall(rb'<p:sldId [^>]+/>', doc[q.P])
        doc[q.P] = doc[q.P].replace(first + second, second + first)
        changed = scan(q.package(doc))
        self.assertEqual(changed['findings'], original['findings'][::-1])
        self.assertEqual(changed['primary']['part'], changed['findings'][0]['part'])
        self.assertNotEqual(original['primary']['part'], changed['primary']['part'])

    def test_sibling_shapes(self):
        path = notes.slide(1)
        for field, phase, attempts in [(b'datetimeFigureOut', 'shape', 3),
                                      (b'PRIVATE', 'grammar', 1)]:
            with self.subTest(phase=phase):
                doc = numbered(2)
                second = SHAPE.replace(b'id="9"', b'id="10"').replace(b'4294967295', b'123')
                doc[path] = doc[path].replace(SHAPE, SHAPE+second).replace(b'slidenum', field)
                report = self.audit(doc, (2, 2), (3, attempts), (2, 0))
                self.locations(doc, report, phase, (1,))
                self.assertEqual(report['issues'], [report['primary']])
                self.assertEqual(report['load'], 'rejected')

    def test_failed_slide(self):
        doc = numbered(2)
        path = notes.slide(1)
        # Duplicate the shape ID. No resolution is safe on this slide.
        doc[path] = doc[path].replace(SHAPE, SHAPE * 2)
        report = self.audit(doc, (2, 2), (3, 1), (2, 0))
        row, = report['findings']
        self.assertEqual((row['phase'], row['part'], row['byte'], row['status']),
                         ('slide', list(doc).index(path)+1, doc[path].index(b'<p:sld '), 'invalid'))
        self.assertEqual(report['issues'], [report['primary']])

    def test_truncation(self):
        doc = numbered(2)
        path = notes.slide(1)
        # Keep the primary in one of 64 slots. Attempt 64 hits the limit.
        shapes = b''.join(SHAPE.replace(b'id="9"', f'id="{i+2}"'.encode()).replace(
            b'4294967295', str(i+10).encode()) for i in range(65))
        doc[path] = doc[path].replace(SHAPE, shapes)
        report = self.audit(doc, (2, 1), (66, 64), (2, 0))
        self.assertTrue(report['truncated'])
        self.assertEqual(report['issues'], [report['primary']])
        ordinary = q.run_cli(OFFICE, q.package(doc))
        for field in ('stage', 'status', 'part', 'byte'):
            self.assertEqual(report['primary'][field], ordinary[field])
        self.assertEqual(len(report['findings']), 63)
        self.assertEqual(len({r['byte'] for r in report['findings']}), 63)

    def test_layout_failures(self):
        doc = numbered(2)
        for i in (1, 2):
            path = notes.slide(i)
            doc[path] = doc[path].replace(b'11155680', b'12192000')
        report = self.audit(doc, (2, 2), (2, 2), (2, 2))
        self.locations(doc, report, 'layout', (1, 2))
        self.assertIsNone(report['primary'])
        self.assertEqual(report['load'], 'strict')
        self.assertEqual([r['rule'] for r in report['issues']], ['placement'])

    def test_rendering_is_independent(self):
        # Same overflow case as a2810_browser.check. Native placement
        # cannot establish browser font metrics or a successful paint.
        from a2810 import mixed
        doc = mixed((b'>B<', b'>BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB<'))
        report = self.audit(doc, (1, 1), (1, 1), (1, 1))
        self.assertEqual(report['load'], 'strict')
        self.assertEqual(report['issues'], [])

    def test_success_and_limit(self):
        doc = numbered(2)
        report = self.audit(doc, (2, 2), (2, 2), (2, 2))
        self.assertEqual(report['load'], 'strict')
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['findings'], [])
        doc[notes.slide(1)] = b'<x>' + b'<a/>' * 4097 + b'</x>'
        doc[notes.slide(2)] = doc[notes.slide(2)].replace(b'slidenum', b'PRIVATE')
        report = self.audit(doc, (None, 0), (None, 0), (None, 0))
        self.assertTrue(report['fatal'])
        self.assertEqual(report['primary']['status'], 'limit')
        self.assertEqual(report['findings'], [])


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
                    if compatible and sha in ('8042790f','af4dfc3a'):
                        part = 33 if sha == '8042790f' else 29
                        self.assertEqual(report['primary'], dict(stage='Structure',status='limit',
                            part=part,byte=0,a0=None,rule='read',severity='fatal'))
                        self.assertEqual(report['warnings'], ['P-MASTER-OVERRIDE-01/1.0'])
                        self.assertTrue(report['fatal'])
                        self.assertEqual(report['visited'], dict(parts=0, charts=0))
                    if sha in ('82420251', '7cf89562') and compatible:
                        self.assertEqual(report['primary']['a0'], 'S04')
                        self.assertTrue(report['fatal'])
                        self.assertEqual(report['visited']['parts'], 0)

    def test_forbidden_target_before_media(self):
        from a2824 import fixture
        for doc in [fixture(role='image'), fixture(url='file:///PRIVATE_PATH'),
                    fixture(url='javascript:PRIVATE_PATH')]:
            report = scan(q.package(doc), True)
            self.assertEqual(report['primary']['a0'], 'S04')
            self.assertTrue(report['fatal'])
            self.assertEqual(report['visited'], dict(parts=0, charts=0))
            self.assertNotIn('PRIVATE_PATH', json.dumps(report))

    def test_two_charts_and_warnings(self):
        result = scan(self.corpus['6875b104'], True)
        self.assertEqual(result['visited']['charts'], 2)
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['blocked'], [])
        self.assertIsNone(result['primary'])
        self.assertEqual(result['load'], 'compatible')
        for key, total, checked in [('slides', 6, 6), ('shapes', 35, 35), ('layout', 6, 6)]:
            self.assertEqual(result['coverage'][key], dict(total=total, checked=checked,
                                                          unchecked=total-checked))
        self.assertEqual(result['issues'], [])
        mixed = scan(q.package(pictures(True)), True)
        self.assertEqual([(r['rule'], r['part'], r['byte']) for r in mixed['issues']],
                         [('plot-bar', 43, 1114), ('plot-doughnut', 46, 1087)])
        self.assertEqual(mixed['referencesToFailedParts'], [[36, 43], [36, 46]])
        previous = ['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0']
        self.assertEqual(result['warnings'], previous + ['P-BAR-AXIS-01/1.0', 'P-DUP-PPR-01/1.0', 'P-BULLET-SIZE-01/1.0', 'P-CHEVRON-INSET-01/1.0'])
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

    def test_audit_diff(self):
        doc = numbered(2)
        for i in (1, 2):
            path = notes.slide(i)
            doc[path] = doc[path].replace(b'slidenum', b'datetimeFigureOut')
        raw = q.package(doc)
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/'PRIVATE.pptx'
            src.write_bytes(raw)
            cmd = [sys.executable, 'tools/rebuild/diagnose.py', str(src)]
            human = subprocess.check_output(cmd)
            self.assertIn(b'findings', human)
            self.assertIn(b'unchecked', human)
            self.assertNotIn(b'PRIVATE', human)
            report = json.loads(subprocess.check_output(cmd+['--json']))
            prior = deepcopy(report)
            old, = prior['documents'].values()
            old['findings'].pop()
            baseline = Path(folder)/'baseline.json'
            baseline.write_text(json.dumps(prior))
            ci = cmd+['--json', '--baseline', str(baseline)]
            diff = subprocess.run(ci, capture_output=True)
            self.assertEqual(diff.returncode, 1)
            row, = json.loads(diff.stdout)['diff'].values()
            self.assertEqual(row['findingsAdded'], [1])
            self.assertFalse(row['primaryChanged'])
            reverse, = compare(report, prior).values()
            self.assertEqual(reverse['findingsNotObserved'], [1])
            old.pop('coverage')
            baseline.write_text(json.dumps(prior))
            self.assertEqual(subprocess.run(ci, capture_output=True).returncode, 2)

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
            human = subprocess.check_output(cmd)
            self.assertIn(b'findings 0', human)
            self.assertIn(b'warning P-CHEVRON-INSET-01/1.0', human)
            self.assertNotIn(b'PRIVATE', human)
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
