export {};
const get = (id: string) => document.getElementById(id)!;
const file = get("file") as HTMLInputElement;
const page = get("page") as HTMLInputElement;
const output = document.querySelector("output")!;
const errors: Record<string,string> = {
  InvalidPackage: "ZIPの構造を確認できません。",
  BrokenRequiredPart: "必要なXMLまたは参照先が不正です。",
  UnsupportedDocument: "通常のPPTX形式を選択してください。",
  EmptyPresentation: "スライドがありません。",
  LimitExceeded: "試験用の入力・展開・解析上限を超えました。",
  ExternalResource: "外部リソースの取得は行いません。",
  EngineStopped: "解析処理が停止しました。ファイルを選び直してください。"
};
function describe(code:string) {
  return (errors[code] ?? "処理に失敗しました。") + " (" + code + ")";
}
let worker: Worker | undefined;
let count = 0;
let index = 0;
let requestId = 0;
let running = false;
function dispatchLatest() {
  running = true;
  worker!.postMessage({index, requestId});
}
function inspect(i:number) {
  if (!Number.isInteger(i) || i < 0 || i >= count) { page.value = String(index+1); return; }
  index = i;
  page.value = String(i+1);
  (get("prev") as HTMLButtonElement).disabled = count < 2;
  (get("next") as HTMLButtonElement).disabled = count < 2;
  get("detail").textContent = "解析中…";
  requestId++;
  if (!running) dispatchLatest();
}
function start(selected?: File) {
  worker?.terminate();
  worker = undefined;
  count = 0;
  running = false;
  get("deck").hidden = true;
  output.textContent = selected ? "解析中…" : "接続中…";
  if (selected && (selected.size === 0 || selected.size > 64 * 1024 ** 2)) {
    output.textContent = describe(selected.size ? "LimitExceeded" : "InvalidPackage"); return;
  }
  const fail = (message: string) => {
    worker?.terminate();
    worker = undefined;
    get("deck").hidden = true;
    output.textContent = message;
  };
  try {
    const current = new Worker(new URL("./probe.worker.js", import.meta.url), {type:"module"});
    worker = current;
    current.onerror = () => { if (current === worker) fail("接続失敗　Worker を実行できません"); };
    current.onmessage = ({data}) => {
      if (current !== worker) return;
      if (data.error) { fail(selected ? describe(data.error) : "接続失敗　" + data.error); return; }
      if (data.result === 42) {
        if (selected) current.postMessage({file:selected});
        else output.textContent = "接続成功　41 → 42";
      } else if (data.deck) {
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
        running = false;
        if (data.requestId !== requestId) { dispatchLatest(); return; }
        const d = data.slide;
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
