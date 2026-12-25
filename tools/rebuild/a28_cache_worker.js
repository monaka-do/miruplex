// Only served by a28_cache.py with the fixed input pins and A31 pool.
const size = 960*540, bytes = size*4, now = () => performance.now();
const cache = new Map(), pool = imageEpoch(16<<20,[],true);
const work = pool.acquire(16<<20); // fixed scratch including transfer and display
if (!work) throw Error("budget");
let wasm, epoch=0, doc="", enabled=false, slots=2, busy=false, pending, resume;
const totals = {created:0,sent:0,closed:0};
function requireOK(ok) { if (!ok) throw Error("invalid"); }
const profile = Object.freeze({
    png:pins.png, crop:[0,0,1920,1080], turn:0, clip:[0,0,960,540], opacity:1,
    width:960,height:540,dpr:1,colour:"RGB8-sRGB",alpha:"binary-black",
    filter:"visible-2x2-half-up",maskVersion:"DPR2-1/v1",safety:"stream-v1",output:"bitmap-v1"
});
function key(p, changes={}) {
    return JSON.stringify({doc,epoch,...profile,native:pins['native'+p],
        screen:pins['screen'+p],...changes});
}
function forget(entry) {
    entry.data.fill(0);
    requireOK(pool.release(entry.lease));
}
function reset(msg) {
    requireOK(Number.isSafeInteger(msg.epoch) && msg.epoch>epoch &&
        ["","fixed","standalone"].includes(msg.doc) && [1,2].includes(msg.slots));
    epoch=msg.epoch; doc=msg.doc; enabled=msg.enabled===true; slots=msg.slots;
    for (const entry of cache.values()) forget(entry);
    cache.clear();
    if (pending?.entry) forget(pending.entry);
    pending=null;
    if (resume) resume();
}
async function hash(data) {
    const b=await crypto.subtle.digest("SHA-256",data);
    return Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
}
let detail, last;
function stamp(stage) {
    const end=now();
    const field=["maskBits","pngCRC","account","inflate","paeth","otherFilter","reduce","account","inflate"][stage];
    detail[field]=(detail[field] || 0)+(end-last);
    last=end;
}
async function verifiedInputs(msg) {
    const begin=detail && now();
    const {png,native,screen,p}=msg;
    for (const [data,len,pin] of [[png,93536,pins.png],[native,size,pins['native'+p]],
                                 [screen,size,pins['screen'+p]]]) {
        requireOK(data instanceof Uint8Array && data.buffer instanceof ArrayBuffer && data.byteLength===len &&
            data.buffer.byteLength===len && await hash(data)===pin);
    }
    return begin;
}
async function checked(msg, hit, begin) {
    const {png,native,screen,p}=msg;
    // Both builds check the envelope and account every row. The experimental
    // module reuses the first full decode only on a verified, committed hit.
    const hashed=detail && now();
    const input=new Uint8Array(wasm.memory.buffer,wasm.input(),93536+size);
    input.set(png); input.set(native,93536);
    const copied=detail && now();
    last=copied;
    const ptr=wasm.run(hit ? 0 : 1);
    const decoded=detail && now();
    requireOK(hit ? ptr===1 : ptr>1);
    const data=hit ? hit.data : new Uint8Array(wasm.memory.buffer,ptr,bytes);
    for (let i=0,j=0;i<size;i++,j+=4) {
        if (screen[i]) {
            if (!hit) data.fill(0,j,j+4);
            requireOK(!(data[j]|data[j+1]|data[j+2]|data[j+3]));
        } else if (!native[i]) requireOK(!(data[j]|data[j+1]|data[j+2]|data[j+3]));
        else requireOK(data[j+3]===255);
    }
    const masked=detail && now();
    requireOK(await hash(data)===pins['rgba'+p]);
    if (detail) Object.assign(detail,{inputHash:hashed-begin,copy:copied-hashed,
        wasm:decoded-copied,screen:masked-decoded,outputHash:now()-masked});
    return data;
}
function register(data, fault) {
    if (cache.size>=slots) return null;
    const lease=pool.acquire(bytes);
    if (!lease) return null;
    try {
        if (fault==="register") throw Error("injected");
        return {lease,data:data.slice()};
    } catch {
        requireOK(pool.release(lease));
        return null;
    }
}
async function paint(msg) {
    const {id,p,fault}=msg;
    const valid=()=>msg.epoch===epoch && doc && msg.doc===doc;
    if (busy || pending) return postMessage({id,status:"busy"});
    busy=true;
    let surface,bitmap,entry;
    try {
        requireOK(valid() && (doc==="fixed" ? (p===1 || p===4) : p===2));
        if (detail) detail={};
        const start=now();
        const begin=await verifiedInputs(msg);
        requireOK(valid());
        const verified=now();
        const k=key(p), hit=enabled && cache.get(k);
        const found=now();
        const data=await checked(msg,hit,begin);
        requireOK(valid());
        const safe=now();
        if (enabled && !hit) entry=register(data,fault);
        const prepared=now();
        surface=new OffscreenCanvas(960,540);
        const ctx=surface.getContext("2d");
        requireOK(ctx && surface.transferToImageBitmap);
        ctx.putImageData(new ImageData(new Uint8ClampedArray(data.buffer,data.byteOffset,bytes),960,540),0,0);
        bitmap=surface.transferToImageBitmap();
        totals.created++;
        const drawn=now();
        if (fault==="pause") await new Promise(resolve=>{
            resume=resolve;
            postMessage({id,status:"paused"});
        });
        requireOK(valid());
        pending={id,k,entry};
        const timings={detail,lookup:found-verified,verifiedLookup:found-start,safety:safe-found+verified-start,store:prepared-safe,generate:drawn-prepared};
        postMessage({id,status:"ok",epoch,bitmap,timings,hit:!!hit,
            skipped:enabled && !hit && !entry,stamp:performance.timeOrigin+now()},
            fault==="send" ? [bitmap,bitmap] : [bitmap]);
        totals.sent++;
        bitmap=entry=null;
    } catch {
        if (pending?.id===id) pending=null;
        if (entry) forget(entry);
        if (bitmap) {bitmap.close(); totals.closed++;}
        postMessage({id,status:valid()?"rejected":"stale"});
    } finally {
        if (surface) surface.width=surface.height=0;
        wasm.clear();
        resume=null;
        busy=false;
    }
}
let active;
self.onmessage=async ({data:m})=>{
    const {id}=m;
    if (m.op==="draw") {
        if (busy || pending) return postMessage({id,status:"busy"});
        active=paint(m);
        await active;
        active=null;
        return;
    }
    if (m.op==="init") {
        requireOK(!wasm);
        if (WebAssembly.Module.imports(m.module).length) detail={};
        wasm=new WebAssembly.Instance(m.module,{probe:{stamp}}).exports;
        wasm.input();
    } else if (m.op==="reset") {
        reset(m);
        // Invalidate immediately but let the old owner release in finally.
        if (active) await active;
    }
    else if (m.op==="resume") { requireOK(resume); resume(); }
    else if (m.op==="commit") {
        requireOK(m.epoch===epoch && pending?.id===m.request);
        if (pending.entry) {
            try { cache.set(pending.k,pending.entry); }
            catch { forget(pending.entry); pending=null; throw Error("registration"); }
        }
        pending=null;
    } else if (m.op==="keys") {
        const base=key(1);
        requireOK(base===key(1) && base!==key(4));
        for (const field of Object.keys(JSON.parse(base))) requireOK(base!==key(1,{[field]:null}));
        requireOK(cache.has(base) && !cache.has(key(4)));
    } else if (m.op==="damage") {
        cache.get(key(1)).data[0]^=1;
    } else if (m.op==="finish") {
        requireOK(!busy && !pending && !doc && !cache.size && pool.release(work) && !pool.used);
    } else throw Error("operation");
    postMessage({id,status:"ok",entries:cache.size,held:pool.used,totals});
};
