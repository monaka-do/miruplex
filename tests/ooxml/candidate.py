"""Common preview candidate regression checks. No publishing or real documents."""
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

from delivery import (FILES, RELEASE, access, candidate, choose, hashes as file_hashes,
                      open_word, serve, snapshot)
from fixtures import word, excel, slides
from blockers import hashes
from word_gate import timing

OUT = RELEASE.parent / "gates"
ROOT = RELEASE.parents[1]
HERE = Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def switch_test(active):
    # The replacement set has its own app and worker generation. Test a stale open page
    # and a clean navigation at the same origin, then restore the complete active set.
    paused = RELEASE / "word-paused"
    files = snapshot(paused/"site", FILES)
    archive = (paused/"preview.zip").read_bytes()
    manifest = load(paused/"manifest.json")
    assert file_hashes(dict(files, **{"preview.zip":archive})) == manifest
    with ZipFile(BytesIO(archive)) as z:
        assert len(z.namelist()) == len(files) and all(z.read(k)==v for k,v in files.items())
    assert files["engine.wasm"] == active["engine.wasm"]
    assert files["_headers"] == active["_headers"]
    assert files["worker.js"] != active["worker.js"]
    with serve(active, True) as server, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        ctx = browser.new_context(service_workers="block")
        access(ctx,server)
        errors = []
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(server.url)
                  and r.request.method=="GET" else (errors.append("network"),r.abort()))
        page = ctx.new_page()
        page.on("pageerror",lambda _: errors.append("pageerror"))
        status, preview = page.locator("#status"), page.locator("#preview")
        open_word(page,server)
        server.inject = files
        choose(page,"sample.docx",word())
        expect(status).to_have_attribute("data-state","error")
        expect(preview).to_be_empty()
        assert page.goto(server.url).ok
        assert page.locator("#file").get_attribute("accept")==".xlsx,.pptx"
        server.events.clear()
        choose(page,"sample.docx",word())
        expect(status).to_contain_text("停止中")
        expect(preview).to_be_empty()
        assert not server.events
        # Also check the pause in the Worker, independently from the chooser.
        generation = re.search(rb'"([0-9a-f]{64})"',files["app.js"])[1].decode()
        response = page.evaluate("""generation=>new Promise((resolve,reject)=>{
          const w=new Worker('./worker.js');
          w.onmessage=e=>{w.terminate();resolve(e.data)};
          w.onerror=()=>reject(Error());
          w.postMessage({generation,request:{kind:1,file:new File(['x'],'x.docx'),index:0,range:''}});
        })""",generation)
        assert response=={"error":"unsupported"} and all(e[1]!="/engine.wasm" for e in server.events)
        for name, data, marker in [("data.xlsx",excel(),"図書室の利用状況"),
                                   ("data.pptx",slides(),"系列 1")]:
            choose(page,name,data)
            expect(status).to_have_attribute("data-state","ready")
            expect(preview).to_contain_text(marker)
        server.inject = {}
        open_word(page,server)
        assert not errors
        browser.close()
    return dict(manifest=manifest,stale="refused",docx="paused",direct_worker="refused",
                xlsx="ready",pptx="ready",restored="ready")


def validate_proof(proof, assets):
    assert proof["assets"]==assets
    total = 0
    for route in ("legacy","common"):
        per_class = {156:2,157:5,158:1,159:5,160:1,161:2,162:2,163:4}
        if route=="common":
            per_class.update({166:8,167:5})
        rows = proof[route]
        assert Counter((r["strict"],r["id"]) for r in rows)=={
            (s,f"CT-{n}"):v for s in (True,False) for n,v in per_class.items()}
        assert len(set((r["strict"],r["id"],r["case"]) for r in rows))==len(rows)
        for row in rows:
            ranges = ["A1:H20","B2:C2"] if row["id"]=="CT-166" else []
            assert row["ranges"]==ranges and row["wasm"] and row["worker_dom_selection_ax"]==[390,1100]
            total += 2*max(1,len(ranges))
    assert total==260
    return total


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    site,manifest = candidate()
    assets = hashes()
    gate = load(RELEASE/"proof/word-gate.json")
    assert gate["passed"] and not gate["smoke"] and not gate["errors"] and gate["build"]==assets["common"]
    assert timing.evaluate(gate["groups"])==gate["summary"]
    assert len(gate["cases"])==22 and all(r["passed"] for r in gate["cases"])
    assert sum(v["matched"] for v in gate["visibility"].values())==486
    # Validate the real build at both widths, including the three frozen
    # office-file regressions and the Strict / Transitional formatting pairs.
    for name, report, count in (("office", "office-fix/after", 26), ("refresh", "iso-refresh/green", 62)):
        subprocess.run([sys.executable, str(HERE / (name + ".py"))], cwd=ROOT, check=True, timeout=420)
        result = load(RELEASE.parent / report / "result.json")
        assert result["assets"] == assets["common"]
        if name == "office":
            assert [(r["width"], len(r["results"])) for r in result["runs"]] == [(390, count), (1100, count)]
        else:
            assert {k: len(v) for k, v in result["runs"].items()} == {"390": count, "1100": count}
    subprocess.run([sys.executable,str(HERE/"semantic_fix.py")],cwd=ROOT,check=True,timeout=420)
    semantic = load(RELEASE.parent/"semantic-fix/green/result.json")
    assert semantic["assets"]==assets["common"]
    assert {k:len(v) for k,v in semantic["runs"].items()}=={"390":54,"1100":54}
    for name in ("prepub","meaning","isolation","interaction","delivery","blockers"):
        args = [sys.executable,str(HERE/(name+".py"))]
        if name=="blockers":
            args.append(str(OUT/"ten"))
        subprocess.run(args,cwd=ROOT,check=True,timeout=420)
        if name=="prepub":
            assert load(RELEASE/"proof/prepub.json")["assets"]==assets["common"]
        elif name=="delivery":
            assert load(OUT/"delivery.json")["manifest"]==manifest
        elif name!="blockers":
            assert load(OUT/(name+".json"))["assets"]==assets["common"]
    proof = load(OUT/"ten/proof.json")
    total = validate_proof(proof,assets)
    switch = switch_test(site)
    assert assets==hashes() and candidate()[1]==manifest
    result = dict(version=proof["version"],manifest=manifest,requests=total,word_pause=switch,
                  w5=gate["summary"],scope="synthetic, loopback, Chromium; no release approval")
    (OUT/"candidate.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS candidate",proof["version"],"including pause and restore")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    main()
