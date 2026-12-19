type Paragraph = {heading:number, runs:{text:string, bold:boolean, italic:boolean}[]};
const omitted = {
  image: "画像", field: "フィールド", content: "未対応の内容",
  format: "書式", link: "リンクの移動先"
};
type Preview = {
  blocks:(Paragraph|{headerRows?:number, rows:{span:number, paragraphs:Paragraph[]}[][]})[],
  partial:boolean,
  omissions:{block:number, kind:keyof typeof omitted}[]
};

const input = document.querySelector("input")!;
const statusLine = document.querySelector("output")!;
const article = document.querySelector("article")!;
statusLine.setAttribute("aria-atomic", "true");
let cancel:(()=>void)|undefined;

function record(value:unknown, ...keys:string[]): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && Object.getPrototypeOf(value) === Object.prototype
    && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

function list(value:unknown, max:number): value is unknown[] {
  return Array.isArray(value) && value.length <= max && Object.keys(value).length === value.length;
}

// Check the complete structured clone before allocating DOM. Count table rows,
// cells, paragraphs and runs with the same shared budget as reader.rs.
function valid(value:unknown): value is Preview {
  if (!record(value, "blocks", "partial", "omissions") || !list(value.blocks, 10000)
      || !list(value.omissions, 256) || value.partial !== (value.omissions.length > 0)) return false;
  const seen = new Set<string>();
  for (const item of value.omissions) {
    if (!record(item, "block", "kind") || typeof item.block !== "number"
        || !Number.isInteger(item.block) || item.block < 0 || item.block > value.blocks.length
        || typeof item.kind !== "string" || !Object.hasOwn(omitted, item.kind)) return false;
    const key = item.block + "/" + item.kind;
    if (seen.has(key)) return false;
    seen.add(key);
  }
  let nodes = 10000;
  let bytes = 1 << 20;
  const encoder = new TextEncoder();
  function checkParagraph(p:unknown) {
    if (--nodes < 0 || !record(p, "heading", "runs") || typeof p.heading !== "number"
        || ![0, 1, 2].includes(p.heading) || !list(p.runs, nodes)) return false;
    for (const run of p.runs) {
      if (--nodes < 0 || !record(run, "bold", "italic", "text") || typeof run.bold !== "boolean"
          || typeof run.italic !== "boolean" || typeof run.text !== "string"
          || !run.text || run.text.length > bytes) return false;
      bytes -= encoder.encode(run.text).length;
      if (bytes < 0) return false;
    }
    return true;
  }
  for (const block of value.blocks) {
    if (!record(block, "rows") && !record(block, "rows", "headerRows")) {
      if (!checkParagraph(block)) return false;
      continue;
    }
    if (--nodes < 0 || !list(block.rows, 256)) return false;
    if (Object.hasOwn(block, "headerRows") && (typeof block.headerRows !== "number"
        || !Number.isInteger(block.headerRows) || block.headerRows < 1
        || block.headerRows > block.rows.length)) return false;
    for (const row of block.rows) {
      if (--nodes < 0 || !list(row, 64)) return false;
      let columns = 0;
      for (const cell of row) {
        if (--nodes < 0 || !record(cell, "span", "paragraphs") || typeof cell.span !== "number"
            || !Number.isInteger(cell.span) || cell.span < 1 || cell.span > 64 - columns
            || !list(cell.paragraphs, nodes)) return false;
        columns += cell.span;
        for (const p of cell.paragraphs) if (!checkParagraph(p)) return false;
      }
    }
  }
  // Only serialize after bounding both depth and size, including escaped text.
  return encoder.encode(JSON.stringify(value)).length <= (4 << 20);
}

function paragraph(p:Paragraph) {
  const node = document.createElement(p.heading === 1 ? "h1" : p.heading === 2 ? "h2" : "p");
  for (const run of p.runs) {
    let child:Node = document.createTextNode(run.text);
    for (const tag of [run.italic && "i", run.bold && "b"]) {
      if (!tag) continue;
      const wrapper = document.createElement(tag);
      wrapper.append(child);
      child = wrapper;
    }
    node.append(child);
  }
  return node;
}

