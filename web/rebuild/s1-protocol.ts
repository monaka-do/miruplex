// Synthetic PPTX page only. No URLs, document content or WASM addresses in keys.
export type Mode = "compatible" | "display";
export interface Key {
    generation: number;
    id: number;
    mode: Mode;
    position: number;
    fragment: 1;
}
export function validKey(k: Key): boolean {
    return !!k && Number.isSafeInteger(k.generation) && k.generation > 0 &&
        Number.isSafeInteger(k.id) && k.id >= 0 &&
        (k.mode === "compatible" || k.mode === "display") &&
        Number.isSafeInteger(k.position) && k.position >= 1 && k.position <= 0xffffffff &&
        k.fragment === 1 && Object.keys(k).length === 5;
}

export type Command =
    | { op: "open"; key: Key; input: ArrayBuffer }
    | { op: "render" | "close"; key: Key };
