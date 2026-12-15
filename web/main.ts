import {ledger, limits, MiB} from "./budget.js";
import {clear,publish} from "./view.js";
const get = (id: string) => document.getElementById(id)!;
const file = get("file") as HTMLInputElement;
const page = get("page") as HTMLInputElement;
const output = document.querySelector("output")!;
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
let count=0, index=0, requestId=0, generation=0;
let dispatchLatest=()=>{};
let retire:()=>Promise<void>=async()=>{};
let draining=Promise.resolve();

function inspect(i:number) {
  if (!Number.isInteger(i) || i < 0 || i >= count) { page.value = String(index+1); return; }
  index = i;
  page.value = String(i+1);
  (get("prev") as HTMLButtonElement).disabled = count < 2;
  (get("next") as HTMLButtonElement).disabled = count < 2;
  get("detail").textContent = "解析中…";
  get("status").textContent = "準備中…";
  requestId++;
  dispatchLatest();
}
async function start(selected?: File) {
  const epoch=++generation;
  clear(get("slide"));
  count=0;
  dispatchLatest=()=>{};
  get("deck").hidden=true;
  output.textContent=selected ? "解析中…" : "接続中…";
  const stop=retire;
  retire=async()=>{};
  draining=Promise.all([draining,stop()]).then(()=>{});
  await draining;
  if (epoch!==generation) return;
  if (selected && (!selected.size || selected.size>64*MiB)) {
    output.textContent=describe(selected.size ? "LimitExceeded" : "InvalidPackage");
    return;
  }
  let owner:symbol|undefined, job:symbol|undefined;
  let worker:Worker|undefined;
  let decoding:Promise<void>|undefined;
  let ticket=-1;
  const finish=()=>{
    if (job) ledger.release(job);
    job=undefined;
  };
  const shutdown=()=>{
    worker?.terminate();
    worker=undefined;
    if (owner) ledger.release(owner);
    owner=undefined;
  };
  const fail=(message:string)=>{
    shutdown();
    if (!decoding) finish();
    dispatchLatest=()=>{};
    output.textContent=message;
    if (!get("slide").dataset.page) get("deck").hidden=true;
  };
  try {
    owner=ledger.reserve("worker",limits.wasm);
    job=ledger.reserve("job",8*MiB);
    const current=new Worker(new URL("./probe.worker.js",import.meta.url),{type:"module"});
    worker=current;
    const alive=()=>epoch===generation && current===worker;
    retire=async()=>{
      // A stop message is processed only after synchronous WASM has returned.
      if (worker) {
        await new Promise<void>(resolve=>{
          current.onerror=current.onmessageerror=()=>resolve();
          current.onmessage=({data})=>{ if (data.stopped || data.error) resolve(); };
          current.postMessage({stop:true});
        });
      }
      shutdown();
      await decoding?.catch(()=>{});
      finish();
    };
    dispatchLatest=()=>{
      if (job || !alive() || !count) return;
      const {free,image}=ledger.snapshot();
      const grant=Math.min(free,limits.job);
      if (!grant) { get("status").textContent=describe("BudgetExceeded"); return; }
      job=ledger.reserve("job",grant);
      ticket=requestId;
      current.postMessage({index,requestId,grant,imageFree:limits.image-image});
    };
    current.onerror=current.onmessageerror=()=>{ if (alive()) fail(describe("EngineStopped")); };
    current.onmessage=async({data})=>{
      if (!alive()) return;
      if (data.error) { fail(selected ? describe(data.error) : "接続失敗　"+data.error); return; }
      if (data.slide && (data.requestId!==ticket || !job || decoding)) return;
      ledger.charge(owner!,data.capacity);
      if (data.result === 42) {
        finish();
        if (selected) {
          job=ledger.reserve("job",limits.job);
          current.postMessage({file:selected,grant:limits.job});
        }
        else output.textContent = "接続成功　41 → 42";
      } else if (data.deck) {
        finish();
        const d = data.deck;
        if (d.error) { fail(describe(d.error)); return; }
        count = d.count;
        output.textContent = selected!.name;
        get("size").textContent = d.width + " × " + d.height + " EMU";
        get("count").textContent = String(count);
        page.max = String(count);
        get("deck").hidden = false;
        inspect(0);
      } else if (data.slide) {
        const valid = () => alive() && data.requestId === requestId && data.index===index;
        const d = data.slide;
        try {
          if (valid() && !d.error) {
            decoding=publish(get("slide"),d.svg,data.images,index,valid,job!,data.work);
            await decoding;
          }
        } catch (err) {
          d.error = err instanceof Error && ["InvalidSVG","LimitExceeded","BudgetExceeded"].includes(err.message) ? err.message : "InvalidImage";
        }
        decoding=undefined;
        finish();
        if (!alive()) return;
        if (!valid()) { dispatchLatest(); return; }
        const shown = get("slide").dataset.page;
        get("status").textContent = d.error ?
          (index+1)+"枚目の表示失敗"+(shown ? " ・ "+shown+"枚目を表示中" : "")+"　"+describe(d.error) :
          (d.warning ? "グラフは簡易表示" : "プレビュー");
        get("status").classList.toggle("error",!!d.error);
        get("detail").textContent = d.error ? describe(d.error) :
          [d.path, "図形など " + d.elements + " 件　参照 " + d.relationships + " 件",
           "レイアウト　" + (d.layout ?? "なし"), "マスター　" + (d.master ?? "なし"), "テーマ　" + (d.theme ?? "なし"), "累積展開量　" + d.expanded.toLocaleString("ja-JP") + " B"].join("\n");
      }
    };
  } catch (error) { fail("接続失敗　" + String(error)); }
}
file.onchange = () => {
  const selected = file.files?.[0];
  if (selected) start(selected);
  file.value = "";
};
page.onchange = () => inspect(page.valueAsNumber - 1);
get("prev").onclick = () => inspect((index + count - 1) % count);
get("next").onclick = () => inspect((index + 1) % count);
start();