function render(data:Preview, deadline:number) {
  const fragment = document.createDocumentFragment();
  for (const [index, block] of data.blocks.entries()) {
    if ("runs" in block) fragment.append(paragraph(block));
    else {
      const box = document.createElement("section");
      box.tabIndex = 0;
      box.setAttribute("aria-label", `本文${index+1}番目の表`);
      const table = document.createElement("table");
      for (const [i, row] of block.rows.entries()) {
        const header = i < (block.headerRows ?? 0);
        const tr = table.insertRow();
        for (const cell of row) {
          const td = document.createElement(header ? "th" : "td");
          if (header) td.scope = "col";
          tr.append(td);
          td.colSpan = cell.span;
          for (const p of cell.paragraphs) td.append(paragraph(p));
        }
      }
      box.append(table);
      fragment.append(box);
    }
  }
  if (performance.now() >= deadline) {
    rejectPreview("処理時間が上限を超えました。");
    return;
  }
  article.replaceChildren(fragment);
  article.hidden = !data.blocks.length;
  statusLine.textContent = data.partial
    ? "部分表示 ・ 省略した項目は " + data.omissions.map(({block, kind}) =>
        (block ? `本文${block}番目` : "文書全体") + "の" + omitted[kind]).join("、") + " です。"
    : data.blocks.length ? "簡易表示 ・ 画面幅に合わせて文字を折り返します。" : "本文がありません。";
}

function clearPreview() {
  article.hidden = true;
  article.replaceChildren();
}

function rejectPreview(reason:string) {
  clearPreview();
  statusLine.textContent = "DOCXを開けませんでした。" + reason;
}

function reasonFor(data:unknown) {
  if (record(data, "error")) {
    switch (data.error) {
      case "LimitExceeded": return "容量または文書構造の上限を超えました。";
      case "UnsupportedDocument": return "対応していない文書形式や書式を含むため、表示を停止しました。";
      case "BrokenRequiredPart":
      case "InvalidPackage": return "文書が破損しているか、必要な情報が不足しています。";
    }
  }
  return "解析結果を確認できませんでした。";
}

window.addEventListener("pagehide", () => {
  cancel?.();
  clearPreview();
  input.value = "";
  statusLine.textContent = "DOCXを選択してください。";
});

input.onchange = () => {
  const file = input.files?.[0];
  if (!file) return;
  input.value = "";
  cancel?.();
  clearPreview();
  if (!file.size || file.size > 8*1024*1024) {
    statusLine.textContent = "空のファイルや8 MiBを超えるファイルは開けません。";
    return;
  }
  const deadline = performance.now() + 10000;
  let worker:Worker;
  try {
    worker = new Worker("./worker.js", {type:"module"});
  } catch {
    rejectPreview("解析用のWorkerを起動できませんでした。");
    return;
  }
  statusLine.textContent = "読み込み中…";
  function stop() {
    clearTimeout(timer);
    worker.terminate();
    cancel = undefined;
  }
  function finish(data?:unknown) {
    if (cancel !== stop) return;
    stop();
    try {
      if (performance.now() >= deadline) rejectPreview("処理時間が上限を超えました。");
      else if (valid(data)) render(data, deadline);
      else rejectPreview(reasonFor(data));
    } catch {
      rejectPreview("解析結果を確認できませんでした。");
    }
  }
  const timer = setTimeout(() => {
    if (cancel !== stop) return;
    stop();
    rejectPreview("処理時間が上限を超えました。");
  }, 10000);
  cancel = stop;
  worker.onerror = event => {
    event.preventDefault();
    finish();
  };
  worker.onmessageerror = () => finish();
  worker.onmessage = event => finish(event.data);
  try {
    worker.postMessage(file);
  } catch {
    finish();
  }
};
