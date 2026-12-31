// Dedicated module Worker. Detach the imported single-use entry synchronously,
// before any message can be dispatched. No fallback to its WASM or listener.
import { oneShot, checkedSection, diagnostic, loadEngine, memoryLimit,
    outputLimit, region, type Receipt } from "./worker.js";
import { requireValid, sourceHash, sectionInputLimit } from "./view.js";
import { validKey, type Command, type Key } from "./s1-protocol.js";

self.removeEventListener("message", oneShot);

interface SessionABI {
    memory: WebAssembly.Memory;
    s1_input(n: number): number;
    s1_reads(): number;
    s1_builds(): number;
    s1_open(mode: number): number;
    s1_render(id: bigint, position: number, fragment: number): number;
    s1_loaded(): number;
    s1_output(): number;
    s1_release(id: bigint): number;
    s1_close(): void;
}

let engine: SessionABI | undefined;
let current: Key | undefined;
let digest = "";
let busy = false;
let terminal = false;

// Do not call back into the instance on a trap. Invalid leases are fatal.
function take(w: SessionABI, id: bigint, length: number) {
    requireValid(Number.isSafeInteger(length) && length > 0 && length <= outputLimit);
    const state = w.s1_loaded();
    const view = region(w, w.s1_output(), length);
    const source = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(view);
    requireValid(w.s1_release(id) === 1);
    requireValid(w.memory.buffer.byteLength <= memoryLimit);
    return { source, state };
}

async function open(key: Key, input: ArrayBuffer) {
    requireValid(!current && key.id === 0 && input instanceof ArrayBuffer &&
        input.byteLength > 0 && input.byteLength <= sectionInputLimit);
    current = key;
    digest = await sourceHash(input);
    const instance = await loadEngine(new URL("./s1.wasm", import.meta.url));
    if (typeof instance === "string") {
        self.postMessage({ op: "unavailable", key, source: instance });
        return;
    }
    const w = engine = instance.exports as unknown as SessionABI;
    region(w, w.s1_input(input.byteLength), input.byteLength).set(new Uint8Array(input));
    const length = w.s1_open(Number(key.mode === "compatible"));
    let source = "";
    if (length !== 0) {
        const out = take(w, 0n, length);
        requireValid(out.state === 0);
        source = diagnostic(out.source);
        requireValid(!source.startsWith("worker:"));
    }
    const capacity = w.memory.buffer.byteLength;
    requireValid(capacity > 0 && capacity <= memoryLimit);
    self.postMessage({ op: "opened", key, digest, capacity, source,
        reads: w.s1_reads(), builds: w.s1_builds(), releases: Number(!!length) });
}

async function handle(command: Command) {
    const { key, op } = command;
    requireValid(validKey(key));
    if (op === "open") return open(key, command.input);
    requireValid(!!current && current.generation === key.generation && current.mode === key.mode);
    if (op === "close") {
        engine?.s1_close();
        engine = undefined;
        digest = "";
        terminal = true;
        self.postMessage({ op: "closed", key });
        self.close();
        return;
    }
    const w = engine;
    if (!w || !current || op !== "render" || key.id !== current.id + 1) throw new Error("state");
    current = key;
    const id = BigInt(key.id);
    const { source, state } = take(w, id, w.s1_render(id, key.position, key.fragment));
    const adjusted = key.mode === "compatible" && state === 3;
    requireValid(state === 0 || state === 1 || adjusted);
    const receipt: Receipt = {
        generation: key.generation, capacity: w.memory.buffer.byteLength,
        load: state === 1 ? "strict" : "rejected",
    };
    const result = await checkedSection(source, key.position, key.mode, adjusted, digest, receipt);
    if (terminal) return;
    self.postMessage({ op: "page", key, digest, receipt, reads: w.s1_reads(),
        builds: w.s1_builds(), source: result },
        { transfer: receipt.pixels?.map(p => p.buffer) });
}

function fail() {
    terminal = true;
    engine = undefined;
    self.postMessage({ op: "fatal" });
    self.close();
}
self.addEventListener("message", (event: MessageEvent<Command>) => {
    if (terminal) return;
    if (busy) return fail();
    busy = true;
    void handle(event.data).then(() => { busy = false; }, fail);
});
