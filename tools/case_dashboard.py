"""検証済み反例台帳の Markdown 集計。--ci は自由記述を出力しない。"""
import argparse
from collections import Counter
import sys

import yaml

from cases import load_cases, summarize
from check_tracking import taxonomy


STATUS = {"identified": "特定", "specified": "方針定義", "modeled": "モデル化",
          "proved": "証明済み", "tested": "試験済み", "accepted_risk": "リスク受容",
          "resolved": "解決済み"}
CHECKS = {"lean": "形式検証", "unit_test": "単体試験",
          "integration_test": "統合試験", "benchmark": "性能試験"}


def literal(text):
    # One Markdown code span per cell. No raw delimiters or line breaks.
    return "`" + " ".join(text.split()).translate(str.maketrans("`|\\<>", "｀｜＼＜＞")) + "`"


def table(headers, rows):
    yield "| " + " | ".join(headers) + " |"
    yield "|---" + "|---:" * (len(headers) - 1) + "|"
    for row in rows:
        yield "| " + " | ".join(map(str, row)) + " |"


def dashboard(rows, labels, ci=False):
    totals = summarize(rows)
    gaps = [r for r in rows if any(v["required"] and v["status"] != "passed"
                                   for v in r["verification"].values())]
    lines = [
        "## 反例台帳の進捗", "",
        f"全{len(rows)}件のうち、公開阻害指定は **{totals['blockers']}件**、"
        f"必要な検証が未完了の反例は **{len(gaps)}件**。両者は重複する場合があります。", "",
        "証明・試験・リスク受容と解決を区別します。公開阻害指定が0件でも公開には別途承認が必要です。",
    ]
    for field, heading, names in (("scope", "対象", labels["scopes"]),
                                  ("category", "主カテゴリ", labels["categories"])):
        lines += ["", f"### {heading}別", ""]
        if field == "scope":
            lines += ["共通分は独立して数えます。形式別の公開確認では共通の阻害指定も含めます。", ""]
        counts = []
        for slug, label in names.items():
            group = summarize([r for r in rows if r[field] == slug])
            counts.append([slug if ci else literal(label), group["total"],
                           *(group["priority"].get(k, 0) for k in ("P0", "P1", "P2")),
                           sum(r[field] == slug for r in gaps), group["blockers"]])
        lines += table([heading, "件数", "P0", "P1", "P2", "検証未完了", "公開阻害"], counts)
    lines += ["", "### 状態別", ""]
    lines += table(["状態", "件数"], [(label, totals["status"].get(k, 0)) for k, label in STATUS.items()])
    lines += ["", "### 検証別", "", "反例ごとに複数の検証があるため、行をまたいだ合計は反例数と異なります。", ""]
    checks = []
    for kind, label in CHECKS.items():
        counts = Counter(r["verification"][kind]["status"] for r in rows)
        checks.append([label, *(counts[k] for k in ("pending", "blocked", "failed", "passed", "not_required"))])
    lines += table(["検証", "待ち", "実施不可", "失敗", "合格", "対象外"], checks)
    if totals["blockers"] and not ci:
        lines += ["", "### 公開阻害の指定一覧", ""]
        for r in sorted(rows, key=lambda r: r["priority"]):
            if r["release_blocker"]:
                lines.append(f"- {literal(r['id'])}　{r['priority']}　{r['scope']}　{literal(r['title'])}")
    return "\n".join(lines)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ci", action="store_true", help="CI向けに集計値と分類キーのみ表示")
    args = cli.parse_args()
    try:
        print(dashboard(load_cases(), taxonomy(), args.ci))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, yaml.YAMLError) as exc:
        print("反例台帳を検証できませんでした。" if args.ci else str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
