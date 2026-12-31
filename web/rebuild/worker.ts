// L5 合成試作専用。Worker インスタンスを要求間で再利用しない。
import { sectionInputLimit, type Raster } from "./view.js";

const inputLimit = 1 << 20;
const outputLimit = 1 << 20;
const memoryLimit = 64 << 20;
const moduleLimit = 8 << 20;

interface Engine {
    memory: WebAssembly.Memory;
    mp_input(size: number): number;
    mp_section_input(size: number): number;
    mp_render(): number;
    mp_document(): number;
    mp_section(position: number): number;
    mp_display(position: number): number;
    mp_compatible(position: number): number;
    mp_trial(position: number): number;
    mp_loaded(): number;
    mp_output(): number;
}

export function region(engine: Pick<Engine, "memory">, ptr: number, size: number): Uint8Array {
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

function diagnostic(source: string): string {
    // bridge の出力に限定。キーの別表記や重複を JSON.parse より先に拒否。
    if (source.length > 1024 || /[^a-z0-9":{}, \-]/.test(source)) return "worker:invalid";
    const keys = new Set<string>();
    for (const match of source.matchAll(/"([a-z0-9-]*)" *:/g)) {
        if (keys.has(match[1])) return "worker:invalid";
        keys.add(match[1]);
    }
    const result = JSON.parse(source);
    let failure: string | undefined;
    for (const [stage, reason] of Object.entries(result)) {
        if (stage === "diagnostic") {
            const d = result.diagnostic;
            if (!d || Object.keys(d).length !== 3 || d.retryable !== false ||
                !Number.isSafeInteger(d.part) || d.part < 0 ||
                !Number.isSafeInteger(d.byte) || d.byte < 0) return "worker:invalid";
            continue;
        }
        if (!stages.has(stage)) return "worker:invalid";
        if (reason === "ok") continue;
        if (failure || typeof reason !== "string" || !reasons.has(reason)) return "worker:invalid";
        failure = stage + ":" + reason;
    }
    return failure ?? "worker:invalid";
}

export interface Receipt {
    generation: number;
    load: "none" | "strict" | "trial" | "compatible" | "rejected";
    sourceSha256?: string;
    capacity: number;
    pixels?: Uint8Array[];
}

// 新規の URL は作らず、検査済み RGB/RGBA PNG のみを Worker 内で復号する。
async function decode({ bytes, width, height, alpha }: Raster) {
    const blob = new Blob([bytes], { type: "image/png" });
    const bitmap = await createImageBitmap(blob, { colorSpaceConversion: "none" });
    let canvas: OffscreenCanvas | undefined;
    try {
        if (bitmap.width !== width || bitmap.height !== height) throw new Error("image size");
        // 16 行ずつ転写。RGBA 作業面と読戻しはそれぞれ最大 256 KiB。
        canvas = new OffscreenCanvas(width, Math.min(height, 16));
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx) throw new Error("canvas");
        const rgb = new Uint8Array((alpha ? 4 : 3) * width * height);
        let j = 0;
        for (let y = 0; y < height; y += 16) {
            const rows = Math.min(16, height - y);
            if (alpha) ctx.clearRect(0, 0, width, rows);
            ctx.drawImage(bitmap, 0, y, width, rows, 0, 0, width, rows);
            const rgba = ctx.getImageData(0, 0, width, rows).data;
            if (rgba.length !== width * rows * 4) throw new Error("image length");
            for (let i = 0; i < rgba.length; i += 4) {
                if (!alpha && rgba[i+3] !== 255) throw new Error("image alpha");
                rgb[j++] = rgba[i];
                rgb[j++] = rgba[i+1];
                rgb[j++] = rgba[i+2];
                if (alpha) rgb[j++] = rgba[i+3];
            }
        }
        return rgb;
    } finally {
        bitmap.close();
        if (canvas) canvas.width = 0;
    }
}

export async function loadEngine(url: URL) {
    const response = await fetch(url, {
        mode: "same-origin", credentials: "omit", redirect: "error",
    });
    if (!response.ok) return "worker:failed";
    const size = Number(response.headers.get("Content-Length"));
    if (!Number.isSafeInteger(size) || size <= 0 || size > moduleLimit ||
        response.headers.has("Content-Encoding")) return "worker:limit";
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength !== size) return "worker:invalid";
    const { instance } = await WebAssembly.instantiate(bytes, {});
    return instance;
}

async function render(input: unknown, receipt?: Receipt, position?: number, mode?: "document" | "section" | "trial" | "display" | "compatible"): Promise<string> {
    if (!(input instanceof ArrayBuffer) || !input.byteLength) return "package:invalid";
    if (input.byteLength > (position === undefined ? inputLimit : sectionInputLimit)) return "package:limit";

    const instance = await loadEngine(new URL("./wasm.wasm", import.meta.url));
    if (typeof instance === "string") return instance;
    const engine = instance.exports as unknown as Engine;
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
        if (state !== 0 && state !== 1 && !adjusted) return "worker:invalid";
        // 変更を伴う試験では表示応答を検査し終えるまで成功にしない。
        receipt.load = state === 1 ? "strict" : "rejected";
    }
    if (!Number.isSafeInteger(length) || length <= 0) return "worker:failed";
    if (length > outputLimit) return "drawing:limit";
    const output = region(engine, engine.mp_output(), length);
    const source = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(output);
    if (position !== undefined) {
        return checkedSection(source, position, mode, adjusted, input, receipt);
    }
    if (!source.startsWith("<")) return diagnostic(source);
    if (receipt) {
        if (receipt.load !== "strict") return "worker:invalid";
        const { validateSvg } = await import("./view.js");
        try { validateSvg(source); } catch { return "worker:invalid"; }
    }
    return source;
}

