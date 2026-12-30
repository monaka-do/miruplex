// Offline synthetic transfer only. The supervising parent supplies the pinned WASM.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Worker, isMainThread, parentPort, workerData} from "node:worker_threads";

const N = 989576, BOTH = 1979152;
const contract = g => [1,g,1,431,574,431,574,1,1,1,1,N];
function preflight(d, budget) {
    const [id,g,p,w,h,x,y,f,a,c,t,len] = d;
    assert(d.length === 12 && id === 1 && (g === 1 || g === 2));
    assert(f === 1 && a === 1 && c === 1 && t === 1);
    if (p !== 1) return 4;
    if (w !== 431 || h !== 574 || x !== w || y !== h) return 3;
    if (len !== x*y*4) return len < N ? 1 : 2;
    if (len > N || len*2 > budget) return 5;
    return 0;
}
function checkBuffer(u, d) {
    assert(u instanceof Uint8Array && u.buffer instanceof ArrayBuffer);
    assert(u.byteOffset === 0 && u.byteLength === d[11] && u.buffer.byteLength === d[11]);
}

// Reserve a reusable pair before instantiation. Never allocate a replacement
// while the one transferable buffer is held by the other endpoint.
function sender() {
    let wasm, slot, pending, sent = false, reserved = 0;
    parentPort.on("message", ({op,d,budget,back}) => {
        if (op === "prepare") {
            assert(!pending && !sent);
            const code = preflight(d, budget);
            if (code) return parentPort.postMessage({code});
            if (!wasm) {
                reserved = 2*d[11];
                const mod = new WebAssembly.Module(readFileSync(workerData));
                wasm = new WebAssembly.Instance(mod, {}).exports;
                assert(preflight(d, reserved) === 0 && reserved === BOTH);
                slot = new Uint8Array(d[11]);
            }
            checkBuffer(slot, d);
            const g = d[1];
            assert(wasm.output(g) === 0 && wasm.generate(g) === N);
            const off = wasm.output(g), mem = wasm.memory.buffer;
            assert(mem instanceof ArrayBuffer && mem.byteLength <= 64*1024*1024);
            assert(off > 0 && off <= mem.byteLength-N && wasm.output(3-g) === 0);
            slot.set(new Uint8Array(mem, off, N));
            wasm.invalidate();
            assert(wasm.output(g) === 0);
            pending = d;
            return parentPort.postMessage({code:0});
        }
        assert(pending);
        if (op === "deliver") {
            assert(!sent);
            checkBuffer(slot, pending);
            parentPort.postMessage({d:pending,u:slot}, [slot.buffer]);
            assert(slot.buffer.byteLength === 0 && slot.byteLength === 0);
            sent = true;
        } else if (op === "ack") {
            assert(sent);
            parentPort.postMessage({detached:1});
        } else {
            assert(op === "release" && sent);
            checkBuffer(back, pending);
            slot = back;
            slot.fill(0);
            pending = null;
            sent = false;
            parentPort.postMessage({released:1});
        }
    });
}

// Independent row/column recurrence. Check every delivered frame, even stale ones.
function verify(u, g) {
    let i = 0;
    for (let y=0; y<574; y++) {
        let red = g === 1 ? 17 : 34, blue = 5*y+g;
        const green = (y+(g === 1 ? 23 : 46)) % 256;
        for (let x=0; x<431; x++, red++, blue+=3) {
            if (u[i++] !== red%256 || u[i++] !== green || u[i++] !== blue%256 ||
                u[i++] !== 255) throw Error("pixels");
        }
    }
    assert(i === N);
}
function accept(d, state) {
    if (state.closed) return 8;
    if (state.cancelled) return 7;
    if (state.expected !== d[1]) return 6;
    state.published++;
    return 0;
}
async function run(worker) {
    // One outstanding request. The supervisor also bounds worker hangs.
    function rpc(message, transfer=[]) {
        return new Promise(resolve => {
            worker.once("message", resolve);
            worker.postMessage(message, transfer);
        });
    }
    const rows = [];
    let received = 0;
    async function trial(id,g,expectedCode) {
        const d = contract(g);
        const state = {expected:g, published:0};
        if (id === 2) d[11]--;
        if (id === 3) d[11]++;
        if (id === 4) d[5]++;
        if (id === 5) d[2]++;
        const budget = id === 6 ? BOTH-1 : BOTH;
        let {code} = await rpc({op:"prepare",d,budget});
        if (code === 0) {
            // Hold response at producer until the receiver changes generation or closes.
            if (id === 7) state.expected = 2;
            if (id === 9) state.closed = true;
            const {d:actual,u} = await rpc({op:"deliver"});
            if (id === 8) state.cancelled = true;
            assert.deepEqual(actual, contract(g));
            checkBuffer(u,actual);
            assert((await rpc({op:"ack"})).detached === 1);
            verify(u,g);
            received++;
            code = accept(actual,state);
            const done = rpc({op:"release",back:u},[u.buffer]);
            assert(u.buffer.byteLength === 0 && (await done).released === 1);
        }
        assert(code === expectedCode && state.published === Number(expectedCode === 0));
        rows.push([id,g,code,state.published]);
    }
    await trial(0,1,0);
    await trial(1,2,0);
    for (let id=2; id<=9; id++) {
        await trial(id,1,id-1);
        await trial(id+8,2,0);
    }
    assert(rows.length === 18 && received === 13);
    return {contracts:[contract(1),contract(2)],rows,received,reserved:BOTH};
}

if (!isMainThread) {
    sender();
} else {
    let code = 1, result;
    try {
        assert(process.argv.length === 3 && typeof WebAssembly === "object");
        const worker = new Worker(new URL(import.meta.url), {workerData:process.argv[2]});
        let stopping = false;
        try {
            const failure = new Promise((_, reject) => {
                worker.once("error",reject);
                worker.once("exit",() => { if (!stopping) reject(Error("early exit")); });
            });
            result = await Promise.race([run(worker), failure]);
        } finally {
            stopping = true;
            assert(await worker.terminate() === 1);
        }
        assert(Buffer.byteLength(JSON.stringify(result)) < 4096);
        code = 0;
    } catch {
        result = {failure:1};
    }
    process.stdout.write(JSON.stringify(result)+"\n");
    process.exitCode = code;
}
