// Only plain text and a fixed MathML vocabulary reach the live DOM.
const svgNS="http://www.w3.org/2000/svg";
const mathNS="http://www.w3.org/1998/Math/MathML";
const tokens=new Set(["mo","mi","mn","mtext"]);
const groups=new Set("mrow mfrac mroot msqrt munder mover munderover msub msup msubsup mmultiscripts mprescripts mtable mtr mtd".split(" "));
const families:Record<string,string>={
  "游ゴシック":"Yu Gothic","游明朝":"Yu Mincho","メイリオ":"Meiryo",
  "ＭＳ Ｐゴシック":"MS PGothic","ＭＳ Ｐ明朝":"MS PMincho",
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
  wrapAnchor?:number; columnAnchor?:number; flowY?:number; flowOffset?:number;
  marker?:string; markerColor?:string; markerOffset?:number; markerImage?:number; markerSize?:number;
  justify?:number; step?:number; indent?:number;
  themeEa?:string; rtl?:boolean; tabs?:[number,number][];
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
// Only an integer media index is accepted. publish() handles the marker
// alongside normal images, including decoding, budgeting and URL cleanup.
function pictureMarker(el:SVGTextElement,id:number,x:number,y:number,z:number,edge=z){
  if(!Number.isInteger(id)||id<0||id>=512||!Number.isFinite(edge)||edge<=0||edge>24000)
    throw Error("InvalidImage");
  const image=document.createElementNS(svgNS,"image");
  attrs(image,{"data-image":id,x,y:y-z*.36-edge/2,width:edge,height:edge});
  el.before(image);
}
function proportionalJapanese(name:string){
  return /^MS P(Gothic|Mincho)$/i.test(families[name]??name);
}
function face(el:SVGTextElement,s:Style,size:number){
  const t=el.style;
  t.whiteSpace="pre";
  t.textRendering="geometricPrecision";
  t.fontFamily=fonts(s.latin,s.ea,pictograph.test(el.textContent!));
  if(s.italic)t.fontStyle="italic";
  // CT-138. The SVG text origin is the physical left edge, even for RTL.
  if(s.rtl && !s.vertical){
    t.direction="rtl";
    t.unicodeBidi="isolate";
    t.textAnchor="end";
  }
  // Request the fallback font's own proportional Japanese metrics.
  if(!s.vertical && !s.spacing && proportionalJapanese(s.ea))
    t.fontFeatureSettings="'palt'";
  if(s.caps===1)el.textContent=el.textContent!.toUpperCase();
  if(s.caps===2)t.fontVariant="small-caps";
  // CT-127. Upright WordArt uses a separate cell per glyph. The observed
  // pitch (~1.17em at 18 and 22pt) includes the spare leading between
  // our default paragraph baseline (1.03em) and line end (1.2em).
  const tracking=s.vertical===4?size*(1.2-1.03):0;
  if(s.spacing||tracking)t.letterSpacing=(s.spacing+tracking)+"px";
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
type Part={before?:number;fit?:number;tighten?:number;run:Run;value:string;w:number;h:number};
// CT-114. A change in run formatting is not a word boundary. Remember
// the last legal break as a run index and a UTF-16 offset, keeping the
// measured prefix so a carried word is never measured twice.
function wrapWords(runs:Run[], extent:number, across:number, graphemes:Intl.Segmenter,
                   emit:(parts:Part[],wrapped:boolean)=>void){
  const latin=/[\p{Script=Latin}0-9]/u;
  const mixed=runs.some(r=>/[ぁ-ヿ一-龯]/.test(r.probe.textContent!)) &&
              runs.some(r=>/[a-zA-Z]/.test(r.probe.textContent!));
  // CT-117. Western spaces in mixed Japanese prose may absorb a small
  // overrun before a whole word moves. Keep at least half the measured
  // space and never tighten by more than an eighth of an em. Preserve
  // intentional tracking and repeated spaces.
  // Treat repeated spaces consistently even when split across style runs.
  const adjustable=mixed && !runs.some(({probe},i)=>{
    const value=probe.textContent!;
    return value.includes("  ") || (value.startsWith(" ") && runs[i-1]?.probe.textContent?.endsWith(" "));
  });
  const spaceBudget=runs.map(({probe,z,s})=>{
    if(!adjustable || s.spacing)return 0;
    const index=probe.textContent!.indexOf(" ");
    if(index<0)return 0;
    return Math.min(z/8,probe.getSubStringLength(index,1)/2);
  });
  let startRun=0,start=0,width=0,slack=0;
  let wordRun=-1,wordStart=0,beforeWord=0;
  function line(endRun:number,end:number,wrapped:boolean){
    const parts:Part[]=[];
    let total=0;
    for(let k=startRun;k<=endRun;k++){
      const run=runs[k],text=run.probe.textContent!;
      const lo=k===startRun?start:0, hi=k===endRun?end:text.length;
      if(hi<=lo)continue;
      const w=run.probe.getSubStringLength(lo,hi-lo);
      total+=w;
      const value=text.slice(lo,hi);
      const tighten=spaceBudget[k];
      parts.push({run,value,w,h:0,tighten});
    }
    // Spaces remain on the preceding row even when we carry a word.
    // Only use this budget beyond the existing 7% fit tolerance.
    const ratio=slack>0 ? Math.min(1,Math.max(0,(total-extent*1.07)/slack)) : 0;
    for(const part of parts){
      if(!part.tighten)continue;
      part.tighten*=ratio;
      if(part.tighten){
        for(let j=0;j<part.value.length;j++)if(part.value[j]===" "){
          part.w-=part.tighten;
          total-=part.tighten;
        }
      }
    }
    // Keep the separator with the preceding word. It must not create
    // a line of its own when the next word takes a full line.
    const endsInSpace=parts.at(-1)?.value.endsWith(" ");
    if((mixed || endsInSpace) && total>extent && total<=extent*1.07+.5){
      for(const p of parts)p.w=p.fit=p.w*extent/total;
    }
    emit(parts,wrapped);
    startRun=endRun;start=end;extent=across;
  }
  for(let i=0;i<runs.length;i++){
    const {probe}=runs[i],text=probe.textContent!;
    for(const {index,segment} of graphemes.segment(text)){
      const length=probe.getSubStringLength(index,segment.length);
      const next=text[index+segment.length]??runs[i+1]?.probe.textContent?.[0]??"";
      if(latin.test(segment)){
        if(wordRun<0){wordRun=i;wordStart=index;beforeWord=width;}
      }else if(!(/^[.,'’]$/.test(segment)&&latin.test(next)))wordRun=-1;
      // Allow a small font substitution tolerance for mixed-script text.
      if(segment===" ")slack+=spaceBudget[i];
      const limit=extent*(mixed?1.07:1)+.5+slack;
      if(width>0 && width+length>limit && !/^[ 、。！？）」』]/.test(segment)){
        const carry=wordRun>=0 && beforeWord>0 && width-beforeWord+length<=across;
        line(carry?wordRun:i,carry?wordStart:index,true);
        width=carry?width-beforeWord:0;
        slack=0;
        beforeWord=0;
      }
      width+=length;
    }
  }
  line(runs.length-1,runs[runs.length-1].probe.textContent!.length,false);
}
// CT-115. Text and list markers share the same column and inline origin.
function verticalPosition(s:Style,origin:number,offset:number,z:number,advance:number){
  // Stacked WordArt fills left to right. Centre each upright em square
  // inside a default line cell; eaVert instead leaves leading on the right.
  const cell=1.2*z;
  if(s.vertical===4)return {x:origin+offset+cell/2,y:s.flowY!+advance+(cell-z)/2};
  const up=s.vertical===3;
  const edge=origin+(up?offset:s.width-offset);
  const axis=edge+(up?z:s.vertical===2?-z:z/2-cell);
  return {x:axis,y:s.flowY!+(up?-advance:advance)};
}
function placeVertical(el:SVGTextElement,s:Style,x:number,y:number){
  if(s.vertical===1||s.vertical===4){
    el.style.writingMode="vertical-rl";
    el.style.textOrientation=s.vertical===4?"upright":"mixed";
    attrs(el,{x,y});
  }else{
    attrs(el,{x:0,y:0,transform:`translate(${x} ${y}) rotate(${s.vertical===3?-90:90})`});
  }
}
// Measure fields across style boundaries, resolving each stop against
// the width of the entire following field before paragraph alignment.
function tabFields(runs:Run[],stops:[number,number][],extent:number){
  const fields:Part[][]=[[]];
  for(const run of runs){
    let offset=0;
    for(const value of run.probe.textContent!.split("\t",65)){
      if(offset)fields.push([]);
      if(fields.length>64)return;
      if(value)fields.at(-1)!.push({run,value,w:run.probe.getSubStringLength(offset,value.length),h:0});
      offset+=value.length+1;
    }
  }
  let x=0,gap=0;
  for(const [i,field] of fields.entries()){
    const width=field.reduce((sum,p)=>sum+p.w,0);
    if(i){
      const stop=stops.find(([pos])=>pos>x);
      const start=stop?stop[0]-stop[1]*width:(Math.floor(x/96)+1)*96;
      gap+=Math.max(0,start-x);
      x=Math.max(x,start);
    }
    if(field.length){field[0].before=gap;gap=0;}
    x+=width;
  }
  if(x<=extent+.5)return fields.flat();
}
function renderLine(parts:Part[],origin:number,baseline:number,offset:number,indent:number,wrapped:boolean,graphemes:Intl.Segmenter,advance=0){
  const first=parts[0].run.s;
  const width=parts.reduce((n,p)=>n+p.w+(p.before??0),0);
  const available=(first.vertical?first.height:first.width)-indent;
  // CT-111. Justification leaves the last row ragged; distribution fills it.
  // Allocate extra spacing between characters, including style boundaries.
  if(!first.vertical && (first.justify===2 || first.justify===1 && wrapped) && width<available &&
      parts.every(p=>!p.run.math)){
    const counts=parts.map(p=>{
      let count=0;
      for(const _ of graphemes.segment(p.value))count++;
      return count;
    });
    const gaps=counts.reduce((n,k)=>n+k,0)-1;
    if(gaps>0){
      const gap=(available-width)/gaps;
      parts.forEach((p,i)=>{
        if(counts[i]>1)p.fit=p.w+(counts[i]-1)*gap;
        p.w+=(counts[i]-(i===parts.length-1?1:0))*gap;
      });
    }
  }
  // Retain source order in the DOM, placing each styled run from the
  // paragraph's leading edge. Chromium orders characters inside each run.
  const rtl=first.rtl && !first.vertical;
  let x=origin+indent+(available-width)*(first.block ? .5 : first.align)+(rtl?width:0);
  for(const {run:{el,s,z,math},value,w,h,fit,tighten,before} of parts){
    x+=rtl?-w-(before??0):before??0;
    const y=baseline-s.rise*z;
    if(math){
      const box=document.createElementNS(svgNS,"foreignObject");
      attrs(box,{x:x-2,y:y-z*.36-h/2-2,width:w+5,height:h+5});
      box.append(math);
      el.before(box);
    }else{
      const out=el.cloneNode(false) as SVGTextElement;
      out.textContent=value;
      // A wrapped fragment cannot occupy the entire WordArt box.
      if(out.hasAttribute("data-warp-box")){
        if(value!==el.textContent)out.removeAttribute("data-warp-box");
        else if(s.wrap)out.dataset.wrapArt="1";
      }
      if(tighten)out.style.wordSpacing=-tighten+"px";
      if(fit)attrs(out,{textLength:fit,lengthAdjust:s.justify&&!tighten?"spacing":"spacingAndGlyphs"});
      attrs(out,{x,y});
      if(s.vertical){
        const pos=verticalPosition(first,origin,offset,parts[0].run.z,x-origin+advance);
        placeVertical(out,s,pos.x,pos.y);
      }
      el.before(out);
      decorate(out,s,x,y,w,Number(out.getAttribute("font-size")));
    }
    if(!rtl)x+=w;
  }
}
// CT-122. Keep the frame height and normal column order when text fits.
// If even the last column overflows, find the smallest common height that
// can place all measured rows. Never shrink the text or discard a row.
type ColumnRow={
  baseline:number; ascent:number; step:number;
  draw:(column:number,baseline:number)=>void;
};
function flowColumns(rows:ColumnRow[],columns:number,height:number,vertical:boolean,anchor:number){
  const frame=height;
  let tallest=0;
  const top=rows[0].baseline-rows[0].ascent;
  function place(limit:number,draw=false){
    let col=0,shift=0;
    if(!draw)tallest=0;
    for(let i=0;i<rows.length;i++){
      const r=rows[i];
      // Center and bottom anchoring depend on complete line boxes.
      // Top-aligned text keeps the existing baseline tolerance.
      const end=vertical?0:anchor?r.step-r.ascent:-r.step*.2;
      if(i && r.baseline+shift-top+end>limit){
        if(++col>=columns)return false;
        shift=top+r.ascent-r.baseline;
      }
      if(draw)r.draw(col,r.baseline+shift+anchor*Math.max(0,frame-tallest));
      else tallest=Math.max(tallest,r.baseline+shift-top+r.step-r.ascent);
    }
    return true;
  }
  if(!place(height)){
    let lower=height;
    for(const r of rows)height=Math.max(height,r.baseline-top+Math.max(0,r.step-r.ascent));
    for(let i=0;i<40 && height-lower>.001;i++){
      const mid=(lower+height)/2;
      if(place(mid))height=mid;
      else lower=mid;
    }
    if(anchor)place(height);
  }
  place(height,true);
}

// CT-145. An unresolved Japanese theme font can push the final glyph
// of a short label onto a row by itself. Measure whole labels, including
// style boundaries, and only switch faces when the text fits unscaled.
// Batch reads and writes so each candidate does not force a new layout.
function fitJapaneseLabels(lines:Map<number,Run[]>){
  const candidates:{runs:Run[],extent:number}[]=[];
  const width=(runs:Run[])=>runs.reduce((sum,r)=>sum+r.probe.getComputedTextLength(),0);
  for(const runs of lines.values()){
    const s=runs[0].s;
    if(!s.wrap || s.vertical || s.columns!==1 || s.tabs || s.diagram ||
       !runs.every(r=>r.s.themeEa && proportionalJapanese(r.s.themeEa) && !r.s.spacing && !r.math))continue;
    const extent=s.width-(s.indent??0);
    const last=runs[runs.length-1].probe,text=last.textContent!;
    const tail=text.match(/[ぁ-ヿ\p{Script=Han}]$/u)?.[0];
    if(!tail || extent<=0)continue;
    const excess=width(runs)-extent;
    if(excess>.5 && excess<=last.getSubStringLength(text.length-tail.length,tail.length)+.5)
      candidates.push({runs,extent});
  }
  for(const {runs} of candidates){
    for(const {probe,s} of runs){
      probe.style.fontFamily=fonts(s.latin,s.themeEa!,pictograph.test(probe.textContent!));
      probe.style.fontFeatureSettings="'palt'";
    }
  }
  const fits=candidates.map(({runs,extent})=>width(runs)<=extent);
  candidates.forEach(({runs},i)=>{
    for(const {probe,el} of runs){
      const [target,source]=fits[i]?[el,probe]:[probe,el];
      target.style.fontFamily=source.style.fontFamily;
      target.style.fontFeatureSettings=source.style.fontFeatureSettings;
    }
  });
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
    if(s.vertical===1||s.vertical===4)placeVertical(probe,s,0,0);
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
  // CT-128. A change of colour may put punctuation in its own run.
  // Choose vertical kana metrics for the whole line before measuring it.
  for(const runs of lines.values()){
    const s=runs[0].s;
    if(s.vertical!==1 || !s.wrap || !runs.some(r=>/[ぁ-ヿ]/.test(r.probe.textContent!)))continue;
    for(const {el,probe,s} of runs){
      if(!s.spacing)el.style.fontFeatureSettings=probe.style.fontFeatureSettings="'vpal'";
    }
  }
  document.body.append(box);
  try{
    fitJapaneseLabels(lines);
    let prev=-1,extra=0,columns=1,height=0,anchor=0,vertical=false;
    const pending:ColumnRow[]=[];
    const finish=()=>{
      if(!pending.length)return;
      // CT-124. All rows in a centered or bottom-aligned frame move
      // together by the additional height of automatic line breaks.
      if(anchor && columns===1 && !vertical){
        for(const row of pending)row.draw(0,row.baseline-extra*anchor);
      }else flowColumns(pending,columns,height,vertical,anchor);
      pending.length=0;
    };
    const graphemes=new Intl.Segmenter("ja",{granularity:"grapheme"});
    for(const runs of lines.values()){
      const {el,s}=runs[0];
      const origin=Number(el.getAttribute("x")),base=Number(el.getAttribute("y"));
      const step=Math.max(...runs.map(r=>r.s.step??r.z*1.2*(1-s.reduction)));
      // CT-126. In vertical text each column occupies a horizontal
      // band. Wrap along its height, then flow lines across the width.
      const bands=!!s.vertical && s.columns>1;
      const across=Math.max(0,((s.vertical?s.height:s.width)-(s.columns-1)*s.gap)/s.columns);
      let indent=s.indent??0;
      let extent=across-indent;
      const multi=!s.vertical && s.columns>1;
      const ascent=Math.max(...runs.map(r=>r.z))*1.03;
      if(s.box!==prev){
        finish();
        extra=0;prev=s.box;columns=s.columns;vertical=!!s.vertical;height=vertical?s.width:s.height;
        anchor=(vertical || multi ? s.columnAnchor : s.wrapAnchor)??0;
      }
      let offset=(s.flowOffset??0)+(s.vertical?extra:0);
      let firstLine=true;
      for(const r of runs){
        if(s.vertical)r.s.height=across;
        else r.s.width=across;
      }
      const allowCompact=bands && s.vertical===1 && runs.every(r=>!r.s.spacing && !r.math);
      let parts:Part[]=[],width=0,mixedFit=false,stopPadding=0,fullStop=false;
      const draw=(parts:Part[],indent:number,firstLine:boolean,wrapped:boolean,column:number,baseline:number)=>{
        const visual=s.rtlColumns ? s.columns-1-column : column;
        const advance=bands?visual*(across+s.gap):0;
        const lineOffset=vertical && (bands||anchor)?baseline-ascent:offset;
        if(firstLine && (s.marker || s.markerImage!==undefined)){
          reserve(cost+=2048);
          const markerZ=runs[0].z;
          const delta=s.markerOffset??0;
          const pos=s.vertical?verticalPosition(s,origin,lineOffset,markerZ,advance+delta+(across-indent-parts.reduce((sum,p)=>sum+p.w,0))*s.align):null;
          const markerX=pos?pos.x-(s.vertical===2?0:s.vertical===3?markerZ:markerZ/2):origin+visual*(across+s.gap)+delta;
          const markerY=pos?pos.y+(s.vertical===3?0:markerZ):baseline;
          if(s.markerImage!==undefined)pictureMarker(el,s.markerImage,markerX,markerY,markerZ,s.markerSize);
          else if(s.marker){
            const marker=document.createElementNS(svgNS,"text");
            attrs(marker,{x:markerX,y:markerY,"font-size":markerZ,
              fill:s.markerColor?color(s.markerColor):el.getAttribute("fill")??"#000000"});
            if(pos)placeVertical(marker,s,pos.x,pos.y);
            marker.textContent=s.marker;
            marker.style.fontFamily=el.style.fontFamily;
            el.before(marker);
          }
        }
        if(parts.length)renderLine(parts,bands?origin:origin+visual*(across+s.gap),baseline,lineOffset,indent,wrapped,graphemes,advance);
      };
      const flush=(wrapped=false)=>{
        if(mixedFit){
          const total=parts.reduce((sum,p)=>sum+p.w,0);
          if(total>extent && total<=extent*1.07){
            for(const p of parts)p.fit=p.w=p.w*extent/total;
          }
        }
        if(multi || bands || anchor){
          const row=parts, inset=indent, first=firstLine;
          pending.push({baseline:vertical?offset+ascent:base+extra,ascent,step,draw:(col,y)=>draw(row,inset,first,wrapped,col,y)});
        }else draw(parts,indent,firstLine,wrapped,0,base+extra);
        firstLine=false;
        indent=0;
        extent=across;
        parts=[];width=0;mixedFit=false;stopPadding=0;fullStop=false;
      };
      if(!s.vertical && s.tabs && runs.some(r=>r.probe.textContent!.includes("\t")) && runs.every(r=>!r.math)){
        const fields=tabFields(runs,s.tabs,extent);
        if(fields?.length){
          reserve(cost+=2048*Math.max(0,fields.length-runs.length));
          parts=fields;
          flush();
          continue;
        }
      }
      if(s.wrap && !multi && !s.vertical && !s.diagram && extent>0 && across>0 &&
         runs.every(r=>!r.math) && runs.some(r=>/[\p{Script=Latin}0-9]/u.test(r.probe.textContent!)) &&
         runs.reduce((sum,r)=>sum+r.probe.getComputedTextLength(),0)>extent+.5){
        wrapWords(runs,extent,across,graphemes,(row,wrapped)=>{
          if(wrapped)reserve(cost+=2048);
          parts=row;
          flush(wrapped);
          if(wrapped)extra+=step;
        });
        continue;
      }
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
          const verticalCjk=s.vertical===1 && !s.spacing;
          const proportional=verticalCjk && !!probe.style.fontFeatureSettings;
          let start=0,end=0,used=0,word=-1,beforeWord=0;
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
            const length=multi && /^[、。]$/.test(segment)
              ? Math.max(measured,run.z+run.s.spacing) : measured;
            if(!multi&&!s.vertical&&/^[a-zA-Z0-9]/.test(segment)){
              if(word<0){word=index;beforeWord=used;}
            }else if(mixed && /^[!-~]$/.test(segment)){
              // Keep the blank before a URL as a break opportunity. Once
              // on its own line, split a long address at measured glyphs.
              if(word<0 && value[index-1]===" " && /^https?:\/\//i.test(value.slice(index,index+8))){
                word=index;beforeWord=used;
              }
            }else word=-1;
            const punctuation=verticalCjk && /^[、。]$/.test(segment);
            const fullCell=punctuation && measured>=run.z*.95;
            const url=mixed && word>=0;
            const over=width+used+length+stopPadding>extent+(proportional?0:.5);
            // CT-145. Only a visibly condensed final stop can reclaim
            // its unused cell space. Full-width stops keep the ordinary
            // quarter-em hanging limit. Leave at least half the gutter free.
            const terminalHang=over && multi && s.hanging && !s.align && !run.s.spacing &&
              measured<=run.z*.75 && run===runs.at(-1) &&
              index+segment.length===value.length && /^[、。]$/.test(segment) &&
              width+used+measured<=extent+Math.min(run.z/2,s.gap/2);
            const hang=terminalHang || (!multi && !bands ||
              (s.hanging && width+used+length<=extent+Math.min(run.z/4,s.gap/2))) && /^[、。！？）」』]/.test(segment);
            // Only reclaim whitespace from a full cell once. A final stop
            // can also tighten with its row instead of standing alone.
            const finalStop=punctuation && run===runs[runs.length-1] && index+segment.length===value.length;
            const compact=allowCompact && width+used+length<=extent+run.z/2 &&
              (fullStop || fullCell || finalStop);
            // A proportional kana fallback may miss the intended edge by
            // a fraction of a glyph. Limit fitting to 2% and a tenth of an em.
            const kanaFit=!s.vertical && probe.style.fontFeatureSettings.includes("palt") &&
              width+used+length<=extent+Math.min(extent*.02,run.z*.1);
            const fit=over && !url && !terminalHang && width+used+length<=extent*1.07 &&
              (compact || kanaFit || (mixed && /[a-zA-Z]/.test(value.slice(start,index))));
            if(fit)mixedFit=true;
            // Keep a single trailing separator with its preceding upright
            // word so the new column starts at the first visible glyph.
            const trailing=s.vertical===4 && segment===" " && width+used<=extent+.5;
            if(over && (used||width) && !hang && !fit && !trailing){
              // Carry an unfinished Latin word, splitting only if the word
              // itself is too wide for the next row.
              const carry=word>=start && (beforeWord>0||width>0) && used-beforeWord+length<=across;
              const next=carry?word:index;
              const rest=carry?used-beforeWord:0;
              if(carry)used=beforeWord;
              append(next);
              reserve(cost+=2048);
              flush(true);
              if(s.vertical){offset+=step;extra+=step;}
              else extra+=step;
              start=next;used=rest;beforeWord=0;
            }
            // Keep at least three quarters of a cell for an internal stop
            // when choosing a break. Do not inflate the rendered advance.
            fullStop ||= fullCell;
            if(punctuation)stopPadding+=Math.max(0,run.z*.75-length);
            used+=length;end=index+segment.length;
          }
          append(end);width+=used;
        }else{
          parts.push({run,value,w,h:size?.height??0});width+=w;
        }
      }
      flush();
    }
    finish();
    for(const node of nodes)node.remove();
  }finally{box.remove()}
}
