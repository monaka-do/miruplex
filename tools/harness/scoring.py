"""Versioned, advisory proposal ratings. Decisions remain separate."""
from pathlib import Path

HITS = ("yes", "no", "unmeasurable")
WEIGHTS = dict(impact=30, evidence=20, reach=15, efficiency=15, safety=10, testability=10)
REASONS = ("security", "data-loss", "major-spec")
STAGES = ("expected", "actual")


def commands(sub):
    cmd = sub.add_parser("score", help="提案者以外が期待値と実績を別に記録する")
    cmd.add_argument("id")
    cmd.add_argument("actor")
    cmd.add_argument("phase", choices=STAGES)
    cmd.add_argument("ratings", type=int, nargs="*", metavar="N",
                     help="各0～5点。改善効果、根拠、波及、費用対効果、変更の安全性、検証可能性の順")
    cmd.add_argument("--reason", help="判断理由と測定上の制限")
    cmd.add_argument("--source", help="提案時の根拠または実装後の検証記録")
    cmd.add_argument("--retrospective", action="store_true", help="判断後に再構成した期待値")
    cmd.add_argument("--critical", choices=REASONS, help="点数を問わず優先する理由")
    cmd.add_argument("--cost-basis", choices=("estimate", "measured"))
    cmd.add_argument("--measured", help="実測値。測定不能の場合のみ省略可")
    cmd.add_argument("--hit", choices=HITS, help="予測の的中、外れ、測定不能")
    cmd.add_argument("--evidence", help="検証記録のプロジェクト相対パス")
    sub.add_parser("scores", help="全提案の期待値・実績と予測的中率・測定不能率")


def recommendation(total):
    for minimum, label in ((85, "優先採用候補"), (70, "採用候補"), (50, "追加調査"), (30, "保留")):
        if total >= minimum:
            return label
    return "見送り候補"


def total(ratings):
    if (not isinstance(ratings, dict) or ratings.keys() != WEIGHTS.keys()
            or any(type(n) is not int or not 0 <= n <= 5 for n in ratings.values())):
        raise ValueError("six integer ratings from 0 to 5 required")
    return sum(ratings[key] * weight for key, weight in WEIGHTS.items()) // 5


def validate_measurement(record, clean):
    keys = {"version", "actor", "at", "hit", "measured", "evidence"}
    if (record.keys() - {"reason"} != keys or record["version"] != 2 or record["hit"] not in HITS):
        raise ValueError("expected a version 2 measurement")
    if record["hit"] != "unmeasurable" or record["measured"] is not None:
        clean(record["measured"])
    if "reason" in record:
        clean(record["reason"])
    path = Path(clean(record["evidence"]))
    if not path.parts or path.is_absolute() or ".." in path.parts or path.as_posix() != record["evidence"]:
        raise ValueError("expected relative evidence path")


def validate(item, clean):
    scores = item.get("scores", {})
    if not isinstance(scores, dict) or set(scores).difference(STAGES):
        raise ValueError("invalid proposal scores")
    if "actual" in scores and ("expected" not in scores or item["status"] != "implemented"):
        raise ValueError("actual requires an implemented proposal with an expectation")
    for phase, record in scores.items():
        if (not isinstance(record, dict) or record.get("actor") == item["author"]
                or record.get("actor") not in (item["peer"], "coordinator")):
            raise ValueError("invalid score record")
        clean(record.get("at"))
        if phase == "actual" and item.get("version") == 2:
            validate_measurement(record, clean)
            continue
        if (record.get("version") != 1 or record.get("critical") not in (None, *REASONS)
                or record.get("cost_basis") not in ("estimate", "measured")
                or type(record.get("retrospective")) is not bool
                or (phase == "actual" and record["retrospective"])
                or record.get("total") != total(record.get("ratings"))):
            raise ValueError("invalid score record")
        for field in ("source", "reason"):
            clean(record.get(field))


def record(item, args, at, clean, root):
    phase = args.phase
    scores = item.setdefault("scores", {})
    if phase in scores:
        raise ValueError("score already recorded; original ratings are immutable")
    if phase == "expected" and item["status"] != "pending" and not args.retrospective:
        raise ValueError("after triage use --retrospective for reconstructed expectations")
    if phase == "actual" and (item["status"] != "implemented" or "expected" not in scores
                              or args.retrospective):
        raise ValueError("actual requires an implemented proposal with an expectation")
    if phase == "actual" and item.get("version") == 2:
        if args.ratings or args.source is not None or args.critical or args.cost_basis:
            raise ValueError("record a measurement instead of ratings")
        result = dict(version=2, actor=args.actor, at=at, hit=args.hit,
                      measured=clean(args.measured) if args.measured is not None else None,
                      evidence=clean(args.evidence))
        if args.reason is not None:
            result["reason"] = clean(args.reason)
        validate_measurement(result, clean)
        path = root/result["evidence"]
        # An exported ledger can outlive the local log. Check the file only at entry.
        if path.resolve() != path or not path.is_file():
            raise ValueError("expected an existing local evidence file")
    else:
        if any(v is not None for v in (args.hit, args.measured, args.evidence)) or len(args.ratings) != 6:
            raise ValueError("expected six ratings, --reason and --source")
        ratings = dict(zip(WEIGHTS, args.ratings, strict=True))
        result = dict(version=1, actor=args.actor, at=at, retrospective=args.retrospective,
                      ratings=ratings, total=total(ratings), critical=args.critical,
                      reason=clean(args.reason), source=clean(args.source), cost_basis=args.cost_basis or "estimate")
    scores[phase] = result
    validate(item, clean)


def summary(item):
    scores = item.get("scores", {})
    expected = scores.get("expected", {}).get("total")
    actual = scores.get("actual", {}).get("total")
    critical = next((s["critical"] for s in scores.values() if s.get("critical")), None)
    priority = "点数にかかわらず優先対応" if critical else (
        recommendation(expected) if expected is not None else None)
    result = dict(expected=expected, retrospective=scores.get("expected", {}).get("retrospective"),
                  critical=critical, recommendation=priority)
    if item.get("version") == 2:
        result.update({k: item[k] for k in ("metric", "predicted", "method")})
        result.update({k: scores.get("actual", {}).get(k) for k in ("measured", "hit", "evidence")})
    else:
        result.update(actual=actual, delta=None if actual is None else actual-expected)
    return result


def report(items):
    rows = [dict(id=p["id"], task=p["task"], category=p["category"], idea=p["idea"],
                 status=p["status"], **summary(p)) for p in items]
    counts = dict.fromkeys(HITS, 0)
    for row in rows:
        if row.get("hit"):
            counts[row["hit"]] += 1
    measured = counts["yes"] + counts["no"]
    total_records = measured + counts["unmeasurable"]
    return dict(items=rows, counts=counts, hit_rate=counts["yes"]/measured if measured else None,
                unmeasurable_rate=counts["unmeasurable"]/total_records if total_records else None)
