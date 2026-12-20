// The private demo embeds only the three generated samples. The release viewer
// owns file validation, cancellation, rendering, and cleanup for every request.
const {data:samples, names, integrity} = __SAMPLES__;
const bar = document.getElementById("samples");
const panel = document.getElementById("sample-panel");
const tabs = [...bar.querySelectorAll('[role="tab"]')];
const file = document.getElementById("file");
let loadingSample = false;

const parts = {
  docx: ["営業報告・運用変更案"],
  xlsx: ["店舗別実績", "月別・店舗別集計"],
  pptx: ["売上サマリー", "月次推移", "運用変更案"]
};
const tips = {
  docx: ["全2ページ。ロゴ、表の縦横結合、2ページ目の本文画像を比べてください。"],
  xlsx: ["14行目の合計と達成率、日付・時刻、見出しの配色を比べてください。",
         "シートをまたぐ集計値と、縦方向に結合したA列を比べてください。"],
  pptx: ["店舗別の棒は長方形の図形です。棒の長さと文字の位置を比べてください。",
         "グラフの2系列は予算と実績です。軸、凡例、金額の表示を比べてください。",
         "左上のロゴ画像と、3段階の工程を示す図形を比べてください。"]
};
const compare = document.getElementById("compare");
const part = document.getElementById("sample-part");
const live = document.getElementById("engine-result");
const ref = document.getElementById("reference");
const nativeButton = document.getElementById("native-view");
const officeButton = document.getElementById("office-view");
let original, referenceData, generation = 0;

function updateTip() {
  document.getElementById("compare-tip").textContent = tips[panel.dataset.sample][part.selectedIndex];
}

async function display(reference) {
  const ticket = ++generation;
  nativeButton.setAttribute("aria-pressed", String(!reference));
  officeButton.setAttribute("aria-pressed", String(reference));
  live.hidden = reference;
  ref.hidden = !reference;
  const holder = ref.querySelector("div");
  holder.replaceChildren();
  if (!reference) return;
  const ext = panel.dataset.sample, i = part.selectedIndex;
  const message = ref.querySelector("p");
  message.textContent = "参考画像を読み込んでいます。";
  try {
    // Only static images exported from our fixtures. Never send user files.
    referenceData ??= fetch("./reference.json", {integrity, mode:"same-origin", redirect:"error"})
      .then(response => {
        if (!response.ok) throw Error();
        return response.json();
      });
    const data = await referenceData;
    if (ticket !== generation) return;
    const pages = ext === "docx" ? data[ext] : [data[ext][i]];
    for (const [n, raw] of pages.entries()) {
      const bytes = Uint8Array.from(atob(raw), c => c.charCodeAt(0));
      const bitmap = await createImageBitmap(new Blob([bytes], {type:"image/png"}));
      try {
        if (ticket !== generation) return;
        const canvas = document.createElement("canvas");
        canvas.width = bitmap.width;
        canvas.height = bitmap.height;
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", parts[ext][i] + (ext === "docx" ? " "+(n+1)+"ページ" : ""));
        canvas.getContext("2d").drawImage(bitmap,0,0);
        holder.append(canvas);
      } finally { bitmap.close(); }
    }
    message.textContent = "参考画像　／　LibreOffice のPDF出力（Microsoft Officeとは表示が異なる場合があります）";
  } catch {
    if (ticket !== generation) return;
    referenceData = null;
    holder.replaceChildren();
    message.textContent = "参考画像を読み込めませんでした。もう一度「参考表示」を押してください。";
  }
}

