import ts from 'typescript';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const src=fs.readFileSync('web/rebuild/view.ts','utf8');
const js=ts.transpileModule(src+'\nexport {WordLines,drawSection};',{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {WordLines,drawSection}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
const ctx={measureText(t){return {width:[...t].length*10,fontBoundingBoxAscent:8,fontBoundingBoxDescent:2}}};
const srcRows=(n)=>Array.from({length:n},(_,j)=>String.fromCodePoint(0x4e00+j)).join('');
let limit=40;
const body=(id=1,y=10,lines=1,flags=1)=>({flow:[1,0,limit],paging:[10,id,y,10,flags,0],rect:[7,y,10,10],align:0,px:8,text:srcRows(lines),image:null});
const plan=(items,f=1)=>new WordLines().paginate(ctx,items,f);
const expected=(items)=>Array.from({length:plan(items).fragments},(_,i)=>Array.from(plan(items,i+1).visible.values(),b=>b.values.length));
assert.deepEqual(expected([body(1,10,7)]),[[3],[2],[2]]);
assert.deepEqual(expected([body(1,10,7,0)]),[[3],[3],[1]]);
assert.deepEqual(expected([body(1,10,2),body(2,20,3)]),[[2],[3]]);
assert.deepEqual(expected([body(1,10,2),body(2,20,3,0)]),[[2,1],[2]]);
assert.deepEqual(expected([body(1,10,1),body(2,20,7,3)]),[[1],[3],[2],[2]]);
assert.deepEqual(expected([body(1,10,1),body(2,20,1,5),body(3,30,1,5),body(4,40,1)]),[[1],[1,1,1]]);
assert.deepEqual(expected([body(1,10,1),body(2,20,2,5),body(3,30,2,5),body(4,40,1)]),[[1],[2],[2,1]]);
assert.deepEqual(expected([body(1,10,1),body(2,20,2,5),body(3,30,2,5),body(4,40,1),body(5,50,2)]),[[1],[2],[2,1],[2]]);
const indent=body(1,10,13);indent.flow[1]=10;indent.rect[0]=17;
assert.deepEqual(expected([indent]),[[3],[2],[2]]);
assert.deepEqual(plan([indent],1).visible.get(0),{rect:[7,10,20,30],first:10,pitch:10,values:[indent.text[0],indent.text.substring(1,3),indent.text.substring(3,5)]});
assert.equal(plan([indent],2).visible.get(0).first,0);
assert.equal(plan([indent],3).visible.get(0).first,0);
const exact=body(1,20,2),over=body(1,20+1/15,2);
assert.deepEqual(expected([body(),{...exact,paging:[10,2,20,10,1,0]}]),[[1,2]]);
assert.deepEqual(expected([body(),{...over,paging:[10,2,20+1/15,10,1,0]}]),[[1],[2]]);
const grid=(x,y)=>({flow:[2,0,limit],paging:[10,2,20,20,0,0],rect:[x,y,25,10],row:1,col:1,align:0,px:8,text:'文',image:null});
const fixed=[body(1,10,2),grid(7,20),grid(32,20),grid(7,30),grid(32,30),body(3,40,1)];
assert.deepEqual(expected(fixed),[[2],[1,1,1,1,1]]);
assert.deepEqual(Array.from(plan(fixed,2).visible.values(),b=>b.rect[1]),[10,10,20,20,30]);
assert.equal(plan([body(1,10,192)]).fragments,64);
const repeated={...body(2,20,1),rect:[7,20,30,10]};
assert.deepEqual(expected([body(1,10,1),{...repeated,paging:[10,3,30,10,1,0],rect:[7,30,30,10]}]),[[1,1]]);
assert.equal(plan([body(1,10,1),{...repeated,paging:[10,3,30,10,1,0],rect:[7,30,30,10]}]).visible.get(1).rect[1],30);
assert.throws(()=>plan([body(1,10,193)]));
assert.throws(()=>plan([body(1,10,2),{...grid(7,20),text:"見切れ"}]));
limit=50;
const lead={...body(1,20,1,5),paging:[10,1,20,10,5,10]};
const kept=[lead,body(2,30,3)];
assert.deepEqual(expected(kept),[[1,3]]);
assert.deepEqual(Array.from(plan(kept).visible.values(),b=>b.rect[1]),[10,20]);
assert.deepEqual(Array.from(plan([lead,body(2,30,2)]).visible.values(),b=>b.rect[1]),[20,30]);
assert.deepEqual(Array.from(plan([lead,body(2,30,4)]).visible.values(),b=>b.rect[1]),[20,30]);
limit=210;
assert.deepEqual(expected([body(1,20,4),body(2,45,2)]),[[4,2]]);
assert.deepEqual(Array.from(plan([body(1,20,4),body(2,45,2)]).visible.values(),b=>b.rect[1]),[20,75]);
const failed=[];
let count=0;
for(let cap=1;cap<=10;cap++)for(let off=0;off<cap;off++)for(let widow of [0,1])for(let n=1;n<=20;n++){
    limit=10+cap*10;
    const para=body(1,10+10*off,n,widow);
    const can= !widow || n===1 || cap>=3 || (cap===2 && n%2===0);
    try {
        if(!can){ assert.throws(()=>plan([para])); count++; continue; }
        const out=expected([para]).flat();
        assert.ok(can);
        assert.equal(out.reduce((a,b)=>a+b,0),n);
        assert.ok(out.every(v=>v<=cap && v>=(widow&&n>1?2:1)));
        if(out.length>1)assert.equal(out[0],cap-off>= (widow?2:1)? Math.min(cap-off,n-(widow?2:1)) : Math.min(cap,n-(widow?2:1)));
    }catch(error){
        failed.push({cap,off,widow,n,msg:error.message});
    }
    count++;
}
if(failed.length) console.log(failed.length,failed.slice(0,3));
assert.equal(failed.length,0);
class Node {
 constructor(tag){this.tag=tag;this.attrs={};this.children=[]}
 append(n){this.children.push(n)}
 setAttributeNS(_,k,v){this.attrs[k]=v}
 setAttribute(k,v){this.attrs[k]=v}
}
globalThis.document={createElementNS:(_,tag)=>new Node(tag),createElement:tag=>({getContext:()=>ctx})};
limit=40;
const img=(id,role,y,h,x=7)=>({ ...body(id,y,1), text:'',image:'PNG',rect:[x,y,10,h],flow:[role,0,limit],paging:id?[10,id,y,h,1,0]:[10,0,0,0,0,0]});
const words=[img(0,0,0,10),img(1,2,10,30),img(2,2,40,20),body(3,60,1),img(0,3,40,10)];
const rasters=[11,22,33,44].map(x=>({width:10,height:10,paths:new Map([[x,'M'+x]])}));
const render=(fragment)=>drawSection({kind:'word',items:words,size:[100,50]},rasters,fragment);
for(const [fragment,images] of [[1,[11,22,44]],[2,[11,33,44]]]){
    const v=render(fragment);
    assert.equal(v.fragments,2);
    const shown=v.svg.children.map(b=>b.children[1]).filter(c=>c.tag==='g');
    assert.deepEqual(shown.map(b=>b.children[0].attrs.d),images.map(x=>'M'+x));
}
for(const f of [0,-1,2.1,3,NaN,Infinity])assert.throws(()=>render(f));
assert.throws(()=>drawSection({kind:'pptx',items:[],position:1},[],2));
const huge={...body(2,20,1),text:'語'.repeat(4096),rect:[7,20,10,1],paging:[10,2,20,1,1,0],flow:[1,0,4000]};
assert.throws(()=>plan([{...body(),flow:[1,0,4000]},huge]));
const val=plan([{...body(),flow:[1,0,4000]},{...huge,text:'語'.repeat(4095)}]);
assert.equal(val.fragments,2);
const result={count,failed,images:'M11,M22,M44 / M11,M33,M44',layoutSha256:createHash('sha256').update(src.slice(src.indexOf('class WordLines {'),src.indexOf('// R3 用。'))).digest('hex')};
fs.writeFileSync('target/paginate/layout/result.json',JSON.stringify(result,null,2)+'\n');
console.log(result);
