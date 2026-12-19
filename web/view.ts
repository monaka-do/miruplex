import {layoutText,prepareFonts} from "./typography.js";
import {drawingEdge,imageScale,imageViewport,planImages,prepare,type Viewport,type ImageDemand} from "./images.js";
import {ledger, sum} from "./budget.js";
const tags = new Set("svg rect ellipse text image line path g".split(" "));
const numbers = new Set("opacity x y x1 x2 y1 y2 width height cx cy rx ry stroke-width font-size font-weight".split(" "));
function check(name:string, value:string) {
  if (numbers.has(name)) return /^-?\d+(\.\d+)?$/.test(value) && Number.isFinite(Number(value));
  switch (name) {
    case "stroke-dasharray": return /^(?:[0-9]+(?:[.][0-9]+)? ){1,7}[0-9]+(?:[.][0-9]+)?$/.test(value);
    case "fill-opacity": case "stroke-opacity": return /^(0(\.\d+)?|1)$/.test(value);
    case "stroke-linecap": return ["round","square","butt"].includes(value);
    case "stroke-linejoin": return ["round","bevel","miter"].includes(value);
    case "text-anchor": return value==="middle";
    case "data-raster": return value==="true"||value==="false";
    case "data-run": return value.length<=524288;
    case "xmlns": return value === "http://www.w3.org/2000/svg";
    case "fill": case "stroke": return /^(none|#[a-fA-F0-9]{6})$/.test(value);
    case "viewBox": return /^0 0 [0-9.]+ [0-9.]+$/.test(value);
    case "d": return /^[MLAZCQ0-9. -]+$/.test(value);
    case "transform": return /^(?:(?:rotate|translate|scale)\([0-9. -]+\) *)+$/.test(value);
    case "data-front-light": return /^0\.\d{5}$/.test(value);
    case "data-contour": return /^\d{1,2}\.\d{4},#[a-fA-F0-9]{6}$/.test(value)&&parseFloat(value)<=32;
    case "data-depth": {
      if (!/^-?\d{1,4}\.\d{4},-?\d{1,4}\.\d{4},\d{1,2}\.\d{4},[0-3],(-1|\d{1,8}),[01]\.\d{5},-?[01],-?[01]$/.test(value)) return false;
      const [dx,dy,bevel,,rgb,alpha,lx,ly]=value.split(",").map(Number);
      return Math.abs(dx)<=1280 && Math.abs(dy)<=1280 && bevel<=32 &&
        rgb<=0xffffff && alpha<=1 && (lx!==0||ly!==0);
    }
    case "data-effect": {
      if(value.length>512)return false;
      const seen=new Set<number>();
      return value.split(";").every(item=>{
        if(!/^[1-5](,-?\d{1,10}(?:\.\d{1,5})?){5,9}$/.test(item))return false;
        const [kind,b,x,y,rgb,a,...fade]=item.split(",").map(Number);
        if(seen.has(kind)||b<0||b>64||Math.abs(x)>256||Math.abs(y)>256||
          !Number.isInteger(rgb)||rgb<0||rgb>0xffffff||a<0||a>1)return false;
        seen.add(kind);
        return kind===5?fade.length===4&&fade.slice(0,3).every(t=>t>=0&&t<=1):!fade.length;
      });
    }
    case "data-warp-box": return /^-?\d{1,10}\.\d{4},-?\d{1,10}\.\d{4},\d{1,10}\.\d{4},\d{1,10}\.\d{4},\d{1,2}\.\d{4}$/.test(value)&&Number(value.split(",")[4])<=32;
    case "data-warp": return /^(?:[1-9]|10|11)$/.test(value);
    case "data-picture": return /^-?\d{1,6}(,-?\d{1,6}){11,19}$/.test(value);
    case "data-image": return /^\d+$/.test(value);
    case "preserveAspectRatio": return value === "none";
    default: return false;
  }
}
// IN-04 / CT-72. Validate before adopting any document nodes. Paints form
// a DAG: ordinary shape -> pattern -> linear gradient, or shape -> gradient.
const gradients=new Set(["linearGradient","radialGradient"]);
const paintAttributes:Record<string,string[]>={
  linearGradient:["id","x1","x2","y1","y2","gradientUnits"],
  radialGradient:["id","gradientUnits","cx","cy","r"],
  stop:["offset","stop-color","stop-opacity"],
  pattern:["id","patternUnits","shape-rendering","width","height","patternContentUnits"],
  defs:[]
};
function paintAttribute(tag:string, name:string, value:string) {
  if (!paintAttributes[tag].includes(name)) return false;
  switch(name) {
    case "id": return /^mpg[1-9]\d{0,4}(s[0-3])?$/.test(value);
    case "gradientUnits": return value==="userSpaceOnUse";
    case "shape-rendering": return value==="crispEdges";
    case "patternContentUnits": return value==="objectBoundingBox";
    case "patternUnits": return value==="userSpaceOnUse";
    case "width": case "height": return ["1","2","4","8","16"].includes(value);
    case "stop-color": return /^#[a-fA-F0-9]{6}$/.test(value);
    case "offset": case "stop-opacity": return /^(0(\.\d+)?|1)$/.test(value);
    default: return /^-?\d+(\.\d+)?$/.test(value) && Math.abs(Number(value))<=(tag==="radialGradient"?50000000:2);
  }
}

export function validateSvg(doc:XMLDocument) {
  const root=doc.documentElement;
  const invalid=()=>{throw Error("InvalidSVG")};
  if (root.localName!=="svg" || doc.doctype) invalid();
  const ids=new Map<string,Element>();
  const uses:[Element,string,string][]=[];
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
      if (a.name==="data-slide" && (tag==="g" || tag==="text") && /^[1-9]\d{0,4}$/.test(a.value)) continue;
      if ((a.name==="fill" || a.name==="stroke") &&
          /^url\(#mpg[1-9]\d{0,4}(s[0-3])?\)$/.test(a.value)) {
        if (!["rect","ellipse","path","text"].includes(tag) ||
            (a.name==="stroke" && el.closest("pattern"))) invalid();
        uses.push([el,a.name,a.value.slice(5,-1)]);
      } else if (!check(a.name,a.value)) invalid();
    }
  }
  // Two simultaneous viewers can both receive mpg1. Scope every reference.
  if (ids.size || uses.length) {
    const prefix="mp-"+Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-")+"-";
    for (const [el,attribute,key] of uses) {
      const target=ids.get(key);
      if (!target || (el.closest("pattern") && target.localName!=="linearGradient")) invalid();
      el.setAttribute(attribute,"url(#"+prefix+key+")");
    }
    for (const [key,el] of ids) el.id=prefix+key;
  }
}