// One validation/decoding boundary. A session supplies the verified digest
// of its transferred input, never a second retained document buffer.
export async function checkedSection(source: string, position: number,
    mode: Parameters<typeof render>[3], adjusted: boolean,
    input: ArrayBuffer | string, receipt?: Receipt): Promise<string> {
    const { validateSection, checkImagePixels, sourceHash } = await import("./view.js");
    const images: Raster[] = [];
    try {
        const section = validateSection(source, position, images,
            mode === "trial" && adjusted, mode === "display", mode === "compatible" && adjusted);
        if ((mode === "compatible" || typeof input === "string") && section.kind !== "pptx") return "worker:invalid";
        if (adjusted !== !!(section.trial || section.compatibility)) return "worker:invalid";
    }
    catch {
        try { return diagnostic(source); } catch { return "worker:invalid"; }
    }
    if (!receipt || (!adjusted && receipt.load !== "strict")) return "worker:invalid";
    // WASM には原本を一度だけ渡す。指紋は WASM メモリから取り直さない。
    const digest = adjusted ? await (typeof input === "string" ? input : sourceHash(input)) : undefined;
    if (images.length) {
        const pixels: Uint8Array[] = [];
        try {
            for (const image of images) pixels.push(await decode(image));
            checkImagePixels(images, pixels);
        } catch (error) {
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

export { diagnostic, memoryLimit, moduleLimit, outputLimit };
export const oneShot = async (event: MessageEvent<unknown>) => {
    try {
        const data = event.data;
        if (data instanceof ArrayBuffer) {
            self.postMessage(await render(data).catch(() => "worker:failed"));
        } else if (data && typeof data === "object" && "mode" in data &&
                   (data.mode === "document" || data.mode === "section" || data.mode === "display" || data.mode === "trial" || data.mode === "compatible") &&
                   "generation" in data && typeof data.generation === "number" &&
                   Number.isSafeInteger(data.generation) && data.generation > 0 && "input" in data) {
            const receipt: Receipt = { generation: data.generation, load: "none", capacity: 0 };
            if (Array.isArray(data) || Object.keys(data).length !== (data.mode === "document" ? 3 : 4)) {
                self.postMessage({ ...receipt, source: "worker:invalid" });
                return;
            }
            let position: number | undefined;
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
        } else {
            self.postMessage("package:invalid");
        }
    } finally {
        self.close();
    }
};
self.addEventListener("message", oneShot, { once: true });
