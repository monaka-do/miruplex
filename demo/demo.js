import {viewer} from "./main.js";
import {ledger, MiB} from "./budget.js";

const el=id=>document.getElementById(id);
const panel=el("panel"), slide=el("slide"), file=el("file");
let start=0, generation=0;

function begin(){
  start=performance.now();
  el("elapsed").textContent=el("memory").textContent="—";
  el("notice").textContent="";
}
new MutationObserver(()=>{
  if(!slide.dataset.page || !start) return;
  el("elapsed").textContent=(performance.now()-start).toFixed(1)+" ms";
  el("memory").textContent=(ledger.snapshot().used/MiB).toFixed(2)+" MiB";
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
