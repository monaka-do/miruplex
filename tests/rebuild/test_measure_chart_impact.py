"""H20. Shared gate for rebuild discovery and chart-dependent development checks."""
import unittest

import chart_scale
import chart_word


class ChartImpact(unittest.TestCase):
    def test_matrix(self):
        # Missing, renamed or skipped probes must not be counted as coverage.
        probes = [
            (chart_word.WordCharts, 'test_without_chart', 'Word plain document'),
            (chart_word.WordCharts, 'test_inline_chart_before_scale', 'Word inline chart: OPC stop before axes'),
            (chart_word.WordCharts, 'test_external_chart_forbidden', 'Word external chart: S04'),
            (chart_scale.ChartScale, 'test_primary_and_secondary',
             'Excel + PowerPoint bars: 0..30/10 and 0..100/20; Excel secondary line: 11200..12800/200'),
            (chart_scale.ChartScale, 'test_slide_secondary_unsupported',
             'PowerPoint secondary line: unsupported before scaling'),
        ]
        for case, method, scope in probes:
            with self.subTest(probe=method):
                result = unittest.TestResult()
                case(method).run(result)
                self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
                self.assertEqual(result.testsRun, 1)
                self.assertEqual(result.skipped, [])
                self.assertEqual(result.expectedFailures, [])
                print('H20 verified', scope, flush=True)


if __name__ == '__main__':
    unittest.main()
