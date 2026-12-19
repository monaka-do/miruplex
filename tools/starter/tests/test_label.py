import unittest

from src.label import label


class LabelTest(unittest.TestCase):
    def test_keeps_internal_spaces(self):
        self.assertEqual(label("A  B"), "A  B")
