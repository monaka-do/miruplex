"""Behavioral checks for the Word line planner, independent of the current binary."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class WordFlow(unittest.TestCase):
    def test_natural_breaks(self):
        # Test the production planner without adding a public API for its internals.
        code = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
const source=fs.readFileSync('web/rebuild/view.ts','utf8')+'\nexport {WordLines};';
const js=ts.transpileModule(source,{compilerOptions:{
    target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022
}}).outputText;
const {WordLines}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
const seg=new Intl.Segmenter('ja',{granularity:'grapheme'});
const ctx={measureText(t) {return {width:[...seg.segment(t)].length*10};}};
const item={flow:[1,10,300],rect:[30,20,70,20],px:12};
function split(text){
  const output=new WordLines().layout(ctx,{...item,text});
  assert.equal(output.values.join(''),text);
  return output.values;
}
for(const token of ["can't","don’t","3.25","10,000","κόσμος","Привет"]){
  const prefix="一".repeat(token==="3.25"?5:3);
  assert.deepEqual(split(prefix+token+"二三").slice(0,1),[prefix]);
}
for(const s of "!%),.:;?]}¢°’”‰′″℃、。々〉》」』】〕゛゜ゝゞ・ヽヾ！％），．：；？］｝｡｣､･ﾞﾟ￠"){
  assert.notEqual(split("一二三四五六七"+s+"八")[1][0],s);
}
for(const s of "$([\\{£¥‘“〈《「『【〔＄（［｛｢￡￥"){
  assert.ok(!split("一二三四五六"+s+"七八")[0].endsWith(s));
}
const flow=new WordLines();
const a=flow.layout(ctx,{...item,text:"一二三四五六七八九十壱弐参四五"});
assert.deepEqual(a.values,["一二三四五六七","八九十壱弐参四五"]);
assert.deepEqual(a.rect,[20,20,80,40]);
assert.equal(a.first,10);
assert.deepEqual(flow.layout(ctx,{...item,rect:[20,48,80,20],flow:[2,0,300],text:"表"}).rect,[20,68,80,20]);
assert.deepEqual(flow.layout(ctx,{...item,rect:[20,300,80,20],flow:[3,0,300],text:"欄外"}).rect,[20,300,80,20]);
assert.throws(()=>split("Oversized"));
"""
        result = subprocess.run(['node','--input-type=module'],input=code,cwd=ROOT,
                                capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr[-500:])
