import {layoutText,prepareFonts} from "./typography.js";
import {planImages,prepare,requiredEdge} from "./images.js";
import {ledger, sum} from "./budget.js";
const tags = new Set("svg rect ellipse text image line path g".split(" "));
const numbers = new Set("opacity x y x1 x2 y1 y2 width height cx cy rx ry stroke-width font-size font-weight".split(" "));
function check(name:string, value:string) {
  if (numbers.has(name)) return /^-?\d+(\.\d+)?$/.test(value) && Number.isFinite(Number(value));
  switch (name) {
    case "text-anchor": return value==="middle";
    case "data-raster": return value==="true"||value==="false";
    case "data-run": return value.length<=524288;
    case "xmlns": return value === "http://www.w3.org/2000/svg";
    case "fill": case "stroke": return /^(none|#[a-fA-F0-9]{6})$/.test(value);
    case "viewBox": return /^0 0 [0-9.]+ [0-9.]+$/.test(value);
    case "d": return /^[MLAZCQ0-9. -]+$/.test(value);
    case "transform": return /^(?:(?:rotate|translate|scale)\([0-9. -]+\) *)+$/.test(value);
    case "data-image": return /^\d+$/.test(value);
    case "preserveAspectRatio": return value === "none";
    default: return false;
  }
}
// IN-04 / CT-72. Validate before importing any document nodes. Paints form
// a DAG: ordinary shape -> pattern -> linear gradient, or shape -> gradient.
const gradients=new Set(["linearGradient","radialGradient"]);
const paintAttributes:Record<string,string[]>={
  linearGradient:["id","x1","x2","y1","y2","gradientUnits"],
  radialGradient:["id","cx","cy","r"],
  stop:["offset","stop-color","stop-opacity"],
  pattern:["id","shape-rendering","width","height","patternContentUnits"],
  defs:[]
};
function paintAttribute(tag:string, name:string, value:string) {
  if (!paintAttributes[tag].includes(name)) return false;
  switch(name) {
    case "id": return /^mpg[1-9]\d{0,4}(s[0-3])?$/.test(value);
    case "gradientUnits": return value==="userSpaceOnUse";
    case "shape-rendering": return value==="crispEdges";
    case "patternContentUnits": return value==="objectBoundingBox";
    case "width": case "height": return value==="1";
    case "stop-color": return /^#[a-fA-F0-9]{6}$/.test(value);
    case "offset": case "stop-opacity": return /^(0(\.\d+)?|1)$/.test(value);
    default: return /^-?\d+(\.\d+)?$/.test(value) && Math.abs(Number(value))<=2;
  }
}

export function validateSvg(doc:XMLDocument) {
  const root=doc.documentElement;
  const invalid=()=>{throw Error("InvalidSVG")};
  if (root.localName!=="svg" || doc.doctype) invalid();
  const ids=new Map<string,Element>();
  const uses:[Element,string][]=[];
  for (const el of doc.querySelectorAll("*")) {
    const tag=el.localName, parent=el.parentElement?.localName;
    if (el.namespaceURI!=="http://www.w3.org/2000/svg") invalid();
    if (Object.hasOwn(paintAttributes,tag)) {
      if (tag==="defs") {
        if (el.parentElement!==root) invalid();
      } else if (tag==="stop") {
        if (!gradients.has(parent??"") || el.childElementCount) invalid();
      } else {
        if (parent!=="defs" || !el.id || ids.has(el.id)) invalid();
        ids.set(el.id,el);
      }
      for (const a of el.attributes) if (!paintAttribute(tag,a.name,a.value)) invalid();
      continue;
    }
    if (!tags.has(tag) || parent==="defs" || gradients.has(parent??"") ||
        (parent==="pattern" && tag!=="path")) invalid();
    for (const a of el.attributes) {
      if (a.name==="fill" && ["rect","ellipse","path"].includes(tag) &&
          /^url\(#mpg[1-9]\d{0,4}(s[0-3])?\)$/.test(a.value)) {
        uses.push([el,a.value.slice(5,-1)]);
      } else if (!check(a.name,a.value)) invalid();
    }
  }
  // Two simultaneous viewers can both receive mpg1. Scope every reference.
  if (ids.size || uses.length) {
    const prefix="mp-"+Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-")+"-";
    for (const [el,key] of uses) {
      const target=ids.get(key);
      if (!target || (el.closest("pattern") && target.localName!=="linearGradient")) invalid();
      el.setAttribute("fill","url(#"+prefix+key+")");
    }
    for (const [key,el] of ids) el.id=prefix+key;
  }
}

// Standard trial source limit. Check before creating a browser decoder.
function imageInfo(data:ArrayBuffer) {
  const b = new Uint8Array(data);
  const v = new DataView(data);
  function checked(type:string, w:number, h:number) {
    if (!w || !h) throw Error("InvalidImage");
    if (w*h > 40_000_000) throw Error("LimitExceeded");
    return {type,width:w,height:h,pixels:w*h};
  }
  if (b.length>=24 && [137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82].every((n,i)=>b[i]===n))
    return checked("image/png",v.getUint32(16),v.getUint32(20));
  // A single-frame GIF is static. Reject animations and oversized subframes
  // before handing bytes to the browser decoder.
  if (b.length>=13 && b[0]===71 && b[1]===73 && b[2]===70) {
    const w=v.getUint16(6,true), h=v.getUint16(8,true);
    const palette=(flags:number)=>flags&128 ? 6<<(flags&7) : 0;
    let i=13+palette(b[10]), frame=false;
    while(i<b.length){
      const marker=b[i++];
      if(marker===59 && frame && i===b.length)return checked("image/gif",w,h);
      if(marker===33)i++;
      else if(marker===44 && !frame && i+9<b.length){
        if(v.getUint16(i,true)+v.getUint16(i+4,true)>w ||
           v.getUint16(i+2,true)+v.getUint16(i+6,true)>h)throw Error("InvalidImage");
        frame=true;
        i+=10+palette(b[i+8]);
      }else throw Error("InvalidImage");
      while(i<b.length && b[i])i+=1+b[i];
      i++;
    }
    throw Error("InvalidImage");
  }
  if (b[0]===255 && b[1]===216) {
    let pos=2;
    while (b[pos]===255) {
      while (b[pos]===255) pos++;
      const marker=b[pos++];
      if (marker===0xda || marker===0xd9 || pos+2>b.length) break;
      const length=v.getUint16(pos);
      if (length<2 || pos+length>b.length) break;
      if ([0xc0,0xc1,0xc2].includes(marker) && length>=8)
        return checked("image/jpeg",v.getUint16(pos+5),v.getUint16(pos+3));
      pos+=length;
    }
  }
  throw Error("InvalidImage");
}
const displays=new WeakMap<HTMLElement,{urls:string[],owner:symbol}>();
export async function settle(pending:Promise<void>[]) {
  // Promise.all would release the reservation while other decoders still run.
  const results=await Promise.allSettled(pending);
  if (results.some(r=>r.status==="rejected")) throw Error("InvalidImage");
}
const revoke = (urls:string[]) => urls.forEach(url=>URL.revokeObjectURL(url));
export function clear(host:HTMLElement) {
  host.replaceChildren();
  const shown=displays.get(host);
  if (shown) {
    revoke(shown.urls);
    ledger.release(shown.owner);
    displays.delete(host);
  }
  delete host.dataset.reduced;
  delete host.dataset.page;
}
export async function publish(host:HTMLElement, svg:string, images:ArrayBuffer[], index:number,
                              current:()=>boolean, job:symbol, work:number) {
  // Estimate one DOM per SVG, including per-node overhead. Allow both trees.
  let nodes=0;
  for (let i=0;i<svg.length;i++) if (svg[i]==="<") nodes++;
  const dom=sum(2*svg.length,512*nodes,4096);
  const resources=images.map(imageInfo);
  const raw=images.reduce((n,img)=>sum(n,img.byteLength),0);
  let other=sum(work,dom,dom);
  ledger.charge(job,sum(other,raw),raw);
  const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
  validateSvg(doc);
  const candidate = document.importNode(doc.documentElement,true) as unknown as SVGSVGElement;
  await prepareFonts(candidate);
  if (!current()) return;
  let layout=0;
  layoutText(candidate,bytes=>{layout=bytes; ledger.charge(job,sum(other,raw,bytes),raw)});
  other=sum(other,layout);
  const urls:string[] = [];
  try {

    const placements=resources.map(()=>[] as (SVGImageElement & {decode():Promise<void>})[]);
    for (const node of candidate.querySelectorAll("image")) {
      const id=node.getAttribute("data-image");
      if (id===null || !placements[+id]) throw Error("InvalidImage");
      placements[+id].push(node as SVGImageElement & {decode():Promise<void>});
    }
    const viewport=candidate.viewBox.baseVal;
    const scale=Math.min(host.clientWidth/viewport.width,
        Math.max(1,innerHeight-255)/viewport.height)*devicePixelRatio;
    const inputs=resources.map((r,i)=>({...r,bytes:images[i].byteLength,
        need:requiredEdge(placements[i],scale)}));
    const {plans,peak,reduced}=planImages(inputs,ledger.imageRoom(job,other));
    ledger.charge(job,sum(other,peak),peak);
    let retainedImages=0;
    const maxResources=4, maxPixels=2_000_000, maxChecks=16;
    for (let first=0; first<resources.length;) {
      let end=first, pixels=0;
      while (end<resources.length && end-first<maxResources) {
        const {type,pixels:cost}=resources[end];
        if (end!==first && pixels+cost>maxPixels) break;
        if (!placements[end].length) throw Error("InvalidImage");
        const plan=plans[end];
        const blob=await prepare(images[end],type,plan,current);
        if (!blob || !current()) return;
        retainedImages=sum(retainedImages,blob.size,4*plan.w*plan.h);
        const url=URL.createObjectURL(blob);
        urls.push(url);
        for (const node of placements[end]) node.setAttribute("href",url);
        pixels+=cost;
        end++;
      }
      // Decode the actual detached SVG elements before committing. Avoid
      // a second HTMLImageElement decode for every unique resource.
      let pending:Promise<void>[]=[];
      for (let id=first; id<end; id++) {
        for (const node of placements[id]) {
          pending.push(Promise.resolve().then(()=>node.decode()));
          if (pending.length===maxChecks) {
            await settle(pending);
            if (!current()) return;
            pending=[];
          }
        }
      }
      await settle(pending);
      if (!current()) return;
      first=end;
    }
    if (!current()) return;
    host.replaceChildren(candidate);
    host.dataset.page=String(index+1);
    if (reduced) host.dataset.reduced="1";
    else delete host.dataset.reduced;
    const previous=displays.get(host);
    const retained=sum(dom,layout,retainedImages);
    ledger.charge(job,retained,retainedImages);
    displays.set(host,{urls,owner:ledger.commit(job,retained)});
    if (previous) {
      revoke(previous.urls);
      ledger.release(previous.owner);
    }
  } finally {
    if (displays.get(host)?.urls !== urls) revoke(urls);
  }
}
