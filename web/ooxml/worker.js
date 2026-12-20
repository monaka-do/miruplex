"use strict";

// Only the local decoder sees compressed data. Never make a document URL.
async function decodeMedia(items, bitmaps) {
  if (!Array.isArray(items) || items.length > 32) throw Error();
  let bytesLeft = 1024 * 1024, pixelsLeft = 8_000_000;
  for (const item of items) {
    const {mime, data, width, height} = item;
    if (Object.keys(item).length !== 4 || !["image/png","image/jpeg"].includes(mime) ||
        typeof data !== "string" || !data.length || data.length > 4 * Math.ceil(bytesLeft / 3) ||
        ![width,height].every(n => Number.isInteger(n) && n > 0 && n <= 4096) ||
        (pixelsLeft -= width * height) < 0) throw Error();
    const raw = atob(data);
    if (btoa(raw) !== data || (bytesLeft -= raw.length) < 0) throw Error();
    const bytes = Uint8Array.from(raw, ch => ch.charCodeAt(0));
    const magic = mime === "image/png" ? [137,80,78,71,13,10,26,10] : [255,216,255];
    if (!magic.every((b,i) => bytes[i] === b)) throw Error();
    const bitmap = await createImageBitmap(new Blob([bytes], {type:mime}));
    bitmaps.push(bitmap);
    if (bitmap.width !== width || bitmap.height !== height) throw Error();
  }
}

// One message and one fresh instance per request. Never interpret document paths as URLs.
self.onmessage = async ({data}) => {
  self.onmessage = null;
  const bitmaps = [];
  try {
    if (data.generation !== "__GENERATION__") throw Error();
    const {file, kind, index, range} = data.request;
    if (kind === 1 && "__WORD_MODE__" !== "active") {
      self.postMessage({error:"unsupported"});
      return;
    }
    if (!(file instanceof File) || !file.size || file.size > 16 * 1024 * 1024 ||
        ![1,2,3].includes(kind) || !Number.isInteger(index) || index < 0 || index > 2147483646 ||
        (kind === 1 && index !== 0) || typeof range !== "string" ||
        (kind === 2 ? !/^[A-Z0-9:]{1,32}$/.test(range) : range !== "")) throw Error();
    const response = await fetch("./engine.wasm", {integrity:"__WASM_SRI__", mode:"same-origin", redirect:"error", credentials:"same-origin"});
    if (!response.ok) throw Error();
    const {instance} = await WebAssembly.instantiate(await response.arrayBuffer(), {});
    const wasm = instance.exports;
    const prefix = new TextEncoder().encode(range);
    const zip = new Uint8Array(await file.arrayBuffer());
    if (zip.length !== file.size) throw Error();
    const size = prefix.length + zip.length;
    const start = wasm.oo_input(size);
    if (!Number.isInteger(start) || start <= 0) throw Error();
    const input = new Uint8Array(wasm.memory.buffer, start, size);
    input.set(prefix);
    input.set(zip, prefix.length);
    const length = wasm.oo_read(kind, index, prefix.length);
    const result = wasm.oo_result();
    if (!Number.isInteger(length) || length <= 0 || length > 2 * 1024 * 1024 ||
        !Number.isInteger(result) || result <= 0) throw Error();
    // Memory can grow during oo_read, so obtain a fresh view.
    const bytes = new Uint8Array(wasm.memory.buffer, result, length);
    const reply = JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(bytes));
    if (Object.hasOwn(reply,"media")) {
      const paged = kind === 1 && Array.isArray(reply.pages);
      const slides = kind === 3 && Array.isArray(reply.items) &&
        reply.media.every(image => image.mime === "image/png");
      if (reply.kind !== kind || !(paged || slides)) throw Error();
      await decodeMedia(reply.media, bitmaps);
      reply.media = bitmaps;
    }
    self.postMessage(reply, bitmaps);
  } catch {
    for (const bitmap of bitmaps) bitmap.close();
    self.postMessage({error:"broken"});
  }
};
