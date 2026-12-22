"""Non-blocking suggestions. The coordinator calls these under the work lock.

The ledger is portable and outside verification inputs. Never treat an idea as
an instruction, an approved task, or a replacement for a blocking finding.
"""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from uuid import uuid4

from . import scoring


ACTIONS = ("propose", "proposals", "triage", "score", "scores")
OPEN = ("pending", "candidate", "deferred")
DECISIONS = ("candidate", "deferred", "declined", "implemented")
FIELDS = ("idea", "basis", "check")
FORECAST = ("metric", "predicted", "method")
MARKER = "改善提案｜"
# Improvement goals are independent of the project's defect categories.
CATEGORIES = ("機能", "仕様準拠", "表示品質", "性能", "安全性", "使いやすさ",
              "保守性", "テスト", "ハーネス", "ドキュメント", "その他")
LEGACY = "未分類"
FORMAT = MARKER + "カテゴリ｜案｜効果の根拠｜確認方法｜指標｜予測値｜測り方"


def commands(sub, plan):
    scoring.commands(sub)
    add = sub.add_parser("propose", help="担当者の改善案を記録する")
    add.add_argument("task")
    add.add_argument("actor")
    note_option(add, FIELDS)
    add.add_argument("--category", choices=CATEGORIES, help="主な改善目的を1つ選択")
    add.add_argument("--metric", help="必須。測る指標")
    add.add_argument("--predicted", help="必須。予測値と単位")
    add.add_argument("--method", help="必須。測り方")
    _scope_options(add)
    show = sub.add_parser("proposals", help="未完了の改善案を一覧する")
    show.add_argument("--all", action="store_true")
    show.add_argument("--task")
    show.add_argument("--id")
    show.add_argument("--category", choices=(*CATEGORIES, LEGACY))
    decide = sub.add_parser("triage", help="開発・承認とは独立した提案の判断")
    decide.add_argument("id")
    decide.add_argument("actor")
    decide.add_argument("decision", choices=DECISIONS)
    decide.add_argument("reason")
    plan.add_argument("--with-proposals", action="store_true")


def note_option(cmd, fields=("note",)):
    for field in fields:
        cmd.add_argument(field, nargs="?")
    help_text = "UTF-8 の返信ファイル。- は標準入力"
    if fields == FIELDS:
        help_text += "。案、根拠、確認方法を順に1行ずつ指定"
    cmd.add_argument("--note-file", metavar="PATH", help=help_text)


def read_note(args):
    """Resolve the legacy arguments or read one reply before locking the board."""
    if not hasattr(args, "note_file"):
        return
    fields = FIELDS if args.action == "propose" else ("note",)
    supplied = [getattr(args, key) is not None for key in fields]
    if args.note_file is None:
        if not all(supplied):
            raise ValueError("provide " + " ".join(fields) + " or --note-file PATH")
        return
    if any(supplied):
        raise ValueError("cannot combine positional text and --note-file")
    if args.note_file == "-":
        data = getattr(sys.stdin, "buffer", sys.stdin).read()
    else:
        data = Path(args.note_file).read_bytes()
    text = data.decode("utf-8") if isinstance(data, bytes) else data
    if args.action == "propose":
        lines = text.splitlines()
        if len(lines) != len(FIELDS):
            raise ValueError("expected three lines: idea, basis, check")
        args.idea, args.basis, args.check = lines
    else:
        args.note = text


def _scope_options(cmd):
    cmd.add_argument("--subtask", action="append", metavar="ID", help="全提案に共通する分担IDを1つ指定")
    cmd.add_argument("--file", action="append", metavar="PATH", help="全提案の対象ファイル。複数指定可")


def feedback_option(cmd):
    cmd.add_argument("--used-feedback", nargs=2, metavar=("ID|none", "REASON"),
                     help="参考情報を受け取った場合は使用したIDまたはnoneと理由を指定")


def option(cmd):
    _scope_options(cmd)
    fields = ("IDEA", "BASIS", "CHECK", "METRIC", "PREDICTED", "METHOD")
    cmd.add_argument("--proposal", action="append", nargs=len(fields), metavar=fields,
                     help="カテゴリなしの改善案、根拠、確認方法、指標、予測値、測り方")
    cmd.add_argument("--categorized-proposal", dest="proposal", action="append", nargs=len(fields)+1,
                     metavar=("CATEGORY", *fields), help="カテゴリ付き改善案。複数指定可")


