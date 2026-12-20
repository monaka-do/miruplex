"""CT-217 / CT-218. Run the same planner used by the viewer."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class AutomaticPages(unittest.TestCase):
    def test_boundary_and_heading(self):
        code = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
const source=fs.readFileSync('web/rebuild/view.ts','utf8')+'\nexport {WordLines};';
const js=ts.transpileModule(source,{compilerOptions:{
    target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022
}}).outputText;
const {WordLines}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
const ctx={measureText(text){return {width:text.length*10}}};
function plan(limit,fragment,keep=false) {
  const row=(id,y,text,mask,before)=>({
    rect:[0,y,10,10],text,px:8,flow:[1,0,limit],paging:[10,id,y,10,mask,before]});
  return new WordLines().paginate(ctx,[
    row(1,20,"題",keep?5:1,10),row(2,30,"甲乙丙",1,0)
  ],fragment);
}
const exact=plan(60,1), under=plan(60-1/15,1), next=plan(60-1/15,2);
assert.equal(exact.fragments,1);
assert.equal(exact.visible.get(0).rect[1],20);
assert.equal(under.fragments,2);
assert.deepEqual([...under.visible.keys()],[0]);
assert.deepEqual([...next.visible.keys()],[1]);
assert.equal(next.visible.get(1).rect[1],10);
assert.deepEqual(next.visible.get(1).values,["甲","乙","丙"]);
const heading=plan(50,1,true);
assert.equal(heading.fragments,1);
assert.deepEqual([...heading.visible.values()].map(b=>b.rect[1]),[10,20]);
assert.equal(plan(60,1,true).visible.get(0).rect[1],20);
"""
        result=subprocess.run(['node','--input-type=module'],input=code,cwd=ROOT,
                              text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr[-500:])
