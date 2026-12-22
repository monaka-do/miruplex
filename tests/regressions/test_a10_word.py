"""Word geometry: pin both the permitted shape and rejection boundaries."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class WordGeometry(unittest.TestCase):
    def test_controls(self):
        subprocess.run(["python", "-B", "tests/rebuild/test_word_rules.py"], cwd=ROOT, check=True)
        result = subprocess.run([
            "cargo", "test", "--locked", "--manifest-path", "src/rebuild/Cargo.toml",
            "--target-dir", "target/rebuild-vertical", "--lib", "a10_"
        ], cwd=ROOT, check=True, text=True, capture_output=True)
        for case in ("indent_inheritance", "indent_invalid", "table_valid", "table_invalid",
                     "paragraphs_valid", "paragraphs_invalid", "merge_split_edge_invalid",
                     "merge_uniform_edge_valid"):
            self.assertIn(f"::a10_{case} ... ok", result.stdout)

    def test_reader_geometry(self):
        script = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
const source=fs.readFileSync('web/rebuild/view.ts','utf8')+'\nexport {WordLines};';
const js=ts.transpileModule(source,{compilerOptions:{
  target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022
}}).outputText;
const {WordLines,validateSection}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
const ctx={measureText(text){return {width:text.length*10}}};
const p={rect:[10,10,30,10],text:"甲乙丙丁戊己庚",px:8,flow:[1,0,30],hanging:10,paging:[10,1,10,10,0,0],
         bold:false,fill:null,ink:"000000",row:0,col:0,span:0,turn:0,align:0,italic:false,
         border:false,rowSpan:0,line:0,image:null};
const check=item=>validateSection(JSON.stringify({size:[100,80],items:[item],position:1,kind:"word"}),1);
check(p);
assert.throws(()=>check({...p,flow:[1,-1,30]}));
assert.throws(()=>check({...p,hanging:30}));
assert.throws(()=>check({...p,flow:[1,10,30]}));
const a=new WordLines().paginate(ctx,[p],1).visible.get(0);
const b=new WordLines().paginate(ctx,[p],2).visible.get(0);
assert.deepEqual(a.values,["甲乙丙","丁戊"]);
assert.deepEqual(b.values,["己庚"]);
assert.equal(a.rect[0],10);
assert.equal(a.rect[2],30);
assert.equal(a.first,0);
assert.equal(a.rest,10);
assert.equal(b.first,10);
const wordCell=[4,-4,12,0,4,6,4,6,false,true];
const cell={...p,row:1,col:1,rowSpan:1,span:1,rect:[10,10,80,20],text:"甲",border:true,
            flow:[2,0,60],paging:[10,1,10,20,0,0],wordCell};
delete cell.hanging;
check(cell);
assert.throws(()=>check({...p,wordCell}));
for(const [i,v] of [[0,97],[1,2.5],[4,-1],[5,90],[8,0],[9,"true"]])
  assert.throws(()=>check({...cell,wordCell:wordCell.with(i,v)}));
assert.throws(()=>check({...cell,wordCell:wordCell.slice(1)}));
"""
        result = subprocess.run(['node', '--input-type=module'], input=script, cwd=ROOT,
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr[-240:])


if __name__ == '__main__':
    unittest.main()
