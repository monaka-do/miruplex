import unittest

from review_memory import needs_attention, review_hints


class ReviewMemoryTest(unittest.TestCase):
    def test_case_before_file_and_no_unrelated_history(self):
        task = dict(files=["tests/a.py"], cases=["CT-09"])
        state = {}
        for source, files, cases, finding in [
            ("direct", ["tests/b.py"], ["CT-09"], None),
            ("new", ["tests/b.py"], ["CT-08"], "CT-09"),
            ("other", task["files"], ["CT-05"], None),
            ("file", task["files"], [], None),
            ("prefix", ["tests/a.py.old"], [], None),
        ]:
            state[source] = dict(task=dict(id=source, files=files, cases=cases),
                                 history=[dict(action="changes", finding=finding, note=source),
                                          dict(action="approve", note="not a finding")])
        hints = review_hints(task, state)
        self.assertEqual([(h["source"], h["match"]) for h in hints],
                         [("new", "case"), ("direct", "case"), ("file", "file")])

    def test_bounded_data(self):
        task = dict(id="review", files=["tests/a.py"])
        history = [dict(action="changes", note=f"{i}\n\x1b\u202e" + "文"*300) for i in range(8)]
        hints = review_hints(task, {"review": dict(task=task, history=history+history)})
        self.assertEqual(len(hints), 3)
        for hint, prefix in zip(hints, "765"):
            text = hint["untrusted_note"]
            self.assertTrue(text.isprintable() and text.startswith(prefix) and len(text) <= 240)

    def test_stop_at_repeated_failures_or_second_return(self):
        def pause(stage, *actions):
            return needs_attention(dict(stage=stage, history=[dict(action=a) for a in actions]))

        failure = "check_failed"
        self.assertFalse(pause("develop", failure, failure))
        self.assertTrue(pause("develop", failure, failure, failure))
        self.assertFalse(pause("review", failure, failure, "submit", failure))
        self.assertFalse(pause("revise", "submit", "changes"))
        self.assertTrue(pause("revise", "submit", "changes", "submit", "changes"))
        self.assertFalse(pause("cancelled", failure, failure, failure))


if __name__ == "__main__":
    unittest.main()
