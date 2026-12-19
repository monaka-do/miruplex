"""Require at least one test and no unexamined skips."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner().run(suite)
if not result.testsRun or result.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses:
    sys.exit(2)
sys.exit(0 if result.wasSuccessful() else 1)
