export {};

declare class FileReaderSync { readAsArrayBuffer(blob: Blob): ArrayBuffer; }
interface Engine extends WebAssembly.Exports {
  memory: WebAssembly.Memory;
  miruplex_probe(n: number): number;
  input_buffer(n: number): number;
  open_deck(): number;
  inspect_slide(index: number): number;
  output_buffer(): number;
}

try {
  const response = await fetch(new URL("./miruplex.wasm", import.meta.url));
  if (!response.ok) throw new Error("HTTP " + response.status);
  const { instance } = await WebAssembly.instantiate(await response.arrayBuffer());
  const api = instance.exports as Engine;
  const decoder = new TextDecoder("utf-8", { fatal: true });
  function read(length: number) {
    // A previous call may have grown memory. Always take a fresh view.
    return JSON.parse(decoder.decode(new Uint8Array(api.memory.buffer, api.output_buffer(), length)));
  }
  let count = 0;
  self.onmessage = ({ data }) => {
    try {
      if (data.file instanceof File) {
        const file = data.file;
        if (!file.size || file.size > 64 * 1024 ** 2) throw new Error("LimitExceeded");
        const ptr = api.input_buffer(file.size);
        if (!ptr) throw new Error("LimitExceeded");
        const reader = new FileReaderSync();
        for (let offset = 0; offset < file.size; offset += 1024 * 1024) {
          const chunk = reader.readAsArrayBuffer(file.slice(offset, offset + 1024 * 1024));
          new Uint8Array(api.memory.buffer, ptr + offset, chunk.byteLength).set(new Uint8Array(chunk));
        }
        const deck = read(api.open_deck());
        count = deck.count ?? 0;
        postMessage({ deck });
      } else if (Number.isInteger(data.index) && data.index >= 0 && data.index < count) {
        postMessage({ slide: read(api.inspect_slide(data.index)), index: data.index, requestId: data.requestId });
      } else {
        postMessage({ error: "InvalidSlideIndex" });
      }
    } catch (error) {
      postMessage({ error: error instanceof WebAssembly.RuntimeError ? "EngineStopped" : String(error) });
    }
  };
  postMessage({ result: api.miruplex_probe(41) });
} catch (error) {
  postMessage({ error: String(error) });
}