// Generate all SVG primitives ourselves after validation. No arbitrary
// document strings, IDs or hrefs are accepted for masks or filters.
const ns="http://www.w3.org/2000/svg";
function svgElement(parent:Element,tag:string,attrs:Record<string,string|number>) {
  const el=document.createElementNS(ns,tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));
  parent.append(el);
  return el;
}
function pictureEffects(root:SVGSVGElement,resources:{width:number,height:number}[]){
  const nodes=root.querySelectorAll<SVGImageElement>("image[data-picture]");
  if(!nodes.length)return;
  const defs=svgElement(root,"defs",{});
  for(const node of nodes){
    const values=node.getAttribute("data-picture")!.split(",").map(Number);
    // CT-140. Preserve the old 12-field picture and 18-field duotone
    // encodings. Extended clips and tiled images add two integer fields.
    const [shape,l,t,r,b,sx,sy,bright,contrast,gray,threshold,clear]=values;
    const extended=values.length===14||values.length===20;
    const adj=extended?values[12]/100000:0, flip=extended?values[13]:0;
    const duo=values.slice(extended?14:12);
    const asset=resources[Number(node.getAttribute("data-image"))];
    if(!asset || (!extended && ![12,18].includes(values.length)) ||
      shape<0 || shape>5 || (shape>=3 && !extended) || adj<0 || flip<0 || flip>3 || values.some(v=>!Number.isInteger(v)||Math.abs(v)>100000) ||
      l+r>99000 || t+b>99000 || duo.some(v=>v<0||v>255))throw Error("InvalidSVG");
    const [x,y,w,h]=["x","y","width","height"].map(k=>Number(node.getAttribute(k)));
    if(!w||!h)continue;
    const id="pic-"+crypto.getRandomValues(new Uint32Array(4)).join("-");
    const group=document.createElementNS(ns,"g");
    node.replaceWith(group);group.append(node);
    if(shape||l||r||t||b){
      const clip=svgElement(defs,"clipPath",{id});
      if(shape===1)svgElement(clip,"path",{transform:"translate("+x+" "+y+") scale("+w/100+" "+h/100+")",
        d:"M50 100 C38 86 0 62 0 30 C0 -5 36 -12 50 23 C64 -12 100 -5 100 30 C100 62 62 86 50 100Z"});
      else if(shape===2)svgElement(clip,"ellipse",{cx:x+w/2,cy:y+h/2,rx:w/2,ry:h/2});
      else if(shape===3){
        // DrawingML star5 is an inscribed five-point star, with the
        // bounding box of its tips stretched onto the picture frame.
        const points=Array.from({length:10},(_,i)=>{
          const angle=i*Math.PI/5, radius=i%2?Math.min(1,adj*2):1;
          const px=x+w/2*(1+1.05146*radius*Math.sin(angle));
          const py=y+h/2*1.10557*(1-radius*Math.cos(angle));
          return px+","+py;
        });
        svgElement(clip,"polygon",{points:points.join(" ")});
      }else if(shape===4){
        const dx=Math.min(w/2,adj*Math.min(w,h));
        svgElement(clip,"polygon",{points:[[x,y+h/2],[x+dx,y],[x+w-dx,y],
          [x+w,y+h/2],[x+w-dx,y+h],[x+dx,y+h]].map(p=>p.join(",")).join(" ")});
      }else svgElement(clip,"rect",{x,y,width:w,height:h,rx:shape===5?Math.min(w,h)*Math.min(.5,adj):0});
      group.setAttribute("clip-path","url(#"+id+")");
    }
    if(sx>0&&sy>0){
      const width=asset.width*sx/100000,height=asset.height*sy/100000;
      if(width<1||height<1||w*h/(width*height)>16384)throw Error("LimitExceeded");
      const cols=(flip&1)?2:1, rows=(flip&2)?2:1;
      const pat=svgElement(defs,"pattern",{id:id+"t",patternUnits:"userSpaceOnUse",x,y,width:width*cols,height:height*rows});
      pat.append(node);
      for(const [k,v] of Object.entries({x:0,y:0,width,height}))node.setAttribute(k,String(v));
      if(flip){
        node.id=id+"i";
        for(let i=0;i<cols;i++)for(let j=0;j<rows;j++){
          if(!i&&!j)continue;
          svgElement(pat,"use",{href:"#"+node.id,
            transform:`translate(${2*width*i} ${2*height*j}) scale(${i?-1:1} ${j?-1:1})`});
        }
      }
      svgElement(group,"rect",{x,y,width:w,height:h,fill:"url(#"+id+"t)"});
    }else if(l||t||r||b){
      const width=w/(1-(l+r)/100000),height=h/(1-(t+b)/100000);
      for(const [k,v] of Object.entries({x:x-l*width/100000,y:y-t*height/100000,width,height}))node.setAttribute(k,String(v));
    }
    if(gray||threshold>=0||bright||contrast||duo.length||clear){
      const filter=svgElement(defs,"filter",{id:id+"f","color-interpolation-filters":"sRGB",x:0,y:0,width:1,height:1});
      if(gray||threshold>=0||duo.length)svgElement(filter,"feColorMatrix",{type:"saturate",values:0});
      if(clear){
        svgElement(filter,"feColorMatrix",{type:"matrix",values:"0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  255 255 255 0 -764"});
        svgElement(filter,"feComposite",{in:"SourceGraphic",operator:"out"});
      }else{
        const fx=svgElement(filter,"feComponentTransfer",{});
        const slope=1+contrast/100000;
        ["R","G","B"].forEach((c,i)=>{
          const tag="feFunc"+c;
          if(duo.length)svgElement(fx,tag,{type:"table",tableValues:duo[i]/255+" "+duo[i+3]/255});
          else if(threshold>=0)svgElement(fx,tag,{type:"linear",slope:255,intercept:-threshold*255/100000});
          else svgElement(fx,tag,{type:"linear",slope,intercept:bright/100000+(1-slope)/2});
        });
      }
      group.setAttribute("filter","url(#"+id+"f)");
    }
  }
}

