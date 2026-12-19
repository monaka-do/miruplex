import {sum} from "./budget.js";

const families:Record<string,string>={
  "游ゴシック":"Yu Gothic","游明朝":"Yu Mincho","メイリオ":"Meiryo",
  "ＭＳ Ｐゴシック":"MS PGothic","ＭＳ Ｐ明朝":"MS PMincho",
  "ＭＳ ゴシック":"MS Gothic","ＭＳ 明朝":"MS Mincho",
};
export function fontName(name:string){
  return Object.hasOwn(families,name)?families[name]:name;
}
// Fixed assets only. Document font names can never become URLs.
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
export const pictograph=/[\p{Emoji_Presentation}\uFE0F\u200D]/u;
export function hasMathFont(){return pendingFonts.has("Miruplex Math")}
export async function loadFonts(math:boolean,emoji:boolean){
  const pending=[];
  if(math){
    pending.push(ensureFont("Miruplex Math",'local("Cambria Math"),local("STIX Two Math"),url("'+new URL("./stix-two-math.woff2",import.meta.url)+'")'));
  }
  if(emoji){
    pending.push(ensureFont("Miruplex Emoji",'local("Apple Color Emoji"),local("Segoe UI Emoji"),local("Noto Color Emoji"),url("'+new URL("./noto-emoji.woff2",import.meta.url)+'")'));
  }
  await Promise.all(pending);
}
const emoji='"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji","Miruplex Emoji"';
export function fonts(latin:string,ea:string,useEmoji:boolean){
  const names=[latin,ea].filter(n=>typeof n==="string" && /^[\p{L}\p{N} ._-]{1,80}$/u.test(n));
  const faces=names.map(n=>'"'+fontName(n)+'"');
  const serif=/Mincho|明朝|Times|Cambria/i.test(names.join(" "));
  const mono=/Courier|Consolas/.test(latin);
  const fallback=mono?'"Liberation Mono",monospace':serif?
    '"Liberation Serif","Yu Mincho","Noto Serif CJK JP",serif':
    'Calibri,Carlito,Arial,"Yu Gothic",Meiryo,"Hiragino Sans","Noto Sans CJK JP",sans-serif';
  return [...faces,...(useEmoji?[emoji]:[]),fallback].join(",");
}

export function textWidth(probe:SVGTextElement){
  return probe.getComputedTextLength();
}
export function substringWidth(probe:SVGTextElement,start:number,length:number){
  return probe.getSubStringLength(start,length);
}
export function mathSize(math:MathMLElement){
  return math.getBoundingClientRect();
}

type Measured<T>=T & {probe:SVGTextElement};
type Batch<T>={
  extraBytes:(el:SVGTextElement)=>number;
  prepare:(el:SVGTextElement)=>T & {math?:MathMLElement};
  beforeMeasure?:(runs:Measured<T>[])=>void;
  layout:(runs:Measured<T>[],chargeFragments:(count:number)=>void)=>void;
};

// Synchronous callbacks only. Callers supply validated plain SVG text and
// build any MathML from a fixed vocabulary. Reserve the entire batch before
// cloning, then report cumulative estimates as layout creates fragments.
export function measureTextBatch<T extends object>(
  nodes:NodeListOf<SVGTextElement>|readonly SVGTextElement[],
  reserve:(bytes:number)=>void,batch:Batch<T>
){
  if(!nodes.length)return;
  if(nodes.length>20000)throw Error("LimitExceeded");
  let cost=0;
  for(const el of nodes)cost=sum(cost,3072,batch.extraBytes(el));
  reserve(cost);
  const box=document.createElement("div");
  Object.assign(box.style,{position:"fixed",visibility:"hidden",pointerEvents:"none",left:"0",top:"0",contain:"strict",width:"1px",height:"1px"});
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  box.append(svg);
  const runs:Measured<T>[]=[];
  for(const el of nodes){
    const run=batch.prepare(el);
    const probe=el.cloneNode(false) as SVGTextElement;
    probe.textContent=el.textContent;
    svg.append(probe);
    if(run.math)box.append(run.math);
    runs.push(Object.assign(run,{probe}));
  }
  batch.beforeMeasure?.(runs);
  document.body.append(box);
  try{
    batch.layout(runs,count=>{cost=sum(cost,2048*count);reserve(cost)});
  }finally{box.remove()}
}
