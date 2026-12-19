import {viewer} from "./main.js";
import {ledger, MiB} from "./budget.js";

const el=id=>document.getElementById(id);
const panel=el("panel"), slide=el("slide"), file=el("file");
let start=0, generation=0;

const measure=el("measure"), result=el("app-memory");
const supported=window.crossOriginIsolated && typeof performance.measureUserAgentSpecificMemory==="function";
const mib=bytes=>(bytes/MiB).toFixed(2)+" MiB";
let revision=0;

function resetMeasurement(){
  revision++;
  measure.disabled=true;
  measure.hidden=!supported;
  measure.textContent="計測する";
  result.textContent=supported?"未計測":"計測非対応";
}

measure.onclick=async()=>{
  if(!supported || measure.disabled) return;
  const ticket=revision;
  measure.disabled=true;
  result.textContent="計測中…";
  // The browser may wait for garbage collection. Navigation and slide rendering
  // must remain independent of this request, even when the API never settles.
  let timer;
  try{
    const {bytes}=await Promise.race([
      performance.measureUserAgentSpecificMemory(),
      new Promise((_,reject)=>{timer=setTimeout(reject,30000);})
    ]);
    if(ticket!==revision) return;
    if(!Number.isSafeInteger(bytes) || bytes<0) throw Error();
    result.textContent=mib(bytes);
  }catch(error){
    if(ticket!==revision) return;
    result.textContent=error?.name==="SecurityError"?"計測不可":"計測失敗";
  }finally{
    clearTimeout(timer);
    if(ticket===revision){
      measure.disabled=false;
      measure.textContent="再計測";
    }
  }
};

function begin(){
  resetMeasurement();
  el("wasm").textContent=el("images").textContent="—";
  start=performance.now();
  el("elapsed").textContent=el("memory").textContent="—";
  el("notice").textContent="";
}
new MutationObserver(()=>{
  if(!slide.dataset.page) return;
  // A viewport-only publication also changes the retained image budget.
  if(!start) resetMeasurement();
  el("elapsed").textContent=start?(performance.now()-start).toFixed(1)+" ms":"—";
  const {used,wasm,image}=ledger.snapshot();
  el("memory").textContent=mib(used);
  el("wasm").textContent=mib(wasm);
  el("images").textContent=mib(image);
  measure.disabled=!supported;
  start=0;
}).observe(slide,{attributes:true,attributeFilter:["data-page"]});
for(const id of ["prev","next"]) el(id).addEventListener("click",begin,true);
el("page").addEventListener("change",()=>{
  const n=el("page").valueAsNumber;
  if(Number.isInteger(n)&&n>=1&&n<=Number(el("count").textContent)) begin();
},true);

function openFile(f){
  if(!f) return;
  if(!/\.pptx$/i.test(f.name)){
    el("notice").textContent="拡張子が .pptx のファイルを選択してください。";
    return;
  }
  generation++;
  begin();
  return viewer.open(f);
}
file.onchange=()=>{const f=file.files[0];file.value="";openFile(f);};
for(const name of ["dragover","drop"]) window.addEventListener(name,e=>{
  e.preventDefault();
  el("drop").classList.toggle("over",name==="dragover");
  if(name==="drop") openFile(e.dataTransfer.files[0]);
});
window.addEventListener("dragleave",e=>{
  if(!e.relatedTarget) el("drop").classList.remove("over");
});
async function sample(){
  const ticket=++generation;
  try{
    const res=await fetch("./alps.pptx");
    if(!res.ok) throw Error();
    const data=await res.blob();
    if(ticket===generation) await openFile(new File([data],"北アルプスの朝.pptx"));
  }catch{
    if(ticket===generation) el("notice").textContent="サンプルを取得できませんでした。";
  }
}
el("sample").onclick=sample;
el("full").onclick=async()=>{
  if(document.fullscreenElement) return document.exitFullscreen();
  if(panel.classList.contains("expanded")) return panel.classList.remove("expanded");
  try{await panel.requestFullscreen();}
  catch{panel.classList.add("expanded");}
};
document.addEventListener("keydown",e=>{
  if(e.key==="Escape") panel.classList.remove("expanded");
  if(e.target instanceof HTMLInputElement||el("deck").hidden||e.altKey||e.ctrlKey||e.metaKey)return;
  if(e.key==="ArrowLeft") el("prev").click();
  if(e.key==="ArrowRight") el("next").click();
});
for(const link of document.querySelectorAll(".bar a")){
  link.onclick=()=>{el(link.hash.slice(1)).open=true;};
}
sample();
