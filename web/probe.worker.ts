import {checkModule, MiB, sum} from "./budget.js";

declare class FileReaderSync { readAsArrayBuffer(blob: Blob): ArrayBuffer; }
interface Engine extends WebAssembly.Exports {
  memory: WebAssembly.Memory;
  miruplex_probe(n: number): number;
  input_buffer(n: number): number;
  open_deck(): number;
  resume_deck(prior:number):number;
  expanded_bytes():number;
  inspect_slide(index: number): number;
  image_bytes(id: number): number;
  output_buffer(): number;
}

async function loadEngine() {
  const response = await fetch(new URL("./miruplex.wasm", import.meta.url));
  if (!response.ok) throw new Error("HTTP " + response.status);
  const reader=response.body?.getReader();
  if (!reader) throw Error("EngineStopped");
  const max=4*MiB;
  const parts:Uint8Array[]=[];
  let size=0;
  while (true) {
    const {done,value}=await reader.read();
    if (done) break;
    size=sum(size,value.byteLength);
    if (size>max) {
      await reader.cancel();
      throw Error("LimitExceeded");
    }
    parts.push(value);
  }
  const binary=new Uint8Array(size);
  let offset=0;
  for (const part of parts) {
    binary.set(part,offset);
    offset+=part.byteLength;
  }
  checkModule(binary.buffer);
  return WebAssembly.instantiate(binary);
}

try {
  const { instance } = await loadEngine();
  const api = instance.exports as Engine;
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let grant=0, work=0;
  const capacity=()=>api.memory.buffer.byteLength;
  function read(length: number) {
    // Decode, parsed fields and structured clone may coexist.
    work=sum(MiB,6*length);
    if (work>grant) return {error:"BudgetExceeded"};
    // A previous call may have grown memory. Always take a fresh view.
    return JSON.parse(decoder.decode(new Uint8Array(api.memory.buffer, api.output_buffer(), length)));
  }
  let count = 0;
  self.onmessage = ({ data }) => {
    try {
      if (data.stop) {
        postMessage({stopped:true});
        self.onmessage=null;
        return;
      }
      grant=sum(data.grant);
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
        const deck = read(data.prior ? api.resume_deck(data.prior) : api.open_deck());
        count = deck.count ?? 0;
        postMessage({ deck, capacity:capacity() });
      } else if (Number.isInteger(data.index) && data.index >= 0 && data.index < count) {
        const slide = read(api.inspect_slide(data.index));
        const images: ArrayBuffer[] = [];
        let total = 0;
        for (let id = 0; id < slide.media; id++) {
          const length = api.image_bytes(id);
          total += length;
          if (sum(work,total)>grant || total>data.imageFree) {
            slide.error="BudgetExceeded";
            break;
          }
          if (!length || total > 64 * 1024 ** 2) {
            slide.error = length ? "LimitExceeded" : "BrokenRequiredPart";
            break;
          }
          const offset = api.output_buffer();
          if (sum(offset,length)>capacity()) throw Error("EngineStopped");
          images.push(api.memory.buffer.slice(offset, offset + length) as ArrayBuffer);
        }
        const send = globalThis.postMessage as unknown as (v:unknown, transfer:ArrayBuffer[]) => void;
        send({slide, images, expanded:api.expanded_bytes(), capacity:capacity(), work, index:data.index, requestId:data.requestId}, images);
      } else {
        postMessage({ error: "InvalidSlideIndex" });
      }
    } catch (error) {
      postMessage({ error: error instanceof WebAssembly.RuntimeError ? "EngineStopped" : String(error) });
    }
  };
  postMessage({ result: api.miruplex_probe(41), capacity:capacity() });
} catch (error) {
  postMessage({ error: String(error) });
}
