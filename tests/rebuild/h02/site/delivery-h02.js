export function getWasm(signal) {
  const url = new URL('./mixzip.wasm', import.meta.url);
  url.searchParams.set('h02', crypto.getRandomValues(new Uint32Array(3)).join('-'));
  return fetch(url, {signal, cache:'no-store', mode:'same-origin', credentials:'same-origin', redirect:'error'});
}

export const expected = 2666941;
const hash = '1aa6b107044f780b796ffcede5aa46f6497b9d14e6d12928f81e9af7bbc0af99';
const limit = 8 << 20;
const block = 65536;
export function validPin() {
  return Number.isSafeInteger(expected) && expected>0 && expected+block+32<=limit &&
    /^[a-f0-9]{64}$/.test(hash);
}
export function gate(response) {
  const h=response.headers, enc=h.get('Content-Encoding'), len=h.get('Content-Length');
  if (response.status!==200 || h.has('Content-Range') ||
      h.get('Content-Type')?.toLowerCase()!=='application/wasm') return 45;
  if (enc!==null && enc.toLowerCase()!=='gzip') return 42;
  if (len!==null && (!/^[0-9]+$/.test(len) || !(Number(len)>0 && Number(len)<=limit) ||
      (enc===null && Number(len)!==expected))) return 43;
  return 0;
}
export async function verified(signal) {
  if (!validPin()) return 46;
  let response, reader, eof=false, failure=47;
  try {
    response=await getWasm(signal);
    const problem=gate(response);
    if (problem) return problem;
    if (!response.body) return 47;
    failure=48;
    reader=response.body.getReader({mode:'byob'});
    const bytes=new Uint8Array(expected);
    let scratch=new ArrayBuffer(block), used=0;
    failure=47;
    for (;;) {
      signal.throwIfAborted();
      // BYOB transfers the scratch buffer. Recover ownership from the returned view.
      const {value,done}=await reader.read(new Uint8Array(scratch));
      signal.throwIfAborted();
      if (done) {
        if (value?.byteLength || used!==expected) return 49;
        eof=true;
        break;
      }
      if (!value?.byteLength || value.buffer.byteLength!==block) return 48;
      if (value.byteLength>expected-used) return 49;
      bytes.set(value,used);
      used+=value.byteLength;
      scratch=value.buffer;
    }
    failure=46;
    const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
    signal.throwIfAborted();
    if (digest.length!==32 || !digest.every((b,i)=>b===parseInt(hash.slice(i*2,i*2+2),16))) return 50;
    return bytes;
  } catch {
    return failure;
  } finally {
    if (!eof) {
      try { await (reader ? reader.cancel() : response?.body?.cancel()); } catch { /* failed stream */ }
    }
    reader?.releaseLock();
  }
}