// CT-108/109. Sweep the visible half of a convex outline along the depth
// vector. Work in the bottom-right quadrant and reflect the result back.
function extrude(face:SVGGraphicsElement, defs:Element, id:string, depth:number[]) {
  const [dx,dy,,material,color,alpha,lx,ly]=depth;
  const fill=face.getAttribute("fill")??"none";
  if ((!dx&&!dy) || (fill==="none" && color===-1 && material!==3)) return;
  const rgb=color!==-1?color:fill.startsWith("#")?parseInt(fill.slice(1),16):null;
  const sx=dx<0?-1:1, sy=dy<0?-1:1, a=Math.abs(dx), b=Math.abs(dy);
  const opacity=color===-1?Number(face.getAttribute("fill-opacity")??1):alpha;
  // Local side normals, diffuse key light and a weaker fill from the left.
  function shade(nx:number,ny:number) {
    if (rgb===null) return fill;
    const dot=(nx*sx*lx+ny*sy*ly)/Math.hypot(lx,ly);
    const level=Math.max(.24, .46 + .30*dot - .12*nx*sx + (material===1 ? .04 : 0));
    const channel=(value:number)=>Math.round((value&255)*level).toString(16).padStart(2,"0");
    return "#"+channel(rgb>>16)+channel(rgb>>8)+channel(rgb);
  }
  // A freeform path may have holes or several subpaths. Keep the bounded
  // approximation for these and wireframes, using the actual paint and camera.
  if (face.localName==="path" || material===3) {
    const length=Math.hypot(a,b);
    const steps=Math.min(12,Math.ceil(length/3));
    const paint=shade(a/length,b/length);
    for(let i=steps;i>=1;i--){
      const side=face.cloneNode(false) as SVGGraphicsElement;
      side.style.filter="";
      if(material===3) {
        side.setAttribute("fill-opacity","0.15");
        side.setAttribute("stroke-opacity","0.35");
      } else {
        side.setAttribute("fill",paint);
        side.setAttribute("fill-opacity",String(opacity));
        side.setAttribute("stroke","none");
      }
      side.setAttribute("transform",`translate(${dx*i/steps} ${dy*i/steps})`);
      face.before(side);
    }
    return;
  }
  const num=(key:string)=>Number(face.getAttribute(key));
  const oval=face.localName==="ellipse";
  const w=oval?2*num("rx"):num("width"), h=oval?2*num("ry"):num("height");
  if(w<=0||h<=0)return;
  const x=oval?num("cx")-w/2:num("x"), y=oval?num("cy")-h/2:num("y");
  const rx=oval?w/2:Math.min(num("rx"),w/2,h/2), ry=oval?h/2:rx;
  const transform=`translate(${x+(sx<0?w:0)} ${y+(sy<0?h:0)}) scale(${sx} ${sy})`;
  function wall(d:string,paint:string) {
    const path=svgElement(face.parentElement!,"path",{d,transform,fill:paint,"fill-opacity":opacity});
    face.before(path);
  }
  if(!rx||!ry) {
    if(a)wall(`M${w} 0 L${w+a} ${b} L${w+a} ${h+b} L${w} ${h} Z`,shade(1,0));
    if(b)wall(`M0 ${h} L${w} ${h} L${w+a} ${h+b} L${a} ${h+b} Z`,shade(0,1));
    return;
  }
  // Tangency occurs where the ellipse normal is perpendicular to (a,b).
  // The opposite tangent is the reflection about the centre. Reuse the same
  // three arcs in reverse order for the back edge.
  const angle=Math.atan2(-ry*a,rx*b);
  const px=w-rx+rx*Math.cos(angle), py=ry+ry*Math.sin(angle);
  const qx=w-px, qy=h-py;
  const cw=`A${rx} ${ry} 0 0 1`, ccw=`A${rx} ${ry} 0 0 0`;
  const d=`M${px} ${py} ${cw} ${w} ${ry} L${w} ${h-ry} ${cw} ${w-rx} ${h} L${rx} ${h} ${cw} ${qx} ${qy}
    L${qx+a} ${qy+b} ${ccw} ${rx+a} ${h+b} L${w-rx+a} ${h+b} ${ccw} ${w+a} ${h-ry+b}
    L${w+a} ${ry+b} ${ccw} ${px+a} ${py+b} Z`;
  if(rgb===null)return wall(d,fill);
  // Project stops onto the vector perpendicular to the extrusion so the
  // lighting stays constant along each generator, even for a wide ellipse.
  const span=(px-qx)*b+(qy-py)*a, scale=span/(a*a+b*b);
  const ramp=svgElement(defs,"linearGradient",{id,gradientUnits:"userSpaceOnUse",
    x1:px,y1:py,x2:px-b*scale,y2:py+a*scale});
  function stop(x:number,y:number,t:number) {
    const nx=Math.cos(t)/rx, ny=Math.sin(t)/ry, len=Math.hypot(nx,ny);
    const offset=Math.min(1,Math.max(0,((px-x)*b+(y-py)*a)/span));
    svgElement(ramp,"stop",{offset,"stop-color":shade(nx/len,ny/len)});
  }
  stop(px,py,angle);
  stop(w,ry,0);
  stop(w,h-ry,0);
  stop(w-rx+rx*Math.SQRT1_2,h-ry+ry*Math.SQRT1_2,Math.PI/4);
  stop(w-rx,h,Math.PI/2);
  stop(rx,h,Math.PI/2);
  stop(qx,qy,angle+Math.PI);
  wall(d,"url(#"+id+")");
}

