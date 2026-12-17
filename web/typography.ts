// Only plain text and a fixed MathML vocabulary reach the live DOM.
const svgNS="http://www.w3.org/2000/svg";
const mathNS="http://www.w3.org/1998/Math/MathML";
const tokens=new Set(["mo","mi","mn","mtext"]);
const groups=new Set("mrow mfrac mroot msqrt munder mover munderover msub msup msubsup mmultiscripts mprescripts mtable mtr mtd".split(" "));
const families:Record<string,string>={
  "游ゴシック":"Yu Gothic","游明朝":"Yu Mincho","メイリオ":"Meiryo",
  "ＭＳ ゴシック":"MS Gothic","ＭＳ 明朝":"MS Mincho",
};
// Fixed assets only. Font names inside PPTX can never become URLs.
const pendingFonts=new Map<string,Promise<void>>();
function ensureFont(name:string,source:string){
  let ready=pendingFonts.get(name);
  if(!ready){
    const face=new FontFace(name,source,name==="Miruplex Emoji"?{unicodeRange:"U+1F000-1FAFF,U+2600-27BF,U+FE0F,U+200D,U+E0020-E007F"}:{});
    ready=face.load().then(font=>{document.fonts.add(font)}).catch(()=>{pendingFonts.delete(name)});
    pendingFonts.set(name,ready);
  }
  return ready;
}
const pictograph=/[\p{Emoji_Presentation}\uFE0F\u200D]/u;
export async function prepareFonts(root:SVGSVGElement){
  const pending=[];
  if(root.querySelector('text[data-run*="\\"math\\""]')){
    pending.push(ensureFont("Miruplex Math",'local("Cambria Math"),local("STIX Two Math"),url("'+new URL("./stix-two-math.woff2",import.meta.url)+'")'));
  }
  if(pictograph.test(root.textContent??"")){
    pending.push(ensureFont("Miruplex Emoji",'local("Apple Color Emoji"),local("Segoe UI Emoji"),local("Noto Color Emoji"),url("'+new URL("./noto-emoji.woff2",import.meta.url)+'")'));
  }
  await Promise.all(pending);
}
const emoji='"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji","Miruplex Emoji"';
function fonts(latin:string,ea:string,useEmoji:boolean){
  const names=[latin,ea].filter(n=>typeof n==="string" && /^[\p{L}\p{N} ._-]{1,80}$/u.test(n));
  const faces=names.map(n=>'"'+(Object.hasOwn(families,n)?families[n]:n)+'"');
  const serif=/Mincho|明朝|Times|Cambria/i.test(names.join(" "));
  const mono=/Courier|Consolas/.test(latin);
  const fallback=mono?'"Liberation Mono",monospace':serif?
    '"Liberation Serif","Yu Mincho","Noto Serif CJK JP",serif':
    'Calibri,Carlito,Arial,"Yu Gothic",Meiryo,"Hiragino Sans","Noto Sans CJK JP",sans-serif';
  return [...faces,...(useEmoji?[emoji]:[]),fallback].join(",");
}
type Style={
  box:number; line:number; columns:number; gap:number; reduction:number; width:number; height:number; align:number; vertical:number;
  diagram?:boolean; wrap:boolean; italic:boolean; u:number; strike:number; mark?:string;
  rise:number; spacing:number; caps:number; latin:string; ea:string;
  outline?:string; weight:number; opacity?:number; math?:unknown; block?:boolean;
};
function color(c:string){
  if(!/^#[a-f0-9]{6}$/i.test(c))throw Error("InvalidSVG");
  return c;
}
function mathTree(a:unknown,depth=0):MathMLElement{
  if(depth>80||!Array.isArray(a)||a.length!==2)throw Error("InvalidSVG");
  const [tag,value]=a;
  if(tokens.has(tag)&&typeof value==="string"){
    const node=document.createElementNS(mathNS,tag);
    if(tag==="mi"&&!pendingFonts.has("Miruplex Math")){
      node.setAttribute("mathvariant","normal");
      node.style.fontStyle="italic";
    }
    node.textContent=value;
    return node;
  }
  if(!groups.has(tag)||!Array.isArray(value))throw Error("InvalidSVG");
  const node=document.createElementNS(mathNS,tag);
  for(const v of value)node.append(mathTree(v,depth+1));
  return node;
}
function attrs(el:Element,values:Record<string,string|number>){
  for(const [key,v] of Object.entries(values))el.setAttribute(key,String(v));
}
function face(el:SVGTextElement,s:Style,size:number){
  const t=el.style;
  t.whiteSpace="pre";
  t.textRendering="geometricPrecision";
  t.fontFamily=fonts(s.latin,s.ea,pictograph.test(el.textContent!));
  if(s.italic)t.fontStyle="italic";
  if(s.caps===1)el.textContent=el.textContent!.toUpperCase();
  if(s.caps===2)t.fontVariant="small-caps";
  if(s.spacing)t.letterSpacing=s.spacing+"px";
  if(s.opacity!==undefined)t.fillOpacity=String(s.opacity);
  if(s.rise)el.setAttribute("font-size",String(size*.65));
  if(s.outline){
    attrs(el,{stroke:color(s.outline),"stroke-width":s.weight,"stroke-linejoin":"round","paint-order":"fill stroke"});
  }
}
function decorate(el:SVGTextElement,s:Style,x:number,y:number,w:number,z:number){
  if(s.mark){
    const rect=document.createElementNS(svgNS,"rect");
    attrs(rect,{x,y:y-z,width:w,height:z*1.24,fill:color(s.mark)});
    el.before(rect);
  }
  const ink=el.getAttribute("fill")!;
  const pen=Math.max(.6,z*.055);
  function line(kind:number,base:number){
    if(!kind||!w)return;
    const path=document.createElementNS(svgNS,"path");
    let d="M"+x+" "+base+"h"+w;
    if(kind===2)d="M"+x+" "+(base-pen)+"h"+w+"M"+x+" "+(base+pen)+"h"+w;
    if(kind===3){
      const count=Math.min(512,Math.max(1,Math.round(w/(pen*3))));
      d="M"+x+" "+base;
      for(let i=0;i<count;i++)d+="q"+(w/count/2)+" "+(i%2?-2:2)*pen+" "+w/count+" 0";
    }
    if(kind===4||kind===5)attrs(path,{"stroke-dasharray":(kind===4 ? .1:pen*3)+" "+pen*2,"stroke-linecap":"round"});
    attrs(path,{d,stroke:ink,fill:"none","stroke-width":pen});
    el.after(path);
  }
  line(s.u,y+z*.135);
  line(s.strike,y-z*.31);
}
type Run={el:SVGTextElement;s:Style;z:number;probe:SVGTextElement;math?:MathMLElement};
type Part={run:Run;value:string;w:number;h:number};
function renderLine(parts:Part[],origin:number,baseline:number,offset:number){
  const first=parts[0].run.s;
  const width=parts.reduce((n,p)=>n+p.w,0);
  let x=origin+(first.width-width)*(first.block ? .5 : first.align);
  for(const {run:{el,s,z,math},value,w,h} of parts){
    const y=baseline-s.rise*z;
    if(math){
      const box=document.createElementNS(svgNS,"foreignObject");
      attrs(box,{x:x-2,y:y-z*.36-h/2-2,width:w+5,height:h+5});
      box.append(math);
      el.before(box);
    }else{
      const out=el.cloneNode(false) as SVGTextElement;
      out.textContent=value;
      attrs(out,{x,y});
      if(s.vertical){
        if(s.vertical===1||s.vertical===4){
          out.style.writingMode="vertical-rl";
          out.style.textOrientation=s.vertical===4?"upright":"mixed";
          attrs(out,{x:origin+first.width-z*.5-offset,y:baseline-z});
        }else{
          const up=s.vertical===3;
          attrs(out,{x:0,y:0,transform:"translate("+(origin+(up?z+offset:first.width-z-offset))+" "+(baseline-z+(up?s.height:0))+") rotate("+(up?-90:90)+")"});
        }
      }
      el.before(out);
      decorate(out,s,x,y,w,Number(out.getAttribute("font-size")));
    }
    x+=w;
  }
}
// Measure a single inert batch. The candidate and its images stay detached until commit.
export function layoutText(root:SVGSVGElement,reserve:(bytes:number)=>void){
  const nodes=root.querySelectorAll<SVGTextElement>("text[data-run]");
  if(!nodes.length)return;
  if(nodes.length>20000)throw Error("LimitExceeded");
  let cost=0;
  for(const el of nodes){
    const raw=el.getAttribute("data-run")!;
    cost+=3072+raw.length*4+(raw.includes('"math":')?raw.split("[").length*1024:0);
  }
  reserve(cost);
  const box=document.createElement("div");
  Object.assign(box.style,{position:"fixed",visibility:"hidden",pointerEvents:"none",left:"0",top:"0",contain:"strict",width:"1px",height:"1px"});
  const svg=document.createElementNS(svgNS,"svg");
  box.append(svg);
  const lines=new Map<number,Run[]>();
  for(const el of nodes){
    const s=JSON.parse(el.getAttribute("data-run")!) as Style;
    el.removeAttribute("data-run");
    const z=Number(el.getAttribute("font-size"));
    face(el,s,z);
    const probe=el.cloneNode(true) as SVGTextElement;
    svg.append(probe);
    const run:Run={el,s,z,probe};
    if(s.math){
      const m=document.createElementNS(mathNS,"math");
      m.setAttribute("display",s.block?"block":"inline");
      m.style.display="inline math";
      if(s.block)m.style.setProperty("math-style","normal");
      m.style.whiteSpace="nowrap";
      m.style.fontSize=z+"px";
      m.style.fontFamily='"Miruplex Math","Cambria Math","STIX Two Math","Latin Modern Math",math,serif';
      m.style.color=el.getAttribute("fill")!;
      m.append(mathTree(s.math));
      box.append(m);
      run.math=m;
    }
    if(!lines.has(s.line))lines.set(s.line,[]);
    lines.get(s.line)!.push(run);
  }
  document.body.append(box);
  try{
    let prev=-1,extra=0;
    const graphemes=new Intl.Segmenter("ja",{granularity:"grapheme"});
    for(const runs of lines.values()){
      const {el,s}=runs[0];
      if(s.box!==prev){extra=0;prev=s.box}
      const origin=Number(el.getAttribute("x")),base=Number(el.getAttribute("y"));
      const step=Math.max(...runs.map(r=>r.z))*1.2*(1-s.reduction);
      const across=(s.width-(s.columns-1)*s.gap)/s.columns;
      const extent=s.vertical?s.height:across;
      const perColumn=Math.max(1,Math.floor(s.height/step));
      let column=0,offset=0;
      if(!s.vertical) s.width=across;
      let parts:Part[]=[],width=0;
      const flush=()=>{
        if(parts.length)renderLine(parts,origin+column*(across+s.gap),base+extra,offset);
        parts=[];width=0;
      };
      for(const run of runs){
        const {probe,math}=run;
        const size=math?.getBoundingClientRect();
        const w=size?.width??probe.getComputedTextLength();
        const value=probe.textContent!;
        if(!Number.isFinite(w)||size&&(!w||!size.height))throw Error("UnsupportedDrawing");
        // Keep a short cached SmartArt label together across font substitutions.
        if(s.diagram && runs.length===1 && !s.vertical && !math && extent>0 && w>extent && w<=extent*1.3){
          attrs(run.el,{textLength:extent,lengthAdjust:"spacingAndGlyphs"});
          parts.push({run,value,w:extent,h:0});
          continue;
        }
        if(s.wrap&&extent>0&&(width+w>extent+.5||s.vertical)&&!math&&value.length>1){
          let start=0,end=0,used=0;
          for(const {index,segment} of graphemes.segment(value)){
            const length=s.vertical===4 ? run.z : probe.getSubStringLength(index,segment.length);
            if(width+used+length>extent+.5 && (used||width) && !/^[、。！？）」』]/.test(segment)){
              if(index>start)parts.push({run,value:value.slice(start,index),w:used,h:0});
              reserve(cost+=2048);
              flush();
              if(s.vertical)offset+=step;
              else if(column+1<s.columns && extra+step>=step*perColumn){column++;extra=0}
              else extra+=step;
              start=index;used=0;
            }
            used+=length;end=index+segment.length;
          }
          parts.push({run,value:value.slice(start,end),w:used,h:0});width+=used;
        }else{
          parts.push({run,value,w,h:size?.height??0});width+=w;
        }
      }
      flush();
      for(const r of runs)r.el.remove();
    }
  }finally{box.remove()}
}
