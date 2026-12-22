"""Check recorded Phase 4.1 data, without turning local timings into CI gates."""
import json
import math
from pathlib import Path

root=Path(__file__).resolve().parents[1]
data=json.loads((root/"tests/fixtures/phase41/samples.json").read_text())
blocks=data["blocks"]
assert [b["tag"] for b in blocks]==list("abba")
for block in blocks:
    assert block["hashes"]==blocks[0]["hashes"]
    assert block["version"]==blocks[0]["version"]
    assert [r["scene"] for r in block["rows"]]==["first"]*10+["gallery","dense","uhd","text"]*20
    for r in block["rows"]:
        assert r["urls"]=={"gallery":12,"uhd":1}.get(r["scene"],0)
        assert 0<=r["decode"]<=r["dom"]<=r["frame"]
    assert block["dist"]==blocks[0 if block["tag"]=="a" else 1]["dist"]
assert {k for k,v in blocks[0]["dist"].items() if v!=blocks[1]["dist"][k]}=={"view.js"}
for tag in "ab":
    for scene in ["first","text","gallery","dense","uhd"]:
        rows=[r for b in blocks if b["tag"]==tag for r in b["rows"] if r["scene"]==scene]
        def pair(k):
            v=sorted(r[k] for r in rows)
            return "/".join(str(v[math.ceil(p*len(v))-1]) for p in [.5,.95])
        print(tag,scene,len(rows),*(k+"="+pair(k) for k in ["dom","frame","decode","wasm","media","svg"]))
print("OK ABBA samples, URL counts, screenshot hashes and build differences")
