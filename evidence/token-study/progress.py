"""Offline replay of ONE saved joint/status.json. No work.py calls."""
from pathlib import Path
from collections import Counter
import hashlib, json, re, subprocess

here = Path("target/token-study")
source = here / "status.json"
raw = source.read_bytes()
original = raw.decode()
data = json.loads(original)
tasks = data["active_and_done"]
proposals = data["proposals"]
target = "joint-trial"
assert len(proposals) == len({p["id"] for p in proposals})

def compact(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"))

# Exclude only formatting whitespace. Verify against original UTF-8 spelling.
small = compact(data)
assert re.sub(r'"(?:[^"\\]|\\.)*"|\s+', lambda m: m[0] if m[0][0]=='"' else '',original)==small

def extract(row, keys):
    return {k:row[k] for k in keys if k in row}

def entry(row):
    brief=extract(row,["stage","dev","reviewer","checks"])
    if "subtasks" in row["task"]:
        brief["subtasks"]=[extract(x,["id","dev","reviewer"]) for x in row["task"]["subtasks"]]
    if row["stage"]!="done":
        brief.update(id=row["task"]["id"], history=row["history"])
    # Preserve explicit evidence references in notes, not just command logs.
    paths=sorted(set(re.findall(r'evidence/[A-Za-z0-9._/-]+',compact(row["history"]))))
    if paths:
        brief["evidence"]=paths
    return brief

def proposal(p):
    row=extract(p,["id","task","status","author","peer","category","idea"])
    row["reason"]=p["history"][-1]["reason"]
    return row

brief = {
    "active_and_done":{k:entry(t) for k,t in tasks.items()},
    "pending":data["pending"],"proposals":[proposal(p) for p in proposals],
    "scores_due":data["scores_due"],"open_by_category":data["open_by_category"]
}
def detail(k):
    return {"active_and_done":{k:tasks[k]}, "proposals":[p for p in proposals if p["task"]==k]}

# Check serialized payloads, including unabridged recovery for every valid key.
b=json.loads(compact(brief))
assert b.keys()==data.keys() and b["active_and_done"].keys()==tasks.keys()
for k in ["pending","scores_due","open_by_category"]:
    assert b[k]==data[k]
for k,t in tasks.items():
    e=b["active_and_done"][k]
    for x in ["dev","reviewer","stage","checks"]:
        assert e.get(x)==t.get(x)
    for sub,saved in zip(t["task"].get("subtasks",[]),e.get("subtasks",[]),strict=True):
        assert all(saved[x]==sub[x] for x in ("id","dev","reviewer"))
    restored=json.loads(compact(detail(k)))
    assert restored["active_and_done"][k]==t
    assert restored["proposals"]==[p for p in proposals if p["task"]==k]
for p,v in zip(proposals,b["proposals"],strict=True):
    assert p["task"] in tasks
    assert all(v[x]==p[x] for x in ("id","task","status","author","peer","category","idea"))
    assert v["reason"]==p["history"][-1]["reason"]

texts=[original,small,compact(brief),compact(detail(target))]
full,mini,first,back=json.loads(subprocess.check_output(
    ["node",str(here/"count.cjs")],input=json.dumps(texts,ensure_ascii=False),text=True))
total=first+back
def savings(n,base):
    return {"tokens":base-n,"percent":round((base-n)*100/base,2)}
report={
    "source":"target/joint/status.json","snapshot":str(source),"sha256":hashlib.sha256(raw).hexdigest(),
    "encoding":"o200k_base","samples":1,"target":target,
    "tokens":{"full":full,"whitespace_only_removed":mini,"summary":first,
              "detail":back,"summary_plus_detail":total,"summary_plus_full_fallback":first+full},
    "savings":{"whitespace_vs_full":savings(mini,full),"first_vs_full":savings(first,full),
               "summary_plus_detail_vs_full":savings(total,full),"summary_plus_detail_vs_minified":savings(total,mini)},
    "verified":{"stages":dict(Counter(x["stage"] for x in tasks.values())),
        "developer_and_reviewer":len(tasks),"subtasks":len(tasks[target]["task"]["subtasks"]),
        "pending":len(data["pending"]),"scores_due":data["scores_due"],
        "checks_retained":sum("checks" in t for t in tasks.values()),
        "deferred_with_reason":sum(p["status"]=="deferred" for p in proposals),
        "category_counts":data["open_by_category"],"full_task_round_trips":len(tasks),
        "target_task_proposals":len(detail(target)["proposals"])},
    "limits":["単一の保存版の入力文字列の比較。実際の全文読取や人件費・会話・所要時間を計測していない。",
              "先読みは検証結果と証跡参照を残す。対象の詳細復帰は履歴・指紋・検証内容と関連提案全文を含み、重複も計上。",
              "ログ本体の存否・実行結果は別途未検証。未処理作業・採点待ちは空のため非空時の判断は未検証。"]}
(here/"progress.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
print(compact(report))
