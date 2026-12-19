// Width queries are lazy UTF-16 slices, preserving shaping across adjacent
// characters without allocating a second array of per-glyph measurements.
export type RunMetrics<R>={
  text:(run:R)=>string;
  width:(run:R,start:number,length:number)=>number;
  em:(run:R)=>number;
  spacing:(run:R)=>number;
};
export type LinePart<R>={before?:number;fit?:number;tighten?:number;run:R;value:string;w:number;h:number};
// CT-114. A change in run formatting is not a word boundary. Remember
// the last legal break as a run index and a UTF-16 offset, keeping the
// measured prefix so a carried word is never measured twice.
export function wrapWords<R>(runs:R[], extent:number, across:number, graphemes:Intl.Segmenter,
                   metrics:RunMetrics<R>,
                   emit:(parts:LinePart<R>[],wrapped:boolean)=>void){
  if(!runs.length)return;
  const latin=/[\p{Script=Latin}0-9]/u;
  const mixed=runs.some(r=>/[ぁ-ヿ一-龯]/.test(metrics.text(r))) &&
              runs.some(r=>/[a-zA-Z]/.test(metrics.text(r)));
  // CT-117. Western spaces in mixed Japanese prose may absorb a small
  // overrun before a whole word moves. Keep at least half the measured
  // space and never tighten by more than an eighth of an em. Preserve
  // intentional tracking and repeated spaces.
  // Treat repeated spaces consistently even when split across style runs.
  const adjustable=mixed && !runs.some((run,i)=>{
    const value=metrics.text(run);
    return value.includes("  ") || (value.startsWith(" ") && i>0 && metrics.text(runs[i-1]).endsWith(" "));
  });
  const spaceBudget=runs.map(run=>{
    if(!adjustable || metrics.spacing(run))return 0;
    const index=metrics.text(run).indexOf(" ");
    if(index<0)return 0;
    return Math.min(metrics.em(run)/8,metrics.width(run,index,1)/2);
  });
  let startRun=0,start=0,width=0,slack=0;
  let wordRun=-1,wordStart=0,beforeWord=0;
  function line(endRun:number,end:number,wrapped:boolean){
    const parts:LinePart<R>[]=[];
    let total=0;
    for(let k=startRun;k<=endRun;k++){
      const run=runs[k],text=metrics.text(run);
      const lo=k===startRun?start:0, hi=k===endRun?end:text.length;
      if(hi<=lo)continue;
      const w=metrics.width(run,lo,hi-lo);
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
    const run=runs[i],text=metrics.text(run);
    for(const {index,segment} of graphemes.segment(text)){
      const length=metrics.width(run,index,segment.length);
      const next=text[index+segment.length]??(i+1<runs.length?metrics.text(runs[i+1]).charAt(0):"");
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
  line(runs.length-1,metrics.text(runs[runs.length-1]).length,false);
}
// CT-115. Text and list markers share the same column and inline origin.
export function verticalPosition(s:{vertical:number;width:number;flowY?:number},origin:number,offset:number,z:number,advance:number){
  // Stacked WordArt fills left to right. Centre each upright em square
  // inside a default line cell; eaVert instead leaves leading on the right.
  const cell=1.2*z;
  if(s.vertical===4)return {x:origin+offset+cell/2,y:s.flowY!+advance+(cell-z)/2};
  const up=s.vertical===3;
  const edge=origin+(up?offset:s.width-offset);
  const axis=edge+(up?z:s.vertical===2?-z:z/2-cell);
  return {x:axis,y:s.flowY!+(up?-advance:advance)};
}
// Measure fields across style boundaries, resolving each stop against
// the width of the entire following field before paragraph alignment.
export function tabFields<R>(runs:R[],stops:[number,number][],extent:number,metrics:RunMetrics<R>){
  const fields:LinePart<R>[][]=[[]];
  for(const run of runs){
    let offset=0;
    for(const value of metrics.text(run).split("\t",65)){
      if(offset)fields.push([]);
      if(fields.length>64)return;
      if(value)fields.at(-1)!.push({run,value,w:metrics.width(run,offset,value.length),h:0});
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
