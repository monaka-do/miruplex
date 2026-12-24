// Exercise the actual compiled validator, independently of the workbook parser.
import {readFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const source = await readFile('target/rebuild-next/site/view.js','utf8');
const {validateSection} = await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const item={text:"",rect:[0,0,320,200],px:1,bold:false,fill:null,ink:"000000",row:0,col:0,span:0,turn:0};
function check(chart) {
    validateSection(JSON.stringify({kind:"excel",position:1,items:[{...item,chart}]}),1);
}
const ring=['cache','比率','','','doughnut',0,0,0,0,0,0,0,0,2,'','A',1,'B',2];
check(ring);
for (const [idx,value] of [[1,'x'.repeat(129)],[4,'scatter'],[7,1],[13,200],[15,'\n'],[16,-1]]) {
    const invalid=ring.slice();
    invalid[idx]=value;
    assert.throws(()=>check(invalid));
}
assert.throws(()=>check([...ring,...ring]));
