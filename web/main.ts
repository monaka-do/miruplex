export {};

const output = document.querySelector("output")!;
try {
  const worker = new Worker(new URL("./probe.worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => {
    output.textContent = data.result === 42
      ? "接続成功　41 → " + data.result
      : "接続失敗　" + (data.error ?? "予期しない応答");
    worker.terminate();
  };
  worker.onerror = () => {
    output.textContent = "接続失敗　Worker を実行できません";
    worker.terminate();
  };
} catch (error) {
  output.textContent = "接続失敗　" + String(error);
}
