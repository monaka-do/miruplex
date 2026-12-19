import {ledger, limits, MiB} from "./budget.js";

// One engine per module instance. Documents retain a File handle, never an
// extra byte copy. The worker stays warm until a different document needs it.
export type Source = {file?: File, expanded?:number};
type Deck = {expanded:number, count:number, width:number, height:number, error?:string};
// CT-133. These codes are selected by Rust. Never surface raw XML labels
// or source paths as drawing names. The caller inserts plain text only.
const kinds={shape:"図形",picture:"画像",connector:"コネクタ",group:"グループ",
  chart:"グラフ",table:"表",diagram:"SmartArt",frame:"グラフィック",other:"その他"};
const parts={slide:"スライド",layout:"レイアウト",master:"マスター",other:"関連パーツ"};
type Diagnostic={
  part:keyof typeof parts, kind:keyof typeof kinds, id:number|null,
  group:boolean, origin:[number,number]|null
} | null;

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
type Reasons=Record<string,[keyof typeof parts,number|null][]>;
export function quality(slide:{warning:boolean,diagnostics?:Diagnostic[],reasons?:Reasons},raster:boolean,reduced:boolean){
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

type Reply = {
  expanded:number, result?:number, capacity:number, error?:string, stopped?:boolean, deck?:Deck,
  requestId:number, index:number, images:ArrayBuffer[], work:number,
  slide:{error?:string, svg:string, warning:boolean, reasons?:Reasons, diagnostics?:Diagnostic[], path:string, elements:number,
    relationships:number, layout?:string, master?:string, theme?:string, expanded:number}
};

class Slot {
  private tail=Promise.resolve();
  private active?:{source:Source, worker:Worker, owner:symbol, deck?:Deck};
  private failed=false;

  private enqueue<T>(fn:()=>Promise<T>):Promise<T> {
    const result=this.tail.then(fn);
    this.tail=result.then(()=>{},()=>{});
    return result;
  }
  private async receive(payload?:object):Promise<Reply> {
    const {worker,owner}=this.active!;
    if (this.failed) throw Error("EngineStopped");
    const reply=await new Promise<Reply>((resolve,reject)=>{
      worker.onmessage=({data})=>resolve(data);
      worker.onerror=worker.onmessageerror=()=>{
        this.failed=true;
        reject(Error("EngineStopped"));
      };
      if (payload) worker.postMessage(payload);
    });
    if (reply.error) throw Error(reply.error);
    if (!reply.stopped) ledger.charge(owner,reply.capacity);
    return reply;
  }
  private async stop() {
    const old=this.active;
    if (!old) return;
    try {
      if (!this.failed) await this.receive({stop:true});
    } catch {
      // A failed worker cannot acknowledge. Terminate before releasing its owner.
    } finally {
      old.worker.terminate();
      ledger.release(old.owner);
      this.active=undefined;
      this.failed=false;
    }
  }
  close(source:Source) {
    return this.enqueue(async()=>{ if (this.active?.source===source) await this.stop(); });
  }
  private async attach(source:Source) {
    if (this.active?.source===source && !this.failed) return;
    await this.stop();
    const owner=ledger.reserve("worker",limits.wasm);
    let boot:symbol|undefined;
    try {
      boot=ledger.reserve("job",8*MiB);
      const worker=new Worker(new URL("./probe.worker.js",import.meta.url),{type:"module"});
      this.active={source,worker,owner};
    } catch (err) {
      if (boot) ledger.release(boot);
      ledger.release(owner);
      throw err;
    }
    try {
      if ((await this.receive()).result!==42) throw Error("EngineStopped");
    } catch (err) {
      this.failed=true;
      throw err;
    } finally { ledger.release(boot); }
    if (source.file) {
      const grant=Math.min(limits.job,ledger.snapshot().free);
      if (grant<MiB) throw Error("BudgetExceeded");
      const job=ledger.reserve("job",grant);
      try {
        const prior=source.expanded;
        // If the worker dies before reporting the consumed bytes, fail closed.
        source.expanded=512*MiB;
        const {deck}=await this.receive({file:source.file,grant,prior});
        if (!deck || deck.error) throw Error(deck?.error ?? "EngineStopped");
        source.expanded=deck.expanded;
        this.active.deck=deck;
      } finally { ledger.release(job); }
    }
  }
  run(source:Source, current:()=>boolean, ready:(deck?:Deck)=>void,
      index:number, requestId:number, publish:(reply:Reply,job:symbol)=>Promise<void>) {
    return this.enqueue(async()=>{
      if (!current()) return;
      try {
        await this.attach(source);
        if (!current()) return;
        ready(this.active!.deck);
        if (!source.file) return;
        const {free,image}=ledger.snapshot();
        const grant=Math.min(limits.job,free);
        if (grant<MiB) throw Error("BudgetExceeded");
        const job=ledger.reserve("job",grant);
        try {
          source.expanded=512*MiB;
          const reply=await this.receive({index,requestId,grant,imageFree:limits.image-image});
          source.expanded=reply.expanded;
          if (reply.requestId!==requestId || reply.index!==index) throw Error("EngineStopped");
          if (current()) await publish(reply,job);
        } finally { ledger.release(job); }
      } catch (err) {
        if (this.active?.source===source && (!this.active.deck || this.failed ||
            (err instanceof Error && err.message==="EngineStopped"))) await this.stop();
        throw err;
      }
    });
  }
}
export const engine=new Slot();
