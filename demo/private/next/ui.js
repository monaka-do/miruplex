import {Reader, sectionInputLimit} from "./view.js";
const examples = @samples;
const el = id => document.getElementById(id);
const reader = new Reader(el("page"));
const tabs = Array.from(el("formats").querySelectorAll("button"));
const names = {P1:"スライド",X1:"シート",D1:"ページ"};
let generation = 0, current = null;
function controls(pending) {
    const doc = current;
    el("prev").disabled = pending || !doc || ((doc.cursor || 0) <= 1 && !(doc.fragment > 1));
    el("next").disabled = pending || !doc || !doc.cursor ||
        (doc.cursor >= doc.max && doc.fragment >= doc.fragments);
    let number = doc?.at, total = doc?.total;
    if (doc?.kind === "D1" && number) {
        // The logical index counts explicit breaks. Only visited intervals
        // have a measured length, so do not guess the final page count.
        number = doc.fragment;
        for (let i = 1; i < doc.at; ++i) number += doc.parts[i];
        if (total) {
            let sum = 0;
            for (let i = 1; i <= total; ++i) sum += doc.parts[i] || 0;
            total = doc.parts[total] ? sum : 0;
        }
    }
    el("position").textContent = number ? names[doc.kind] + " " + number + (total ? " / " + total : "") : "—";
    el("zoom").disabled = !doc?.at;
}
function status(state, text, hint="") {
    el("compatible").hidden = true;
    el("status").dataset.state = state;
    el("status").textContent = text;
    el("empty").textContent = hint;
    el("empty").hidden = !!current?.at;
    controls(state==="busy");
}
function reset() {
    ++generation;
    current = null;
    reader.clear();
    el("title").textContent = "サンプルまたはファイルを選択";
    el("note").textContent = "";
    el("file").value = "";
    el("sample").disabled = true;
    el("sample").replaceChildren(new Option("検証項目",""));
    for (const tab of tabs) tab.setAttribute("aria-pressed","false");
    status("idle","未選択","表示する文書がありません。");
}
async function show(position, fragment = 1) {
    const doc = current;
    if (!doc || position<1 || position>doc.max) return;
    status("busy","読み込み中","読み込んでいます");
    let result;
    try {
        result = doc.compatible
            ? await reader.openCompatible(doc.data,generation,position)
            : await reader.openDisplay(doc.data,generation,position,fragment);
    }
    catch { result="worker:failed"; }
    if (current!==doc) return;
    const snapshot = reader.snapshot();
    const loaded = snapshot.load==="strict" || snapshot.load==="compatible";
    if (result==="ok") {
        doc.at = doc.cursor = position;
        doc.fragment = snapshot.fragment;
        doc.fragments = snapshot.fragments;
        doc.parts[position] = doc.fragments;
        el("stage").scrollTo(0,0);
        status("ready",snapshot.display?.status==="partial" ? "読み込み成功 ・ 部分表示" : "読み込み成功 ・ 表示中");
        return;
    }
    let label = "読み込みを停止しました";
    let hint = "この試作版の対応範囲を超えているか、文書の構造に問題があります。従来版もお試しください。";
    if (result==="meaning:invalid-reference" && (loaded || (doc.compatible && doc.at && position===doc.cursor+1))) {
        doc.max = doc.cursor;
        if (doc.kind === "D1") doc.total = doc.cursor;
        label = "これより先の位置はありません";
    } else if (result==="meaning:suppressed") {
        label = names[doc.kind] + " " + position + " は非表示";
        hint = "この位置は非表示に設定されています。";
        doc.cursor = position;
    } else if (loaded) {
        label = "読み込み成功 ・ 表示を停止";
        hint = "文字や図形が表示枠に収まらないなどの理由で、安全に表示できません。";
    } else if (result === "package:limit" || result === "xml:limit" || result === "structure:limit") {
        hint = "ファイルサイズは上限内ですが、展開後の容量や文書の構造が処理上限を超えています。";
    } else if (/^(worker|viewer):/.test(result)) {
        label = "表示処理を開始できませんでした";
        hint = "通信状況やログイン状態を確認してから、もう一度お試しください。";
    }
    if (doc.at) label += "（前の表示を維持）";
    const retry = doc.selected && doc.kind==="P1" && !doc.at && !doc.compatible &&
        (result==="package:invalid" || result==="structure:unsupported");
    if (retry) hint = "厳密な読み込みを停止しました。互換で開くと、マスターの宣言や一覧の順序を補正できる場合があります。原本は変更しません。";
    status("error",label,hint);
    el("compatible").hidden = !retry;
}
function sample(kind,index=0) {
    reset();
    const rows=examples[kind], item=rows[index];
    for (const tab of tabs) tab.setAttribute("aria-pressed",String(tab.dataset.kind===kind));
    el("sample").replaceChildren(...rows.map((r,i)=>new Option(r.title,String(i))));
    el("sample").selectedIndex=index;
    el("sample").disabled=false;
    el("title").textContent=item.title;
    el("note").textContent=item.note;
    current={kind,parts:[],at:0,data:Uint8Array.from(atob(item.data),c=>c.charCodeAt(0)),max:item.total,total:item.total};
    void show(item.start);
}
for (const tab of tabs) tab.onclick=()=>sample(tab.dataset.kind);
el("sample").onchange=()=>sample(current.kind,el("sample").selectedIndex);
el("prev").onclick=()=>{
    const {cursor,fragment,parts} = current;
    if (fragment > 1) void show(cursor,fragment-1);
    else void show(cursor-1,parts[cursor-1] || 1);
};
el("next").onclick=()=>{
    const {cursor,fragment,fragments} = current;
    if (fragment < fragments) void show(cursor,fragment+1);
    else void show(cursor+1);
};
el("clear").onclick=reset;
el("compatible").onclick=()=>{
    if (!current?.selected || current.kind!=="P1" || el("compatible").hidden) return;
    current.compatible=true;
    void show(1);
};
el("zoom").onclick=()=>{
    const on=el("stage").classList.toggle("full");
    el("zoom").setAttribute("aria-pressed",String(on));
    el("zoom").textContent=on?"幅に合わせる":"原寸表示";
};
el("file").onchange=async event=>{
    const file=event.target.files[0];
    if (!file) return;
    reset();
    const tick=generation;
    const kind=({pptx:"P1",xlsx:"X1",docx:"D1"})[file.name.split(".").pop().toLowerCase()];
    if (!names[kind] || file.size>sectionInputLimit || file.size===0) {
        status("error","対象外のファイル","16 MiB 以下の PPTX、XLSX、DOCX を選択してください。");
        return;
    }
    el("title").textContent="選択したファイル";
    el("note").textContent="新エンジンのみで処理します。従来版へ自動で切り替わることはありません。";
    status("busy","読み込み中","読み込んでいます");
    try {
        const data=new Uint8Array(await file.arrayBuffer());
        if (tick!==generation) return;
        current={kind,parts:[],data,at:0,max:48,selected:true};
        await show(1);
    } catch {
        if (tick===generation) status("error","読み込みを停止しました","ファイルを開き直してください。");
    }
};
window.addEventListener("pagehide",reset);
function openExample() {
    if (location.hash === "#word") sample("D1");
    else if (location.hash === "#report") sample("D1", 1);
    else sample("P1");
}
window.addEventListener("hashchange",openExample);
openExample();
