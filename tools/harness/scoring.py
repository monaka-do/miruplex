"""Versioned, advisory proposal ratings. Decisions remain separate."""
WEIGHTS = dict(impact=30, evidence=20, reach=15, efficiency=15, safety=10, testability=10)
REASONS = ("security", "data-loss", "major-spec")
STAGES = ("expected", "actual")


def commands(sub):
    cmd = sub.add_parser("score", help="提案者以外が期待値と実績を別に記録する")
    cmd.add_argument("id")
    cmd.add_argument("actor")
    cmd.add_argument("phase", choices=STAGES)
    cmd.add_argument("ratings", type=int, nargs=6, metavar="N",
                     help="各0～5点。改善効果、根拠、波及、費用対効果、変更の安全性、検証可能性の順")
    cmd.add_argument("--reason", required=True, help="判断理由と測定上の制限")
    cmd.add_argument("--source", required=True, help="提案時の根拠または実装後の検証記録")
    cmd.add_argument("--retrospective", action="store_true", help="判断後に再構成した期待値")
    cmd.add_argument("--critical", choices=REASONS, help="点数を問わず優先する理由")
    cmd.add_argument("--cost-basis", choices=("estimate", "measured"), default="estimate")
    sub.add_parser("scores", help="全提案の期待値・実績・差と未採点の一覧")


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


def validate(item, clean):
    scores = item.get("scores", {})
    if not isinstance(scores, dict) or set(scores).difference(STAGES):
        raise ValueError("invalid proposal scores")
    if "actual" in scores and ("expected" not in scores or item["status"] != "implemented"):
        raise ValueError("actual requires an implemented proposal with an expectation")
    for phase, record in scores.items():
        if (not isinstance(record, dict) or record.get("version") != 1
                or record.get("actor") == item["author"] or record.get("actor") not in (item["peer"], "coordinator")
                or record.get("critical") not in (None, *REASONS)
                or record.get("cost_basis") not in ("estimate", "measured")
                or type(record.get("retrospective")) is not bool
                or (phase == "actual" and record["retrospective"])
                or record.get("total") != total(record.get("ratings"))):
            raise ValueError("invalid score record")
        for field in ("source", "reason", "at"):
            clean(record.get(field))


def record(item, args, at, clean):
    phase = args.phase
    scores = item.setdefault("scores", {})
    if phase in scores:
        raise ValueError("score already recorded; original ratings are immutable")
    if phase == "expected" and item["status"] != "pending" and not args.retrospective:
        raise ValueError("after triage use --retrospective for reconstructed expectations")
    if phase == "actual" and (item["status"] != "implemented" or "expected" not in scores
                              or args.retrospective):
        raise ValueError("actual requires an implemented proposal with an expectation")
    ratings = dict(zip(WEIGHTS, args.ratings, strict=True))
    scores[phase] = dict(version=1, actor=args.actor, at=at, retrospective=args.retrospective,
                         ratings=ratings, total=total(ratings), critical=args.critical,
                         reason=clean(args.reason), source=clean(args.source), cost_basis=args.cost_basis)
    validate(item, clean)


def summary(item):
    scores = item.get("scores", {})
    expected = scores.get("expected", {}).get("total")
    actual = scores.get("actual", {}).get("total")
    critical = next((s["critical"] for s in scores.values() if s.get("critical")), None)
    priority = "点数にかかわらず優先対応" if critical else (
        recommendation(expected) if expected is not None else None)
    return dict(expected=expected, actual=actual, delta=None if actual is None else actual-expected,
                retrospective=scores.get("expected", {}).get("retrospective"),
                critical=critical, recommendation=priority)


def report(items):
    return [dict(id=p["id"], task=p["task"], category=p["category"], idea=p["idea"],
                 status=p["status"], **summary(p)) for p in items]
