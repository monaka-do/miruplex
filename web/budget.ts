// Standard trial limits. These cover managed bytes and estimates, not RSS.
export const MiB = 1024 ** 2;
export const limits = {engine:256*MiB, wasm:128*MiB, job:96*MiB, image:64*MiB};
export function sum(...sizes:number[]) {
  let total=0;
  for (const n of sizes) {
    if (!Number.isSafeInteger(n) || n<0 || !Number.isSafeInteger(total+=n))
      throw Error("LimitExceeded");
  }
  return total;
}

type Kind = "worker" | "job" | "shown";
type Charge = {kind:Kind, bytes:number, image:number, used:number};
export class Ledger {
  private entries = new Map<symbol, Charge>();
  private peak=0;
  constructor(readonly ceiling=limits.engine) {}
  snapshot() {
    let total=0, image=0, used=0, wasm=0;
    for (const e of this.entries.values()) {
      total=sum(total,e.bytes);
      image=sum(image,e.image);
      used=sum(used,e.used);
      if (e.kind==="worker") wasm=sum(wasm,e.used);
    }
    return {total, image, used, wasm, reserved:total-used, free:this.ceiling-total,
            peak:this.peak, owners:this.entries.size};
  }
  reserve(kind:"worker"|"job", bytes:number) {
    const key=Symbol(kind);
    const total=sum(this.snapshot().total,bytes);
    if (!bytes || total>this.ceiling || (kind==="job" && bytes>limits.job))
      throw Error("BudgetExceeded");
    this.entries.set(key,{kind,bytes,image:0,used:0});
    this.peak=Math.max(this.peak,total);
    return key;
  }
  imageRoom(key:symbol,other:number) {
    const e=this.entries.get(key);
    if (!e || e.kind!=="job") throw Error("InvalidOwner");
    return Math.min(e.bytes-sum(other),limits.image-this.snapshot().image+e.image);
  }
  charge(key:symbol, used:number, image=0) {
    const e=this.entries.get(key);
    if (!e || e.kind==="shown") throw Error("InvalidOwner");
    if (sum(used)>e.bytes || sum(image)>used ||
        sum(this.snapshot().image-e.image,image)>limits.image) throw Error("BudgetExceeded");
    e.used=used;
    e.image=image;
  }
  // Convert only the retained subset. A late release of the job cannot free the display.
  commit(job:symbol, retained:number) {
    const e=this.entries.get(job);
    if (!e || e.kind!=="job" || sum(retained)>e.used || retained<e.image)
      throw Error("InvalidOwner");
    const key=Symbol("shown");
    this.entries.delete(job);
    this.entries.set(key,{kind:"shown",bytes:retained,used:retained,image:e.image});
    return key;
  }
  release(key:symbol) { return this.entries.delete(key); }
}
export const ledger=new Ledger();

// Read the single defined memory's actual hard maximum before instantiation.
// Reject imported, unbounded, shared and memory64 layouts for this ABI.
export function checkModule(buffer:ArrayBuffer) {
  const bytes=new Uint8Array(buffer);
  let i=8;
  function uint() {
    let value=0;
    for(let shift=0;shift<=28 && i<bytes.length;shift+=7) {
      const b=bytes[i++];
      value+=(b&127)*2**shift;
      if (b<128 && value<=0xffffffff) return value;
    }
    throw Error("EngineStopped");
  }
  while(i<bytes.length) {
    const id=bytes[i++], size=uint(), end=i+size;
    if (end>bytes.length || id===2) break;
    if (id===5) {
      if (uint()!==1 || uint()!==1) break;
      const min=uint(), max=uint();
      if (i===end && min<=max && max*65536<=limits.wasm) return;
      break;
    }
    i=end;
  }
  throw Error("BudgetExceeded");
}
