"""Compare fresh synthetic browser measurements with reviewed Word criteria."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from cases import load_cases
from check_tracking import ROOT

# Updating an acceptance criterion requires reviewing the corresponding oracle.
SUFFIX = "非対応として明示拒否する案は別判定とし、汎用の部分表示通知だけでは不可。"
CONTRACT = {
    "CT-164": ("controls", "入力欄の表示内容を本文順に読み、表のセル位置を保ち、非表示文字と制御情報を出さない。"),
    "CT-165": ("styleBullet", "番号IDのない副題とスタイルに対応する単一の黒丸項目を区別して表示する。"),
    "CT-163": ("fieldCode", "複合フィールドの命令区間の文字をWASM応答、本文、選択、読み上げ対象に含めない。"),
    "CT-162": ("deletedRow", "削除行の文字をWASM応答、本文、選択、読み上げ対象に含めない。"),
    "CT-156": ("hidden", "非表示指定が有効なランを本文・コピー・読み上げ対象から除外する。" + SUFFIX),
    "CT-157": ("styled", "継承した非表示指定を解決して本文・コピー・読み上げ対象から除外する。" + SUFFIX),
    "CT-158": ("revision", "最終版として期限明日を表示し、削除済みの昨日を含めない。" + SUFFIX),
    "CT-159": ("numbering", "3と4の番号と項目の対応を保持する。" + SUFFIX),
    "CT-160": ("merge", "金額見出しを50円と同じ3列目に配置する。" + SUFFIX),
    "CT-161": ("alternate", "未対応の選択肢に続く代替書式の非表示文字をWASMの応答・本文・選択・読み上げ対象に含めない。"
               "書式を判別できない場合は表示を拒否する案を検証する。"),
}


# Shared-engine cases are exercised separately from the legacy viewer's DOM.
COMMON = {
    "CT-177": ("ooxml::word::tests::ct_177_grid_expansion",
               "Wordの17.4.17に従い不足列を補い、どちらもABを2列にまたがる単一のセルとして表示する"),
    "CT-172": ("ooxml::word::tests::office_word_visible_color_cascade_and_table",
               "港町ロースタリーの先頭見出しに w:color=13695C を直接指定。文字スタイルの15344Bに優先し、他の本文を欠落させない。"),
}


def check_criteria(rows):
    from regressions import validate
    expected = CONTRACT | COMMON
    actual = {}
    for row in rows:
        if "regression_test" in row:
            validate(row)
            if row["id"] not in expected:
                continue
        if row["scope"] == "word":
            actual[row["id"]] = row["resolution"]["criterion"]
    for case in sorted(actual.keys() | expected.keys()):
        if case not in expected or actual.get(case) != expected[case][1]:
            raise ValueError(f"{case}: Word criterion needs an updated test contract")


def matches(m):
    key, text = m["key"], m["text"]
    if key == "alternate":
        return (m["visible"] is False and text == "" and m["selection"] == ""
                and "開けません" in m["notice"] and bool(m["reply"].get("error"))
                and "SECRET" not in str(m["reply"]) and "SECRET" not in m["aria"])
    if m["visible"] is not True:
        return False
    if key == "controls":
        return (text == "企画読書会会場図書室" and m["cells"] == [[["会場", 1], ["図書室", 1]]]
                and all("SECRET" not in output and "読書会" in output
                        for output in (str(m["reply"]), m["selection"], m["aria"])))
    if key == "styleBullet":
        return "".join(text.split()) == "持ち物•筆記用具"
    if key in ("deletedRow", "fieldCode"):
        forbidden = "DELETED" if key == "deletedRow" else "HIDDEN"
        structure = (m["cells"] == [[["公開", 1]]] if key == "deletedRow"
                     else {"kind": "field", "block": 1} in m["reply"]["omissions"] and "フィールド" in m["notice"])
        return (structure and text == "公開" and bool(m["reply"].get("blocks"))
                and all("公開" in s and forbidden not in s
                        for s in (m["selection"], m["aria"], str(m["reply"]))))
    if key in ("hidden", "styled", "revision"):
        want, forbidden = ("期限明日", "昨日") if key == "revision" else ("公開", "非表示")
        return (text == want and bool(m["reply"].get("blocks"))
                and all(want in s and forbidden not in s
                        for s in (m["selection"], m["aria"]))
                and forbidden not in str(m["reply"]))
    if key == "merge":
        return m["cells"] == [[["担当", 2], ["金額", 1]], [["東", 1], ["西", 1], ["50円", 1]]]
    if key == "numbering":
        return (m["items"] == ["確認", "承認"] and "".join(text.split()) == "確認承認"
                or "".join(text.split()) == "3.確認4.承認")
    return key == "basic" and "24人" in text


def check_results(measurements):
    ids = {key: case for case, (key, _) in CONTRACT.items()}
    expected = {(width, key) for width in (390, 1100) for key in (*ids, "basic")}
    for m in measurements:
        pair = (m["width"], m["key"])
        if pair not in expected:
            raise ValueError(f"unexpected or duplicate measurement {pair}")
        expected.remove(pair)
        if not matches(m):
            raise ValueError(f"{ids.get(m['key'], 'basic')} mismatch at {m['width']}px")
    if expected:
        raise ValueError(f"missing measurements: {sorted(expected)}")


def check_native_result(case, output):
    # A missing or ignored test can still make cargo exit successfully.
    name = COMMON[case][0]
    if output.splitlines().count(f"test {name} ... ok") != 1:
        raise ValueError(f"{case}: missing or duplicate common Word result")


def main():
    check_criteria(load_cases())
    with TemporaryDirectory() as folder:
        report = Path(folder)/"observations.json"
        subprocess.run([sys.executable, "tests/word/preflight.py", "--report", str(report)],
                       cwd=ROOT, check=True)
        check_results(json.loads(report.read_text(encoding="utf-8")))
    for case, (name, _) in COMMON.items():
        result = subprocess.run(
            ["cargo", "test", "--locked", "--lib", "--features", "ooxml-prototype",
             name, "--", "--exact", "--format", "pretty", "--color", "never"],
            cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True)
        check_native_result(case, result.stdout)
    print(f"Word contract PASS cases={len(CONTRACT)} widths=2 common_native={len(COMMON)}")


if __name__ == "__main__":
    main()
