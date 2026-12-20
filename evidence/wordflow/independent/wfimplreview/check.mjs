import ts from "typescript";
import fs from "node:fs";
import {createHash} from 'node:crypto';
const sum=s=>createHash('sha256').update(s).digest('hex');
const src=fs.readFileSync('web/rebuild/view.ts','utf8');
const t=ts.transpileModule(src+'\nexport {drawSection};',{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}});
const dest=new URL('./instrument.mjs',import.meta.url);
fs.writeFileSync(dest,t.outputText);
const {drawSection,validateSection}=await import(dest);
const segmenter=new Intl.Segmenter('ja',{granularity:'grapheme'});
let calls=0,units=0;
class El {
  attrs={}; children=[];
  setAttribute(k,v){this.attrs[k]=v}
  setAttributeNS(ns,k,v){this.attrs[k]=v}
  getAttribute(k){return this.attrs[k]}
  append(n){this.children.push(n)}
}
globalThis.document={createElementNS(){return new El()},createElement(){return {getContext(){return {measureText(str){calls++;units+=str.length;return {width:10*[...segmenter.segment(str)].length,fontBoundingBoxAscent:12,fontBoundingBoxDescent:4}}}}}}};
const defaultRow={text:'本文',rect:[40,50,70,24],px:14,bold:false,fill:null,ink:'132E47',row:0,col:0,span:0,turn:0,align:0,italic:false,border:false,rowSpan:0,line:0,image:null,flow:[1,0,1000]};
function render(rows,changes={}) {
  const source={kind:'word',position:1,size:[640,1080],items:rows.map(r=>({...defaultRow,...r})),...changes};
  let checked,trees;
  try {checked=validateSection(JSON.stringify(source),1)}catch(e){return 'invalid'}
  try {trees=drawSection(checked,[])}catch(e){return 'stopped'}
  return trees.children.map(g=>({x:+g.attrs.x,y:+g.attrs.y,w:+g.attrs.width,h:+g.attrs.height,lines:g.children.slice(1).map(t=>({x:+t.attrs.x + +g.attrs.x,text:t.textContent,compressed:!!t.attrs.textLength}))}));
}
let passed=[],failures=[];
function inspect(label,rows,fn,changes){
  const r=render(rows,changes);
  try {if(fn(r)) passed.push(label);else failures.push([label,r]);}
  catch(e){failures.push([label,r])}
}
function matchRows(r,lines,pos) {
  if(typeof r!=='object')return false;
  let a=r[0].lines;
  return a.length===lines.length&&a.every((v,i)=>v.text===lines[i]&&!v.compressed&&(!pos||pos[i]===v.x));
}
for(let align=0;align<3;align++) {
  const row={text:'一二三四五六七八九十甲乙丙丁戊己',flow:[1,20,1000],align};
  inspect('indent'+align,[row],r=>matchRows(r,['一二三四五六七','八九十甲乙丙丁戊己'],[[40,20],[75,65],[110,110]][align])&&r[0].x===20&&r[0].w===90&&r[0].h===48);
  inspect('exact'+align,[{...row,text:'一二三四五六七'}],r=>matchRows(r,['一二三四五六七'],[[40],[75],[110]][align])&&r[0].x===40&&r[0].w===70&&r[0].h===24);
}
const jp=fs.readFileSync('/workspace/scratch/part1.txt','utf8').split('17.3.1.16        kinsoku (')[1].split('\nJapanese\n')[1].split('\nKorean')[0];
const [start,end]=jp.split('Cannot end a line:').map(t=>[...t.matchAll(/U\+([0-9A-F]{4})/g)].map(m=>String.fromCodePoint(parseInt(m[1],16))));
for(const [cat,chars] of [['start',start],['end',end]])for(const ch of chars){
  const str=cat==='start'?'一二三四五六七'+ch+'甲乙':'一二三四五六'+ch+'七甲乙';
  inspect(cat+ch,[{text:str}],r=>r.length===1&&r[0].lines.length===2&&r[0].lines.map(x=>x.text).join('')===str&&!start.includes(r[0].lines[1].text[0])&&!end.includes(r[0].lines[0].text.at(-1)));
}
for(const w of ['ABC123','café','can\'t','don’t','e\u0301tude','A_B_C','Straße','Ἀθήνα','ＡＢＣ','👩‍💻','ば','👨‍👩‍👧‍👧','🇯🇵','3.25','10,000']) {
for (let n=1;n<=6;n++){
 let str='一二三四五六'.slice(0,n)+w+'八九十甲';
 inspect('word:'+w+n,[{text:str}],r=>r.length===1&&r[0].lines.some(l=>l.text.includes(w))&&r[0].lines.map(l=>l.text).join('')===str);
}
}
inspect('leading space',[{text:'  abc de'}],r=>r.length===1&&r[0].lines.map(l=>l.text).join('')==='  abc de');
inspect('too long',[{text:'abcdefghijklmnopqrstuvwxyz'}],r=>r==='stopped');
inspect('shift amount',[{text:'一二三四五六七八'}, {rect:[10,74,100,24]},{flow:[3,0,1000],rect:[10,1010,120,24]}],r=>r[1].y===98&&r[2].y===1010);
inspect('overshoot',[{text:'一二三四五六七八',rect:[10,953,70,24]}],r=>typeof r==='string');
inspect('fits',[{text:'一二三四五六七八',rect:[10,952,70,24]}],r=>r[0].h===48);
for(const [i,flow] of [null,[],[1,0],[1,0,1000,0],[-1,0,1000],[4,0,1000],[1,-1,1000],[1,41,1000],[1,0,1081],[1,0,73],[1,'0',1000],[false,0,1000],[0,1,1000],[2,1,1000],[3,0,1000],[1,0,null],{},undefined].entries())inspect('invalidflow'+i,[{flow}],r=>r==='invalid');
for(const [k,row]of Object.entries({table:{row:1,col:1,span:1,rowSpan:1,border:true},empty:{text:''},line:{line:20},border:{border:true}}))inspect('frame'+k,[row],r=>r==='invalid');
inspect('role order',[{},{flow:[0,0,1000]}],r=>r==='invalid');
inspect('different limit',[{},{flow:[1,0,1001],rect:[40,80,100,24]}],r=>r==='invalid');
inspect('slide flow',[{insets:[0,0,0,0],anchor:1,shadow:null}],r=>r==='invalid',{kind:'pptx'});
inspect('sheet flow',[{wrap:true,missing:false,row:1,col:1,span:1,rowSpan:1}],r=>r==='invalid',{kind:'excel'});
for(let n of [4095,4096,4097]){
 const para={text:'字'.repeat(n),rect:[0,0,10,1],px:1,flow:[1,0,4096]};
 inspect('lines'+n,[para],r=>n>4096?r==='stopped':r[0].h===n&&r[0].lines.length===n,{size:[24,4096]});
}
for(let n of [16_383,16_384,16_385]){
 inspect('bytes'+n,[{text:'A'.repeat(n)}],r=>n>16384?r==='invalid':r==='stopped');
}
const table={row:1,col:1,span:1,rowSpan:1,flow:[2,0,1000],rect:[10,950,40,24],border:true};
const over={text:'あいうえおかきく'};
inspect('table moves',[over,table],r=>r[1].y===974&&r[1].lines[0].x===14);
inspect('table overflow',[over,{...table,rect:[10,953,40,24]}],r=>r==='stopped');
inspect('cell no squeezing',[{...table,text:'ABCD'}],r=>r==='stopped');
inspect('header no squeezing',[{flow:[0,0,1000],text:'ABCDEFGH'}],r=>r==='stopped');
inspect('footer no squeezing',[{flow:[3,0,1000],rect:[10,1001,70,24],text:'ABCDEFGH'}],r=>r==='stopped');
inspect('header no pad',[{flow:[0,0,1000],text:'ABCDEFG'}],r=>matchRows(r,['ABCDEFG'],[40]));
inspect('footer no pad',[{flow:[3,0,1000],rect:[10,1001,70,24],text:'ABCDEFG'}],r=>matchRows(r,['ABCDEFG'],[10]));
for(let w of ['A\u00A0B','一\u2011二','A\u202FB','一\u2060二','一\uFEFF二'])for(let n of [5,6]){
 const str='壱'.repeat(n)+w+'甲';
 inspect('glue'+n+w,[{text:str}],r=>r.length===1&&r[0].lines.some(l=>l.text.includes(w))&&r[0].lines.map(l=>l.text).join('')===str);
}
console.log(sum(src).slice(0,12),start.length,end.length,passed.length,failures.length,{calls,units});
console.log(JSON.stringify(failures).slice(0,1300));
fs.writeFileSync(new URL('./checks.json',import.meta.url),JSON.stringify({source:sum(src),passed,failures},null,2));
