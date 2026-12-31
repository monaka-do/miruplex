// Isolated synthetic PPTX page only. No regular entry imports this module.
// One module instance is the issuer and ledger for all Readers on this page.
import { budget, partialNotice, reportNotice, display, failure, font, japanese, mib, prepareSection,
    requireValid, sectionInputLimit, sourceHash, template, validReceipt, visibleNotice,
    type Presentation } from "./view.js";
import { validKey, type Command, type Key, type Mode } from "./s1-protocol.js";
import type { Receipt } from "./worker.js";

const documentBytes = 72 * mib;
const face = display + template;
const requestBytes = 15 * mib + face;
const maxId = Number.MAX_SAFE_INTEGER;
let generation = 0;
let owner: S1Reader | undefined;
let peak = 0;
const hosts = new WeakSet<HTMLElement>();

type Pending = { position: number; resolve: (status: string) => void };
type Job = Pending & { strictRead?: boolean; cancelled: boolean; deadline: number; timer: number };
type Phase = "idle" | "opening" | "ready" | "rendering" | "closing" | "quarantined";
type Reply = {
    op: string; key: Key; source: string; digest: string;
    capacity: number; releases: number; reads: number; builds: number; receipt: Receipt;
};
type Exchange = { command: Command["op"]; resolve: (r: Reply) => void; reject: () => void };

function validPosition(position: number) {
    return Number.isSafeInteger(position) && position > 0 && position <= 0xffffffff;
}

