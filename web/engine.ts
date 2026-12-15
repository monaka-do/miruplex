import {ledger, limits, MiB} from "./budget.js";

// One engine per module instance. Documents retain a File handle, never an
// extra byte copy. The worker stays warm until a different document needs it.
export type Source = {file?: File, expanded?:number};
type Deck = {expanded:number, count:number, width:number, height:number, error?:string};
type Reply = {
  expanded:number, result?:number, capacity:number, error?:string, stopped?:boolean, deck?:Deck,
  requestId:number, index:number, images:ArrayBuffer[], work:number,
  slide:{error?:string, svg:string, warning:boolean, path:string, elements:number,
    relationships:number, layout?:string, master?:string, theme?:string, expanded:number}
};

class Slot {
  private tail=Promise.resolve();
  private active?:{source:Source, worker:Worker, owner:symbol, deck?:Deck};
  private failed=false;

  private enqueue<T>(fn:()=>Promise<T>):Promise<T> {
    const result=this.tail.then(fn);
    this.tail=result.then(()=>{},()=>{});
    return result;
  }
  private async receive(payload?:object):Promise<Reply> {
    const {worker,owner}=this.active!;
    if (this.failed) throw Error("EngineStopped");
    const reply=await new Promise<Reply>((resolve,reject)=>{
      worker.onmessage=({data})=>resolve(data);
      worker.onerror=worker.onmessageerror=()=>{
        this.failed=true;
        reject(Error("EngineStopped"));
      };
      if (payload) worker.postMessage(payload);
    });
    if (reply.error) throw Error(reply.error);
    if (!reply.stopped) ledger.charge(owner,reply.capacity);
    return reply;
  }
  private async stop() {
    const old=this.active;
    if (!old) return;
    try {
      if (!this.failed) await this.receive({stop:true});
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
      if ((await this.receive()).result!==42) throw Error("EngineStopped");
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
        const {deck}=await this.receive({file:source.file,grant,prior});
        if (!deck || deck.error) throw Error(deck?.error ?? "EngineStopped");
        source.expanded=deck.expanded;
        this.active.deck=deck;
      } finally { ledger.release(job); }
    }
  }
  run(source:Source, current:()=>boolean, ready:(deck?:Deck)=>void,
      index:number, requestId:number, publish:(reply:Reply,job:symbol)=>Promise<void>) {
    return this.enqueue(async()=>{
      if (!current()) return;
      try {
        await this.attach(source);
        if (!current()) return;
        ready(this.active!.deck);
        if (!source.file) return;
        const {free,image}=ledger.snapshot();
        const grant=Math.min(limits.job,free);
        if (grant<MiB) throw Error("BudgetExceeded");
        const job=ledger.reserve("job",grant);
        try {
          source.expanded=512*MiB;
          const reply=await this.receive({index,requestId,grant,imageFree:limits.image-image});
          source.expanded=reply.expanded;
          if (reply.requestId!==requestId || reply.index!==index) throw Error("EngineStopped");
          if (current()) await publish(reply,job);
        } finally { ledger.release(job); }
      } catch (err) {
        if (this.active?.source===source && (!this.active.deck || this.failed ||
            (err instanceof Error && err.message==="EngineStopped"))) await this.stop();
        throw err;
      }
    });
  }
}
export const engine=new Slot();
