import {verified} from './delivery-h02.js';
// L5 合成試作専用。Worker インスタンスを要求間で再利用しない。
import { sectionInputLimit } from "./view-h02.js";
const inputLimit = 1 << 20;
const outputLimit = 1 << 20;
const memoryLimit = 64 << 20;
const stop = new AbortController();
self.addEventListener('message', e => {
    if (e.data==='cancel-fetch') stop.abort();
});
function region(engine, ptr, size) {
    // memory.grow 前の buffer は使わない。最大ページ数はビルド時にも固定。
    const buffer = engine.memory.buffer;
    if (buffer.byteLength > memoryLimit || !Number.isSafeInteger(ptr) ||
        ptr <= 0 || ptr > buffer.byteLength - size) {
        throw new Error("invalid region");
    }
    return new Uint8Array(buffer, ptr, size);
}
const stages = new Set(["package", "xml", "structure", "meaning", "layout", "drawing"]);
const reasons = new Set(["invalid", "unsupported", "unsupported-cmyk-jpeg", "unsupported-png16", "forbidden", "limit", "suppressed", "invalid-reference"]);
function diagnostic(source) {
    // bridge の出力に限定。キーの別表記や重複を JSON.parse より先に拒否。
    if (source.length > 1024 || /[^a-z0-9":{}, \-]/.test(source))
        return "worker:invalid";
    const keys = new Set();
    for (const match of source.matchAll(/"([a-z0-9-]*)" *:/g)) {
        if (keys.has(match[1]))
            return "worker:invalid";
        keys.add(match[1]);
    }
    const result = JSON.parse(source);
    let failure;
    for (const [stage, reason] of Object.entries(result)) {
        if (stage === "diagnostic") {
            const d = result.diagnostic;
            if (!d || Object.keys(d).length !== 3 || d.retryable !== false ||
                !Number.isSafeInteger(d.part) || d.part < 0 ||
                !Number.isSafeInteger(d.byte) || d.byte < 0)
                return "worker:invalid";
            continue;
        }
        if (!stages.has(stage))
            return "worker:invalid";
        if (reason === "ok")
            continue;
        if (failure || typeof reason !== "string" || !reasons.has(reason))
            return "worker:invalid";
        failure = stage + ":" + reason;
    }
    return failure ?? "worker:invalid";
}
// 新規の URL は作らず、検査済み RGB/RGBA PNG のみを Worker 内で復号する。
async function decode({ bytes, width, height, alpha }) {
    const blob = new Blob([bytes], { type: "image/png" });
    const bitmap = await createImageBitmap(blob, { colorSpaceConversion: "none" });
    let canvas;
    try {
        if (bitmap.width !== width || bitmap.height !== height)
            throw new Error("image size");
        // 16 行ずつ転写。RGBA 作業面と読戻しはそれぞれ最大 256 KiB。
        canvas = new OffscreenCanvas(width, Math.min(height, 16));
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx)
            throw new Error("canvas");
        const rgb = new Uint8Array((alpha ? 4 : 3) * width * height);
        let j = 0;
        for (let y = 0; y < height; y += 16) {
            const rows = Math.min(16, height - y);
            if (alpha)
                ctx.clearRect(0, 0, width, rows);
            ctx.drawImage(bitmap, 0, y, width, rows, 0, 0, width, rows);
            const rgba = ctx.getImageData(0, 0, width, rows).data;
            if (rgba.length !== width * rows * 4)
                throw new Error("image length");
            for (let i = 0; i < rgba.length; i += 4) {
                if (!alpha && rgba[i + 3] !== 255)
                    throw new Error("image alpha");
                rgb[j++] = rgba[i];
                rgb[j++] = rgba[i + 1];
                rgb[j++] = rgba[i + 2];
                if (alpha)
                    rgb[j++] = rgba[i + 3];
            }
        }
        return rgb;
    }
    finally {
        bitmap.close();
        if (canvas)
            canvas.width = 0;
    }
}
async function render(input, receipt, position, mode) {
    if (!(input instanceof ArrayBuffer) || !input.byteLength)
        return "package:invalid";
    if (input.byteLength > (position === undefined ? inputLimit : sectionInputLimit))
        return "package:limit";
    const bytes = await verified(stop.signal);
    if (typeof bytes === 'number') {
        if (receipt) receipt.detail=[bytes,0,0,0];
        return [42,43,48].includes(bytes) ? "worker:limit" :
            [45,49,50].includes(bytes) ? "worker:invalid" : "worker:failed";
    }
    stop.signal.throwIfAborted();
    let instance;
    try { ({instance}=await WebAssembly.instantiate(bytes, {})); }
    catch {
        if (receipt) receipt.detail=[51,0,0,0];
        return "worker:failed";
    }
    stop.signal.throwIfAborted();
    const engine = instance.exports;
    const ptr = position === undefined ? engine.mp_input(input.byteLength) : engine.mp_section_input(input.byteLength);
    region(engine, ptr, input.byteLength).set(new Uint8Array(input));
    // 呼出前に経路を決める。新入口の失敗時にも旧 ABI に移らない。
    const length = position !== undefined ?
        (mode === "compatible" ? engine.mp_compatible(position) :
            mode === "display" ? engine.mp_display(position) :
                mode === "trial" ? engine.mp_trial(position) : engine.mp_section(position)) :
        receipt ? engine.mp_document() : engine.mp_render();
    let adjusted = false;
    if (receipt) {
        receipt.capacity = engine.memory.buffer.byteLength;
        const state = engine.mp_loaded();
        adjusted = (mode === "trial" && state === 2) || (mode === "compatible" && state === 3);
        if (state !== 0 && state !== 1 && !adjusted)
            return "worker:invalid";
        // 変更を伴う試験では表示応答を検査し終えるまで成功にしない。
        receipt.load = state === 1 ? "strict" : "rejected";
    }
    if (!Number.isSafeInteger(length) || length <= 0)
        return "worker:failed";
    if (length > outputLimit)
        {receipt.detail=[20,length,outputLimit,0];return "drawing:limit";}
    const output = region(engine, engine.mp_output(), length);
    const source = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(output);
    if (position !== undefined) {
        const { validateSection, imagePaths, sourceHash } = await import("./view-h02.js");
        const images = [];
        try {
            const section = validateSection(source, position, images, mode === "trial" && adjusted, mode === "display", mode === "compatible" && adjusted);
            if (mode === "compatible" && section.kind !== "pptx")
                return "worker:invalid";
            if (adjusted !== !!(section.trial || section.compatibility))
                return "worker:invalid";
        }
        catch {
            try {
                const status = diagnostic(source);
                if (status!=="worker:invalid") receipt.detail = [0,1,2,3].map(i=>engine.mp_reason(i)>>>0);
                return status;
            }
            catch {
                return "worker:invalid";
            }
        }
        if (!receipt || (!adjusted && receipt.load !== "strict"))
            return "worker:invalid";
        // WASM には原本を一度だけ渡す。指紋は WASM メモリから取り直さない。
        const digest = adjusted ? await sourceHash(input) : undefined;
        if (images.length) {
            const pixels = [];
            try {
                for (const image of images)
                    pixels.push(await decode(image));
                imagePaths(images, pixels);
            }
            catch (error) {
                if(error instanceof RangeError && error.budget) receipt.detail=error.budget;
                return error instanceof RangeError ? "drawing:limit" : "drawing:invalid";
            }
            receipt.pixels = pixels;
        }
        if (digest) {
            receipt.sourceSha256 = digest;
            receipt.load = mode === "compatible" ? "compatible" : "trial";
        }
        return source;
    }
    if (!source.startsWith("<")) return diagnostic(source);
    if (receipt) {
        if (receipt.load !== "strict")
            return "worker:invalid";
        const { validateSvg } = await import("./view-h02.js");
        try {
            validateSvg(source);
        }
        catch {
            return "worker:invalid";
        }
    }
    return source;
}
self.addEventListener("message", async (event) => {
    try {
        const data = event.data;
        if (data instanceof ArrayBuffer) {
            self.postMessage(await render(data).catch(() => "worker:failed"));
        }
        else if (data && typeof data === "object" && "mode" in data &&
            (data.mode === "document" || data.mode === "section" || data.mode === "display" || data.mode === "trial" || data.mode === "compatible") &&
            "generation" in data && typeof data.generation === "number" &&
            Number.isSafeInteger(data.generation) && data.generation > 0 && "input" in data) {
            const receipt = { generation: data.generation, load: "none", capacity: 0 };
            if (Array.isArray(data) || Object.keys(data).length !== (data.mode === "document" ? 3 : 4)) {
                self.postMessage({ ...receipt, source: "worker:invalid" });
                return;
            }
            let position;
            if (data.mode !== "document") {
                if (!("position" in data) || typeof data.position !== "number" ||
                    !Number.isSafeInteger(data.position) || data.position < 1 || data.position > 0xffffffff) {
                    self.postMessage({ ...receipt, source: "worker:invalid" });
                    return;
                }
                position = data.position;
            }
            const source = await render(data.input, receipt, position, data.mode).catch(() => "worker:failed");
            self.postMessage({ ...receipt, source }, { transfer: receipt.pixels?.map(rgb => rgb.buffer) });
        }
        else {
            self.postMessage("package:invalid");
        }
    }
    finally {
        self.close();
    }
}, { once: true });
