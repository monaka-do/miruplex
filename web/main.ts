import {MiB} from "./budget.js";
import {engine, quality, type Source} from "./engine.js";
import {clear,publish} from "./view.js";
const errors: Record<string,string> = {
  BudgetExceeded: "表示に必要なメモリ予算が不足しています。",
  InvalidPackage: "ZIPの構造を確認できません。",
  BrokenRequiredPart: "必要なXMLまたは参照先が不正です。",
  UnsupportedDocument: "通常のPPTX形式を選択してください。",
  EmptyPresentation: "スライドがありません。",
  LimitExceeded: "試験用の入力・展開・解析上限を超えました。",
  ExternalResource: "外部リソースの取得は行いません。",
  InvalidImage: "必要な画像を読み込めません。",
  InvalidSVG: "SVG検証に失敗しました。",
  UnsupportedDrawing: "未対応の図形またはグラフがあります。",
  EngineStopped: "解析処理が停止しました。ファイルを選び直してください。"
};
function describe(code:string) {
  return (errors[code] ?? "処理に失敗しました。") + " (" + code + ")";
}

// The root may be a document or an isolated viewer (e.g. a shadow root).
export function mount(root:ParentNode) {
  const get=(id:string)=>root.querySelector<HTMLElement>("#"+id)!;
  const file=get("file") as HTMLInputElement;
  const page=get("page") as HTMLInputElement;
  const output=root.querySelector("output")!;
  const host=get("slide");
  let source:Source={}, count=0, index=0, requestId=0, disposed=false;

  // CT-133. When the next page fails, the old drawing remains visible.
  // Preserve its omission report until a new page is actually published.
  let report:ReturnType<typeof quality>|undefined;
  async function request(i:number) {
    if (disposed) return;
    const ticket=++requestId, doc=source;
    const valid=()=>!disposed && ticket===requestId && source===doc;
    index=i;
    page.value=String(i+1);
    get("detail").textContent="解析中…";
    get("status").textContent="準備中…";
    try {
      await engine.run(doc,valid,deck=>{
        if (!deck) { output.textContent="接続成功　41 → 42"; return; }
        count=deck.count;
        output.textContent=doc.file!.name;
        get("size").textContent=deck.width+" × "+deck.height+" EMU";
        get("count").textContent=String(count);
        page.max=String(count);
        for (const id of ["prev","next"]) (get(id) as HTMLButtonElement).disabled=count<2;
        get("deck").hidden=false;
      },i,ticket,async(data,job)=>{
        const d = data.slide;
        if (d.error) throw Error(d.error);
        try {
          await publish(host,d.svg,data.images,i,valid,job,data.work);
        } catch (err) {
          if (err instanceof Error && err.message in errors) throw err;
          throw Error("InvalidImage");
        }
        if (!valid()) return;
        for (const link of host.querySelectorAll<SVGElement>("[data-slide]")) {
          const target=Number(link.dataset.slide);
          if (target>count) continue;
          link.style.cursor="pointer";
          link.setAttribute("role","link");
          link.setAttribute("aria-label",target+"枚目へ移動");
          link.setAttribute("tabindex","0");
        }
        report=quality(d,!!host.querySelector('image[data-raster="true"]'),!!host.dataset.reduced);
        get("status").textContent=report.status;
        get("status").classList.remove("error");
        get("detail").textContent=[d.path,"図形など "+d.elements+" 件　参照 "+d.relationships+" 件",
          "レイアウト　"+(d.layout??"なし"),"マスター　"+(d.master??"なし"),
          "テーマ　"+(d.theme??"なし"),"累積展開量　"+d.expanded.toLocaleString("ja-JP")+" B",...report.lines].join("\n");
      });
    } catch(err) {
      if (!valid()) return;
      const reason=err instanceof Error ? err.message : "EngineStopped";
      if (!count) {
        output.textContent=doc.file ? describe(reason) : "接続失敗　"+reason;
        return;
      }
      const shown=host.dataset.page;
      const retain=shown && report && report.status!=="プレビュー" ? report : undefined;
      get("status").textContent=(i+1)+"枚目の表示失敗"+(shown?" ・ "+shown+"枚目を表示中":"")+
        (retain?" ・ "+retain.status:"")+"　"+describe(reason);
      get("status").classList.add("error");
      get("detail").textContent=retain
        ? [describe(reason),shown+"枚目の表示内容",...retain.lines].join("\n") : describe(reason);
    }
  }
  function open(selected:File) {
    if (disposed) throw Error("Disposed");
    void engine.close(source);
    source={file:selected};
    count=0;
    report=undefined;
    clear(host);
    get("deck").hidden=true;
    if (!selected.size || selected.size>64*MiB) {
      output.textContent=describe(selected.size?"LimitExceeded":"InvalidPackage");
      return;
    }
    output.textContent="解析中…";
    return request(0);
  }
  // CT-113. Only page numbers from the current, validated slide are
  // actionable. No URLs, window navigation or document code.
  function jump(event:MouseEvent|KeyboardEvent) {
    if (event instanceof KeyboardEvent && (event.key!=="Enter" || event.repeat)) return;
    const link=event.target instanceof Element && event.target.closest("[data-slide]");
    if (!link || !host.contains(link)) return;
    const n=Number(link.getAttribute("data-slide"))-1;
    if (Number.isInteger(n) && n>=0 && n<count) {
      event.preventDefault();
      void request(n);
    }
  }
  host.addEventListener("click",jump);
  host.addEventListener("keydown",jump);
  file.onchange=()=>{
    const selected=file.files?.[0];
    if (selected) void open(selected);
    file.value="";
  };
  page.onchange=()=>{
    const n=page.valueAsNumber-1;
    if (Number.isInteger(n) && n>=0 && n<count) void request(n);
    else page.value=String(index+1);
  };
  get("prev").onclick=()=>{ if (count) void request((index+count-1)%count); };
  get("next").onclick=()=>{ if (count) void request((index+1)%count); };
  void request(0);
  return {open,dispose(){
    disposed=true;
    host.removeEventListener("click",jump);
    host.removeEventListener("keydown",jump);
    file.onchange=page.onchange=get("prev").onclick=get("next").onclick=null;
    clear(host);
    const old=source;
    source={};
    return engine.close(old);
  }};
}
export const viewer=mount(document);