// CT-139. Sample the envelope at grapheme centres. Keep glyphs as SVG
// text, including the original outline, gradient and hyperlink.
function envelope(el:SVGGraphicsElement,warp:number,size:number){
  if(![1,4,5].includes(warp)||!el.dataset.warpBox||!el.textContent||
     el.childElementCount||el.textContent.length>32||size<=0)return;
  const [x,y,w,h]=el.dataset.warpBox.split(",").map(Number);
  if(w<=0||h<=0)return;
  const ctx=document.createElement("canvas").getContext("2d");
  if(!ctx)return;
  ctx.font=(el.getAttribute("font-weight")??"normal")+" "+size+"px "+(el.style.fontFamily||"sans-serif");
  const chars=Array.from(new Intl.Segmenter(undefined,{granularity:"grapheme"}).segment(el.textContent),s=>s.segment);
  const metrics=chars.map(c=>ctx.measureText(c));
  const width=metrics.reduce((a,m)=>a+m.width,0);
  const ascent=Math.max(...metrics.map(m=>m.actualBoundingBoxAscent));
  const descent=Math.max(...metrics.map(m=>m.actualBoundingBoxDescent));
  if(!width||ascent+descent<=0)return;
  // A proportional fallback can compress a trailing Latin word into the
  // first line. Use full Japanese cells to decide whether it fits.
  const suffix=chars.findIndex(c=>/^[A-Za-z0-9]$/.test(c));
  const tailWidth=suffix>0?metrics.slice(suffix).reduce((a,m)=>a+m.width,0):0;
  const split=warp!==1 && el.dataset.wrapArt && suffix>0 &&
    chars.slice(0,suffix).every(c=>/^[ぁ-ヿ一-鿿]$/.test(c)) &&
    chars.slice(suffix).every(c=>/^[A-Za-z0-9]$/.test(c)) &&
    tailWidth<=width/2 &&
    suffix*size+tailWidth>w && h>=size*2
    ? suffix : chars.length;
  const lineWidth=metrics.slice(0,split).reduce((a,m)=>a+m.width,0);
  if(!lineWidth)return;
  const group=document.createElementNS(ns,"g");
  for(const a of el.attributes){
    if(!["x","y","textLength","lengthAdjust","text-anchor"].includes(a.name))group.setAttribute(a.name,a.value);
  }
  el.replaceWith(group);
  // The ArchUp baseline is a half ellipse. Track its arc length so that
  // narrow Latin letters advance less than full-width Japanese glyphs.
  const rx=w/2,ry=h/2;
  let angle=0,advance=0;
  const step=(length:number)=>{
    const speed=(a:number)=>Math.hypot(rx*Math.sin(a),ry*Math.cos(a));
    angle+=length/speed(angle+length/(2*speed(angle)));
  };
  for(let i=0;i<chars.length;i++){
    const half=metrics[i].width/2;
    if(i===split)advance=0;
    const t=(advance+half)/lineWidth;
    let transform:string;
    if(warp===1){
      const fit=Math.min(1,Math.PI*Math.hypot(rx,ry)/Math.SQRT2/width);
      step(half*fit);
      const slope=Math.atan2(-ry*Math.cos(angle),rx*Math.sin(angle));
      transform=`translate(${x+rx-rx*Math.cos(angle)} ${y+ry-ry*Math.sin(angle)}) rotate(${slope*180/Math.PI}) scale(${fit} 1)`;
      step(half*fit);
    }else{
      // Wave1 uses one period with a 1/8-height amplitude. Inflate
      // expands from half height at either end to full height centrally.
      const wave=warp===4;
      const mid=y+ry-(wave?h/8*Math.sin(t*2*Math.PI):0);
      const height=h*(wave ? .75 : 1-2*(t-.5)**2);
      const lines=split<chars.length?2:1;
      const sy=height/(ascent+descent)/lines;
      const center=mid+(lines===1?0:(i<split?-1:1)*height/4);
      transform=`translate(${x+t*w} ${center+sy*(ascent-descent)/2}) scale(${w/lineWidth} ${sy})`;
    }
    svgElement(group,"text",{transform,x:-half,y:0}).textContent=chars[i];
    advance+=half*2;
  }
  return group;
}

