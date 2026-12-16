// Local headless integration harness for the trusted phase41.fixture ONLY.
import {readFileSync,writeFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {planImages,prepare,installTurboTrial} from '../../dist/images.js';
import {ledger,limits} from '../../dist/budget.js';
const require=createRequire(import.meta.url);
const {createCanvas,loadImage,ImageData}=require('@napi-rs/canvas');
const sharp=require('sharp');
sharp.cache(false);
sharp.concurrency(1);
const [mode,run]=process.argv.slice(2);
assert.ok(['canvas','full','half'].includes(mode));
const input=readFileSync('target/turbo/fixture.pptx');
const wasm=readFileSync('dist/miruplex.wasm');
const sha=b=>createHash('sha256').update(b).digest('hex');
const fixtureHash=sha(input);
assert.equal(fixtureHash,'f2ebeb1110182f23e2e5827b224b85f5f655ebcae298bfda6c53a4ccc3dd6601');
let calls=0,decodeTime=0,reply;
const now=()=>performance.now();
globalThis.ImageData=ImageData;
globalThis.document={createElement(tag){assert.equal(tag,'canvas');return createCanvas(1,1)}};
// Skia substitute for browser createImageBitmap. Canvas2D is shared for PNG.
globalThis.createImageBitmap=async(blob,{resizeWidth:w,resizeHeight:h})=>{
  const start=now();
  const img=await loadImage(Buffer.from(await blob.arrayBuffer()));
  const small=createCanvas(w,h),ctx=small.getContext('2d');
  ctx.imageSmoothingQuality='high';
  ctx.drawImage(img,0,0,w,h);
  small.close=()=>{small.width=small.height=0};
  calls++;decodeTime+=now()-start;
  return small;
};
if(mode!=='canvas') await installTurboTrial(async()=>{
  const decode=require('../../target/turbo/decoder.node');
  assert.throws(()=>decode(new ArrayBuffer(16),256,144,1),/InvalidImage/);
  return (src,w,h)=>{
    const start=now();
    const pixels=decode(src,w,h,mode==='full'?1:2);
    calls++;decodeTime+=now()-start;
    return pixels;
  };
});
const worker=ledger.reserve('worker',limits.wasm);
globalThis.self=globalThis;
globalThis.fetch=async url=>{
  assert.equal(url.href,new URL('../../dist/miruplex.wasm',import.meta.url).href);
  return new Response(wasm);
};
globalThis.postMessage=data=>{reply=data};
globalThis.FileReaderSync=class {readAsArrayBuffer(chunk){return chunk}};
class SyntheticFile extends File {
  slice(a,b){return input.buffer.slice(input.byteOffset+a,input.byteOffset+Math.min(input.length,b))}
}
await import('../../dist/probe.worker.js');
assert.equal(reply.result,42);
const grant=limits.job;
function send(data){
  reply=undefined;self.onmessage({data:{grant,...data}});
  assert.ok(reply&&!reply.error,reply?.error);
  ledger.charge(worker,reply.capacity);
  return reply;
}
const open=ledger.reserve('job',grant);
assert.equal(send({file:new SyntheticFile([input],'fixture.pptx'),prior:0}).deck.count,4);
ledger.release(open);
let previous,previousRaster;
const records=[];
for(let cycle=0;cycle<10;cycle++)for(const index of [1,2,3,0]){
  const start=now();
  calls=decodeTime=0;
  const job=ledger.reserve('job',grant);
  const {slide,images,work}=send({index,requestId:cycle*4+index,imageFree:limits.image-ledger.snapshot().image});
  assert.ok(!slide.error,slide.error);
  const svg=slide.svg;
  const elements=[...svg.matchAll(/<image [^>]+\/>/g)];
  assert.equal(elements.length,images.length);
  const infos=images.map((data,i)=>{
    // Exactly the two known source sizes in the generated fixture.
    const [width,height]=index===1?[640,360]:[3840,2160];
    const element=elements[i][0];
    assert.equal(+element.match(/data-image='(\d+)'/)[1],i);
    const need=Math.ceil(Number(element.match(/width='([\d.]+)'/)[1])*1060/1280);
    return {width,height,bytes:data.byteLength,need};
  });
  const dom=2*svg.length+512*svg.split('<').slice(1).length+4096;
  const other=work+2*dom;
  const {plans,peak,reduced}=planImages(infos,ledger.imageRoom(job,other));
  assert.equal(reduced,false);
  ledger.charge(job,other+peak,peak);
  const parsed=now();
  let retained=0;
  const pngs=[];
  for(const [i,plan] of plans.entries()){
    assert.equal(plan.w,index===1?256:1024);
    const blob=await prepare(images[i],'image/jpeg',plan,()=>true);
    retained+=blob.size+4*plan.w*plan.h;
    pngs.push(Buffer.from(await blob.arrayBuffer()));
  }
  const ready=now();
  assert.equal(calls,[0,12,0,1][index]);
  // Only the offscreen host uses data URIs. Browser preview still uses Blob URLs.
  const xml=svg.replace('<svg ', '<svg xmlns:xlink="http://www.w3.org/1999/xlink" width="1060" height="596" ')
    .replace(/data-image='(\d+)'/g,(_,id)=>'xlink:href="data:image/png;base64,'+pngs[id].toString('base64')+'"');
  const raster=await sharp(Buffer.from(xml)).ensureAlpha().raw().toBuffer();
  assert.equal(raster.length,1060*596*4);
  ledger.charge(job,retained+dom,retained);
  const owner=ledger.commit(job,retained+dom);
  if(previous)ledger.release(previous);
  previous=owner;previousRaster=raster;
  const end=now();
  if(!cycle && images.length){
    writeFileSync('target/turbo/'+mode+'-'+index+'.rgba',raster);
    // Ensure the actual image layer changed pixels at the slide centre.
    const empty=await sharp(Buffer.from(xml.replace(/<image [^>]+\/>/g,''))).ensureAlpha().raw().toBuffer();
    let changed=0;
    for(let p=0;p<empty.length;p+=4)if(empty[p]!==raster[p])changed++;
    assert.ok(changed>100000,'no image layer');
  }
  if(cycle>=2 && images.length)records.push({index,cycle,calls,peak,retained,decodeTime,
      parse:parsed-start,ready:ready-start,frame:end-start,hash:sha(raster)});
}
assert.ok(previousRaster);
ledger.release(previous);ledger.release(worker);
console.log(JSON.stringify({mode,run,fixtureHash,wasm:sha(wasm),rssKiB:Number(readFileSync('/proc/self/status','utf8').match(/VmHWM:\s*(\d+)/)[1]),records}));
