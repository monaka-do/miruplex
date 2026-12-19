const input = document.querySelector("#file");
const drop = document.querySelector("#drop");
const status = document.querySelector("output");
const button = document.querySelector("#sample");
let pending;
function openFile(file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
    input.dispatchEvent(new Event("change"));
}
input.addEventListener("change", () => pending?.abort(), true);
async function sample() {
    pending?.abort();
    const request = pending = new AbortController();
    try {
        const response = await fetch("./sample.docx", {signal:request.signal, redirect:"error"});
        if (!response.ok) throw Error();
        const blob = await response.blob();
        if (!request.signal.aborted) openFile(new File([blob], "sample.docx"));
    } catch {
        if (!request.signal.aborted) status.textContent = "サンプルを取得できませんでした。";
    }
}
button.onclick = sample;
window.addEventListener("pagehide", () => pending?.abort());
window.ondragover = window.ondrop = event => event.preventDefault();
drop.ondragover = () => drop.classList.add("over");
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = event => {
    event.preventDefault();
    drop.classList.remove("over");
    const file = event.dataTransfer.files[0];
    if (file) openFile(file);
};
sample();
