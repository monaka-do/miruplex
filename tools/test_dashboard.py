"""Synthetic accounting and Markdown safety checks."""
import unittest

from case_dashboard import dashboard


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.labels = {"scopes": {"shared": "共通", "word": "文書", "excel": "表計算"},
                       "categories": {"visibility": "可視性"}}
        checks = {k: dict(required=v != "not_required", status=v) for k, v in
                  zip(("lean", "unit_test", "integration_test", "benchmark"),
                      ("not_required", "pending", "failed", "blocked"))}
        row = dict(id="CT-01", scope="word", category="visibility", priority="P0",
                   title="要確認", status="identified", release_blocker=True, verification=checks)
        self.rows = [row, row | dict(id="CT-02", scope="shared", priority="P2",
                                     status="tested", release_blocker=False,
                                     verification={k: dict(required=True, status="passed") for k in checks})]

    def test_totals(self):
        result = dashboard(self.rows, self.labels, ci=True)
        self.assertIn("| word | 1 | 1 | 0 | 0 | 1 | 1 |", result)
        self.assertIn("| excel | 0 | 0 | 0 | 0 | 0 | 0 |", result)
        self.assertIn("| visibility | 2 | 1 | 0 | 1 | 1 | 1 |", result)
        self.assertIn("| 統合試験 | 0 | 0 | 1 | 1 | 0 |", result)
        self.assertIn("| 試験済み | 1 |", result)
        self.assertIn("| 解決済み | 0 |", result)
        self.assertIn("公開には別途承認", result)

    def test_untrusted_fields(self):
        payload = "秘密` | <img>\r\n### [リンク](https://example.invalid)"
        self.rows[0]["title"] = payload
        self.labels["scopes"]["word"] = payload
        ci = dashboard(self.rows, self.labels, ci=True)
        self.assertNotIn("秘密", ci)
        self.assertNotIn("CT-01", ci)
        local = dashboard(self.rows, self.labels)
        self.assertIn("CT-01", local)
        self.assertNotIn("CT-02", local)
        for unsafe in ("<img>", "\n### [リンク]", "秘密` |"):
            self.assertNotIn(unsafe, local)


if __name__ == "__main__":
    unittest.main()
