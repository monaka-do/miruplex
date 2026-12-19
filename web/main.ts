import {MiB} from "./budget.js";
import {engine, type Source} from "./engine.js";
import {observeViewport,type Viewport} from "./viewport.js";
import {describe,presentation} from "./presentation.js";

// The root may be a document or an isolated viewer (e.g. a shadow root).
export function mount(root:ParentNode) {
  const get=(id:string)=>root.querySelector<HTMLElement>("#"+id)!;
  const file=get("file") as HTMLInputElement;
  const page=get("page") as HTMLInputElement;
  const output=root.querySelector("output")!;
  const host=get("slide");
  let source:Source={}, index=0, requestId=0, disposed=false;

  // CT-151. The containing UI supplies its CSS constraints. The current
  // drawing's actual height may reflect a different page aspect ratio.
  function viewport():Viewport {
    const limit=getComputedStyle(host).maxHeight;
    return {width:host.clientWidth,height:limit.endsWith("px")?parseFloat(limit):Infinity,
      dpr:window.devicePixelRatio};
  }
  const resize=observeViewport(host,viewport);
  const slides=presentation(get,viewport,resize.set,request);

  async function request(i:number) {
    if (disposed) return;
    // A pending or failed navigation must not refresh the retained old page.
    resize.set();
    const ticket=++requestId, doc=source;
    const valid=()=>!disposed && ticket===requestId && source===doc;
    index=i;
    page.value=String(i+1);
    get("detail").textContent="解析中…";
    get("status").textContent="準備中…";
    try {
      await engine.run(doc,valid,deck=>{
        if (!deck) { output.textContent="接続成功　41 → 42"; return; }
        if (deck.kind!=="presentation") throw Error("UnsupportedDocument");
        output.textContent=doc.file!.name;
        slides.ready(deck);
      },()=>({kind:"slide",index:i}),ticket,
        (data,job)=>slides.render(data,job,valid));
    } catch(err) {
      if (!valid()) return;
      const reason=err instanceof Error ? err.message : "EngineStopped";
      if (!slides.count) {
        output.textContent=doc.file ? describe(reason) : "接続失敗　"+reason;
        return;
      }
      slides.failure(i,reason);
    }
  }
  function open(selected:File) {
    if (disposed) throw Error("Disposed");
    void engine.close(source);
    source={file:selected};
    slides.reset();
    get("deck").hidden=true;
    if (!selected.size || selected.size>64*MiB) {
      output.textContent=describe(selected.size?"LimitExceeded":"InvalidPackage");
      return;
    }
    output.textContent="解析中…";
    return request(0);
  }
  file.onchange=()=>{
    const selected=file.files?.[0];
    if (selected) void open(selected);
    file.value="";
  };
  page.onchange=()=>{
    const n=page.valueAsNumber-1;
    if (Number.isInteger(n) && n>=0 && n<slides.count) void request(n);
    else page.value=String(index+1);
  };
  get("prev").onclick=()=>{ if (slides.count) void request((index+slides.count-1)%slides.count); };
  get("next").onclick=()=>{ if (slides.count) void request((index+1)%slides.count); };
  void request(0);
  return {open,dispose(){
    disposed=true;
    resize.dispose();
    slides.dispose();
    file.onchange=page.onchange=get("prev").onclick=get("next").onclick=null;
    const old=source;
    source={};
    return engine.close(old);
  }};
}
export const viewer=mount(document);
