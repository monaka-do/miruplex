import {ledger, limits, MiB} from "./budget.js";
import type {Command, DocumentInfo, RenderReply, RenderTarget, WorkerReply} from "./protocol.js";

// One engine per module instance. Documents retain a File handle, never an
// extra byte copy. The worker stays warm until a different document needs it.
export type Source = {file?: File, expanded?:number};

// Reply envelopes include payload and accounting fields. Match every scalar
// in the requested address, including all coordinates of a future range.
export function matchesRequest<T extends Record<string,string|number>>(
    target:T, requestId:number, reply:T & {requestId:number}):boolean {
  return reply.requestId===requestId &&
    Object.keys(target).every(key=>Object.hasOwn(reply,key) && reply[key]===target[key]);
}

function checkedTarget(info:DocumentInfo, selected:RenderTarget):RenderTarget {
  if (info.kind==="presentation" && selected.kind==="slide") {
    // Snapshot only the address. A later caller mutation must not affect
    // response matching or override grant and request metadata.
    const index=selected.index;
    if (!Number.isSafeInteger(index) || index<0 || index>=info.count) throw Error("InvalidSlideIndex");
    return {kind:"slide",index};
  }
  throw Error("UnsupportedDocument");
}

class Slot {
  private tail=Promise.resolve();
  private active?:{source:Source, worker:Worker, owner:symbol, info?:DocumentInfo};
  private failed=false;

  private enqueue<T>(fn:()=>Promise<T>):Promise<T> {
    const result=this.tail.then(fn);
    this.tail=result.then(()=>{},()=>{});
    return result;
  }
  private async receive(payload?:Command) {
    const {worker,owner}=this.active!;
    if (this.failed) throw Error("EngineStopped");
    const reply=await new Promise<WorkerReply>((resolve,reject)=>{
      worker.onmessage=({data})=>resolve(data);
      worker.onerror=worker.onmessageerror=()=>{
        this.failed=true;
        reject(Error("EngineStopped"));
      };
      if (payload) worker.postMessage(payload);
    });
    if (reply.kind==="error") throw Error(reply.error);
    const expected=payload?.kind==="stop" ? "stopped" : payload?.kind ?? "ready";
    if (reply.kind!==expected) {
      // No further handshake is safe if this isn't the expected Worker.
      this.failed=true;
      throw Error("EngineStopped");
    }
    if (reply.kind!=="stopped") ledger.charge(owner,reply.capacity);
    return reply;
  }
  private async stop() {
    const old=this.active;
    if (!old) return;
    try {
      if (!this.failed) await this.receive({kind:"stop"});
    } catch {
      // A failed worker cannot acknowledge. Terminate before releasing its owner.
    } finally {
      old.worker.terminate();
      ledger.release(old.owner);
      this.active=undefined;
      this.failed=false;
    }
  }
  close(source:Source) {
    return this.enqueue(async()=>{ if (this.active?.source===source) await this.stop(); });
  }
  private async attach(source:Source) {
    if (this.active?.source===source && !this.failed) return;
    await this.stop();
    const owner=ledger.reserve("worker",limits.wasm);
    let boot:symbol|undefined;
    try {
      boot=ledger.reserve("job",8*MiB);
      const worker=new Worker(new URL("./probe.worker.js",import.meta.url),{type:"module"});
      this.active={source,worker,owner};
    } catch (err) {
      if (boot) ledger.release(boot);
      ledger.release(owner);
      throw err;
    }
    try {
      const ready=await this.receive();
      if (ready.kind!=="ready" || ready.result!==42) throw Error("EngineStopped");
    } catch (err) {
      this.failed=true;
      throw err;
    } finally { ledger.release(boot); }
    if (source.file) {
      const grant=Math.min(limits.job,ledger.snapshot().free);
      if (grant<MiB) throw Error("BudgetExceeded");
      const job=ledger.reserve("job",grant);
      try {
        const prior=source.expanded;
        // If the worker dies before reporting the consumed bytes, fail closed.
        source.expanded=512*MiB;
        const opened=await this.receive({kind:"open",file:source.file,grant,prior});
        if (opened.kind!=="open") throw Error("EngineStopped");
        if ("error" in opened.info) throw Error(opened.info.error);
        source.expanded=opened.info.expanded;
        this.active.info=opened.info;
      } finally { ledger.release(job); }
    }
  }
  run(source:Source, current:()=>boolean, ready:(info?:DocumentInfo)=>void,
      select:(info:DocumentInfo)=>RenderTarget, requestId:number, publish:(reply:RenderReply,job:symbol)=>Promise<void>) {
    return this.enqueue(async()=>{
      if (!current()) return;
      try {
        await this.attach(source);
        if (!current()) return;
        const info=this.active!.info;
        ready(info);
        if (!source.file || !current()) return;
        if (!info) throw Error("EngineStopped");
        const target=checkedTarget(info,select(info));
        const {free,image}=ledger.snapshot();
        const grant=Math.min(limits.job,free);
        if (grant<MiB) throw Error("BudgetExceeded");
        const job=ledger.reserve("job",grant);
        try {
          source.expanded=512*MiB;
          const reply=await this.receive({...target,requestId,grant,imageFree:limits.image-image});
          if (reply.kind!==target.kind || !matchesRequest(target,requestId,reply)) {
            this.failed=true;
            throw Error("EngineStopped");
          }
          source.expanded=reply.expanded;
          if (current()) await publish(reply,job);
        } finally { ledger.release(job); }
      } catch (err) {
        if (this.active?.source===source && (!this.active.info || this.failed ||
            (err instanceof Error && err.message==="EngineStopped"))) await this.stop();
        throw err;
      }
    });
  }
}
export const engine=new Slot();
