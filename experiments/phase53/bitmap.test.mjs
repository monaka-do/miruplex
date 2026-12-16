import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import {sum} from "../../dist/budget.js";

function trial(lost=false){
  let transferred=0,closed=0;
  const attrs={};
  const node={getAttribute:k=>({preserveAspectRatio:"none",x:"62.4",y:"158.4",width:"275.52",height:"154.97994750656167"})[k],
    hasAttribute:()=>false,replaceWith(){}};
  const canvas={style:{},getContext:()=>({isContextLost:()=>lost,
    transferFromImageBitmap(){transferred++}})};
  const context={sum,Blob,document:{createElement:()=>canvas,createElementNS:()=>({setAttribute(k,v){attrs[k]=v},append(){}})},
    createImageBitmap:async()=>({width:256,height:144,close(){closed++}})};
  runInNewContext(readFileSync(new URL("bitmap.js",import.meta.url),"utf8"),context);
  const owner=[];
  return {attrs,canvas,counts:()=>[transferred,closed],release:()=>context.releaseSurfaces(owner),
    draw:(active=true,kept=434176,count=1)=>context.placeBitmap(new ArrayBuffer(8),"image/jpeg",
      {w:256,h:144,resize:true,kept},Array(count).fill(node),owner,()=>active)};
}
test("trial bitmap placement accounts surface and clears it on retirement",async()=>{
  const a=trial();assert.equal(await a.draw(),151552);assert.deepEqual(a.counts(),[1,1]);
  a.release();assert.equal(a.canvas.width,0);assert.equal(a.canvas.height,0);
});
test("cancelled, over-budget, duplicate and lost-context trials do not publish",async()=>{
  const a=trial();
  assert.equal(await a.draw(false),0);
  await assert.rejects(a.draw(true,151551),/BudgetExceeded/);
  await assert.rejects(a.draw(true,434176,2),/OutsideTrial/);
  assert.deepEqual(a.counts(),[0,1]);
  const b=trial(true);
  await assert.rejects(b.draw(),/InvalidImage/);
  b.release();assert.deepEqual(b.counts(),[0,1]);assert.equal(b.canvas.width,0);
});

test("CT-49 keep the original fractional placement in the SVG transform",async()=>{
  const a=trial();
  await a.draw();
  assert.deepEqual(a.attrs,{width:"256",height:"144",
    transform:`translate(62.4 158.4) scale(${275.52/256} ${154.97994750656167/144})`});
  a.release();
});
