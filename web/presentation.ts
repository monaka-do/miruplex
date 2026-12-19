import type {Diagnostic, Reasons, RenderReply, DocumentInfo} from "./protocol.js";
import type {Viewport} from "./viewport.js";
import {resolutionChanged,type ImageDemand} from "./images.js";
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
export function describe(code:string) {
  return (errors[code] ?? "処理に失敗しました。") + " (" + code + ")";
}

// CT-133. These codes are selected by Rust. Never surface raw XML labels
// or source paths as drawing names. The caller inserts plain text only.
const kinds={shape:"図形",picture:"画像",connector:"コネクタ",group:"グループ",
  chart:"グラフ",table:"表",diagram:"SmartArt",frame:"グラフィック",other:"その他"};
const parts={slide:"スライド",layout:"レイアウト",master:"マスター",other:"関連パーツ"};
export function omissions(items:Diagnostic[]=[]):string[]{
  if(!items.length)return [];
  const lines=["未対応のため省略した要素"];
  for(const item of items){
    if(!item){
      lines.push("ほかにも省略した要素があります。");
      break;
    }
    const {part,kind,id,group,origin}=item;
    const position=origin ? (group?"グループ内の左上":"左上")+" ("+origin.join(", ")+") px" : "位置不明";
    lines.push([parts[part],kinds[kind],"ID "+(id??"不明"),position].join("　"));
  }
  return lines;
}

// CT-137. Keep the protocol independent of presentation strings. Each
// code carries up to 16 part-scoped object IDs plus an overflow marker.
const labels:Record<string,string>={
  shadow:"外側の影",innerShadow:"内側の影",glow:"光彩",softEdge:"ぼかし",reflection:"反射",
  depth:"3D投影・陰影",warp:"文字の変形",chart:"グラフの配置・描画",tint:"図形の濃淡",
  tile:"画像の繰り返し",stroke:"非等倍の線幅",gradient:"グラデーション",math:"数式",
  vector:"ベクター画像",metafile:"メタファイル",fallbackPicture:"代替画像",
  fallbackPattern:"未対応の模様を背景色で表示",fallbackClip:"画像の切り抜き形状",
  fallbackOle:"埋め込みオブジェクトの画像",fallbackBackground:"背景の塗り",
  fallbackEffect:"未対応または重複した効果",fallbackAdjustment:"図形の調整値",
  fallbackColor:"色の変換",fallbackLine:"線の書式",fallbackTable:"表のスタイル",
  fallbackWarp:"未対応の文字変形",fallbackPath:"自由曲線の塗り"
};

function quality(slide:{warning:boolean,diagnostics?:Diagnostic[],reasons?:Reasons},raster:boolean,reduced:boolean){
  const lines=omissions(slide.diagnostics);
  const missing=lines.length>0;
  let partial=missing||raster;
  for(const [code,locations] of Object.entries(slide.reasons??{})){
    const fallback=code.startsWith("fallback");
    partial ||= fallback;
    const groups=new Map<string,string[]>();
    for(const [part,id] of locations.slice(0,16)){
      const name=parts[part]??parts.other;
      if(!groups.has(name))groups.set(name,[]);
      groups.get(name)!.push(String(id??"不明"));
    }
    const where=Array.from(groups,([part,ids])=>part+" ID "+ids.join(", ")).join(" / ");
    const name=Object.hasOwn(labels,code)?labels[code]:"その他";
    lines.push((fallback?"代替":"近似")+"　"+name+"　"+where+(locations.length>16?" ほか":""));
  }
  const warnings=[
    partial?"部分表示":slide.warning||reduced?"近似表示":"",
    missing?"一部の要素を省略（解析情報を参照）":"",
    raster?"SVG画像は代替画像を表示":"",
    reduced?"画像を縮小表示":"",
    !missing&&lines.length?"解析情報を参照":""
  ];
  return {status:warnings.filter(Boolean).join(" ・ ")||"プレビュー",lines};
}

// Keep the SVG view, slide navigation and diagnostic state local to one mount.
// The caller owns request identity, cancellation and the job reservation.
export function presentation(get:(id:string)=>HTMLElement, viewport:()=>Viewport,
    onResize:(listener?:(box:Viewport)=>void)=>void, navigate:(index:number)=>void) {
  const host=get("slide");
  let count=0;
  // A fixed slide is independent of CSS dimensions except for image tiers.
  // Keep only the numeric plan, not the full Worker reply, across resizes.
  function watchImages(demand:ImageDemand,index:number) {
    onResize(box=>{
      if (resolutionChanged(demand,box)) navigate(index);
    });
  }

  // CT-133. When the next page fails, the old drawing remains visible.
  // Preserve its omission report until a new page is actually published.
  let report:ReturnType<typeof quality>|undefined;
  // CT-113. Only page numbers from the current, validated slide are
  // actionable. No URLs, window navigation or document code.
  function jump(event:MouseEvent|KeyboardEvent) {
    if (event instanceof KeyboardEvent && (event.key!=="Enter" || event.repeat)) return;
    const link=event.target instanceof Element && event.target.closest("[data-slide]");
    if (!link || !host.contains(link)) return;
    const n=Number(link.getAttribute("data-slide"))-1;
    if (Number.isInteger(n) && n>=0 && n<count) {
      event.preventDefault();
      navigate(n);
    }
  }
  host.addEventListener("click",jump);
  host.addEventListener("keydown",jump);

  function reset() {
    count=0;
    onResize();
    report=undefined;
    clear(host);
  }
  return {
    reset,
    get count(){return count},
    ready(deck:Extract<DocumentInfo,{kind:"presentation"}>){
      count=deck.count;
      get("size").textContent=deck.width+" × "+deck.height+" EMU";
      get("count").textContent=String(count);
      (get("page") as HTMLInputElement).max=String(count);
      for (const id of ["prev","next"]) (get(id) as HTMLButtonElement).disabled=count<2;
      get("deck").hidden=false;
    },
    dispose(){
      host.removeEventListener("click",jump);
      host.removeEventListener("keydown",jump);
      reset();
    },
    async render(data:Extract<RenderReply,{kind:"slide"}>, job:symbol, valid:()=>boolean) {
      const i=data.index;
      const d = data.slide;
      if ("error" in d) throw Error(d.error);
      try {
        const planned=await publish(host,d.svg,data.images,i,valid,job,data.work,viewport);
        if (!valid()) return;
        if (planned) watchImages(planned,i);
      } catch (err) {
        if (err instanceof Error && err.message in errors) throw err;
        throw Error("InvalidImage");
      }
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
    },
    failure(i:number,reason:string) {
      const shown=host.dataset.page;
      const retain=shown && report && report.status!=="プレビュー" ? report : undefined;
      get("status").textContent=(i+1)+"枚目の表示失敗"+(shown?" ・ "+shown+"枚目を表示中":"")+
        (retain?" ・ "+retain.status:"")+"　"+describe(reason);
      get("status").classList.add("error");
      get("detail").textContent=retain
        ? [describe(reason),shown+"枚目の表示内容",...retain.lines].join("\n") : describe(reason);
    }
  };
}
