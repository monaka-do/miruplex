"""反例台帳の検索・集計。公開阻害指定の確認と公開承認は別の判断。"""
import argparse
from collections import Counter
import json

import yaml
from check_tracking import check, load, taxonomy


def load_cases():
    data = load("tracking/cases.yaml")
    check(data)
    return data["cases"]


def select(rows, scope=None, category=None, tag=None, priority=None, status=None,
           verification=(), search=None, blockers=False):
    """Exact filters intersect. Search by ID or title, case insensitive."""
    fields = dict(scope=scope, category=category, priority=priority, status=status)
    checks = [v.split("=") for v in verification]
    term = (search or "").casefold()
    return [
        r for r in rows
        if all(v is None or r[k] == v for k, v in fields.items())
        and (tag is None or tag in r["tags"])
        and (not blockers or r["release_blocker"])
        and all(r["verification"][k]["status"] == v for k, v in checks)
        and (term in r["id"].casefold() or term in r["title"].casefold())
    ]


def summarize(rows):
    return dict(total=len(rows), blockers=sum(r["release_blocker"] for r in rows),
                **{k: dict(sorted(Counter(r[k] for r in rows).items()))
                   for k in ("scope", "category", "status", "priority")})


def release_blockers(rows, scope):
    if scope not in taxonomy()["scopes"]:
        raise ValueError("不明な公開対象")
    return [r for r in rows if r["release_blocker"] and r["scope"] in {"shared", scope}]


def brief(row):
    return {k: row[k] for k in ("id", "scope", "category", "tags", "priority",
                                "status", "release_blocker", "title")}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    try:
        labels = taxonomy()
        cli.add_argument("--scope", choices=labels["scopes"])
        cli.add_argument("--category", choices=labels["categories"])
        cli.add_argument("--tag", choices=labels["tags"] | labels["categories"])
        cli.add_argument("--priority", choices=labels["priorities"])
        cli.add_argument("--status", choices=("identified", "specified", "modeled", "proved",
                                             "tested", "accepted_risk", "resolved"))
        cli.add_argument("--verification", action="append", default=[], metavar="KIND=STATUS",
                         help="例 unit_test=passed （複数指定は全条件一致）")
        cli.add_argument("--search", help="IDまたは件名の部分一致")
        cli.add_argument("--blockers", action="store_true", help="公開阻害指定のみ")
        cli.add_argument("--summary", action="store_true")
        cli.add_argument("--json", action="store_true")
        cli.add_argument("--check-release", choices=labels["scopes"], action="append",
                         help="対象と共通の公開阻害指定があれば終了コード1。併用は --json のみ")
        args = vars(cli.parse_args(argv))
        machine = args.pop("json")
        summary = args.pop("summary")
        release = args.pop("check_release")
        if release and (len(release) != 1 or summary or any(
                v is not None and v is not False and v != [] for v in args.values())):
            cli.error("--check-release は1対象に限り、--json のみ併用できます")
        for expr in args["verification"]:
            kind, _, outcome = expr.partition("=")
            if kind not in ("lean", "unit_test", "integration_test", "benchmark") or outcome not in (
                    "pending", "blocked", "passed", "failed", "not_required"):
                cli.error(f"不正な検証条件 {expr!r}")

        rows = load_cases()
        if release:
            found = release_blockers(rows, release[0])
            notice = f"{release[0]}（共通を含む）の公開阻害指定 {len(found)}件。公開承認には別途レビューが必要です。"
            result = dict(scope=release[0], blockers=list(map(brief, found)), notice=notice)
        else:
            found = select(rows, **args)
            notice = f"該当 {len(found)}件"
            result = summarize(found) if summary else list(map(brief, found))
        if machine:
            print(json.dumps(result, ensure_ascii=False))
        elif summary:
            print(f"該当 {result['total']}件　公開阻害指定 {result['blockers']}件")
            for field in ("scope", "category", "priority", "status"):
                print(field, " ".join(f"{key}={n}" for key, n in result[field].items()))
        else:
            print(notice)
            for r in found:
                print(r["id"], r["priority"], r["scope"], r["category"], r["status"],
                      "公開阻害" if r["release_blocker"] else "-", r["title"])
        return 1 if release and found else 0
    except (OSError, ValueError, TypeError, AttributeError, KeyError, yaml.YAMLError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