function drawingEffects(root:SVGSVGElement){
  const targets=root.querySelectorAll<SVGGraphicsElement>("[data-effect],[data-depth],[data-warp]");
  if(!targets.length)return;
  if(targets.length>2048)throw Error("LimitExceeded");
  const defs=svgElement(root,"defs",{});
  const prefix="fx-"+crypto.getRandomValues(new Uint32Array(4)).join("-");
  let serial=0;
  // CT-139. Chain primitives on a single filter so adding a glow or shadow
  // cannot replace the bevel applied earlier to the same face.
  const filters=new Map<SVGGraphicsElement,SVGElement>();
  function shadow(el:SVGGraphicsElement,kind:number,blur:number,x:number,y:number,color:string,opacity:number) {
    let filter=filters.get(el);
    if(!filter){
      const id=prefix+(serial++);
      filter=svgElement(defs,"filter",{id,x:"-60%",y:"-60%",width:"220%",height:"220%","color-interpolation-filters":"sRGB"});
      filters.set(el,filter);
      el.setAttribute("filter","url(#"+id+")");
    }
    const input=filter.lastElementChild?.getAttribute("result")??"SourceGraphic";
    const result="layer"+filter.childElementCount;
    if(kind===2){
      svgElement(filter,"feOffset",{in:"SourceAlpha",dx:-x,dy:-y});
      svgElement(filter,"feGaussianBlur",{stdDeviation:blur/3,result:"soft"});
      svgElement(filter,"feComposite",{operator:"out",in:"SourceAlpha",result:"inside",in2:"soft"});
      svgElement(filter,"feFlood",{"flood-color":color,"flood-opacity":opacity});
      svgElement(filter,"feComposite",{operator:"in",in2:"inside"});
      svgElement(filter,"feComposite",{operator:"over",in2:input,result});
    }else if(kind===3||kind===4){
      // Spread glow outside the silhouette. Soft edge instead erodes alpha
      // before blurring, then clips to the original coloured artwork.
      svgElement(filter,"feMorphology",{in:"SourceAlpha",operator:kind===3?"dilate":"erode",radius:blur/2});
      svgElement(filter,"feGaussianBlur",{stdDeviation:kind===4?blur/3:blur/5,result:"feather"});
      if(kind===4)svgElement(filter,"feComposite",{operator:"in",in:input,in2:"feather",result});
      else{
        svgElement(filter,"feFlood",{"flood-color":color,"flood-opacity":opacity});
        svgElement(filter,"feComposite",{operator:"in",in2:"feather",result:"halo"});
        svgElement(filter,"feComposite",{operator:"over",in:input,in2:"halo",result});
      }
    }else{
      svgElement(filter,"feDropShadow",{in:input,dx:x,dy:y,stdDeviation:blur/2,"flood-color":color,"flood-opacity":opacity,result});
    }
  }
  function bevelFace(face:SVGGraphicsElement,width:number,lx:number,ly:number){
    // Opposite inset highlights and shadows follow the light rig.
    shadow(face,2,width,width*lx/2,width*ly/2,"#ffffff",.52);
    shadow(face,2,width,-width*lx/2,-width*ly/2,"#102040",.72);
  }
  for(let el of targets){
    const num=(key:string)=>Number(el.getAttribute(key));
    const text=el.localName==="text";
    const size=num("font-size");
    const warp=num("data-warp");
    const art=warp&&text?envelope(el,warp,size):undefined;
    if(art){
      el=art;
      const bevel=Number(el.dataset.warpBox!.split(",")[4]);
      if(bevel)bevelFace(el,bevel,0,-1);
    }else if(warp&&text&&el.textContent&&el.textContent.length<=128){
      const n=Array.from(el.textContent).length;
      const base=num("y"),ys:number[]=[],angles:number[]=[];
      const arc=(t:number)=>{
        const mid=2*t-1;
        switch(warp){
          case 1:return -Math.sin(t*Math.PI);
          case 2:return Math.sin(t*Math.PI);
          case 3:return -1.35*Math.sin(2*t*Math.PI);
          case 4:return .48*Math.sin(t*Math.PI*2);
          case 5:case 11:return -.32*Math.sin(t*Math.PI);
          case 6:return .32*Math.sin(t*Math.PI);
          case 7:return .85*Math.abs(mid);
          case 8:return -.65*Math.abs(mid);
          case 9:return -mid*.7;
          default:return 0;
        }
      };
      for(let i=0;i<n;i++){
        const t=i/Math.max(1,n-1);
        ys.push(base+size*arc(t));
        angles.push(Math.atan((arc(t+.01)-arc(t-.01))/(.016*n))*180/Math.PI);
      }
      el.setAttribute("y",ys.join(" "));
      el.setAttribute("rotate",angles.join(" "));
      if(warp===3 && n>2){
        const radius=size*n*.14;
        const center=num("x")+size*n*.44;
        const points=Array.from({length:n},(_,i)=>i*2*Math.PI/n);
        el.setAttribute("x",points.map(t=>center+radius*Math.sin(t)).join(" "));
        el.setAttribute("y",points.map(t=>base+size*.65-radius*Math.cos(t)).join(" "));
        el.setAttribute("rotate",points.map(t=>t*180/Math.PI).join(" "));
      }
      if(warp===10)el.setAttribute("transform","translate(0 "+base*.2+") scale(1 .8)");
    }
    if(el.hasAttribute("data-depth")&&el.localName==="g"){
      const depth=el.getAttribute("data-depth")!.split(",").map(Number);
      const [,,bevel,material]=depth;
      const face=el.querySelector<SVGGraphicsElement>("rect,ellipse,path");
      if(!face)continue;
      if(material===3){face.setAttribute("fill","#dddddd");face.setAttribute("fill-opacity","0.45");face.setAttribute("stroke","#687788")}
      // A multi-face preset already describes the sides. Sweeping only
      // its first path would create a spurious second wall under the base.
      const compound=face.localName==="path"&&face.parentElement?.querySelector("path ~ path");
      if(!compound){
        extrude(face,defs,prefix+(serial++),depth);
        if(el.dataset.contour&&face.localName!=="path"){
          const [width,ink]=el.dataset.contour.split(",");
          const rear=face.cloneNode(false) as SVGGraphicsElement;
          rear.removeAttribute("data-effect");
          rear.setAttribute("transform",`translate(${depth[0]} ${depth[1]})`);
          rear.setAttribute("fill","none");
          rear.setAttribute("stroke",ink);
          rear.setAttribute("stroke-width",width);
          face.before(rear);
        }
        if(bevel && material===1 && face.getAttribute("fill")!=="none"){
          // A bevelled metal face reflects a broad highlight towards the key light.
          const id=prefix+(serial++),u=depth[6]/2,v=depth[7]/2;
          const shine=svgElement(defs,"linearGradient",{id,x1:.5+u,y1:.5+v,x2:.5-u,y2:.5-v});
          for(const [offset,alpha] of [[0,.98],[.42,.88],[1,.12]])
            svgElement(shine,"stop",{offset,"stop-color":"#ffffff","stop-opacity":alpha});
          const sheen=face.cloneNode(false) as SVGGraphicsElement;
          sheen.removeAttribute("data-effect");
          sheen.setAttribute("fill","url(#"+id+")");
          sheen.setAttribute("stroke","none");
          face.after(sheen);
          bevelFace(sheen,bevel,depth[6],depth[7]);
        }else if(bevel)bevelFace(face,bevel,depth[6],depth[7]);
      }
      if(el.dataset.frontLight){
        const add=255*Number(el.dataset.frontLight);
        for(const surface of el.querySelectorAll("rect,ellipse,path")){
          const fill=surface.getAttribute("fill");
          if(!fill?.startsWith("#")||surface.hasAttribute("transform")||surface.hasAttribute("opacity"))continue;
          const lit=fill.replace(/[a-f0-9]{2}/gi,v=>Math.min(255,Math.round(parseInt(v,16)+add)).toString(16).padStart(2,"0"));
          surface.setAttribute("fill",lit);
        }
      }
      if(material===1)el.style.filter="brightness(1.04) saturate(.94)";
    }
    if(!el.hasAttribute("data-effect"))continue;
    for(const item of el.getAttribute("data-effect")!.split(";")){
      const [kind,blur,x,y,rgb,opacity,start,end,endAlpha,bottom]=item.split(",").map(Number);
      if(kind===5){
        const edge=bottom||(text?parseFloat(el.getAttribute("y")!)+size*.15:el.localName==="ellipse"?num("cy")+num("ry"):num("y")+num("height"));
        const id=prefix+(serial++);
        const gradient=svgElement(defs,"linearGradient",{id,x1:0,x2:0,y1:0,y2:1});
        const stop=(offset:number,alpha:number)=>svgElement(gradient,"stop",{offset,"stop-color":"white","stop-opacity":alpha});
        stop(0,0);stop(1-end,0);stop(1-end,endAlpha);stop(1-start,opacity);
        const mask=svgElement(defs,"mask",{id:id+"m",maskContentUnits:"objectBoundingBox"});
        svgElement(mask,"rect",{width:1,height:1,fill:"url(#"+id+")"});
        const copy=el.cloneNode(true) as SVGGraphicsElement;
        copy.setAttribute("transform","translate("+x+" "+(2*edge+y)+") scale(1 -1)");
        copy.setAttribute("mask","url(#"+id+"m)");
        copy.setAttribute("aria-hidden","true");
        copy.removeAttribute("data-effect");
        copy.setAttribute("pointer-events","none");
        copy.removeAttribute("data-slide");
        for(const link of copy.querySelectorAll("[data-slide]"))link.removeAttribute("data-slide");
        if(blur)copy.style.filter="blur("+blur/2+"px)";
        el.before(copy);
      }else shadow(el,kind,blur,x,y,"#"+rgb.toString(16).padStart(6,"0"),opacity);
    }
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
                              current:()=>boolean, job:symbol, work:number, readViewport:()=>Viewport):Promise<ImageDemand|undefined> {
  // Still validate every placement below, including references with no resource.
  const viewport=imageViewport(images.length,readViewport);
  // Keep the existing conservative DOM allowance during preparation.
  let nodes=0;
  for (let i=0;i<svg.length;i++) if (svg[i]==="<") nodes++;
  const dom=sum(2*svg.length,512*nodes,4096,12288*(svg.match(/ data-(picture|effect|depth|warp)=/g)?.length??0),
    32768*(svg.match(/ data-warp-box=/g)?.length??0),
    12288*(svg.match(/ data-effect='[^']*;/g)?.length??0));
  const resources=images.map(imageInfo);
  const raw=images.reduce((n,img)=>sum(n,img.byteLength),0);
  let other=sum(work,dom,dom);
  ledger.charge(job,sum(other,raw),raw);
  const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
  validateSvg(doc);
  // Transfer the validated tree without cloning it. It stays detached until
  // layout, image decoding and the final current-request check have passed.
  const candidate = document.adoptNode(doc.documentElement) as unknown as SVGSVGElement;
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
    const {width,height}=candidate.viewBox.baseVal;
    const bounds={width,height};
    const scale=viewport?imageScale(viewport,bounds):0;
    // Only numeric measurements survive a replan, never detached DOM or buffers.
    const demand=resources.map((r,i)=>({
      source:Math.max(r.width,r.height),edge:drawingEdge(placements[i])
    }));
    const inputs=resources.map((r,i)=>({...r,bytes:images[i].byteLength,
        need:demand[i].edge*scale}));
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
    drawingEffects(candidate);
    pictureEffects(candidate,resources);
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
    return viewport?{bounds,scale,images:demand}:undefined;
  } finally {
    if (displays.get(host)?.urls !== urls) revoke(urls);
  }
}
