import fs from 'node:fs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import ts from 'typescript';
const source=fs.readFileSync("web/rebuild/view.ts","utf8");
const digest=createHash('sha256').update(source).digest('hex');
const js=ts.transpileModule(source+"\nexport {WordLines};",{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {WordLines,validateSection}=await import("data:text/javascript;base64,"+Buffer.from(js).toString('base64'));
const orig=WordLines.prototype.layout;
const ctx={measureText(s){return {width:s.length*10}}};
const base={text:"あ",px:8,fill:null,ink:'000000',bold:false,italic:false,border:false,row:0,col:0,span:0,rowSpan:0,line:0,image:null,align:0,turn:0};
function para(n,i,y,cap,flags=1,before=0) {
 const h=10;
 return {...base,text:'あ'.repeat(n),rect:[10,10+y*h,10,h],flow:[1,0,10+cap*h],paging:[10,i,10+y*h,h,flags,before*h]};
}
function margin(cap,t) {
 const y=t?10+10*cap:0;
 return {...base,rect:[10,y,10,10],flow:[t?3:0,0,10+10*cap],paging:[10,0,0,0,0,0]};
}
function solve(items,cap){
 const a=[margin(cap,false),...items,margin(cap,true)];
 const section=validateSection(JSON.stringify({kind:'word',position:1,size:[30,20+10*cap],items:a}),1);
 const out=[];
 let fragments=1;
 for(let i=1;i<=fragments;i++) {
   const result=new WordLines().paginate(ctx,section.items,i);
   if(i===1) fragments=result.fragments;
   assert.equal(result.fragments,fragments);
   const p=result.visible;
   assert(p.has(0)&&p.has(a.length-1));
   assert.equal(p.get(0).rect[1],0);
   assert.equal(p.get(a.length-1).rect[1],10+10*cap);
   let y=10;
   const pg=[];
   for(let j=1;j<a.length-1;++j){
     const b=p.get(j);
     if(!b)continue;
     assert(b.rect[1]>=y);
     y=b.rect[1]+b.rect[3];
     assert(y<=10+10*cap);
     pg.push([j,b.values.length,b.rect[1]]);
   }
   out.push(pg);
 }
 return out;
}
const counts={single:0,impossible:0,chain:0};
const bad=[];
function partitions(n,cap,min) {
 // Dynamic programming counts legal partitions, without using implementation recurrence.
 const ok=new Array(n+1).fill(false); ok[0]=true;
 for(let i=1;i<=n;i++)for(let z=min;z<=Math.min(i,cap);z++)if(ok[i-z])ok[i]=true;
 return ok;
}
function expected(n,cap,used,flags) {
 const min=flags&1&&n>1?2:1;
 const feasible=partitions(n,cap,min);
 if(!feasible[n])return null;
 let room=(flags&2)&&n>cap-used?cap:cap-used;
 const result=[];
 while(n>0){
  const all=Array.from({length:Math.min(n,room)},(_,k)=>k+1).filter(v=>v>=min&&feasible[n-v]);
  if(all.length){const k=all.at(-1);result.push(k);n-=k;}
  room=cap;
 }
 return result;
}
for(let cap=1;cap<=8;cap++)for(let used=0;used<=cap;used++)for(let n=1;n<=13;n++)for(let flags=0;flags<4;flags++){
 const prefix=used?[para(used,1,0,cap,0)]:[];
 const expectedCounts=expected(n,cap,used,flags);
 let result;
 try{result=solve([...prefix,para(n,prefix.length+1,prefix.length,cap,flags)],cap)}catch(e){
   if(expectedCounts!==null)bad.push({cap,used,n,flags,error:e.message});
   else counts.impossible++;
   continue;
 }
 const actual=result.flat().filter(([i])=>i===prefix.length+1).map(r=>r[1]);
 if(JSON.stringify(expectedCounts)!==JSON.stringify(actual))bad.push({cap,used,n,flags,expectedCounts,actual});
 counts.single++;
}
for(let cap=2;cap<=8;cap++)for(let a=1;a<cap;a++)for(let b=1;a+b<=cap;b++)for(let used=0;used<cap;used++){
 const prefix=used?[para(used,1,0,cap,0)]:[],u=prefix.length+1;
 const ps=[...prefix,para(a,u,u-1,cap,5),para(b,u+1,u,cap,1)];
 const out=solve(ps,cap);
 const last=out.at(-1);
 assert.deepEqual(last.slice(-2).map(v=>v.slice(0,2)),[[u,a],[u+1,b]]);
 assert.equal(out.length,used+a+b>cap?2:1);
 counts.chain++;
}
const lead=solve([para(1,1,1,4,5,1),para(3,2,2,4,1)],4);

counts.leadingGap=0;
const gapErrors=[];
for(let cap=2;cap<=7;cap++)for(let a=1;a<cap;a++)for(let b=1;a+b<=cap;b++)for(let gap=0;gap<=cap;gap++) {
 const out=solve([para(a,1,gap,cap,5,gap),para(b,2,gap+1,cap,1)],cap);
 if(out.length!==1)gapErrors.push({a,b,gap,cap,out});
 counts.leadingGap++;
}
let seed=0x14bed70;
const rng=max=>((seed=seed*16807%2147483647)%max);
counts.mixed=0;
for(let i=0;i<350;i++){
 const cap=3+rng(10),items=[];
 let y=0;
 for(let j=1;j<=2+rng(9);j++){
  const gap=rng(3);
  y+=gap;
  const n=1+rng(12),flags=rng(8);
  if(rng(3)){
    items.push(para(n,j,y,cap,flags,gap));
    y++;
  }else{
    const h=1+rng(cap);
    for(let k=0;k<h;k++)items.push({...para(1,j,y,cap,0),rect:[10,10+10*(y+k),20,10],flow:[2,0,10+cap*10],paging:[10,j,10+y*10,10*h,0,0],row:k+1,col:1,span:1,rowSpan:1,border:true});
    y+=h;
  }
 }
 const out=solve(items,cap),all=out.flat().map(([j])=>j);
 assert(all.every((v,j)=>!j||v>=all[j-1]));
 for(let j=0;j<items.length;j++){
  const ids=out.flatMap((page,k)=>page.filter(([id])=>id===j+1).map(([id,n])=>[k,n]));
  assert.equal(ids.reduce((sum,[k,n])=>sum+n,0),items[j].text.length);
  const [,block,,,flags]=items[j].paging;
  if(flags&1&&ids.length>1)assert(ids.every(([k,n])=>n>=2));
  if(flags&2&&items[j].text.length<=cap)assert.equal(ids.length,1);
  if(j && items[j-1].paging[1]===block)assert(out[ids[0][0]].some(([id])=>id===j));
 }
 counts.mixed++;
}
console.log(JSON.stringify({digest,counts,bad:bad.slice(0,4),lead,errors:bad.length,gapErrors:gapErrors.length},null,2));
