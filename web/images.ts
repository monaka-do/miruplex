import type {Viewport} from "./viewport.js";
export type {Viewport} from "./viewport.js";
import {sum} from "./budget.js";

const edges=[128,256,512,1024,2048,4096];
type Input={width:number,height:number,bytes:number,need:number};
type Dimensions={width:number,height:number};
export type ImageDemand={
  bounds:Dimensions, scale:number, images:{source:number,edge:number}[]
};

// CT-152. Reading CSS dimensions can force layout. Fixed slides need them only for images.
export function imageViewport(count:number,read:()=>Viewport) {
  return count>0?read():undefined;
}

// Fit a drawing in a CSS box and plan its images in device pixels.
export function imageScale(viewport:Viewport,bounds:Dimensions) {
  return Math.min(viewport.width/bounds.width,viewport.height/bounds.height)*viewport.dpr;
}

function stage(source:number,need:number) {
  if (!Number.isFinite(need)) throw Error("InvalidSVG");
  const idx=edges.findIndex(n=>n>=Math.min(source,need));
  return idx<0 ? edges.length : idx;
}

export function resolutionChanged(previous:ImageDemand,viewport:Viewport) {
  const scale=imageScale(viewport,previous.bounds);
  // Compare requested tiers, independent of transient budget reductions.
  return previous.images.some(({source,edge})=>
    stage(source,edge*scale)!==stage(source,edge*previous.scale));
}

function size(input:Input,stage:number) {
  const {width,height,bytes}=input;
  const source=Math.max(width,height);
  const edge=Math.min(source,edges[stage]??source);
  const w=Math.ceil(width*edge/source), h=Math.ceil(height*edge/source);
  const resize=edge<source;
  // Encoded PNG allowance, including small/narrow image scanline overhead.
  const encoded=resize ? sum(65536,6*w*h) : bytes;
  const kept=sum(encoded,4*w*h);
  // Original Blob + full source decode + resized bitmap, canvas and readback.
  const scratch=resize ? sum(bytes,4*width*height,12*w*h) : 0;
  return {w,h,resize,encoded,kept,scratch,sync:false};
}

export function planImages(inputs:Input[],room:number) {
  const stages=inputs.map(i=>stage(Math.max(i.width,i.height),i.need));
  const raw=inputs.reduce((n,i)=>sum(n,i.bytes),0);
  let reduced=false;
  // Sequential conversion. Each pass lowers the quality tier at most once.
  for (;;) {
    let retained=0, extra=0;
    const plans=inputs.map((input,i)=>{
      const plan=size(input,stages[i]);
      retained=sum(retained,plan.kept);
      extra=Math.max(extra,plan.scratch);
      return plan;
    });
    const peak=sum(raw,retained,extra);
    if (peak<=room) {
      // Never buy latency by reducing quality or removing a mandatory image.
      // Single slot: only the largest encoder workspace can be live at once.
      for (const p of plans) {
        if (!p.resize || p.w*p.h>65536 || reduced) continue;
        // PNG encoder, UTF-16 URL and slice, atob, typed bytes and Blob copy.
        const fastScratch=sum(p.scratch,12*p.encoded);
        if (sum(raw,retained,fastScratch)<=room) {
          p.sync=true;
          extra=Math.max(extra,fastScratch);
        }
      }
      return {plans,peak:sum(raw,retained,extra),reduced};
    }
    if (!stages.some(s=>s>0)) throw Error("BudgetExceeded");
    for (let i=0;i<stages.length;i++) {
      const original=Math.max(inputs[i].width,inputs[i].height);
      while (stages[i]>0 && edges[stages[i]-1]>=original) stages[i]--;
      if (stages[i]>0) stages[i]--;
    }
    reduced=true;
  }
}

export function drawingEdge(nodes:SVGImageElement[]) {
  let edge=0;
  for (const node of nodes) {
    let matrix=new DOMMatrix();
    for (let el:Element|null=node;el;el=el.parentElement) {
      if (el instanceof SVGGraphicsElement) {
        const list=el.transform.baseVal;
        for (let i=list.numberOfItems-1;i>=0;i--)
          matrix.preMultiplySelf(list.getItem(i).matrix);
      }
    }
    edge=Math.max(edge,Number(node.getAttribute("width"))*Math.hypot(matrix.a,matrix.b),
      Number(node.getAttribute("height"))*Math.hypot(matrix.c,matrix.d));
  }
  if (!Number.isFinite(edge)) throw Error("InvalidSVG");
  return edge;
}

// This intermediate URL never enters the SVG, the DOM or the resource cache.
export function smallPng(canvas:HTMLCanvasElement,limit:number) {
  const prefix="data:image/png;base64,";
  const value=canvas.toDataURL("image/png");
  if (!value.startsWith(prefix)) throw Error("InvalidImage");
  // Canvas emits padded base64. Check the exact length before decoding:
  // up to three different byte counts share the same encoded length.
  const length=value.length-prefix.length;
  if (!length || length%4) throw Error("InvalidImage");
  const padding=value.endsWith("==") ? 2 : value.endsWith("=") ? 1 : 0;
  const size=length/4*3-padding;
  if (size>limit) throw Error("BudgetExceeded");
  const payload=value.slice(prefix.length);
  // ES2022 targets may lack the native decoder. Keep the same conservative
  // scratch reservation for both paths, including internal browser copies.
  const typed=Uint8Array as typeof Uint8Array & {fromBase64?:(s:string)=>Uint8Array};
  let bytes:Uint8Array;
  if (typeof typed.fromBase64==="function") {
    bytes=typed.fromBase64(payload);
  } else {
    const binary=atob(payload);
    bytes=new Uint8Array(binary.length);
    for (let i=0;i<bytes.length;i++) bytes[i]=binary.charCodeAt(i);
  }
  if (bytes.length!==size) throw Error("InvalidImage");
  return new Blob([bytes],{type:"image/png"});
}

async function resize(data:ArrayBuffer,type:string,plan:ReturnType<typeof size>) {
  const decoded=await createImageBitmap(new Blob([data],{type}),{
    resizeWidth:plan.w,resizeHeight:plan.h,resizeQuality:"high"
  });
  return {paint:(ctx:CanvasRenderingContext2D)=>ctx.drawImage(decoded,0,0),close:()=>decoded.close()};
}

export async function prepare(data:ArrayBuffer,type:string,plan:ReturnType<typeof size>,
                              current:()=>boolean) {
  if (!plan.resize) return new Blob([data],{type});
  const bitmap=await resize(data,type,plan);
  let surface:HTMLCanvasElement|undefined;
  try {
    if (!current()) return null;
    const canvas=document.createElement("canvas");
    surface=canvas;
    canvas.width=plan.w;
    canvas.height=plan.h;
    const context=canvas.getContext("2d");
    if (!context) throw Error("InvalidImage");
    bitmap.paint(context);
    const blob=plan.sync ? smallPng(canvas,plan.encoded) : await new Promise<Blob|null>(resolve=>canvas.toBlob(resolve,"image/png"));
    if (!blob) throw Error("InvalidImage");
    if (blob.size>plan.encoded) throw Error("BudgetExceeded");
    return blob;
  } finally {
    bitmap.close();
    if (surface) surface.width=surface.height=0;
  }
}
