"""Missing observations, criterion drift and false positive reports must fail."""
import unittest

from word_contract import COMMON, CONTRACT, check_criteria, check_native_result, check_results


def results():
    for width in (390, 1100):
        yield dict(width=width, key="controls", visible=True, text="企画読書会会場図書室",
                   cells=[[["会場", 1], ["図書室", 1]]], selection="読書会", aria="読書会",
                   reply={"blocks": ["読書会"]})
        yield dict(width=width, key="styleBullet", visible=True, text="持ち物• 筆記用具")
        for key in ("fieldCode", "deletedRow"):
            yield dict(width=width, key=key, visible=True, text="公開", aria="公開", selection="公開",
                       cells=[[["公開", 1]]], notice="フィールド",
                       reply={"blocks":["公開"], "omissions":[{"kind":"field", "block":1}]})
        yield dict(width=width, key="basic", visible=True, text="24人")
        for key, text in (("hidden", "公開"), ("styled", "公開"), ("revision", "期限明日")):
            yield dict(width=width, key=key, visible=True, text=text, selection=text,
                       aria=text, reply={"blocks": [text]})
        yield dict(width=width, key="numbering", visible=True, text="3.確認 4.承認", items=[])
        yield dict(width=width, key="merge", visible=True, text="担当金額東西50円",
                   cells=[[["担当", 2], ["金額", 1]], [["東", 1], ["西", 1], ["50円", 1]]])
        yield dict(width=width, key="alternate", visible=False, text="", selection="", aria="",
                   notice="開けません", reply={"error": "UnsupportedDocument"})


class WordContractTest(unittest.TestCase):
    def test_drift(self):
        rows = [dict(id=k, scope="word", resolution={"criterion": criterion})
                for k, (_, criterion) in (CONTRACT | COMMON).items()]
        check_criteria(rows)
        with self.assertRaises(ValueError):
            check_criteria(rows + [dict(rows[0], id="CT-999")])
        with self.assertRaises(ValueError):
            check_criteria(rows[1:])
        rows[0]["resolution"]["criterion"] = "要変更"
        with self.assertRaises(ValueError):
            check_criteria(rows)

    def test_common_criterion(self):
        rows = [dict(id=k, scope="word", resolution={"criterion": c})
                for k, (_, c) in (CONTRACT | COMMON).items()]
        with self.assertRaises(ValueError):
            check_criteria([r for r in rows if r["id"] != "CT-172"])
        next(r for r in rows if r["id"] == "CT-172")["resolution"]["criterion"] = "色なし"
        with self.assertRaises(ValueError):
            check_criteria(rows)

    def test_native_result(self):
        name = COMMON["CT-172"][0]
        line = f"test {name} ... ok"
        check_native_result("CT-172", line)
        for output in ("", "test other ... ok", f"test {name} ... ignored", line+"\n"+line):
            with self.assertRaises(ValueError):
                check_native_result("CT-172", output)

    def test_coverage(self):
        good = list(results())
        check_results(good)
        for altered in [good[:-1], good + [good[0]], good[:7] * 2, []]:
            with self.assertRaises(ValueError):
                check_results(altered)

    def test_false_success(self):
        for key, change in [
            ("controls", {"reply": {"blocks": ["読書会SECRET"]}}),
            ("styleBullet", {"text": "持ち物筆記用具"}),
            ("deletedRow", {"aria": "公開 DELETED"}),
            ("fieldCode", {"selection": "公開 HIDDEN"}),
            ("hidden", {"reply": {"blocks": ["公開非表示"]}}),
            ("styled", {"selection": "公開非表示"}),
            ("revision", {"aria": "昨日 期限明日"}),
            ("numbering", {"text": "1.確認2.承認"}),
            ("merge", {"cells": []}),
            ("alternate", {"reply": {"error": "SECRET"}}),
        ]:
            rows = list(results())
            next(m for m in rows if m["key"] == key).update(change, passed=True)
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_results(rows)


if __name__ == "__main__":
    unittest.main()
