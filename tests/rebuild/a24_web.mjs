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

// A25. [groupThousands, majorUnit, min, max] belong to the value axis.
// Bars sharing an axis must agree, even where all points fit both ranges.
const combo=['cache','Sales','Units','Total',
    'bar',0,0,1,2,1,500,0,2500,2,'X','A',5,'B',15,
    'bar',1,1,1,2,1,500,0,2500,2,'Y','A',6,'B',12,
    'line',2,2,3,4,0,200,11200,12800,2,'Z','A',12663,'B',11952];
check(combo);
for(const [idx,value] of [[24,0],[25,400],[26,1],[27,2600],
    [39,2],[40,0],[40,-1],[40,0.001],[41,12000],[42,12662],[42,3e12],[41,-1]]) {
    const changed=combo.slice();
    changed[idx]=value;
    assert.throws(()=>check(changed));
}
const indistinct=combo.slice();
indistinct.splice(40,3,0.0001,999999999999.999,1e12);
indistinct[46]=indistinct[48]=1e12;
assert.throws(()=>check(indistinct));
const boundary=combo.slice();
boundary.splice(40,3,0.01,0.7,1.02);
boundary[46]=0.7;
boundary[48]=1.02;
check(boundary);
boundary[42]=1.03;
assert.throws(()=>check(boundary));
