"""A8 tests only use the pinned synthetic testset and small in-memory controls."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT/'tools/rebuild/audit_stops.py'
sys.path.insert(0, str(SCRIPT.parent))


class AuditTests(unittest.TestCase):
    def test_multi_stop(self):
        import audit_stops as a
        report = a.audit()
        self.assertEqual(report['total'], 12)
        self.assertEqual(report['verdict'], 'pass',
                         [(r['sha256'], r['change']) for r in report['documents'] if r['change'] != 'unchanged'])
        self.assertEqual({r['sha256'] for r in report['documents'] if r['original']['stage'] == 'Read'},
                         {h for h, (_, expected) in a.PINS.items() if expected == 'strict'})
        self.assertTrue(a.DISPLAY_EVIDENCE.keys() <= {r['sha256'] for r in report['documents']
                                                     if r['original']['stage'] == 'Read'})
        self.assertEqual({r['sha256']: r['layout_and_display'] for r in report['documents']
                          if r['layout_and_display'] != 'unassessed'}, a.DISPLAY_EVIDENCE)
        self.assertEqual(report['opened'], sum(r['original']['stage'] == 'Read' for r in report['documents']))
        rows = {r['sha256'][:8]: r for r in report['documents']}
        self.assertEqual(len(rows), 12)
        # A17-1. Part 4:2026 §19.5.2.12. S04 now occurs on the original.
        # Do not replay past a safety stop, even to remove VML.
        self.assertEqual(rows['7cf89562']['controls'], [])
        self.assertEqual(rows['7cf89562']['original']['relationship'], 'hyperlink')
        # A17-2 §§18.3.1.36, 20.5.2.33. S06 on the original precludes
        # the two former drawing and sheet-extension replays.
        self.assertEqual(rows['31dd0f6c']['original']['a0'], 'U07')
        self.assertEqual(sum(len(r['controls']) for r in rows.values()), 59)
        self.assertEqual(rows['a214c5e3']['controls'], [])
        # A10 §§17.3.1.12, 17.4.38, 17.4.65. Keep the same 14 Word
        # contrasts, including rejection of an undeclared numbering extension.
        word = rows['b0b9c633']
        self.assertEqual(word['original']['reason'], 'strict')
        self.assertEqual(len(word['controls']), 14)
        for step in word['controls']:
            if step['change'] == 'ignorable-declarations':
                self.assertEqual((step['reason'], step['part_name']),
                                 ('Structure.unsupported', 'word/numbering.xml'))
            else:
                self.assertEqual(step['reason'], 'strict', step['change'])
        self.assertEqual(word['controls'][-1]['removed'], 6)
        for key in ('189e01f6', 'ce752afd'):
            row = rows[key]
            # A9. Part 2 §6.5.3.3, Part 1 §§11.3.4, 11.3.7, 15.2.12.3,
            # 17.7.4.3, 17.7.5 and 20.1.2.3.20. Retain all Word contrasts
            # but require progress past the obsolete failures.
            reason = 'Structure.unsupported'
            code, rule, part = {
                '189e01f6': ('U14', 'document-background', 'word/document.xml'),
                'ce752afd': ('U10', 'update-fields', 'word/settings.xml'),
            }[key]
            original = row['original']
            self.assertEqual((original['a0'], original['rule'], original['part_name'],
                              original['reason']), (code, rule, part, reason))
            steps = {item['change']: item for item in row['controls']}
            self.assertEqual(len(steps), 15 if key == '189e01f6' else 14)
            for change in ('empty-rels', 'custom-properties', 'footnotes', 'endnotes'):
                self.assertEqual(steps[change]['rule'], rule)
            self.assertEqual(steps['ignorable-declarations']['part_name'], 'word/numbering.xml')
            for change in ('explicit-paragraph-default', 'theme-vocabulary',
                           'vertical-alignment', 'unresolved-parents'):
                self.assertEqual(steps[change]['part_name'], 'word/document.xml')
                self.assertEqual(steps[change]['reason'], reason)
            self.assertEqual(steps['unresolved-parents']['removed'], 6)
        # A17-3 §§18.2.5, 18.8.30. Keep both controls after resolving names.
        steps = {c['change']: c for c in rows['31dd0f6c']['controls']}
        for change in ('sheet-extensions', 'defined-names', 'number-formats'):
            item = steps[change]
            self.assertEqual((item['reason'], item['part_name'], item['a0'], item['rule']),
                             ('Structure.unsupported', 'xl/styles.xml', 'U18',
                              None if change == 'number-formats' else 'number-format'))
        # A11. The reader admits 51 entries under its new budget. The
        # independent A8 scanner still stops before extraction at 49.
        pptx = rows['6875b104']
        self.assertEqual(pptx['original'], dict(stage='Opc', reason='Opc.invalid',
                         part=1, part_name='[Content_Types].xml', relationship=None,
                         a0='U03', rule='override-without-part'))
        self.assertIsNone(pptx['members'])
        self.assertEqual(pptx['xml_parts'], 0)
        for name in ('controls', 'static', 'isolated'):
            self.assertEqual(pptx[name], [])
        self.assertEqual(len(steps), 6)
        self.assertEqual(steps['vml']['reason'], 'Opc.invalid')
        self.assertEqual(rows['28e617cd']['controls'], [])
        self.assertEqual(report['affected']['S04'], 3)
        for key in ('7cf89562', '8042790f', '82420251'):
            self.assertEqual((rows[key]['controls'] or [rows[key]['original']])[-1]['a0'], 'S04')
        self.assertEqual(rows['a214c5e3']['static'], [])
        limit = rows['28e617cd']['original']
        self.assertEqual((limit['a0'], limit['reason'], limit['part_name']),
                         ('S06', 'Xml.limit', 'xl/charts/chart1.xml'))
        self.assertEqual({x['part'] for x in rows['28e617cd']['static'] if x['a0'] == 'S06'},
                         {'xl/worksheets/sheet2.xml', 'xl/charts/chart1.xml'})
        self.assertNotIn('xl/worksheets/sheet2.xml', {x['part'] for x in rows['28e617cd']['isolated']})
        # A21. Strict diagnostic copies retain the inverse lists, then an
        # orphaned ID, before removing that ID. Never count these as originals.
        deck = rows['6cb576b8']['controls']
        self.assertEqual([c['change'] for c in deck], [
            'unused-overrides', 'notes', 'theme-extensions', 'known-theme',
            'notes-master-reference', 'header-footer', 'bullet-font', 'slide-background'])
        self.assertEqual([(c['reason'], c['part'], c['part_name'], c.get('byte')) for c in deck],
                         [('Structure.unsupported', 7, 'ppt/presentation.xml', 560)]
                         + [('Structure.invalid', 7, 'ppt/presentation.xml', 580)] * 3
                         + [('strict', None, None, None)] * 4)
        self.assertEqual([c['element'] for c in deck[:4]], ['p:notesMasterIdLst'] + ['p:notesMasterId'] * 3)
        self.assertEqual(rows['6cb576b8']['original']['a0'], 'U03')
        findings = rows['6cb576b8']['static']
        self.assertFalse({c['a0'] for c in findings} & {'U07', 'U11', 'U21'})
        self.assertTrue({c['rule'] for c in findings if c['a0'] is None} >= {
            'notes-style', 'master-header-footer', 'shape-properties', 'slide-background',
            'bullet-font-attributes', 'theme-luminance', 'extension-namespace'})
        self.assertEqual(report['by_evidence']['original']['S04'], 2)
        self.assertEqual(report['by_evidence']['controls']['S04'], 1)
        self.assertEqual(report['affected']['S06'], 1)
        self.assertEqual(report, a.audit(reversed(list(a.inputs()))))
        payload = json.dumps(report)
        for token in ('http:', 'https:', 'file:', 'Target=', '<w:', '.docx', '.xlsx', '.pptx'):
            self.assertNotIn(token, payload)

    def test_read_delta_is_per_hash_and_not_display_evidence(self):
        import audit_stops as a
        blobs = a.pinned(a.inputs())
        strict = a.observe(next(b for h, b in blobs.items() if h.startswith('a214c5e3')))
        previous = {h[:8]: a.observe(b) for h, b in blobs.items()}
        moved = {**previous['31dd0f6c'], 'rule': None, 'a0': None}

        def simulate(changes):
            def observe(data):
                key = a.sha256(data).hexdigest()[:8]
                return dict(changes.get(key, previous[key]))
            with patch.object(a, 'observe', observe), patch.object(a, 'structures', return_value=[]), \
                    patch.object(a, 'replay', return_value=[]):
                return a.audit()

        new = {'31dd0f6c': strict}
        for changes, opened, verdict, labels in [
                (new, 3, 'review', {'31dd0f6c': 'new-read'}),
                ({**new, 'a214c5e3': moved}, 2, 'reject',
                 {'31dd0f6c': 'new-read', 'a214c5e3': 'lost-read'}),
                ({'31dd0f6c': moved}, 2, 'review', {'31dd0f6c': 'stop-changed'}),
                ({'7cf89562': strict, '28e617cd': moved}, 3, 'reject',
                 {'7cf89562': 'safety-regression', '28e617cd': 'safety-regression'}),
                ({'8042790f': strict}, 3, 'reject', {'8042790f': 'safety-regression'})]:
            with self.subTest(labels=labels):
                result = simulate(changes)
                self.assertEqual((result['opened'], result['verdict']), (opened, verdict))
                changed = {r['sha256'][:8]: r for r in result['documents'] if r['change'] != 'unchanged'}
                self.assertEqual({k: v['change'] for k, v in changed.items()}, labels)
                for row in changed.values():
                    self.assertEqual(row['layout_and_display'], 'unassessed')
                    self.assertNotIn('positive', row['model'])
                    self.assertEqual(row['controls'], [])

    def test_identity_before_processing(self):
        import audit_stops as a
        with patch.object(a, 'observe') as observe, patch.object(a, 'unpack') as unpack:
            src = list(a.inputs())
            for docs in ([], [b'secret'] * 12, src[:-1], src + [b'unknown'], src[:-1] + src[:1],
                         src[:-1] + [src[-1] + b'x']):
                with self.assertRaises(ValueError):
                    a.audit(docs)
            unpack.assert_not_called()
            observe.assert_not_called()

    def test_zip_budget_before_read(self):
        import audit_stops as a
        from zipfile import ZipFile
        data = a.pack({str(i): b'opaque' for i in range(49)})
        with patch.object(ZipFile, 'open', side_effect=AssertionError):
            self.assertIsNone(a.unpack(data))

    def test_unknown_path(self):
        p = subprocess.run([sys.executable, SCRIPT, 'SECRET'], capture_output=True)
        self.assertEqual(p.returncode, 1)
        self.assertIn(b'A8 unavailable', p.stderr)
        self.assertNotIn(b'SECRET', p.stderr + p.stdout)


if __name__ == '__main__':
    unittest.main()
