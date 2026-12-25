// Offline, fixed inputs only. No automatic fallback.
async ([code, encoded])=>{
    const now=()=>performance.now();
    const check=v=>{ if (!v) throw Error("cache invariant"); };
    const unpack=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
    const module=await WebAssembly.compile(unpack(code));
    const inputs={};
    for (const [p,items] of Object.entries(encoded))
        inputs[p]=Object.fromEntries(Object.entries(items).map(([k,v])=>[k,unpack(v)]));
    const begin=now();
    const w=new Worker("/a28_cache_worker.js");
    const requests=new Map();
    let serial=0,epoch=0,doc="",consumed=0,closed=0,paused;
    function fail() {
        w.terminate();
        for (const {reject} of requests.values()) reject(Error("worker failed"));
        requests.clear();
    }
    w.onerror=w.onmessageerror=fail;
    function close(b) {b.close();closed++;}
    w.onmessage=({data:r})=>{
        const q=requests.get(r.id);
        if (!q) {if (r.bitmap) close(r.bitmap);fail();return;}
        if (r.status==="paused") { paused();return; }
        requests.delete(r.id);
        q.resolve(r);
    };
    function call(op,params={}) {
        const id=++serial;
        let timer;
        return new Promise((resolve,reject)=>{
            requests.set(id,{resolve,reject});
            timer=setTimeout(fail,30000);
            w.postMessage({id,op,epoch,doc,...params});
        }).finally(()=>clearTimeout(timer));
    }
    await call("init",{module});
    const boot=now()-begin;
    function clear() {
        host.querySelectorAll("canvas").forEach(c=>c.width=c.height=0);
        host.replaceChildren();
    }
    async function reset(next,enabled=true,slots=2) {
        clear(); epoch++;doc=next;
        const r=await call("reset",{enabled,slots});
        check(!r.entries && r.held===(16<<20));
    }
    function request(p,fault="",extra={}) {
        return call("draw",{p,...inputs[p],fault,...extra});
    }
    async function display(r,frame,svg) {
        let b=r.bitmap,node;
        try {
            check(b && r.status==="ok" && b.width===960 && b.height===540);
            if (r.epoch!==epoch) return null;
            node=a28Tools.canvas();
            const ctx=node.getContext("bitmaprenderer");
            check(ctx?.transferFromImageBitmap);
            ctx.transferFromImageBitmap(b);
            consumed++; b=null;
            node.style.cssText="position:absolute;left:0;top:0;pointer-events:none";
            svg.before(node);
            const state=await call("commit",{request:r.id});
            if (r.epoch!==epoch) {node.width=0;return null;}
            check(state.held===(16<<20)+state.entries*2073600);
            host.replaceChildren(frame);
            return state;
        } finally {if(b) close(b);}
    }
    async function draw(p,fault="") {
        clear();
        const [frame,svg]=prepare(p);
        const start=now();
        if (p===0) {
            host.replaceChildren(frame);
            await tick();
            return {blank:true,total:now()-start};
        }
        const r=await request(p,fault);
        const recv=now();
        const state=await display(r,frame,svg);
        check(state);
        const ready=now();
        await tick();
        return {...r.timings,hit:r.hit,skipped:r.skipped,entries:state.entries,
            wire:performance.timeOrigin+recv-r.stamp,transferDisplay:performance.timeOrigin+ready-r.stamp,
            ready:ready-start,total:now()-start};
    }
    const pages={fixed:[1,4,1],standalone:[2,0,2]};
    window.trip=async ([name,enabled])=>{
        await reset(name,enabled);
        const rows=[];
        for(const p of pages[name]) rows.push(await draw(p));
        const [a,b,c]=rows;
        check(!a.hit && !b.hit && c.hit===enabled && !rows.some(r=>r.skipped));
        check(c.entries===(enabled?(name==="fixed"?2:1):0));
        await reset("");
        return rows;
    };
    window.cacheShot=async ([name,enabled,i])=>{
        if (i===0) await reset(name,enabled);
        return draw(pages[name][i]);
    };
    window.cacheTests=async ()=>{
        await reset("fixed");
        check(!(await draw(1)).hit);
        await call("keys");
        check((await draw(1)).hit);
        for (const field of ["png","native","screen"]) {
            const bad=inputs[1][field].slice();
            bad[0]^=1;
            clear();
            check((await request(1,"",{[field]:bad})).status==="rejected" && !host.childElementCount);
        }
        await call("damage");
        check((await request(1)).status==="rejected");
        await reset("fixed",true,1);
        check((await draw(1)).entries===1);
        check((await draw(4)).skipped && (await draw(1)).hit);
        await reset("fixed");
        const skipped=await draw(1,"register");
        check(skipped.skipped && !skipped.entries && !(await draw(1)).hit);
        await reset("fixed");
        check((await request(1,"send")).status==="rejected");
        check(!(await draw(1)).hit);
        // A second request cannot race a pending registration.
        const pause=()=>{
            let ack;
            const ready=new Promise(resolve=>{paused=resolve;});
            ack=request(1,"pause");
            return [ready,ack];
        };
        await reset("fixed");
        const [waiting,current]=pause();
        await waiting;
        check((await request(1)).status==="busy");
        await call("resume");
        check((await display(await current,...prepare(1))).entries===1);
        check((await draw(1)).hit);
        for (const next of ["fixed","standalone",""]) {
            await reset("fixed");
            const [ready,pending]=pause();
            await ready;
            await reset(next);
            check((await pending).status==="stale" && !host.childElementCount);
            if(next) check(!(await draw(next==="fixed"?1:2)).hit);
        }
        await reset("fixed");
        const old=await request(1);
        await reset("standalone");
        check(!await display(old,...prepare(1)) && !host.childElementCount);
        check((await request(1)).status==="rejected");
        await reset("");
        const {totals,held}=await call("finish");
        w.terminate();
        check(!held && !requests.size && totals.created===totals.sent+totals.closed &&
              totals.sent===consumed+closed && closed===1 && totals.closed===4);
        return {...totals,consumed,mainClosed:closed,held};
    };
    return boot;
}
