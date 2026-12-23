"""The planner must not mutate the board or repeatedly start identical work."""
from copy import deepcopy
import unittest

from cases import load_cases
from plan_work import plan
from verify import ROOT


class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_cases()

    def test_live_routes(self):
        expected = {r["id"] for r in self.rows if r["release_blocker"] or
                    any(v["required"] and v["status"] != "passed" for v in r["verification"].values())}
        tasks = plan(self.rows, {}, {})
        self.assertCountEqual([t["cases"][0] for t in tasks], expected)
        self.assertEqual(tasks, plan(reversed(self.rows), {}, {}))
        self.assertEqual([t["priority"] for t in tasks], sorted(t["priority"] for t in tasks))
        for task in tasks:
            self.assertTrue(all((ROOT/name).is_file() for name in task["files"]))
            self.assertTrue(all(name.startswith("tests/rebuild/") for name in task["files"]))
            self.assertIn("rebuild", task["checks"])
            self.assertTrue(set(task["checks"]) <= {"rebuild", "spec", "work"})

    def test_reserved_and_reopen(self):
        row = deepcopy(self.rows[0])
        row.update(scope="word", release_blocker=True)
        task, = plan([row, row], {}, {})
        self.assertIn("rebuild", task["checks"])
        self.assertEqual(plan([row], {}, {"manual": task}), [])
        state = {task["id"]: dict(task=task, stage="done")}
        self.assertEqual(plan([dict(row, title="別表記")], state, {}), [])
        row["resolution"]["criterion"] += " 再検証"
        fresh, = plan([row], state, {})
        self.assertNotEqual(fresh["id"], task["id"])
        state[task["id"]]["stage"] = "revise"
        self.assertEqual(plan([row], state, {}), [])

    def test_blockers_and_unsupported_routes(self):
        row = dict(self.rows[0], verification={}, release_blocker=False)
        self.assertEqual(plan([row], {}, {}), [])
        row["release_blocker"] = True
        self.assertEqual(len(plan([row], {}, {})), 1)
        task, = plan([dict(row, scope="excel")], {}, {})
        self.assertEqual(task["files"], ["tests/rebuild/a17_3_browser.py"])
        self.assertEqual(task["checks"], ["rebuild"])
        self.assertTrue((ROOT / task["files"][0]).is_file())
        with self.assertRaisesRegex(ValueError, "no automatic regression"):
            plan([dict(row, scope="unknown")], {}, {})


if __name__ == "__main__":
    unittest.main()
