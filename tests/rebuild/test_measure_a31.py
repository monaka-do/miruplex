"""Run the same allocation and navigation code as the offline browser trial."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ImageBudget(unittest.TestCase):
    def js(self, script):
        subprocess.run(['node','-e',"""
const assert=require('node:assert/strict');
const api={};require('node:vm').runInNewContext(require('node:fs').readFileSync('tools/rebuild/a31_pool.js','utf8'),{exports:api});
const {ImagePool,imageEpoch,TrialView}=api;
const m=1048576;
""" + script],check=True,cwd=ROOT,timeout=15)

    def test_parent_tighter(self):
        self.js("""
const pool=imageEpoch(16*m,Array(5).fill(16*m),true);
const token=pool.acquire(5*m); // 121+16+80+34=251
assert.ok(token);
assert.equal(pool.acquire(1),null);
assert.equal(pool.used,5*m);
assert.equal(pool.release(token),true);
assert.equal(pool.release(token),false);
assert.throws(()=>imageEpoch(16*m,Array(6).fill(16*m),true));
assert.throws(()=>imageEpoch(1,[0],false));
assert.throws(()=>imageEpoch(16*m+1,[],false));
""")

    def test_image_tighter(self):
        self.js("""
const p=imageEpoch(1,[],false), q=imageEpoch(1,[],false);
const a=p.acquire(32*m);
assert.ok(a);
for(const n of [1,0,-1,1.5,NaN,Infinity,2**53,"1",true]) assert.equal(p.acquire(n),null);
assert.equal(q.release(a),false);
assert.equal(p.used,32*m);
assert.equal(p.release(a),true);
assert.throws(()=>new ImagePool(256*m+1,m,0));
assert.throws(()=>new ImagePool(256*m,32*m+1,0));
""")

    def test_old_screen_and_late_cleanup(self):
        self.js("""
const deadline=setTimeout(()=>{throw Error("unfinished");},3000);
(async()=>{
 const p=imageEpoch(1,[1],true), view=new TrialView();
 const ok=async()=>({reason:'ok',hash:'old'});
 await view.move(ok);
 await view.move(async()=>({reason:'invalid'}));
 assert.deepEqual(Array.from(view.snapshot()),['old',1]);
 let finish;
 const slow=()=>new Promise(resolve=>{
    const token=p.acquire(32*m);
    finish=()=>{ assert.ok(p.release(token)); resolve({reason:'ok',hash:'late'}); };
 });
 for(const clear of [false,true]) {
    const pending=view.move(slow);
    if(clear) view.clear(); else await view.move(async()=>({reason:'budget'}));
    assert.equal(p.acquire(1),null);
    finish();
    assert.equal(await pending,'stale');
    assert.equal(p.used,0);
    assert.deepEqual(Array.from(view.snapshot()),clear?[null,0]:['old',1]);
 }
})().then(()=>clearTimeout(deadline)).catch(e=>{console.error(e);process.exitCode=1;});
""")


if __name__ == "__main__":
    unittest.main()
