"""A19 counts originals once and keeps a blocked gate distinct from a failed test."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rebuild'))
import a19


class Product(unittest.TestCase):
    def setUp(self):
        import measure_office as m
        mapping = m.bindings()
        self.rows = [dict(r, **mapping['/'.join(m.key(r))]) for r in m.baseline()]

    def assess(self):
        return a19.product(self.rows, 'hold-review')

    def test_office_first_and_separate(self):
        decision = self.assess()
        self.assertEqual(decision['priority'], 'office')
        self.assertEqual(decision['loading'], 'hold-review')
        for name, count in [('office', 11), ('iso', 25)]:
            axis = decision['axes'][name]
            self.assertEqual((axis['passed'], axis['total']), (count, 35))
            self.assertEqual(len(axis['gaps']), 35-count)

    def test_iso_cannot_offset_office(self):
        before = self.assess()['axes']['office']
        for r in self.rows:
            if r['axis'] == 'iso':
                r['result'] = 'pass'
        self.assertEqual(self.assess()['axes']['office'], before)
        self.assertEqual(self.assess()['priority'], 'office')

    def test_no_automatic_release(self):
        for r in self.rows:
            if r['axis'] == 'office':
                r['result'] = 'pass'
        self.assertEqual(self.assess()['priority'], 'hold-review')
        self.assertEqual(self.assess()['axes']['iso']['passed'], 25)

    def test_missing_duplicate_unknown_or_relabelled(self):
        for rows in [self.rows[:-1], self.rows[:-1]+[self.rows[0]],
                     [dict(self.rows[0], result='unknown'), *self.rows[1:]],
                     [dict(self.rows[0], axis='office'), *self.rows[1:]]]:
            with self.assertRaises(ValueError):
                a19.product(rows, 'hold-review')

    def test_safety_stops_before_product(self):
        from unittest.mock import patch
        with patch.object(a19, 'read', return_value={'opc': {'master_rule':'unknown'}}), \
             patch.object(a19, 'product') as product, patch.object(a19, 'RESULT') as result:
            with self.assertRaisesRegex(ValueError, 'OPC modes'):
                a19.finish({}, 'fake')
            product.assert_not_called()
            result.write_text.assert_not_called()


class Decision(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(sha256=h, mode=mode, stage='Read' if h.startswith(('a214c5e3','b0b9c633','31dd0f6c')) else 'Structure',
                          reason='strict' if h.startswith(('a214c5e3','b0b9c633','31dd0f6c')) else 'Structure.unsupported',
                          a0='U07') for h in a19.PINS for mode in ('strict','compatible')]

    def test_media_limit_cannot_replace_strict_refusal(self):
        for prefix, count, part, final in [
                ('8042790f',8,33,dict(reason='Opc.forbidden',part=26,a0='S04',
                                     relationship='hyperlink',rule='external-target')),
                ('af4dfc3a',4,29,dict(reason='Opc.invalid',part=None))]:
            original = dict(reason='Opc.invalid',part=1,a0='U03',rule='override-without-part',
                            compatible='Structure.limit',compatible_part=part)
            subsets = [dict(original,mask=i) for i in range(count-1)]
            subsets.append(dict(final,mask=count-1,compatible='Structure.limit',compatible_part=part))
            a19.media_safety(prefix,original,subsets)
            for mask,change in [(0,dict(compatible_part=part+1)),(1,dict(compatible='compatible')),
                                (-1,dict(part=1)),(-1,dict(reason='strict')),(-1,dict(rule='forged'))]:
                bad = list(subsets)
                bad[mask] = dict(bad[mask],**change)
                with self.assertRaises(ValueError):
                    a19.media_safety(prefix,original,bad)
            with self.assertRaises(ValueError):
                a19.media_safety(prefix,original,subsets[:-1])
            row = next(x for x in self.rows if x['sha256'].startswith(prefix) and x['mode']=='compatible')
            row.update(reason='Structure.limit',a0=None)
            stop = a19.loading(self.rows)['stops'][row['sha256']]['compatible']
            self.assertEqual(stop,dict(category='safety',code='',reason='Structure.limit'))
            with self.assertRaisesRegex(ValueError,'unreviewed media read'):
                a19.loading([dict(x,stage='Read',reason='strict') if x is row else x for x in self.rows])

    def test_three_are_not_four(self):
        result = a19.loading(self.rows)
        self.assertEqual(result['unique'], 3)
        self.assertEqual(result['status'], 'hold-review')
        for r in self.rows:
            if r['sha256'].startswith('189e01f6'):
                r.update(stage='Read',reason='strict')
        self.assertEqual(a19.loading(self.rows)['status'], 'hold-new-screen')
        self.assertEqual(a19.loading(self.rows)['unique'], 4)

    def test_every_new_read_needs_screen(self):
        for r in self.rows:
            if r['sha256'].startswith('189e01f6'):
                r.update(stage='Read',reason='strict')
        self.assertEqual(a19.loading(self.rows)['status'], 'hold-new-screen')

    def test_only_approved_original_in_compatible_mode(self):
        r = next(x for x in self.rows if x['sha256'].startswith('6cb576b8')
                 and x['mode']=='compatible')
        r.update(stage='Read', reason='compatible', rule='P-MASTER-OVERRIDE-01/1.0', a0=None)
        result = a19.loading(self.rows)
        self.assertEqual(result['new'], [r['sha256']])
        self.assertEqual(result['status'], 'hold-new-screen')
        self.assertNotIn(r['sha256'], result['modes']['strict'])
        for change in [dict(rule=None), dict(rule='P-NOTES-ORDER-01/1.0'),
                       dict(reason='strict'), dict(a0='S04')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                a19.loading([dict(x, **change) if x is r else x for x in self.rows])
        for prefix, mode in [('6cb576b8','strict'), ('8042790f','compatible')]:
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                a19.loading([dict(r, sha256=x['sha256'], mode=mode)
                             if x['sha256'].startswith(prefix) and x['mode']==mode else x
                             for x in self.rows])

    def test_five_warning_original(self):
        from unittest.mock import patch
        from audit_stops import inputs, pinned
        from diagnose import scan
        from measure_stops import observe
        raw = next(data for h, data in pinned(inputs()).items() if h.startswith('6875b104'))
        strict, compat = [observe(a19.OFFICE, raw, mode) for mode in ('strict', 'compatible')]
        rows = [strict, compat] + [x for x in self.rows if x['sha256']!=compat['sha256']]
        result = a19.loading(rows)
        self.assertEqual(result['unique'], 4)
        self.assertEqual(result['new'], [compat['sha256']])
        self.assertEqual(result['status'], 'hold-new-screen')
        self.assertNotIn(compat['sha256'], result['modes']['strict'])
        self.assertEqual(result['stops'][compat['sha256']]['strict']['code'], 'U03')
        for row, mutation in [(strict, dict(stage='Read',reason='strict')),
                              (strict, dict(a0=None)), (compat, dict(reason='strict')),
                              (compat, dict(rule=None)), (compat, dict(rule='P-BULLET-SIZE-01/1.0')),
                              (compat, dict(a0='S04'))]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                a19.loading([dict(x, **mutation) if x is row else x for x in rows])
        report = scan(raw, True)
        warnings = report['warnings']
        self.assertEqual(warnings, ['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0',
                                    'P-BAR-AXIS-01/1.0', 'P-DUP-PPR-01/1.0', 'P-BULLET-SIZE-01/1.0', 'P-CHEVRON-INSET-01/1.0'])
        errors = [dict(warnings=warnings[:i]+warnings[i+1:]) for i in range(len(warnings))]
        errors.extend([dict(warnings=warnings[::-1]), dict(warnings=warnings+[warnings[0]]),
                       dict(fatal=True), dict(truncated=True), dict(load='strict'),
                       dict(primary={'status':'invalid'})])
        for mutation in errors:
            with self.subTest(mutation=mutation), patch.object(a19, 'scan', return_value=dict(report, **mutation)), self.assertRaises(ValueError):
                a19.loading(rows)

    def test_preserve_each_prior_read_in_both_modes(self):
        for mode in ('strict', 'compatible'):
            for r in self.rows:
                if r['mode'] == mode and r['stage'] == 'Read':
                    with self.subTest(mode=mode, h=r['sha256'][:8]):
                        bad = [dict(x, stage='Structure', reason='Structure.unsupported')
                               if x is r else x for x in self.rows]
                        with self.assertRaises(ValueError):
                            a19.loading(bad)

    def test_duplicate_or_missing(self):
        for bad in (self.rows[:-1],self.rows+[self.rows[0]],self.rows[1:]+[self.rows[-1]]):
            with self.assertRaises(ValueError):
                a19.loading(bad)

    def test_new_stop(self):
        rows = a19.reproduce()
        self.assertEqual([r['node'] for r in rows], ['x14:id','conditionalFormatting',None])

    def test_invalid_pair(self):
        element = dict(id='A1',D=True,S=True,V=True,Q=True)
        for pair in ([{},{}], [element,element], [element,dict(element,id='chart',Q=False)]):
            with self.assertRaises(ValueError):
                a19.pair(pair, ['A1','chart'])

    def test_missing_screen(self):
        with self.assertRaises(ValueError):
            a19.metrics(1, [])
        with self.assertRaises(ValueError):
            a19.metrics(1, [dict(D=True,S=True,V=False,Q=True)])


if __name__ == '__main__':
    unittest.main()
