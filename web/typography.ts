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
  rtlColumns?:boolean; hanging?:boolean; diagram?:boolean; wrap:boolean; italic:boolean; u:number; strike:number; mark?:string;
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
type Part={fit?:number;run:Run;value:string;w:number;h:number};
function renderLine(parts:Part[],origin:number,baseline:number,offset:number){
  const first=parts[0].run.s;
  const width=parts.reduce((n,p)=>n+p.w,0);
  let x=origin+(first.width-width)*(first.block ? .5 : first.align);
  for(const {run:{el,s,z,math},value,w,h,fit} of parts){
    const y=baseline-s.rise*z;
    if(math){
      const box=document.createElementNS(svgNS,"foreignObject");
      attrs(box,{x:x-2,y:y-z*.36-h/2-2,width:w+5,height:h+5});
      box.append(math);
      el.before(box);
    }else{
      const out=el.cloneNode(false) as SVGTextElement;
      out.textContent=value;
      if(fit)attrs(out,{textLength:fit,lengthAdjust:"spacingAndGlyphs"});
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
    let prev=-1,extra=0,column=0,top=0;
    const graphemes=new Intl.Segmenter("ja",{granularity:"grapheme"});
    for(const runs of lines.values()){
      const {el,s}=runs[0];
      const origin=Number(el.getAttribute("x")),base=Number(el.getAttribute("y"));
      const step=Math.max(...runs.map(r=>r.z))*1.2*(1-s.reduction);
      const across=(s.width-(s.columns-1)*s.gap)/s.columns;
      const extent=s.vertical?s.height:across;
      const multi=!s.vertical && s.columns>1;
      const ascent=Math.max(...runs.map(r=>r.z))*1.03;
      if(s.box!==prev){
        extra=0;column=0;prev=s.box;top=base-ascent;
      }
      // Rust supplies paragraph baselines. Carry the wrapped advance and
      // column across explicit breaks, resetting only on a new text body.
      const nextColumn=()=>{
        if(multi && column+1<s.columns && base+extra-top>s.height+step*.2){
          column++;extra=top+ascent-base;
        }
      };
      nextColumn();
      let offset=0;
      if(!s.vertical)for(const r of runs)r.s.width=across;
      let parts:Part[]=[],width=0,mixedFit=false;
      const flush=()=>{
        const visual=multi && s.rtlColumns ? s.columns-1-column : column;
        if(multi && s.wrap && parts.length===1 && parts[0].w>extent && parts[0].w<=extent*1.07 && mixedFit){
          parts[0].fit=extent;parts[0].w=extent;
        }
        if(parts.length)renderLine(parts,origin+visual*(across+s.gap),base+extra,offset);
        parts=[];width=0;mixedFit=false;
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
        if(s.wrap&&extent>0&&(width+w>extent+.5||s.vertical)&&!math&&value.length>0){
          let start=0,end=0,used=0;
          // Small metric differences in fallback Latin fonts can push one
          // full-width character out of a narrow, mixed-script column.
          const mixed=multi && runs.length===1 && /[a-zA-Z]/.test(value) && /[ぁ-ヿ一-龯]/.test(value);
          const append=(end:number)=>{
            if(end===start)return;
            const slice=value.slice(start,end);
            parts.push({run,value:slice,w:used,h:0});
          };
          for(const {index,segment} of graphemes.segment(value)){
            const measured=probe.getSubStringLength(index,segment.length);
            // A CJK stop at the start of a wrapped row retains a full cell
            // even when the probe kerns consecutive punctuation.
            const length=s.vertical===4 ? run.z : multi && /^[、。]$/.test(segment)
              ? Math.max(measured,run.z+run.s.spacing) : measured;
            const over=width+used+length>extent+.5;
            // In columns, limit punctuation overhang to a quarter em and
            // never consume more than half the gutter.
            const hang=(!multi || (s.hanging && width+used+length<=extent+Math.min(run.z/4,s.gap/2))) && /^[、。！？）」』]/.test(segment);
            const fit=mixed && over && used+length<=extent*1.07 && /[a-zA-Z]/.test(value.slice(start,index));
            if(fit)mixedFit=true;
            if(over && (used||width) && !hang && !fit){
              append(index);
              reserve(cost+=2048);
              flush();
              if(s.vertical)offset+=step;
              else {extra+=step;nextColumn()}
              start=index;used=0;
            }
            used+=length;end=index+segment.length;
          }
          append(end);width+=used;
        }else{
          parts.push({run,value,w,h:size?.height??0});width+=w;
        }
      }
      flush();
      for(const r of runs)r.el.remove();
    }
  }finally{box.remove()}
}