def clean(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 500 or not value.strip().replace("　", " ").isprintable():
        raise ValueError("proposal fields require 1–500 printable characters")
    return value.strip()


def _paths(paths):
    if (not isinstance(paths, list) or not paths
            or any(not isinstance(p, str) or not p.strip() or p.strip() != p
                   or Path(p).is_absolute() or ".." in Path(p).parts or not Path(p).parts
                   or Path(p).as_posix() != p for p in paths)
            or len(set(paths)) != len(paths)):
        raise ValueError("expected distinct nonempty relative proposal files")
    return paths


def scope_files(task, subtask=None, files=None):
    """Resolve a single scope against the assignment, never the working directory."""
    if subtask is None and files is None:
        return task["files"]
    allowed = _paths(task["files"])
    if subtask is not None:
        children = task.get("subtasks")
        if not isinstance(children, list) or any(not isinstance(c, dict) for c in children):
            raise ValueError("expected declared subtasks")
        ids = [c.get("id") for c in children]
        if (any(clean(k) != k for k in ids) or len(set(ids)) != len(ids)
                or subtask not in ids):
            raise ValueError("unknown or ambiguous subtask")
        child = _paths(children[ids.index(subtask)].get("files"))
        if not set(child) <= set(allowed):
            raise ValueError("subtask files outside parent")
        allowed = child
    if files is None:
        return allowed
    chosen = set(_paths(files))
    if not chosen <= set(allowed):
        raise ValueError("proposal files outside assignment")
    return [name for name in allowed if name in chosen]


def scope_info(item):
    if "subtask" in item:
        return dict(subtask=item["subtask"], files=item["files"])
    if item.get("file_scoped"):
        return dict(file_scoped=True, files=item["files"])
    return {}


def _in_scope(item, task):
    if item["task"] == task["id"] and "subtask" in task and "subtask" in item:
        if task["subtask"] != item["subtask"]:
            return False
    if "subtask" in task or "subtask" in item or item.get("file_scoped"):
        if "files" not in task and "subtask" not in task:
            return item["task"] == task["id"]  # Parent-only completion or pending status.
        return not set(item.get("files", ())).isdisjoint(task.get("files", ()))
    return True


def relevant(item, task):
    return _in_scope(item, task) and (item["task"] == task["id"] or any(
        not set(item.get(k, ())).isdisjoint(task.get(k, ())) for k in ("files", "cases")))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Board:
    def __init__(self, path, *, root=None, command=("python3", "-m", "harness")):
        self.command = command
        self.root = root or path.parent
        self.path = path
        if path.resolve() != path:
            raise ValueError("proposal ledger must be a local file")
        self.items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(self.items, list):
            raise ValueError("expected proposal list")
        self.uncategorized = set()
        seen = set()
        for item in self.items:
            if not isinstance(item, dict):
                raise ValueError("invalid proposal")
            version = item.get("version", 1)
            if type(version) is not int or version not in (1, 2):
                raise ValueError("unsupported proposal version")
            if version == 2:
                for field in FORECAST:
                    clean(item.get(field))
            elif any(field in item for field in FORECAST):
                raise ValueError("forecast requires proposal version 2")
            if item.get("category", LEGACY) not in (*CATEGORIES, LEGACY):
                raise ValueError("invalid proposal category")
            for key in ("id", "task", "author", "peer", "created", *FIELDS):
                clean(item.get(key))
            if (item["id"] in seen or item.get("status") not in (*OPEN, "declined", "implemented")
                    or not isinstance(item.get("history"), list)
                    or not all(isinstance(item.get(k), list) and all(isinstance(v, str) for v in item[k])
                               for k in ("files", "cases"))):
                raise ValueError("invalid or duplicate proposal")
            if "subtask" in item and clean(item["subtask"]) != item["subtask"]:
                raise ValueError("invalid subtask ID")
            if "file_scoped" in item and (item["file_scoped"] is not True or "subtask" in item):
                raise ValueError("invalid file scope")
            if scope_info(item):
                _paths(item["files"])
            if "category" not in item:
                self.uncategorized.add(item["id"])
                item["category"] = LEGACY
            scoring.validate(item, clean)
            seen.add(item["id"])
        self.added = []

    def save(self, *, staging=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=staging or self.path.parent, delete=False) as tmp:
            # A default for display must not migrate old records on the next append.
            rows = [({k: v for k, v in item.items() if k != "category"}
                     if item["id"] in self.uncategorized and item["category"] == LEGACY else item)
                    for item in self.items]
            json.dump(rows, tmp, ensure_ascii=False, indent=2)
            tmp.write("\n")
        Path(tmp.name).replace(self.path)

    def capture(self, args, state):
        entries = list(getattr(args, "proposal", None) or ())
        if hasattr(args, "proposal") and MARKER in args.note:
            # Only explicit, standalone records count. Keep them out of review hints.
            from_file = getattr(args, "note_file", None) is not None
            note = []
            for line in args.note.splitlines(keepends=from_file):
                if line.strip().startswith(MARKER):
                    fields = line.strip().removeprefix(MARKER).split("｜")
                    # A missing field after a category must not shift the remaining values.
                    if len(fields) not in (6, 7) or (len(fields) == 6 and fields[0].strip() in CATEGORIES):
                        raise ValueError("expected " + FORMAT)
                    entries.append(fields)
                else:
                    note.append(line)
            args.note = ("" if from_file else "\n").join(note)
        if args.action == "propose":
            if any(getattr(args, field) is None for field in FORECAST):
                raise ValueError("provide --metric, --predicted and --method")
            prefix = [args.category] if args.category else []
            entries = [prefix + [getattr(args, field) for field in (*FIELDS, *FORECAST)]]
        subtask_ids = getattr(args, "subtask", None)
        files = getattr(args, "file", None)
        if subtask_ids is not None and len(subtask_ids) != 1:
            raise ValueError("expected a single subtask")
        subtask = subtask_ids[0] if subtask_ids else None
        if not entries:
            if subtask is not None or files is not None:
                raise ValueError("scope requires a proposal")
            return
        row = state.get(args.task)
        if (not row or row["stage"] not in ("develop", "revise", "review")
                or args.actor not in (row["dev"], row["reviewer"])):
            raise ValueError("proposal requires an active task and assigned participant")
        task = row["task"]
        selected = scope_files(task, subtask, files)
        scope = {}
        if subtask is not None:
            scope = dict(subtask=subtask, files=selected)
        elif files is not None:
            scope = dict(file_scoped=True, files=selected)
        for entry in entries:
            category = LEGACY
            if len(entry) == 7:
                category = clean(entry[0])
                if category not in CATEGORIES:
                    raise ValueError("改善カテゴリは次から選択してください " + "、".join(CATEGORIES))
                entry = entry[1:]
            values = dict(zip(FIELDS, map(clean, entry[:3]), strict=True))
            forecast = dict(zip(FORECAST, map(clean, entry[3:]), strict=True))
            key = dict(task=task["id"], author=args.actor, **values)
            existing = next((p for p in self.items if p.get("version") == 2
                             and all(p[k] == v for k, v in key.items())
                             and scope_info(p) == scope), None)
            if existing is None:
                peer = row["reviewer"] if args.actor == row["dev"] else row["dev"]
                existing = dict(version=2, **forecast, id=uuid4().hex, created=now(), status="pending", peer=peer,
                                category=category, files=selected, cases=task.get("cases", []), history=[], **key)
                existing.update(scope)
                self.items.append(existing)
            elif any(existing[k] != v for k, v in forecast.items()):
                raise ValueError("proposal forecast cannot be changed")
            elif existing["category"] == LEGACY:
                existing["category"] = category
            elif category not in (LEGACY, existing["category"]):
                raise ValueError("same proposal already classified as " + existing["category"])
            if existing["id"] not in self.added:
                self.added.append(existing["id"])

    def active(self):
        return [p for p in self.items if p["status"] in OPEN]

    def dispatch(self, args):
        if args.action == "propose":
            self.save()
            return next(p for p in self.items if p["id"] == self.added[0])
        if args.action == "scores":
            return scoring.report(self.items)
        if args.action == "proposals":
            return [p for p in (self.items if args.all else self.active())
                    if (args.task is None or p["task"] == args.task)
                    and (args.id is None or p["id"] == args.id)
                    and (args.category is None or p["category"] == args.category)]
        item = next((p for p in self.items if p["id"] == args.id), None)
        if not item or args.actor == item["author"] or args.actor not in (item["peer"], "coordinator"):
            raise ValueError("requires proposal ID and independent peer or coordinator")
        if args.action == "score":
            scoring.record(item, args, now(), clean, self.root)
            self.save()
            return dict(id=item["id"], **scoring.summary(item))
        if (item["status"] not in OPEN or item["status"] == args.decision
                or (args.decision == "implemented" and item["status"] != "candidate")):
            raise ValueError("invalid proposal transition")
        item["history"].append(dict(actor=args.actor, decision=args.decision,
                                    reason=clean(args.reason), at=now()))
        item["status"] = args.decision
        self.save()
        return item

    def feedback(self, task):
        """Advisory only. Prefer matching cases, then critical, then hits, then latest actual."""
        cases, files = set(task.get("cases", [])), set(task.get("files", []))
        best = item = None
        for p in self.items:
            actual = p.get("scores", {}).get("actual")
            if not actual or p["status"] != "implemented" or p["task"] == task["id"]:
                continue
            # Disjoint named cases cannot match merely by touching a shared file.
            by_case = bool(cases and p["cases"])
            unrelated = cases.isdisjoint(p["cases"]) if by_case else files.isdisjoint(p["files"])
            if unrelated or not _in_scope(p, task):
                continue
            rank = (by_case, bool(scoring.summary(p)["critical"]), actual.get("hit") == "yes", actual["at"])
            if best is None or rank >= best:  # Later ledger entry breaks ties.
                best, item = rank, p
        if item is None:
            return None

        def brief(text):
            return text if len(text) <= 200 else text[:199] + "…"

        # argv only. Neither the task nor the ID is executable shell text.
        command = [*self.command, "proposals", "--all", "--task=" + item["task"], "--id=" + item["id"]]
        actual = item["scores"]["actual"]
        scores = scoring.summary(item)
        if item.get("version") == 2:
            return dict(id=item["id"], task=item["task"], full_command=command,
                        idea=brief(item["idea"]), **scope_info(item),
                        check=brief(item["check"]), expected=scores["expected"], critical=scores["critical"],
                        retrospective=scores["retrospective"],
                        **{k: brief(scores[k]) if scores[k] else None
                           for k in (*FORECAST, "measured", "hit", "evidence")})
        return dict(id=item["id"], task=item["task"], full_command=command,
                    idea=brief(item["idea"]), **scope_info(item),
                    check=brief(item["check"]), reason=brief(actual["reason"]),
                    source=brief(actual["source"]), cost_basis=actual["cost_basis"],
                    **{k: scores[k] for k in ("expected", "actual", "delta", "critical", "retrospective")})

    @contextmanager
    def submission(self, args, state):
        """Bind the receipt to this attempt, including check failures and interruptions."""
        if args.action != "submit" or args.task not in state:
            yield
            return
        row = state[args.task]
        if "feedback" in row:
            offered = row["feedback"]["id"]
        elif args.used_feedback:
            # Legacy assignments have no snapshot. Only check an explicit response.
            offered = (self.feedback(row["task"]) or {}).get("id")
        else:
            offered = None
        if offered is None and args.used_feedback is None:
            yield
            return
        if not offered or not args.used_feedback or args.used_feedback[0] not in (offered, "none"):
            raise ValueError("expected --used-feedback with the offered ID or none and a reason")
        key, reason = args.used_feedback
        receipt = dict(version=3, offered=offered, id=key, reason=clean(reason))
        history = row["history"]
        start = len(history)
        try:
            yield
        finally:
            if len(history) > start:
                history[-1]["used_feedback"] = receipt

    def present(self, args, result, state=None):
        if args.action in ACTIONS or args.action == "metrics":
            return result
        active = self.active()
        if args.action == "plan":
            if args.with_proposals:
                return dict(tasks=result, proposals=active)
            if active:
                print(f"{len(active)} open proposals (plan --with-proposals)", file=sys.stderr)
            return result
        if args.action == "status":
            due = {"expected": [p["id"] for p in active if "expected" not in p.get("scores", {})],
                   "actual": [p["id"] for p in self.items if p["status"] == "implemented"
                              and "actual" not in p.get("scores", {})]}
            return dict(result, proposals=active, scores_due=due, open_by_category=dict(Counter(p["category"] for p in active)))
        task = result.get("task")
        if isinstance(task, str):
            task = {"id": task}
        if task:
            matches = [p for p in reversed(active) if relevant(p, task)]
            matches.sort(key=lambda p: p["task"] != task["id"])
            result["untrusted_proposals"] = [
                dict({k: p[k] for k in ("id", "task", "status", "category", "idea")},
                     assessment=scoring.summary(p), **scope_info(p)) for p in matches[:3]]
            if "agent" in result:
                feedback = self.feedback(task)
                if state is not None and result.get("stage") in ("develop", "revise"):
                    # Only developer handoffs establish the next submit obligation.
                    state[task["id"]]["feedback"] = dict(version=3, id=feedback["id"] if feedback else None)
                if feedback:
                    result["untrusted_feedback"] = feedback
                result["proposal_prompt"] = (
                    f"改善案があれば作業中でも親へ1行ずつ「{FORMAT}」の形式で返す。"
                    f"主な改善目的を1つ選ぶ（{'、'.join(CATEGORIES)}）。"
                    "提案は参考情報。担当外の実装はしない。不具合や阻害事項は別に報告する。")
        result["open_proposals"] = len(active)
        if self.added:
            result["proposal_ids"] = self.added
        return result
