"""ISO 29500-1 §17.3.1.15. Check the full chain before splitting its tail."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class KeepNextChain(unittest.TestCase):
    def test_chain_first_page(self):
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
const row=(limit,id,y,text,mask,before)=>({
    rect:[0,y,10,10],text,px:8,flow:[1,0,limit],paging:[10,id,y,10,mask,before]});
// §17.3.1.15. The body holds six lines. A seven-line chain starts
// on a new page even though a heading and four lines could fit here.
for (const [tail,pages] of [
  ["甲乙丙丁戊己",["前","題甲乙丙丁","戊己"]],
  ["甲乙丙丁戊",["前題甲乙丙","丁戊"]],
]) {
  const items=[row(70,1,10,"前",1,0),row(70,2,20,"題",5,0),row(70,3,30,tail,1,0)];
  for (const [index,text] of pages.entries()) {
    const page=new WordLines().paginate(ctx,items,index+1);
    assert.equal([...page.visible.values()].flatMap(b=>b.values).join(""),text);
    assert.equal(page.fragments,pages.length);
  }
}
"""
        result=subprocess.run(['node','--input-type=module'],input=code,cwd=ROOT,
                              text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr[-500:])