nativeButton.addEventListener("click", () => display(false));
officeButton.addEventListener("click", () => display(true));
part.addEventListener("change", () => {
  if (!original) return;
  document.getElementById("index").value = part.value;
  document.getElementById("apply").click();
  updateTip();
  if (!ref.hidden) display(true);
});
document.getElementById("save-sample").addEventListener("click", () => {
  if (!original) return;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(original);
  link.download = original.name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

function mark(active) {
  display(false);
  compare.hidden = !active;
  part.replaceChildren();
  if (!active) original = null;
  for (const tab of tabs) {
    tab.setAttribute("aria-selected", String(tab === active));
    tab.tabIndex = tab === (active || tabs[0]) ? 0 : -1;
  }
  if (active) {
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", active.id);
    const ext = active.dataset.ext;
    panel.dataset.sample = ext;
    part.parentElement.hidden = ext === "docx";
    part.previousElementSibling.textContent = ext === "xlsx" ? "シート" : "スライド";
    parts[ext].forEach((title,i) => part.add(new Option((i+1)+"　"+title, String(i+1))));
    updateTip();
  } else {
    panel.removeAttribute("role");
    panel.removeAttribute("aria-labelledby");
    delete panel.dataset.sample;
  }
}

function openSample(tab) {
  if (file.disabled) return;
  const ext = tab.dataset.ext;
  const bytes = Uint8Array.from(atob(samples[ext]), c => c.charCodeAt(0));
  const transfer = new DataTransfer();
  original = new File([bytes], "港町ロースタリー_" + names[ext] + "." + ext);
  transfer.items.add(original);
  file.files = transfer.files;
  mark(tab);
  loadingSample = true;
  try {
    file.dispatchEvent(new Event("change", {bubbles:true}));
  } finally {
    loadingSample = false;
  }
}

// Only the private site has a second, same-origin PowerPoint viewer at /.
// Capture before the release viewer resets the input. Never retry automatically.
function enablePowerPointHelp() {
  const help = document.getElementById("pptx-help");
  const open = document.getElementById("open-pptx");
  const retry = document.getElementById("pptx-retry");
  const status = document.getElementById("status");
  let selected = null, timer;
  function cancel() {
    clearInterval(timer);
    open.disabled = false;
    retry.hidden = true;
    help.hidden = true;
    selected = null;
  }
  file.addEventListener("change", () => {
    cancel();
    const source = file.files[0];
    if (!loadingSample && source?.size && source.size <= 16 * 1024 * 1024 && /\.pptx$/i.test(source.name)) {
      selected = source;
    }
  }, true);
  document.getElementById("clear").addEventListener("click", cancel);
  window.addEventListener("pagehide", cancel);
  new MutationObserver(() => {
    help.hidden = !selected || status.dataset.state !== "error";
    if (!help.hidden && status.textContent.startsWith("読み込めませんでした。")) {
      status.textContent = "共通プレビューではこのスライドを表示できません。未対応の書式やスライド番号をご確認ください。";
    }
  }).observe(status, {attributes:true, attributeFilter:["data-state"]});

  open.addEventListener("click", event => {
    if (!event.isTrusted || !selected || help.hidden || open.disabled) return;
    retry.hidden = true;
    open.disabled = true;
    const target = new URL("/", location.origin);
    const deadline = performance.now() + 10000;
    function finish(success) {
      clearInterval(timer);
      open.disabled = false;
      retry.hidden = success;
    }
    try {
      const tab = window.open(target.href, "_blank");
      if (!tab) return finish(false);
      tab.opener = null;
      // No shared storage, document URLs or broadcast. Check the exact new
      // window, route and viewer controls before supplying the in-memory File.
      timer = setInterval(() => {
        try {
          if (tab.closed || performance.now() > deadline) return finish(false);
          if (tab.location.href === "about:blank") return;
          if (tab.location.href !== target.href) return finish(false);
          const doc = tab.document;
          if (doc.readyState !== "complete") return;
          const input = doc.querySelector('input#file[type=file][accept=".pptx"]');
          if (!input?.onchange || !doc.querySelector("#deck #slide")) return finish(false);
          const transfer = new tab.DataTransfer();
          transfer.items.add(selected);
          input.files = transfer.files;
          input.dispatchEvent(new tab.Event("change", {bubbles:true}));
          finish(true);
        } catch { finish(false); }
      }, 100);
    } catch { finish(false); }
  });
}

function enableTabs() {
  if (file.disabled || !file.accept.includes(".docx") || typeof DataTransfer !== "function") return;
  file.addEventListener("change", () => { if (!loadingSample) mark(null); });
  document.getElementById("clear").addEventListener("click", () => mark(null));
  window.addEventListener("pagehide", () => mark(null));
  for (const [i, tab] of tabs.entries()) {
    tab.addEventListener("click", () => openSample(tab));
    tab.addEventListener("keydown", event => {
      const next = {ArrowRight:i+1, ArrowLeft:i-1, Home:0, End:tabs.length-1}[event.key];
      if (typeof next !== "number" || event.altKey || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      const dest = tabs[(next + tabs.length) % tabs.length];
      dest.focus();
      openSample(dest);
    });
  }
  enablePowerPointHelp();
  bar.hidden = false;
  openSample(tabs[0]);
}

if (document.readyState === "complete") enableTabs();
else window.addEventListener("load", enableTabs, {once:true});