export class S1Reader {
    readonly #host: HTMLElement;
    #phase: Phase = "idle";
    #worker?: Worker;
    #exchange?: Exchange;
    #key?: Key;
    #documentId?: number;
    #digest?: string;
    #active?: Job;
    #next?: Pending;
    #closing?: Promise<void>;
    #closed?: () => void;
    #closeTimer?: number;
    #face?: { svg: SVGSVGElement; notice?: HTMLDivElement; source: string;
        key: Key; load: Receipt["load"]; compatibility: Presentation["compatibility"]; outcome: Presentation["outcome"] };
    #history = 0;
    #last?: { generation: number; id: number; status: string; load: Receipt["load"] };
    #capacity = 0;
    #held = 0;
    #disposed = false;
    #stats = { starts: 0, opens: 0, reads: 0, builds: 0, requests: 0, deliveries: 0,
        releases: 0, commits: 0, terminals: 0, closes: 0, reserves: 0, refunds: 0 };

    constructor(host: HTMLElement) {
        if (hosts.has(host) || host.childNodes.length || !host.isConnected ||
            host.ownerDocument !== document) throw new Error("isolated host required");
        hosts.add(host);
        this.#host = host;
    }

    snapshot() {
        const shown = this.#face;
        return { ...this.#stats, last: this.#last && { ...this.#last }, phase: this.#phase, generation: this.#key?.generation,
            request: this.#key?.id, documentId: this.#documentId, mode: this.#key?.mode,
            position: shown?.key.position, committed: shown?.key.id, history: this.#history,
            compatibility: structuredClone(shown?.compatibility), display: structuredClone(shown?.outcome),
            // Only a committed face owns its load. Preserve the diagnostic for
            // a page refusal before the first commit, until the session closes.
            load: shown?.load ?? (this.#key ? this.#last?.load : undefined) ?? "none",
            lastWasmBytes: this.#capacity, reserved: this.#held, budget, peak,
            queue: Number(!!this.#next), live: Number(!!this.#active) };
    }

    #reserve(bytes: number) {
        if (owner !== this || this.#held + bytes > budget) return false;
        this.#held += bytes;
        this.#stats.reserves++;
        peak = Math.max(peak, this.#held);
        return true;
    }

    #refund(bytes: number) {
        requireValid(owner === this && bytes > 0 && this.#held >= bytes);
        this.#held -= bytes;
        this.#stats.refunds++;
    }

    async open(input: Uint8Array, documentId: number, position: number, mode: Mode): Promise<string> {
        if (this.#disposed) return "cancelled";
        // Switch via await close(); open(...). Never queue a caller's new
        // buffer while the previous generation is still being recovered.
        if (owner) {
            if (owner === this) void this.#stop();
            return "viewer:busy";
        }
        if (generation === maxId) return "viewer:busy";
        if (!Number.isSafeInteger(documentId) || documentId < 0 || !validPosition(position) ||
            (mode !== "compatible" && mode !== "display") || !this.#host.isConnected ||
            this.#host.ownerDocument !== document) return "viewer:invalid";
        if (!(input instanceof Uint8Array) || !input.byteLength) return "package:invalid";
        if (input.byteLength > sectionInputLimit) return "package:limit";
        const copies = 3 * Math.max(mib, input.byteLength);
        owner = this;
        if (!this.#reserve(documentBytes + copies + requestBytes)) {
            owner = undefined;
            return "viewer:busy";
        }
        this.#key = { generation: ++generation, mode, position, fragment: 1, id: 0 };
        this.#documentId = documentId;
        this.#last = undefined;
        this.#phase = "opening";
        this.#stats.opens++;
        return new Promise(resolve => {
            const job = this.#begin({ position, resolve });
            let fixed: ArrayBuffer;
            try {
                fixed = new Uint8Array(input).buffer;
                const w = this.#worker = new Worker(new URL("./s1-worker.js", import.meta.url), { type: "module" });
                this.#stats.starts++;
                w.onmessage = event => { if (w === this.#worker) this.#receive(event.data); };
                w.onerror = w.onmessageerror = () => {
                    if (w === this.#worker) this.#isolate("worker:failed");
                };
            } catch {
                this.#isolate("viewer:failed");
                return;
            }
            void this.#build(job, fixed, copies);
        });
    }

    #begin(p: Pending) {
        const job: Job = { ...p, cancelled: false, deadline: performance.now() + 30000,
            timer: window.setTimeout(() => {
                if (this.#active === job) this.#isolate("worker:timeout");
            }, 30000) };
        this.#active = job;
        return job;
    }

    #send(command: Command): Promise<Reply> {
        requireValid(!this.#exchange && !!this.#worker);
        return new Promise((resolve, reject) => {
            this.#exchange = { command: command.op, resolve, reject };
            this.#worker!.postMessage(command, command.op === "open" ? [command.input] : []);
        });
    }

    #receive(data: Reply) {
        const key = this.#key!;
        const pending = this.#exchange;
        if (!data || !validKey(data.key)) return this.#isolate("worker:failed");
        const k = data.key;
        if (k.generation < key.generation || (k.generation === key.generation && k.id < key.id)) return;
        if (k.generation !== key.generation || k.id !== key.id || k.position !== key.position ||
            k.mode !== key.mode || k.fragment !== key.fragment) return this.#isolate("worker:invalid");
        // The close acknowledgement uses the last key but a distinct operation.
        const duplicate = k.id === 0 ? data.op === "opened" || data.op === "unavailable" : data.op === "page";
        if (duplicate && (!pending || pending.command === "close")) return;
        if (!pending || (pending.command === "close" ? data.op !== "closed" :
            pending.command === "open" ? data.op !== "opened" && data.op !== "unavailable" :
            data.op !== "page")) return this.#isolate("worker:invalid");
        this.#exchange = undefined;
        pending.resolve(data);
    }

    async #build(job: Job, input: ArrayBuffer, copies: number) {
        try {
            const hash = sourceHash(input);
            const response = this.#send({ op: "open", key: this.#key!, input });
            const [digest, r] = await Promise.all([hash, response]);
            if (!this.#live(job)) return;
            if (r.op === "unavailable") {
                requireValid(Object.keys(r).length === 3 && typeof r.source === "string" && /^worker:(failed|limit|invalid)$/.test(r.source));
                return this.#end(job, r.source, true);
            }
            requireValid(Object.keys(r).length === 8 && r.digest === digest &&
                r.reads === 1 && r.builds === Number(!r.source) &&
                Number.isSafeInteger(r.capacity) && r.capacity > 0 && r.capacity <= 64*mib &&
                typeof r.source === "string" && r.releases === Number(!!r.source));
            this.#stats.reads += r.reads;
            this.#stats.releases += r.releases;
            if (!job.cancelled) this.#capacity = r.capacity;
            this.#refund(copies);
            if (r.source) {
                requireValid(failure.test(r.source) && !r.source.startsWith("worker:"));
                return this.#end(job, r.source, true);
            }
            this.#stats.builds += r.builds;
            this.#digest = digest;
            if (job.cancelled) return this.#end(job, "cancelled", true);
            this.#issue(job);
        } catch { this.#isolate("worker:failed", job); }
    }

    page(position: number): Promise<string> {
        if (owner !== this || this.#key?.mode !== "compatible" ||
            (this.#phase !== "ready" && this.#phase !== "rendering") ||
            this.#key.id === maxId || this.#held + (this.#active ? 0 : requestBytes) > budget)
            return Promise.resolve("viewer:busy");
        if (!validPosition(position)) return Promise.resolve("viewer:invalid");
        return new Promise(resolve => {
            const pending = { position, resolve };
            if (this.#active) {
                this.#active.cancelled = true;
                this.#next?.resolve("cancelled");
                this.#next = pending;
            } else this.#start(pending);
        });
    }

    #start(p: Pending) {
        if (this.#key!.id === maxId || !this.#reserve(requestBytes)) return p.resolve("viewer:busy");
        this.#issue(this.#begin(p));
    }

    #issue(job: Job) {
        const key = this.#key!;
        requireValid(key.id < maxId && this.#held <= budget);
        this.#key = { ...key, id: key.id + 1, position: job.position };
        this.#phase = "rendering";
        this.#stats.requests++;
        void this.#render(job, this.#key);
    }

    #live(job: Job) {
        if (job !== this.#active) return false;
        if (performance.now() >= job.deadline) {
            this.#isolate("worker:timeout", job);
            return false;
        }
        return true;
    }

    async #render(job: Job, key: Key) {
        try {
            const r = await this.#send({ op: "render", key });
            if (!this.#live(job)) return;
            requireValid(Object.keys(r).length === 7 && r.digest === this.#digest &&
                r.reads === 1 && r.builds === 1 &&
                !!r.receipt && !Array.isArray(r.receipt) && !Object.hasOwn(r.receipt, "source"));
            const data = { ...r.receipt, source: r.source };
            requireValid(validReceipt(data, key.generation, key.mode) && data.capacity > 0 &&
                data.load !== "none" && data.load !== "trial" &&
                (data.load !== "compatible" || data.sourceSha256 === this.#digest));
            this.#stats.deliveries++;
            this.#stats.releases++;
            if (!job.cancelled) this.#capacity = data.capacity;
            // Strict parsing survives a later drawing refusal. Compatibility
            // remains provisional until both the face and notice are committed.
            job.strictRead = data.load === "strict";
            if (failure.test(data.source)) {
                requireValid(!data.source.startsWith("worker:"));
                return this.#end(job, data.source, key.mode === "display");
            }
            requireValid(data.load === "strict" || data.load === "compatible");
            const t: Presentation = { mode: key.mode, position: key.position, fragment: key.fragment };
            requireValid(prepareSection(t, data) === "pptx");
            // A display-mode switch control only observes the first request.
            // It cannot serve subsequent page requests or fall back to S0.
            if (job.cancelled) return this.#end(job, "cancelled");
            const fonts = t.fonts ?? [font];
            try {
                const loaded = await Promise.allSettled(fonts.map(f => document.fonts.load(f)));
                if (!this.#live(job)) return;
                requireValid(loaded.every(x => x.status === "fulfilled"));
                for (const label of t.labels ?? []) {
                    await document.fonts.load("bold " + label.px + "px " + japanese, label.text);
                    if (!this.#live(job)) return;
                }
                await document.fonts.ready;
                if (!this.#live(job)) return;
                requireValid(fonts.every(f => document.fonts.check(f)));
            } catch { return this.#end(job, "viewer:font"); }
            if (job.cancelled) return this.#end(job, "cancelled");
            const drawn = t.draw!();
            requireValid(drawn.fragments === 1);
            t.outcome = drawn.outcome;
            const partial = partialNotice(t);
            const notice = t.compatibility ? reportNotice(t, partial) : partial;
            if (!this.#live(job)) return;
            if (!this.#host.isConnected || this.#host.ownerDocument !== document)
                return this.#end(job, "cancelled", true);
            const old = this.#face;
            try {
                if (notice && t.compatibility) {
                    this.#host.prepend(notice);
                    visibleNotice(notice);
                }
                if (notice) this.#host.replaceChildren(notice, drawn.svg);
                else this.#host.replaceChildren(drawn.svg);
                if (notice) visibleNotice(notice, drawn.svg);
            } catch {
                if (old?.notice) this.#host.replaceChildren(old.notice, old.svg);
                else if (old) this.#host.replaceChildren(old.svg);
                else this.#host.replaceChildren();
                return this.#end(job, "viewer:invalid");
            }
            if (!this.#live(job)) return;
            this.#face = { key, load: data.load, svg: drawn.svg, notice, source: data.source,
                compatibility: t.compatibility, outcome: t.outcome };
            this.#history++;
            this.#stats.commits++;
            this.#end(job, "ok", false, !old);
        } catch { this.#isolate("worker:invalid", job); }
    }

    #end(job: Job, status: string, close = false, firstFace = false) {
        if (!this.#live(job)) return;
        window.clearTimeout(job.timer);
        this.#active = undefined;
        this.#stats.terminals++;
        const result = job.cancelled ? "cancelled" : status;
        this.#last = { generation: this.#key!.generation, id: this.#key!.id, status: result,
            load: result === "cancelled" ? "none" : result === "ok" ? this.#face!.load :
                job.strictRead ? "strict" : "rejected" };
        if (close || this.#phase === "closing") {
            // Keep all outstanding charges through the close acknowledgement.
            const alreadyClosing = this.#phase === "closing";
            const done = this.#stop();
            if (alreadyClosing) void this.#drain();
            void done.then(() => job.resolve(this.#phase === "quarantined" ? "worker:failed" : result));
            return;
        }
        job.resolve(result);
        this.#refund(requestBytes - (firstFace ? face : 0));
        this.#phase = "ready";
        const next = this.#next;
        this.#next = undefined;
        if (next) this.#start(next);
    }

    cancel() {
        this.#next?.resolve("cancelled");
        this.#next = undefined;
        if (this.#phase === "opening") void this.#stop();
        else if (this.#active) this.#active.cancelled = true;
    }

    close() {
        return this.#stop();
    }

    async destroy() {
        this.#disposed = true;
        await this.close();
        if (this.#phase === "idle") hosts.delete(this.#host);
    }

    #clear() {
        this.#next?.resolve("cancelled");
        this.#next = undefined;
        const selection = this.#host.ownerDocument.getSelection();
        if (selection?.containsNode(this.#host, true)) selection.removeAllRanges();
        this.#host.replaceChildren();
        this.#face = undefined;
        this.#history = 0;
        this.#documentId = undefined;
        this.#capacity = 0;
    }

    #stop(): Promise<void> {
        if (this.#phase === "idle" || this.#phase === "quarantined") return Promise.resolve();
        if (this.#closing) return this.#closing;
        this.#phase = "closing";
        if (this.#active) this.#active.cancelled = true;
        const done = this.#closing = new Promise<void>(resolve => { this.#closed = resolve; });
        try { this.#clear(); }
        catch { this.#isolate("viewer:failed"); return done; }
        if (!this.#active) void this.#drain();
        return done;
    }

    async #drain() {
        const deadline = performance.now() + 30000;
        this.#closeTimer = window.setTimeout(() => this.#isolate("worker:timeout"), 30000);
        try {
            const ack = await this.#send({ op: "close", key: this.#key! });
            requireValid(Object.keys(ack).length === 2 && performance.now() < deadline);
            this.#detach();
            this.#refund(this.#held);
            this.#stats.closes++;
            this.#key = undefined;
            this.#phase = "idle";
            owner = undefined;
            this.#closed?.();
            this.#closed = this.#closing = undefined;
        } catch { this.#isolate("worker:failed"); }
    }

    #detach() {
        window.clearTimeout(this.#closeTimer);
        this.#worker?.terminate();
        this.#worker = undefined;
        this.#digest = undefined;
        this.#exchange?.reject();
        this.#exchange = undefined;
    }

    // No proven cleanup after a trap, broken transport, timeout or malformed
    // acknowledgement. Never lend these reservations to another generation.
    #isolate(reason: string, job?: Job) {
        if (owner !== this || this.#phase === "quarantined" || (job && job !== this.#active)) return;
        this.#phase = "quarantined";
        this.#detach();
        if (this.#active) {
            window.clearTimeout(this.#active.timer);
            this.#stats.terminals++;
            this.#last = { generation: this.#key!.generation, id: this.#key!.id, status: reason, load: "none" };
            this.#active.resolve(reason);
            this.#active = undefined;
        }
        try { this.#clear(); }
        finally { this.#closed?.(); }
    }
}
