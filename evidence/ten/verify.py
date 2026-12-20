"""Independent completeness check. Compare a blockers.py receipt with BOTH current builds."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/'tests/ooxml'))
from blockers import hashes


def verify(proof):
    if proof["assets"] != hashes():
        raise ValueError("build changed")
    version = "ten-"+sha256(json.dumps(proof["assets"],sort_keys=True).encode()).hexdigest()[:20]
    if proof["version"] != version:
        raise ValueError("wrong version")
    requests = 0
    for engine in ("legacy","common"):
        expected = {156:2,157:5,158:1,159:5,160:1,161:2,162:2,163:4}
        if engine=="common":
            expected.update({166:8,167:5})
        counts = Counter()
        seen = set()
        for row in proof[engine]:
            key = row["strict"],row["id"],row["case"]
            if key in seen or row["wasm"] is not True or row["worker_dom_selection_ax"] != [390,1100]:
                raise ValueError(key)
            seen.add(key)
            counts[key[:2]] += 1
            ranges = ["A1:H20","B2:C2"] if row["id"]=="CT-166" else []
            if row["ranges"] != ranges:
                raise ValueError("missing clipped range")
            requests += 2*max(1,len(ranges))
        if counts != {(s,f"CT-{n}"):num for s in (False,True) for n,num in expected.items()}:
            raise ValueError(counts)
    if requests != 260:
        raise ValueError(requests)
    return version


if __name__=="__main__":
    data = json.loads(Path(sys.argv[1]).read_text())
    version = verify(data)
    # A falsey clipped reply would cause the original probe to omit the second request.
    missing = deepcopy(data)
    next(r for r in missing["common"] if r["id"]=="CT-166")["ranges"]=[]
    try:
        verify(missing)
    except ValueError as err:
        if str(err)!="missing clipped range":
            raise
    else:
        raise RuntimeError("incomplete proof accepted")
    print(version,"PASS assets, 260 requests, missing range rejected")
