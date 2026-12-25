// Appended only to the offline test site's compiled view ES module.
// Charge the live Reader ledger synchronously before any async work.
function coupledPool() {
    const images = new ImagePool(budget,32*mib,0);
    const sizes = new Map();
    return {
        get used() { return images.used; },
        acquire(n) {
            if (!Number.isSafeInteger(n) || n <= 0 || n > budget-managed) return null;
            const token = images.acquire(n);
            if (token !== null) {
                sizes.set(token,n);
                adjust(n);
            }
            return token;
        },
        release(token) {
            if (!images.release(token)) return false;
            adjust(-sizes.get(token));
            sizes.delete(token);
            return true;
        }
    };
}

const imageAccount = coupledPool();

export async function exerciseReader({data,damaged,scene,hash,chart}) {
    const expect = (v,what)=>{ if(!v) throw Error(what); };
    const bytes = b64 => Uint8Array.from(atob(b64),c=>c.charCodeAt(0));
    const source = bytes(data), broken = bytes(damaged);
    const make = () => new Reader(document.body.appendChild(document.createElement("div")));
    const reader = make(), host = document.body.lastChild;
    const pool = imageAccount;
    const snap = () => reader.snapshot();
    const open = (id,pos=2,input=source) => reader.openCompatible(input,id,pos);
    // Observe the real unmodified Wasm worker. Only the fixed picture control
    // can enter this secondary compositor, and only after Reader success.
    const Actual = window.Worker;
    let payload = null;
    window.Worker = class extends Actual {
        constructor(...args) {
            super(...args);
            this.addEventListener("message",({data})=>{
                if (data.pixels?.length===1) payload=data.pixels[0];
            });
        }
    };
    try {
        const status = await open(1);
        expect(status==="ok","control "+status);
        expect(snap().reserved===34*mib && payload?.length===144*144*4,"worker output");
        const image = scene.layers[1];
        expect(await sourceHash(payload.buffer)===image.sha,"worker pixels");
        const old = host.innerHTML;
        const previous = () => expect(old && old===host.innerHTML && snap().history===1 &&
            snap().position===2 && snap().reserved===34*mib,"old screen");
        // The fixture transport uses the bounded 144x144 plane only.
        let encoded="";
        for(let i=0;i<payload.length;i+=4096)
            encoded+=String.fromCharCode(...payload.subarray(i,i+4096));
        image.rgba=btoa(encoded);
        payload=null;
        const render = async (fault) => trialDraw(pool,scene,fault);
        const result = await render();
        expect(result.reason==="ok" && result.hash===hash,"mixed pixels");
        for(const fault of ["corrupt","late","throw"]) {
            const failed=await render(fault);
            expect(!failed.hash && failed.reason===({corrupt:"invalid",late:"late",throw:"exception"})[fault],fault);
            previous();
        }
        const bad = await open(1,2,broken);
        expect(bad!=="ok" && bad!=="cancelled" && !payload,"broken part");
        previous();

        // Substitute a controlled test worker only for these fault cases.
        // Leave the production Reader watchdog at 30 seconds.
        const observer=window.Worker;
        const faults=[];
        for (const [code,want] of [
            ["self.onmessage=()=>{throw new WebAssembly.RuntimeError('test trap')}", "worker:failed"],
            ["self.onmessage=()=>{}", "worker:timeout"]
        ]) {
            const url=URL.createObjectURL(new Blob([code],{type:"text/javascript"}));
            window.Worker=class extends Actual { constructor(){super(url,{type:"module"});} };
            const token=pool.acquire(4*mib);
            const releases=snap().releases;
            try {
                const started=open(1,1);
                expect(snap().reserved===160*mib,"fault admission");
                const outcome=await started;
                expect(outcome===want && snap().releases===releases+1 && snap().reserved===38*mib,
                    "fault cleanup "+outcome);
                faults.push(outcome);
            } finally {
                window.Worker=observer;
                URL.revokeObjectURL(url);
                expect(pool.release(token),"fault balance");
            }
            previous();
        }

        // Old 34 + active 122 + 6 waiting inputs of 16 = 252 MiB.
        const large = new Uint8Array(16*mib);
        const queued = Array.from({length:6},make);
        const requests = () => queued.map((q,i)=>q.openDisplay(large,i+1,1));
        for(const first of [false,true]) {
            const releases = snap().releases;
            const active=open(1,1);
            expect(snap().reserved===156*mib,"active");
            const token=first ? pool.acquire(32*mib) : null;
            const pending=requests();
            expect(snap().queue===(first?4:6) && snap().reserved===252*mib,"queue");
            expect(pool.acquire(first?1:4*mib+1)===null,"overrun");
            const lease=first?token:pool.acquire(4*mib);
            const held=first?252:256;
            expect(lease && snap().reserved===held*mib,"boundary");
            reader.cancel();
            expect(snap().reserved===held*mib && snap().live===1,"early refund");
            queued.forEach(q=>q.cancel());
            expect(pool.release(lease) && !pool.release(lease),"lease");
            const statuses=await Promise.all(pending);
            expect(statuses.every((s,i)=>s===(first && i>=4?"viewer:busy":"cancelled")),"queued");
            expect(await active==="cancelled" && snap().releases===releases+1,"terminal");
            previous();
        }
        // A real chart page must still commit after both cancellation orders.
        expect(await open(1,1)==="ok" && snap().history===2 && snap().position===1 &&
               host.innerHTML!==old && snap().reserved===34*mib,"chart retry");
        const bars = [...host.querySelectorAll("g[data-chart] > rect")]
            .filter(r=>Number(r.getAttribute("width"))>10)
            .map(r=>({kind:"rect", x:Math.round(r.x.baseVal.value),y:Math.round(r.y.baseVal.value),
                w:Math.round(r.width.baseVal.value),h:Math.round(r.height.baseVal.value),
                color:r.getAttribute("fill").toUpperCase()}));
        expect(JSON.stringify(bars)===JSON.stringify(chart.bars),"bar geometry "+bars.length);
        const layers=[chart.background,...bars];
        const compose=() => trialDraw(pool,{width:960,height:540,layers});
        const mixed=await compose();
        expect(mixed.reason==="ok" && mixed.hash===chart.expected,"masked background");
        // Opaque occlusion makes reversal invisible in the masked area.
        // Add a visible foreground control to catch incorrect ordering.
        layers.push({kind:"rect",x:0,y:0,w:24,h:24,color:"#227799"});
        const front=await compose();
        layers.reverse();
        const back=await compose();
        expect(front.reason==="ok" && back.reason==="ok" && front.hash!==back.hash,"z order");
        const generation=snap().generation;
        const inFlight=compose().then(result=>snap().generation===generation ?
            result : {reason:"stale",hash:null});
        const charge=pool.used;
        expect(charge===mixed.peak && charge>0,"pending image");
        const next=open(2);
        expect(snap().reserved===122*mib+charge && pool.used===charge,"live coexistence");
        expect(!host.childNodes.length && snap().history===0,"switch clear");
        reader.clear();
        expect(await next==="cancelled" && !host.childNodes.length && snap().history===0,"late");
        const discarded=await inFlight;
        expect(discarded.reason==="stale" && !discarded.hash && !host.childNodes.length &&
            snap().history===0,"obsolete draw");
        expect(!snap().reserved && pool.used===0 && snap().peak===budget,"final ledger");
        return {bad,faults,bars:bars.length,peak:snap().peak,remaining:snap().reserved,history:snap().history};
    } finally {
        window.Worker=Actual;
        reader.destroy();
    }
}
