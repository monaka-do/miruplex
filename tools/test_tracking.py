"""Classification and evidence guards. All test mutations are in memory."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from check_tracking import check, check_classification, load, taxonomy


class TrackingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.labels = taxonomy()
        cls.row = dict(id="CT-example", scope="word", category="visibility", tags=["privacy", "tables"],
                       priority="P0", release_blocker=True)

    def test_classification(self):
        check_classification(self.row, self.labels)
        check_classification(self.row | dict(scope="excel", tags=[], release_blocker=False), self.labels)

    def test_missing_or_invalid_fields(self):
        for field, invalid in {
            "scope": ["docx", ["word"]],
            "category": ["privacy", 2],
            "priority": ["P3", 0],
            "tags": ["tables", ["typo"], ["visibility"], ["privacy", "privacy"], [[]]],
            "release_blocker": ["false", 0, 1],
        }.items():
            missing = self.row.copy()
            del missing[field]
            with self.subTest(missing=field), self.assertRaisesRegex(ValueError, field):
                check_classification(missing, self.labels)
            for value in [None, *invalid]:
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field.rstrip("s")):
                    check_classification(self.row | {field: value}, self.labels)

    def test_blank_title(self):
        data = load("tracking/cases.yaml")
        data["cases"][0]["title"] = "  "
        with self.assertRaisesRegex(ValueError, "title"):
            check(data)

    def test_duplicate_yaml_key(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"ledger.yaml"
            path.write_text("cases:\n- release_blocker: true\n  release_blocker: false\n")
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                load(path)

    def test_bad_taxonomy(self):
        for group, key, label in (("tags", "tables", "duplicate"), ("priorities", "P3", "extra"),
                                  ("categories", "Invalid Slug", "invalid"), ("scopes", "word", " ")):
            labels = deepcopy(self.labels)
            labels[group][key] = label
            with patch("check_tracking.load", return_value=labels), self.assertRaises(ValueError):
                taxonomy()

    def test_format_scope_cannot_implicitly_approve_risk(self):
        data = load("tracking/cases.yaml")
        row = data["cases"][0]
        row.update(status="accepted_risk", approval="review", residual_risk="risk", revisit="next")
        row.pop("risk_scope", None)
        with self.assertRaisesRegex(ValueError, "acceptance"):
            check(data)


if __name__ == "__main__":
    unittest.main()
