interface Reader extends WebAssembly.Exports {
  allocate(size:number):number;
  parse_docx():number;
  output():number;
  memory:WebAssembly.Memory;
}
const send=globalThis.postMessage as (data:unknown)=>void;
globalThis.onmessage=async ({data:file}:MessageEvent<File>)=>{
  try {
    if (!(file instanceof File) || !file.size || file.size>8*1024*1024) return send({error:"LimitExceeded"});
    const response=await fetch("./word.wasm",{redirect:"error",mode:"same-origin",credentials:"same-origin",referrerPolicy:"no-referrer"});
    if (!response.ok) throw Error();
    const {instance}=await WebAssembly.instantiate(await response.arrayBuffer());
    const api=instance.exports as Reader;
    const ptr=api.allocate(file.size);
    if (!ptr) throw Error();
    new Uint8Array(api.memory.buffer,ptr,file.size).set(new Uint8Array(await file.arrayBuffer()));
    const size=api.parse_docx();
    if (!size) throw Error();
    if (size>4*1024*1024) return send({error:"LimitExceeded"});
    const bytes=new Uint8Array(api.memory.buffer,api.output(),size);
    send(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes)));
  } catch {
    send({error:"InvalidDocument"});
  }
};
export {};
