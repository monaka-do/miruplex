export {};

try {
  const response = await fetch(new URL("./miruplex.wasm", import.meta.url));
  if (!response.ok) throw new Error("HTTP " + response.status);
  const { instance } = await WebAssembly.instantiate(await response.arrayBuffer());
  const probe = instance.exports.miruplex_probe;
  if (typeof probe !== "function") throw new Error("miruplex_probe がありません");
  postMessage({ result: probe(41) });
} catch (error) {
  postMessage({ error: String(error) });
}
