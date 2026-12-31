// L5 合成試作。drawing::render の閉じた書式だけを認める。画像・URL・参照はない。
const svgNS = "http://www.w3.org/2000/svg";
const mib = 1 << 20;
export const sectionInputLimit = 16 * mib;
const page = "0.0000 0.0000 960.0000 720.0000";
const root = '<svg xmlns="' + svgNS + '" width="960.0000" height="720.0000" viewBox="' + page + '">';
const decimal = String.raw`(-?(?:0|[1-9][0-9]{0,12})\.[0-9]{4})`;
const integer = "(0|[1-9][0-9]{0,9})";
const box = ` x="${decimal}" y="${decimal}" width="${decimal}" height="${decimal}"`;
const clipTag = new RegExp('<svg' + box + ' viewBox="\\1 \\2 \\3 \\4" overflow="hidden" data-order="' + integer + '" ', "y");
const originTag = new RegExp(
    'data-kind="(word|excel|pptx)"(?: data-row="' + integer + '" data-column="' + integer +
    '"(?: data-span="' + integer + '")?)?>', "y");
const rectTag = new RegExp('<rect' + box + ' fill="(none|#[0-9A-F]{6})"/>', "y");
const textTag = new RegExp(
    `<text x="${decimal}" y="${decimal}" font-size="16\\.0000" font-family="Liberation Sans" ` +
    'fill="(#FFFFFF|#000000)" xml:space="preserve">', "y");

function requireValid(valid: boolean): asserts valid {
    if (!valid) throw new Error("invalid svg");
}

function element<K extends "svg" | "tspan" | "text" | "rect" | "g" | "path" | "circle">(name: K, attributes: Record<string, string>) {
    const node = document.createElementNS(svgNS, name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
}

function decodeText(value: string): string {
    requireValid(value.length > 0 && !/[<>\x00-\x08\x0B-\x1F\uD800-\uDFFF\uFFFE\uFFFF]/u.test(value));
    return value.replace(/&(?:amp;|lt;|gt;|quot;|apos;|#13;)?/g, token => {
        switch (token) {
            case "&amp;": return "&";
            case "&lt;": return "<";
            case "&gt;": return ">";
            case "&quot;": return '"';
            case "&apos;": return "'";
            case "&#13;": return "\r";
            default: throw new Error("invalid escape");
        }
    });
}

function coordinate(raw: string): number {
    const value = Number(raw);
    requireValid(Math.abs(value) <= 1e12);
    return value;
}

function uint(raw: string, min = 1, max = 0xffffffff): number {
    const value = Number(raw);
    requireValid(value >= min && value <= max);
    return value;
}

function geometry(tag: RegExpExecArray) {
    const [, x, y, width, height] = tag;
    requireValid(coordinate(width) > 0 && coordinate(height) > 0);
    return { x, y, width, height };
}

function validateAxis(pos: string, size: string, start: string, extent: string, limit: number) {
    const a = coordinate(pos), b = a + Number(size);
    const c = coordinate(start), d = c + Number(extent);
    // 各値を小数4桁へ丸めた後で、ページと枠の交差を照合。
    requireValid(a >= 0 && b <= limit + 0.0002 && c < limit && d > 0 &&
        Math.abs(a - Math.max(c, 0)) <= 0.0002 && Math.abs(b - Math.min(d, limit)) <= 0.0002);
}

export function parseSvg(source: string): SVGSVGElement {
    return scanSvg(source, true)!;
}

// 生成側でも同じ閉じた書式を検査。Worker では DOM を作らない。
export function validateSvg(source: string): void {
    scanSvg(source, false);
}

function scanSvg(source: string, build: boolean) {
    const utf8 = new TextEncoder();
    requireValid(typeof source === "string" && source.length <= mib &&
        utf8.encode(source).length <= mib && source.startsWith(root));
    let offset = root.length;
    function read(tag: RegExp) {
        tag.lastIndex = offset;
        const match = tag.exec(source);
        requireValid(match !== null);
        offset = tag.lastIndex;
        return match;
    }
    function consume(literal: string) {
        requireValid(source.startsWith(literal, offset));
        offset += literal.length;
    }

    const svg = build ? element("svg", { width: "960.0000", height: "720.0000", viewBox: page }) : null;
    svg?.setAttributeNS("http://www.w3.org/2000/xmlns/", "xmlns", svgNS);
    let previous = -1, count = 0, textBytes = 0;
    while (source.startsWith("<svg ", offset)) {
        requireValid(++count <= 4096);
        const clip = read(clipTag);
        const bounds = geometry(clip);
        const order = uint(clip[5], 0);
        requireValid(order > previous);
        previous = order;
        const [, kind, row, col, span] = read(originTag);
        const item = build ? element("svg", {
            ...bounds, viewBox: clip.slice(1, 5).join(" "), overflow: "hidden",
            "data-order": clip[5], "data-kind": kind,
        }) : null;
        if (kind === "pptx") {
            requireValid(row === undefined);
        } else {
            uint(row, 1, kind === "excel" ? 1048576 : 0xffffffff);
            const column = uint(col, 1, kind === "excel" ? 16384 : 0xffffffff);
            item?.setAttribute("data-row", row);
            item?.setAttribute("data-column", col);
            if (kind === "word") {
                requireValid(column - 1 + uint(span) <= 0xffffffff);
                item?.setAttribute("data-span", span);
            } else {
                requireValid(span === undefined);
            }
        }
        const rect = read(rectTag);
        const frame = geometry(rect);
        validateAxis(bounds.x, bounds.width, frame.x, frame.width, 960);
        validateAxis(bounds.y, bounds.height, frame.y, frame.height, 720);
        item?.append(element("rect", { ...frame, fill: rect[5] }));
        if (source.startsWith("<text ", offset)) {
            const [, x, y, fill] = read(textTag);
            // layout::Request::default() の固定余白・基準線。丸め前の比較は生成側。
            const left = Number(frame.x), top = Number(frame.y), height = Number(frame.height);
            const tx = coordinate(x), baseline = coordinate(y);
            requireValid(height >= 16 && tx <= left + Number(frame.width) + 0.0002 &&
                Math.abs(tx - (left + 4)) <= 0.0002 &&
                Math.abs(baseline - (top + height / 2 + 5)) <= 0.0002);
            const end = source.indexOf("<", offset);
            requireValid(end > offset);
            const value = decodeText(source.slice(offset, end));
            textBytes += utf8.encode(value).length;
            requireValid(textBytes <= 256 * 1024);
            offset = end;
            consume("</text>");
            if (item) {
                const text = element("text", { x, y, fill, "font-size": "16.0000", "font-family": "Liberation Sans" });
                text.setAttributeNS("http://www.w3.org/XML/1998/namespace", "xml:space", "preserve");
                text.textContent = value;
                item.append(text);
            }
        }
        consume("</svg>");
        if (item) svg?.append(item);
    }
    consume("</svg>");
    requireValid(offset === source.length);
    return svg;
}

// RB-01〜06 合成用の共有予約。WASM の強制上限64、モジュール8、入力1、
// 入力が1 MiBを超える場合は超過分も予約する。転送・検査等15 MiB。別に DOM の推計32、完成テンプレート2 MiB。
// 実際のブラウザの物理メモリ使用量を制限・計測するものではない。
const budget = 256 * mib;
const display = 32 * mib;
const template = 2 * mib;
const reservation = 88 * mib + display + template;
let reserved = 0;
const font = '16px "Liberation Sans"';
const failure = /^(?:(?:package|xml|structure|meaning|layout|drawing):(?:invalid|unsupported|unsupported-cmyk-jpeg|unsupported-png16|forbidden|limit|suppressed|invalid-reference)|worker:(?:limit|invalid|failed))$/;

interface Request {
    worker?: Worker;
    timer?: number;
    svg?: SVGSVGElement;
    source?: string;
    resolve: (status: string) => void;
}

function terminate(request: Request) {
    const worker = request.worker;
    if (!worker) return;
    request.worker = undefined;
    worker.terminate();
}

// LC-01〜05。1回の open が新文書・新描画・専用 Worker と一対一。
// 要求オブジェクトの同一性が3世代と実行権を兼ねる。位置は常に第1ページ。
// R3 と過去の合成対照は別ページで実行。破棄後の旧要求の終端までも経路を混在させない。
const owners = new WeakSet<HTMLElement>();
let route: "document" | "legacy" | undefined;
function claim(host: HTMLElement, mode: "document" | "legacy") {
    if ((route && route !== mode) || owners.has(host)) throw new Error("viewer ownership");
    owners.add(host);
    route = mode;
}

export class Viewer {
    readonly #host: HTMLElement;
    #active?: Request;
    #destroyed = false;
    #history = 0;
    #shown?: SVGSVGElement;
    #template?: string;

    constructor(host: HTMLElement) {
        claim(host, "legacy");
        this.#host = host;
    }

    get historyLength(): number { return this.#history; }

    #alive(): boolean {
        return !this.#destroyed && this.#host.isConnected && this.#host.ownerDocument === document;
    }

    open(bytes: Uint8Array): Promise<string> {
        this.cancel();
        if (!this.#alive()) return Promise.resolve("cancelled");
        if (!(bytes instanceof Uint8Array) || !bytes.byteLength) return Promise.resolve("package:invalid");
        if (bytes.byteLength > mib) return Promise.resolve("package:limit");
        if (reservation > budget - reserved) return Promise.resolve("viewer:busy");
        return new Promise(resolve => {
            const request: Request = { resolve };
            reserved += reservation;
            this.#active = request;
            try {
                const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
                request.worker = worker;
                request.timer = window.setTimeout(() => {
                    this.#finish(request, request.worker ? "worker:timeout" : "viewer:timeout");
                }, 30000);
                worker.onerror = worker.onmessageerror = () => {
                    if (request.worker === worker) this.#finish(request, "worker:failed");
                };
                worker.onmessage = event => {
                    if (request.worker !== worker || request !== this.#active) return;
                    terminate(request);
                    this.#receive(request, event.data);
                };
                const copy = new Uint8Array(bytes).buffer;
                worker.postMessage(copy, [copy]);
            } catch {
                this.#finish(request, "worker:failed");
            }
        });
    }

    #receive(request: Request, source: unknown) {
        if (!this.#alive()) return this.#finish(request, "cancelled");
        if (typeof source !== "string") return this.#finish(request, "worker:invalid");
        if (failure.test(source)) return this.#finish(request, source);
        try {
            request.svg = parseSvg(source);
            request.source = source;
        } catch {
            return this.#finish(request, "viewer:invalid");
        }
        void this.#prepare(request);
    }

    async #prepare(request: Request) {
        try {
            await document.fonts.load(font);
            if (request !== this.#active) return;
            await document.fonts.ready;
            if (request !== this.#active) return;
            if (!document.fonts.check(font)) return this.#finish(request, "viewer:font");
        } catch {
            return this.#finish(request, "viewer:font");
        }
        if (request !== this.#active || !this.#alive() || !request.svg) return this.#finish(request, "cancelled");
        try {
            this.#host.replaceChildren(request.svg);
        } catch {
            return this.#finish(request, "viewer:failed");
        }
        this.#history++;
        this.#finish(request, "ok");
    }

    #finish(request: Request, status: string) {
        if (this.#active !== request) return;
        this.#active = undefined;
        window.clearTimeout(request.timer);
        terminate(request);
        // 返却の前に確定済みの枠と正常テンプレートの所有権を移す。
        let release = reservation;
        if (status === "ok") {
            if (!this.#shown) release -= display;
            this.#shown = request.svg;
        }
        if (request.source && status !== "cancelled") {
            if (!this.#template) release -= template;
            this.#template = request.source;
        }
        request.svg = undefined;
        request.source = undefined;
        reserved -= release;
        request.resolve(status);
    }

    cancel(): void {
        if (this.#active) this.#finish(this.#active, "cancelled");
    }

    destroy(): void {
        if (this.#destroyed) return;
        this.#destroyed = true;
        owners.delete(this.#host);
        this.cancel();
        if (this.#shown) {
            this.#shown.remove();
            this.#shown = undefined;
            reserved -= display;
        }
        if (this.#template) {
            this.#template = undefined;
            reserved -= template;
        }
    }
}

// P1・X1・D1。WASM からは描画命令や SVG を受け取らず、選択した1面の値だけを渡す。
interface SectionItem {
    chart?: (string | number)[];
    text: string;
    rect: [number, number, number, number];
    px: number;
    bold: boolean;
    fill: string | null;
    ink: string;
    row: number;
    col: number;
    span: number;
    turn: number;
}
interface RichItem extends SectionItem {
    align: 0 | 1 | 2;
    italic: boolean;
    border: boolean;
    rowSpan: number;
    line: number;
    image: string | null;
}
// Top/right/bottom/left edges in eighths of a point (negative = dotted,
// zero = painted by neighbour), same order for padding in CSS px, then
// vertical text and vertical centering. Flat to preserve the JSON depth cap.
type WordCell = [number,number,number,number,number,number,number,number,boolean,boolean];
interface WordItem extends RichItem {
    wordCell?: WordCell;
    hanging?: number;
    // header, body paragraph, body fixed block (inline drawing or table), footer
    flow: [0 | 1 | 2 | 3, number, number];
    // Body start, logical block, unpaginated y/height, paragraph flags, spacing before.
    paging: [number, number, number, number, number, number];
}
type Conditional = ["bar", number, string, boolean, boolean] | ["light", 0 | 1 | 2];
interface SheetItem extends RichItem {
    conditional?: Conditional;
    rotation?: 45 | 255;
    indent?: [number, boolean, boolean];
    autoBorder?: true;
    mediumTop?: true;
    diagonal?: number;
    stripe?: string;
    wrap: boolean;
    missing: boolean;
}
interface SlideItem extends RichItem {
    chevronInset?: true;
    cellBorder?: string;
    cellBorderEmu?: 6350;
    preset?: Preset;
    angle?: number;
    underline?: "sng" | "none";
    underlines?: (number | "sng" | "none")[];
    runs?: (number | string | boolean)[];
    insets: [number, number, number, number];
    anchor: 0 | 1 | 2;
    shadow: [number, number, number, string, number] | null;
}
// ST_Angle. Keep the exact axes at the resource and page boundaries.
function slideRotation(angle: number) {
    const units = ((angle % 21600000) + 21600000) % 21600000;
    const degrees = units / 60000;
    const radians = degrees * Math.PI / 180;
    const quarter = units % 5400000 === 0 ? units / 5400000 : undefined;
    const c = quarter === undefined ? Math.cos(radians) : [1,0,-1,0][quarter];
    const s = quarter === undefined ? Math.sin(radians) : [0,1,0,-1][quarter];
    return { degrees, turn: quarter ?? 0, c, s };
}
const trialVersion = "W-DRAW-ID-01/0.2";
const trialMessage = "描画番号の重複を閲覧中だけ調整しました。原本は変更していません";
const masterRule = "P-MASTER-OVERRIDE-01/1.0";
const notesRule = "P-NOTES-ORDER-01/1.0";
const barAxisRule = "P-BAR-AXIS-01/1.0";
const paragraphRule = "P-DUP-PPR-01/1.0";
const bulletRule = "P-BULLET-SIZE-01/1.0";
const chevronRule = "P-CHEVRON-INSET-01/1.0";
const lineRule = "P-LINE-PROFILE-01/1.0";
const webRule = "P-WEB-OFF-01/1.0";
const slideRules = [masterRule, notesRule, barAxisRule, paragraphRule, bulletRule, chevronRule, webRule, "P-JPG-MIME-01/1.0", lineRule, "P-PNG-STREAM-01/1.0"] as const;
type SlideRule = typeof slideRules[number];
interface SlideReport {
    rules: SlideRule[];
    sourceSha256: string;
}
function slideMessage({rules}: SlideReport) {
    return rules.map(rule => rule === masterRule ?
        "実体も参照もないスライドマスターの型宣言を閲覧時だけ除外しました。" :
        rule === notesRule ?
        "スライド一覧とノートマスター一覧の配置順を閲覧時だけ補正しました。スライド順は保持しています。" :
        rule === webRule ?
        "外部Webリンクを無効化しました。" :
        rule === "P-JPG-MIME-01/1.0" ?
        "画像の型指定 image/jpg を検査し、閲覧時だけ JPEG として扱いました。" :
        rule === "P-PNG-STREAM-01/1.0" ?
        "背景PNGを行単位で読み込み、表示用に縦横を半分に縮小しました。" :
        rule === lineRule ?
        "折れ線を標準として扱い、未定義の第3軸と負値反転指定を除外し、マーカーの順序を閲覧時だけ補正しました。" :
        rule === chevronRule ?
        "山形の切り欠きにかかる番号付きラベルの左右余白を閲覧時だけ広げました。" :
        rule === bulletRule ?
        "箇条書きの記号サイズ100000を閲覧時だけ100%として扱いました。" :
        rule === paragraphRule ?
        "重複した同一の段落設定を閲覧時だけ除外しました。" :
        "棒グラフの末尾にある3番目の軸参照は、対応する軸がないため閲覧時だけ除外しました。"
    ).join("") + "原本は変更していません";
}

interface Adjustment {
    rule: typeof trialVersion;
    count: number;
}
interface TrialReport extends Adjustment {
    sourceSha256: string;
}

export async function sourceHash(input: ArrayBuffer) {
    const digest = await crypto.subtle.digest("SHA-256", input);
    requireValid(digest.byteLength === 32);
    return Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2,"0")).join("");
}

interface Section {
    background?: string[];
    chevronLabels?: number[];
    trial?: Adjustment;
    compatibility?: SlideRule[];
    size?: [number, number];
    kind: "pptx" | "excel" | "word";
    position: number;
    items: SectionItem[];
}
const sectionKeys = ["kind", "position", "items"];
const itemKeys = ["text", "rect", "px", "bold", "fill", "ink", "row", "col", "span", "turn"];
const richKeys = [...itemKeys, "align", "italic", "border", "rowSpan", "line", "image"];
const wordKeys = [...richKeys, "flow", "paging"];
const sheetKeys = [...richKeys, "wrap", "missing"];
const slideKeys = [...richKeys, "insets", "anchor", "shadow"];
const itemLimit = 4096;
const latin = "Liberation Sans";
const japanese = "Noto Sans CJK JP, Noto Color Emoji";

function exactFields(value: object, keys: string[]) {
    requireValid(value !== null && typeof value === "object" && !Array.isArray(value) &&
        Object.keys(value).length === keys.length && keys.every(k => Object.hasOwn(value, k)));
}

// JSON.parse で重複キーが上書きされる前に全フィールド数を取得。
// 文字列内の記号は数えない。深い入れ子や過大な配列も解析前に止める。
function fieldCount(source: string) {
    let fields = 0, commas = 0, depth = 0, quoted = false;
    for (let i = 0; i < source.length; i++) {
        const c = source[i];
        if (c === '"') quoted = !quoted;
        else if (quoted) { if (c === "\\") i++; }
        else if (c === "{" || c === "[") requireValid(++depth <= 4);
        else if (c === "}" || c === "]") requireValid(--depth >= 0);
        else if (c === ":") fields++;
        else if (c === ",") requireValid(++commas <= 6 + itemLimit * (slideKeys.length + 10));
    }
    return fields;
}

function color(value: unknown) {
    return typeof value === "string" && /^[A-F0-9]{6}$/.test(value);
}

// Worker・表示側とも、画像の種類・符号化・寸法を PNG 本体から検査する。
// 圧縮列の展開とフィルタの検証は WASM、実画素の取得は Worker のみ。
export interface Raster {
    alpha: boolean;
    bytes: Uint8Array<ArrayBuffer>;
    width: number;
    height: number;
}

function png(base64: string): Raster {
    requireValid(typeof base64 === "string" && base64.length <= 4 * Math.ceil(mib / 6));
    const data = atob(base64);
    requireValid(data.length <= mib / 2 && btoa(data) === base64 && data.startsWith("\x89PNG\r\n\x1a\n"));
    const bytes = Uint8Array.from(data, c => c.charCodeAt(0));
    const view = new DataView(bytes.buffer);
    let offset = 8;
    function chunk(type: string) {
        const length = view.getUint32(offset);
        const start = offset + 4;
        const end = start + 4 + length;
        requireValid(end + 4 <= bytes.length && data.startsWith(type, start));
        let crc = -1;
        for (let i = start; i < end; i++) {
            crc ^= bytes[i];
            for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
        }
        requireValid(view.getUint32(end) === (~crc >>> 0));
        offset = end + 4;
        return length;
    }
    requireValid(chunk("IHDR") === 13 && bytes[24] === 8 &&
        (bytes[25] === 2 || bytes[25] === 6) && data.startsWith("\0\0\0", 26));
    const width = view.getUint32(16), height = view.getUint32(20);
    requireValid(width > 0 && width <= 4096 && height > 0 && height <= 4096 && width * height <= mib);
    let compressed = 0;
    do { compressed += chunk("IDAT"); } while (data.startsWith("IDAT", offset + 4));
    requireValid(compressed > 0 && chunk("IEND") === 0 && offset === bytes.length);
    return { bytes, width, height, alpha: bytes[25] === 6 };
}

function codec(value: string) {
    return value === "unsupported-png16" ? "16ビットPNG" :
        value === "unsupported-cmyk-jpeg" ? "CMYK JPEG" : undefined;
}

export function validateSection(source: string, position: number, images: Raster[] = [], trial = false, allowFrames = false, compatible = false): Section {
    const utf8 = new TextEncoder();
    requireValid(typeof source === "string" && source.length <= mib && utf8.encode(source).length <= mib);
    const fields = fieldCount(source);
    const section: Section = JSON.parse(source);
    const rich = Object.hasOwn(section, "size");
    const keys = rich ? [...sectionKeys, "size"] : sectionKeys;
    const slide = rich && section.kind === "pptx";
    const sheet = rich && section.kind === "excel";
    const word = rich && section.kind === "word";
    const fieldsPerItem = slide ? slideKeys : sheet ? sheetKeys : word ? wordKeys : itemKeys;
    const adjusted = Object.hasOwn(section, "trial");
    if (adjusted) {
        const info = section.trial;
        requireValid(trial && rich && section.kind === "word" && !!info);
        exactFields(info, ["rule", "count"]);
        requireValid(info.rule === trialVersion && Number.isSafeInteger(info.count) &&
            info.count >= 1 && info.count <= 4);
        keys.push("trial");
    }
    if (Object.hasOwn(section, "compatibility")) {
        const rules = section.compatibility;
        requireValid(compatible && !trial && section.kind === "pptx" && Array.isArray(rules) &&
            (slide || (rules.length === 1 && rules[0] === webRule)) &&
            rules.length > 0 && rules.length <= slideRules.length);
        let previous = -1;
        for (const rule of rules) {
            const index = slideRules.indexOf(rule);
            requireValid(index > previous);
            previous = index;
        }
        keys.push("compatibility");
    }
    if (slide && Object.hasOwn(section, "chevronLabels")) {
        const targets = section.chevronLabels;
        requireValid(!!section.compatibility?.includes(chevronRule) && Array.isArray(targets) &&
            targets.length >= 1 && targets.length <= 3);
        keys.push("chevronLabels");
    }
    if (slide && Object.hasOwn(section, "background")) {
        const bg = section.background;
        requireValid(Array.isArray(bg) && (bg.length === 1 || bg.length === 2) && bg.every(color));
        keys.push("background");
    }
    exactFields(section, keys);
    if (rich) {
        const size = section.size;
        requireValid(Array.isArray(size) && size.length === 2 &&
            size.every(n => Number.isFinite(n) && n >= 24 && n <= 4096) && size[0] * size[1] <= 8 * mib);
    }
    const [width, height] = section.size ?? [960, 720];
    const { kind, items } = section;
    requireValid(kind === "pptx" || kind === "excel" || kind === "word");
    requireValid(Number.isSafeInteger(position) && position > 0 && position <= 0xffffffff &&
        section.position === position && Array.isArray(items) && items.length <= itemLimit);
    let expected = keys.length + (adjusted ? 2 : 0) + fieldsPerItem.length * items.length;
    let overlays = 0, placements = 0;
    function picture(value: string) {
        requireValid(++placements <= 32 && typeof value === "string");
        if (allowFrames && codec(value)) return;
        const raster = png(value);
        imageBytes += raster.bytes.length;
        pixels += raster.width * raster.height;
        requireValid(imageBytes <= mib / 2 && pixels <= mib);
        images.push(raster);
    }
    let bytes = 0, lines = 0, imageBytes = 0, pixels = 0;
    let shadows = 0, shadowArea = 0;
    let drawingUnits = items.length;
    let slidePicture = false;
    let bodyEnd: number | undefined;
    let region = 0;
    let bodyStart: number | undefined;
    let block: WordItem | undefined;
    for (const item of items) {
        const overlay = !rich && allowFrames && kind !== "word" && Object.hasOwn(item, "image");
        const chart = (slide || kind === "excel") && Object.hasOwn(item, "chart");
        requireValid(!overlays || overlay || chart);
        const extra = sheet ? ["stripe", "autoBorder", "mediumTop", "diagonal", "rotation", "indent", "conditional"].filter(k => Object.hasOwn(item, k)) : [];
        if (word && Object.hasOwn(item, "wordCell")) extra.push("wordCell");
        if (word && Object.hasOwn(item, "hanging")) extra.push("hanging");
        const rotated = slide && Object.hasOwn(item, "angle");
        if (rotated) extra.push("angle");
        if (slide && Object.hasOwn(item, "preset")) extra.push("preset");
        if (slide && Object.hasOwn(item, "underline")) extra.push("underline");
        if (slide && Object.hasOwn(item, "underlines")) extra.push("underlines");
        if (slide && Object.hasOwn(item, "cellBorder")) extra.push("cellBorder");
        const thinCell = slide && Object.hasOwn(item, "cellBorderEmu");
        if (thinCell) {
            requireValid(Object.hasOwn(item, "cellBorder") && (item as SlideItem).cellBorderEmu === 6350);
            extra.push("cellBorderEmu");
        }
        if (slide && Object.hasOwn(item, "chevronInset")) extra.push("chevronInset");
        if (slide && Object.hasOwn(item, "runs")) extra.push("runs");
        expected += extra.length;
        exactFields(item, chart ? [...fieldsPerItem, "chart"] : overlay ? [...fieldsPerItem, "image"] : extra.length ? [...fieldsPerItem, ...extra] : fieldsPerItem);
        const { text, rect, px, bold, fill, ink, row, col, span, turn } = item;
        requireValid(typeof text === "string" && !/[\x00-\x08\x0B-\x1F\uD800-\uDFFF\uFFFE\uFFFF]/u.test(text));
        const length = utf8.encode(text).length;
        bytes += length;
        requireValid(bytes <= 256 * 1024 && typeof bold === "boolean" && color(ink) &&
            (fill === null || color(fill)));
        requireValid([row, col, span, turn].every(n => Number.isSafeInteger(n) && n >= 0 && n <= 0xffffffff));
        requireValid(turn <= 3 && (kind === "pptx" || turn === 0));
        let titleWidth = 0;
        if (chart) {
            requireValid(!row && !col && !span && !turn && !text && fill === null && ++placements <= 32);
            if (sheet) {
                const cell = item as SheetItem;
                requireValid(!cell.wrap && !cell.missing && cell.image === null &&
                    !cell.rowSpan && !cell.border && !extra.length && width === 960 && height === 720);
            }
            if (slide) {
                const frame = item as SlideItem;
                requireValid(!slidePicture && !extra.length && px === 1 && !bold && ink === "000000" &&
                    frame.image === null && !frame.italic && frame.align === 0 &&
                    frame.anchor === 0 && frame.shadow === null && Array.isArray(frame.insets) &&
                    frame.insets.every(n => n === 0));
                const { series } = slideChart(item.chart);
                titleWidth = series[0].kind==="line" ? 500 : Array.from(series[0].titles![0]).length * 20 + 12;
                // Count axis lines, labels, marks, series groups and legend keys.
                drawingUnits += series.length === 2 ? 96 : 18;
                requireValid(drawingUnits <= itemLimit);
                for (const value of item.chart!) {
                    if (typeof value === "string") bytes += utf8.encode(value).length;
                }
                requireValid(bytes <= 256 * 1024);
            } else {
                chartSeries(item.chart);
                // Only spreadsheet charts must follow every cell. Slide order is z-order.
                overlays++;
            }
            expected++;
        } else if (overlay) {
            requireValid(!row && !col && !span && !turn && !text && fill === null);
            expected++;
            overlays++;
            picture((item as RichItem).image!);
        } else if (kind === "excel") {
            requireValid(row >= 1 && row <= 1048576 && col >= 1 && col <= 16384 &&
                (rich ? span >= 1 && col - 1 + span <= 16384 : span === 0));
        } else if (kind === "word" && row > 0) {
            requireValid(col >= 1 && span >= 1 && col - 1 + span <= 0xffffffff);
        } else {
            requireValid(row === 0 && col === 0 && span === 0);
        }
        requireValid(Array.isArray(rect) && rect.length === 4 && rect.every(Number.isFinite));
        const [x, y, w, h] = rect;
        if (chart) {
            const cache = slide || item.chart?.[0] === "cache";
            requireValid(w >= titleWidth && w >= (cache ? 240 : 96) && h >= (cache ? 160 : 96));
        }
        const cx = x + w / 2, cy = y + h / 2;
        const angle = rotated ? (item as SlideItem).angle : 0;
        requireValid(typeof angle === "number" && Number.isSafeInteger(angle) &&
            angle >= -2147483648 && angle <= 2147483647);
        const rotation = slideRotation(slide ? angle : turn * 5400000);
        if (slide) requireValid(turn === rotation.turn);
        const halfW = (w * Math.abs(rotation.c) + h * Math.abs(rotation.s)) / 2;
        const halfH = (w * Math.abs(rotation.s) + h * Math.abs(rotation.c)) / 2;
        const tolerance = rich ? 1e-7 : 0;
        requireValid(w > 0 && h > 0 && cx >= halfW && cx + halfW <= width + tolerance &&
            cy >= halfH && cy + halfH <= height * (word ? 64 : 1) + tolerance);
        requireValid(Number.isFinite(px) && px > 0 && px <= h && (!text || w > 4));
        let count = text ? 1 : 0;
        for (const c of text) if (c === "\n") count++;
        if (sheet) {
            const { wrap, missing, stripe } = item as SheetItem;
            const { diagonal, autoBorder, rotation, indent } = item as SheetItem;
            if (Object.hasOwn(item, "conditional")) {
                const rule = (item as SheetItem).conditional;
                requireValid(Array.isArray(rule) && !missing && !wrap && !rotation && !indent &&
                    !stripe && !diagonal && !!text.trim() && count === 1 && span === 1 &&
                    (item as SheetItem).rowSpan === 0 && h >= 8);
                if (rule[0] === "bar") {
                    requireValid(rule.length === 5 && Number.isFinite(rule[1]) &&
                        rule[1] >= 0 && rule[1] <= 1 && color(rule[2]) &&
                        typeof rule[3] === "boolean" && typeof rule[4] === "boolean");
                } else {
                    requireValid(rule[0] === "light" && rule.length === 2 &&
                        [0,1,2].includes(rule[1]) && w > 24 && h >= 14);
                }
            }
            if (Object.hasOwn(item, "indent")) requireValid(Array.isArray(indent) &&
                indent.length === 3 && Number.isFinite(indent[0]) && indent[0] >= 1 && indent[0] <= 512 &&
                typeof indent[1] === "boolean" && typeof indent[2] === "boolean" && !rotation &&
                (item as SheetItem).align === 0 && !overlay);
            if (Object.hasOwn(item, "rotation")) requireValid((rotation === 45 || rotation === 255) &&
                !wrap && !missing && !text.includes("\n"));
            if (Object.hasOwn(item, "diagonal")) requireValid(typeof diagonal === "number" && [1,2,3].includes(diagonal));
            if (Object.hasOwn(item, "mediumTop")) requireValid((item as SheetItem).mediumTop === true && autoBorder === true);
            if (Object.hasOwn(item, "autoBorder")) requireValid(autoBorder === true && (item as SheetItem).border);
            if (Object.hasOwn(item, "stripe")) requireValid(color(stripe) && color(fill));
            requireValid(typeof wrap === "boolean" && typeof missing === "boolean" &&
                (!missing || (!text && w > 8)));
            if (missing) count++;
        }
        lines += count;
        requireValid(lines <= itemLimit);
        if (!rich) {
            requireValid(count <= 1 || (kind === "word" && h >= count * 24 && px <= 24));
            continue;
        }
        const { align, italic, border, rowSpan, line, image } = item as RichItem;
        requireValid(px >= 1 && px <= 512 && (slide || !text || w > 8) && [0,1,2].includes(align) &&
            typeof italic === "boolean" && typeof border === "boolean" &&
            Number.isFinite(line) && (line === 0 || (line >= px && line <= 4096)) &&
            (count <= 1 || (count - 1) * (line || px * 1.25) + px <= h + tolerance));
        requireValid(Number.isSafeInteger(rowSpan) && rowSpan >= 0 && (row > 0 ?
            row - 1 + rowSpan <= (kind === "excel" ? 1048576 : 0xffffffff) : rowSpan === 0));
        if (word) {
            const current = item as WordItem;
            const { flow, paging } = current;
            if (Object.hasOwn(current, "wordCell")) {
                const a = current.wordCell;
                requireValid(row > 0 && border && image === null && Array.isArray(a) && a.length === 10 &&
                    a.slice(0,4).every(v => typeof v === "number" && Number.isInteger(v) &&
                        (v === 0 || (Math.abs(v) >= 2 && Math.abs(v) <= 96))) &&
                    a.slice(4,8).every(v => typeof v === "number" && Number.isFinite(v) && v >= 0) &&
                    a[4] + a[6] < h && a[5] + a[7] < w &&
                    typeof a[8] === "boolean" && typeof a[9] === "boolean");
            }
            requireValid(length <= 16384 && Array.isArray(flow) && flow.length === 3 && flow.every(Number.isFinite));
            requireValid(Array.isArray(paging) && paging.length === 6 && paging.every(Number.isFinite));
            const [role, indent, limit] = flow;
            if (Object.hasOwn(current, "hanging")) {
                const n = current.hanging;
                requireValid(role === 1 && indent === 0 && typeof n === "number" && n > 0 && n < w);
            }
            const [top, id, by, bh, flags, before] = paging;
            const next = role === 2 ? 1 : role;
            requireValid([0,1,2,3].includes(role) && next >= region &&
                indent >= 0 && indent <= x && (role === 1 || indent === 0) &&
                top >= 0 && top < limit && limit <= height &&
                (bodyStart === undefined || top === bodyStart) && (bodyEnd === undefined || limit === bodyEnd));
            bodyStart = top;
            bodyEnd = limit;
            region = next;
            requireValid(!row || role === 2);
            if (role === 0 || role === 3) {
                requireValid(id === 0 && by === 0 && bh === 0 && flags === 0 && before === 0 &&
                    (role === 0 ? y + h <= top + tolerance :
                        y + tolerance >= limit && y + h <= height + tolerance));
            } else {
                // Only virtual body coordinates may extend beyond the physical sheet.
                requireValid(Number.isSafeInteger(id) && id > 0 && id <= itemLimit &&
                    Number.isSafeInteger(flags) && flags >= 0 && flags <= 7 &&
                    before >= 0 && by + tolerance >= top + before &&
                    bh > 0 && bh <= limit - top + tolerance && by + bh <= 64 * height + tolerance &&
                    by <= y + tolerance && y + h <= by + bh + tolerance);
                if (role === 1) {
                    requireValid(!!text && count === 1 && image === null && !border && line === 0 &&
                        y === by && h === bh);
                } else if (row) {
                    requireValid(flags === 0 && before === 0);
                }
                if (block) {
                    const [,last,prevY,prevH] = block.paging;
                    if (id === last) {
                        requireValid(role === 2 && block.flow[0] === 2 && !!row === !!block.row &&
                            paging.every((v,i) => v === block!.paging[i]));
                    } else {
                        requireValid(id > last && by + tolerance >= prevY + prevH + before);
                    }
                }
                block = current;
            }
        }
        if (slide) {
            const { insets, anchor, shadow, underline, underlines } = item as SlideItem;
            if (Object.hasOwn(item, "cellBorder")) {
                const edge = (item as SlideItem).cellBorder;
                requireValid(typeof edge === "string" && color(edge) && extra.length === (thinCell ? 2 : 1) &&
                    shadow === null && !turn && (item as SlideItem).image === null && count <= 1 &&
                    Array.isArray(insets) && insets.every(v => v >= 1));
            }
            if (Object.hasOwn(item,"preset")) {
                drawingUnits += validatePreset(item as SlideItem,width,height);
                requireValid(drawingUnits <= itemLimit);
            }
            if (Object.hasOwn(item, "runs")) {
                const {runs} = item as SlideItem;
                requireValid(Array.isArray(runs) && count >= 1 && count <= 2 &&
                    !Object.hasOwn(item,"angle") && !Object.hasOwn(item,"underline") &&
                    !Object.hasOwn(item,"underlines"));
                // At most one extra tspan if a soft break splits a run.
                drawingUnits += runs.length/6 + count-1;
                requireValid(drawingUnits <= itemLimit);
                slideRunLines(item as SlideItem);
            }
            if (Object.hasOwn(item, "underline")) {
                requireValid(underline === "sng" || underline === "none");
            }
            if (Object.hasOwn(item, "underlines")) {
                // Alternating Unicode scalar end offset and style. Never raw markup.
                requireValid(!underline && count === 1 && Array.isArray(underlines) &&
                    underlines.length >= 4 && underlines.length <= 8192 && underlines.length % 2 === 0);
                let previous = 0;
                for (let k = 0; k < underlines.length; k += 2) {
                    const end = underlines[k], u = underlines[k+1];
                    requireValid(typeof end === "number" && Number.isSafeInteger(end) &&
                        end > previous && (u === "sng" || u === "none"));
                    previous = end;
                }
                requireValid(previous === Array.from(text).length);
            }
            requireValid(!border && line === 0 && [0,1,2].includes(anchor) &&
                Array.isArray(insets) && insets.length === 4 &&
                insets.every(n => Number.isFinite(n) && n >= 0 && n <= 4096));
            const [left, top, right, bottom] = insets;
            if (Object.hasOwn(item,"runs")) requireValid(top === 0 && bottom === 0);
            requireValid(!text || (w > left + right && h - top - bottom + tolerance >= px * 1.25 * count));
            if (shadow !== null) {
                const singleText = (item as SlideItem).preset?.[0] === "textBox" &&
                    !!text && !text.includes("\n") && !Object.hasOwn(item,"runs") && !angle;
                requireValid((fill !== null || singleText) && Array.isArray(shadow) && shadow.length === 5);
                const [dx, dy, radius, rgb, opacity] = shadow;
                requireValid([dx, dy, radius, opacity].every(Number.isFinite) &&
                    Math.abs(dx) <= 256 && Math.abs(dy) <= 256 && radius >= 0 && radius <= 64 &&
                    color(rgb) && opacity >= 0 && opacity <= 1);
                const localX = dx * rotation.c + dy * rotation.s;
                const localY = dy * rotation.c - dx * rotation.s;
                requireValid(Math.abs(localX) <= 256 && Math.abs(localY) <= 256);
                // Charge the same expanded viewport that drawPreset paints.
                const [margin, tip] = paintPadding((item as SlideItem).preset);
                const localW = w + 2*margin, localH = h + 2*margin + tip;
                const projectedW = localW*Math.abs(rotation.c) + localH*Math.abs(rotation.s);
                const projectedH = localW*Math.abs(rotation.s) + localH*Math.abs(rotation.c);
                const bound = (v:number)=>Math.max(Math.abs(v),Math.abs(shadowOffset(item as SlideItem,radius,v)));
                shadowArea += Math.max(
                    (localW + 4 * radius + bound(localX)) * (localH + 4 * radius + bound(localY)),
                    (projectedW + 4 * radius + bound(dx)) * (projectedH + 4 * radius + bound(dy)));
                requireValid(++shadows <= 64 && shadowArea <= 16 * mib);
            }
        }
        if (image !== null) {
            if (slide) {
                // A28-4: exactly one real picture, no mixed chart or placeholder.
                const frame = item as SlideItem;
                requireValid(placements === 0 && !extra.length && !text && !turn && !bold &&
                    px === 1 && ink === "000000" && fill === null && !italic && align === 0 &&
                    frame.anchor === 0 && frame.shadow === null && frame.insets.every(n => n === 0) &&
                    codec(image) === undefined);
                slidePicture = true;
            } else {
                requireValid(kind === "word" && !text && !row && images.length < 32);
            }
            picture(image);
        }
    }
    requireValid(fields === expected);
    if (slide) validateChevronInsets(section);
    return section;
}

// 画素は RGB24 の転送バッファだけを許可。色ごとに横一列の区間をまとめる。
// URL・外部参照・入力に由来する SVG 命令は一切用いない。
export function imagePaths(images: Raster[], pixels: unknown) {
    return scanImages(images, pixels, true);
}

export function checkImagePixels(images: Raster[], pixels: unknown): void {
    scanImages(images, pixels, false);
}

function scanImages(images: Raster[], pixels: unknown, draw: boolean) {
    if (!images.length) {
        requireValid(pixels === undefined);
        return [];
    }
    requireValid(Array.isArray(pixels) && pixels.length === images.length);
    let runs = 0, colors = 0;
    return images.map(({ width, height, alpha }, index) => {
        const stride = alpha ? 4 : 3;
        const rgb = pixels[index];
        requireValid(rgb instanceof Uint8Array && rgb.buffer instanceof ArrayBuffer &&
            rgb.byteLength === rgb.buffer.byteLength && rgb.byteLength === stride * width * height);
        const paths = new Map<number, string>();
        let offset = 0;
        for (let y = 0; y < height; y++) {
            for (let x = 0; x < width;) {
                const start = x;
                const r = rgb[offset], g = rgb[offset+1], b = rgb[offset+2];
                const a = alpha ? rgb[offset+3] : 255;
                do { x++; offset += stride; }
                while (x < width && r === rgb[offset] && g === rgb[offset+1] && b === rgb[offset+2] &&
                       (!alpha || a === rgb[offset+3]));
                const color = (a << 24) | (r << 16) | (g << 8) | b;
                const path = paths.get(color);
                if (++runs > 32768 || (path === undefined && ++colors > 4096)) throw new RangeError("image limit");
                if (draw) {
                    paths.set(color, (path ?? "") + "M" + start + " " + y + "h" + (x-start) + "v1H" + start + "z");
                } else if (path === undefined) {
                    // Worker は配置内の既出色だけを記録。空文字も登録済みとして数える。
                    paths.set(color, "");
                }
            }
        }
        return { width, height, paths };
    });
}

// ISO/IEC 29500-1 §18.8.1 は折返し指定を定義する。分割位置は当ビューアの
// 描画方針。明示改行を優先し、空白を含むすべての書記素を順に残す。
class SheetLines {
    #remaining = itemLimit;
    #segmenter?: Intl.Segmenter;

    layout(ctx: CanvasRenderingContext2D, item: SheetItem, width: number, line: number) {
        const lines: string[] = [];
        const add = (value: string) => {
            requireValid(--this.#remaining >= 0 && lines.length * line + item.px <= item.rect[3] + 1e-7);
            lines.push(value);
        };
        if (item.missing) {
            add("未計算");
            return lines;
        }
        for (const part of item.text.split("\n")) {
            if (!item.wrap || ctx.measureText(part).width <= width) {
                add(part);
                continue;
            }
            this.#segmenter ??= new Intl.Segmenter("ja", {granularity:"grapheme"});
            // 位置だけを確保する。文字列全体の上限は UTF-8 で 256 KiB。
            const ends = new Uint32Array(part.length + 1);
            let count = 0;
            for (const {index, segment} of this.#segmenter.segment(part)) {
                ends[++count] = index + segment.length;
            }
            for (let begin = 0; begin < count;) {
                // 1行分だけ倍増探索→二分探索。長い残り全体の反復計測を避ける。
                const fits = (end: number) => ctx.measureText(part.slice(ends[begin], ends[end])).width <= width;
                let lo = begin, hi = begin + 1;
                while (hi <= count && fits(hi)) {
                    lo = hi;
                    hi = Math.min(count + 1, begin + 2 * (hi - begin));
                }
                requireValid(lo > begin);
                while (hi - lo > 1) {
                    const mid = (lo + hi) >>> 1;
                    if (fits(mid)) lo = mid;
                    else hi = mid;
                }
                add(part.slice(ends[begin], ends[lo]));
                begin = lo;
            }
        }
        return lines;
    }
}

// 保存値なしの注記は元の文字色や下線に依存せず、背景とのコントラストを確保する。
function markerInk(fill: string | null) {
    const n = Number.parseInt(fill ?? "FFFFFF", 16);
    const luminance = [0.2126, 0.7152, 0.0722].reduce((sum, weight, i) => {
        const c = ((n >> (16 - i * 8)) & 255) / 255;
        return sum + weight * (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
    }, 0);
    return luminance > 0.179 ? "000000" : "FFFFFF";
}

// ISO/IEC 29500-1 §§17.3.1.16, 17.3.1.45. Default Japanese restrictions.
// Keep Latin words, digit sequences, and grapheme clusters together. No hanging punctuation.
const noStart = "!%),.:;?]}¢°’”‰′″℃、。々〉》」』】〕゛゜ゝゞ・ヽヾ！％），．：；？］｝｡｣､･ﾞﾟ￠";
const noEnd = "$([\\{£¥‘“〈《「『【〔＄（［｛｢￡￥";
const eastAsian = /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u;
const glued = /^[\u00a0\u2011\u202f\u2060\ufeff]/u;

function wordStops(part: string, segmenter: Intl.Segmenter, words: Intl.Segmenter) {
    // Mark word interiors once. This also binds apostrophes and numeric
    // separators, without treating a whole Japanese token as indivisible.
    const inside = new Uint8Array(part.length);
    for (const {index, segment, isWordLike} of words.segment(part)) {
        if (isWordLike && !eastAsian.test(segment)) inside.fill(1, index + 1, index + segment.length);
    }
    const stops = new Uint32Array(part.length + 1);
    let count = 0, prev = "";
    for (const {index, segment} of segmenter.segment(part)) {
        if (index > 0 && !noStart.includes(segment[0]) && !noEnd.includes(prev[0]) &&
            !inside[index] && !glued.test(prev) && !glued.test(segment)) {
            stops[++count] = index;
        }
        prev = segment;
    }
    stops[++count] = part.length;
    return stops.subarray(0, count + 1);
}

interface WordBox {
    rect: number[];
    values: string[];
    first: number;
    rest?: number;
    pitch: number;
}

function setFont(ctx: CanvasRenderingContext2D, {italic,bold,px}: Pick<RichItem, "italic" | "bold" | "px">) {
    ctx.font = (italic ? "italic " : "") + (bold ? "bold " : "") + px + "px " + japanese;
}

// Only the Reader has the actual fonts. The worker rect describes a single
// first line. Each extra line advances subsequent body blocks on this page.
class WordLines {
    #remaining = itemLimit;
    #shift = 0;
    #words?: Intl.Segmenter;
    #segmenter?: Intl.Segmenter;

    layout(ctx: CanvasRenderingContext2D, item: WordItem): WordBox {
        const [role, firstLine] = item.flow;
        const indent = firstLine - (item.hanging ?? 0);
        const [x, y, w, h] = item.rect;
        const top = y + (role === 1 || role === 2 ? this.#shift : 0);
        const values: string[] = [];
        const add = (text: string) => {
            requireValid(--this.#remaining >= 0);
            values.push(text);
        };
        if (item.text) setFont(ctx, item);
        if (item.wordCell) {
            const [,,,,t,r,b,l,vertical] = item.wordCell;
            const pitch = item.line || item.px * 1.25;
            const span = vertical ? h - t - b : w - l - r;
            const cross = vertical ? w - l - r : h - t - b;
            if (item.text) for (const part of item.text.split("\n")) {
                // Direct cells are fixed boxes. Never silently trim a line.
                if (vertical) {
                    requireValid(Array.from(part).length * item.px <= span + 1e-7);
                    add(part);
                } else if (ctx.measureText(part).width <= span) {
                    add(part);
                } else {
                    this.#segmenter ??= new Intl.Segmenter("ja", {granularity:"grapheme"});
                    let line = "";
                    for (const {segment} of this.#segmenter.segment(part)) {
                        if (ctx.measureText(line + segment).width > span) {
                            requireValid(!!line && ctx.measureText(segment).width <= span);
                            add(line);
                            line = "";
                        }
                        line += segment;
                    }
                    add(line);
                }
            }
            requireValid(values.length * pitch <= cross + 1e-7);
            return {rect:[x,top,w,h],values,first:0,pitch};
        }
        if (role !== 1) {
            // Fixed blocks cannot wrap. Validate them even on unselected pages.
            if (item.text) for (const part of item.text.split("\n")) {
                requireValid(ctx.measureText(part).width <= w - (item.row ? 8 : 0) + 1e-7);
                add(part);
            }
            return {rect:[x, top, w, h], values, first:0, pitch:item.line || item.px * 1.25};
        }
        const text = item.text;
        if (ctx.measureText(text).width <= w) {
            add(text);
        } else {
            this.#segmenter ??= new Intl.Segmenter("ja", {granularity:"grapheme"});
            this.#words ??= new Intl.Segmenter("ja", {granularity:"word"});
            const stops = wordStops(text, this.#segmenter, this.#words);
            for (let start = 0; start < stops.length - 1;) {
                const width = start ? w + indent : w;
                const fits = (end: number) => ctx.measureText(text.slice(stops[start], stops[end])).width <= width;
                // Exponential search avoids measuring the full suffix for every line.
                let lo = start, hi = start + 1;
                while (hi < stops.length && fits(hi)) {
                    lo = hi;
                    hi = Math.min(stops.length, start + 2 * (hi - start));
                }
                requireValid(lo > start);
                while (hi - lo > 1) {
                    const mid = (lo + hi) >>> 1;
                    if (fits(mid)) lo = mid;
                    else hi = mid;
                }
                add(text.slice(stops[start], stops[lo]));
                start = lo;
            }
        }
        const height = h * values.length;
        this.#shift += height - h;
        // The clipping box spans the union of the first and continuation lines.
        const first = values.length > 1 ? Math.max(indent, 0) : 0;
        const rest = Math.max(-indent, 0);
        return {rect:[x - first, top, w + first, height], values, first, rest, pitch:h};
    }

    // One pass over the logical page. These y positions include all measured
    // advances, but not yet any space skipped at physical page boundaries.
    paginate(ctx: CanvasRenderingContext2D, items: WordItem[], fragment: number) {
        const visible = new Map<number, WordBox>();
        const blocks: WordBlock[] = [];
        const boxes = items.map((item, index) => {
            const advance = this.#shift;
            const box = this.layout(ctx, item);
            const [, id, start, height, flags] = item.paging;
            if (!id) {
                // Section headers and footers repeat independently of body flow.
                visible.set(index, box);
            } else {
                const last = blocks.at(-1);
                if (last?.id === id) last.end = index + 1;
                else blocks.push({
                    id, begin:index, end:index + 1, flags, y:start + advance,
                    height:item.flow[0] === 1 ? box.rect[3] : height,
                });
            }
            return box;
        });
        let page = 1, skipped = 0, occupied = false;
        if (!blocks.length) return {visible, fragments:page};
        const top = items[0].paging[0], bottom = items[0].flow[2];
        const fresh = (at: number) => {
            // Avoid manufacturing empty pages when a leading gap alone overflows.
            if (occupied) {
                page++;
                requireValid(page <= 64);
            }
            skipped = at - top;
            occupied = false;
        };
        const minimumLines = (block: WordBlock) =>
            (block.flags & 1) && boxes[block.begin].values.length > 1 ? 2 : 1;
        let chainEnd = -1;
        for (let i = 0; i < blocks.length; ++i) {
            const block = blocks[i], item = items[block.begin];
            const { y, height, begin, end, flags } = block;
            // ISO/IEC 29500-1 §§17.3.1.14–15. Start an oversized chain (or
            // keepLines paragraph) on a fresh page, then split it as necessary.
            if (i > chainEnd) {
                chainEnd = i;
                while ((blocks[chainEnd].flags & 4) && chainEnd + 1 < blocks.length &&
                    blocks[chainEnd + 1].id === blocks[chainEnd].id + 1) ++chainEnd;
                const last = blocks[chainEnd];
                let endY = last.y + last.height;
                // Oversized chains start on a new page (§17.3.1.15). Otherwise
                // count the first legal portion of a splittable tail, reserving
                // the minimum on both sides (§17.3.1.44).
                const fitsPage = endY - y <= bottom - top + 1e-7;
                if (chainEnd > i && fitsPage && items[last.begin].flow[0] === 1 && !(last.flags & 2)) {
                    const tail = boxes[last.begin], minimum = minimumLines(last);
                    if (tail.values.length >= 2 * minimum) endY = last.y + minimum * tail.pitch;
                }
                // A leading gap must not split a chain that fits at the top.
                if (chainEnd > i && (occupied || fitsPage) &&
                    endY - skipped > bottom + 1e-7) fresh(y);
            }
            if (item.flow[0] === 2) {
                // Move a whole grid or inline picture with its adjacent text.
                if (y + height - skipped > bottom + 1e-7) fresh(y);
                requireValid(y + height - skipped <= bottom + 1e-7);
                if (page === fragment) for (let j = begin; j < end; ++j) {
                    const box = boxes[j];
                    box.rect[1] -= skipped;
                    visible.set(j, box);
                }
                occupied = true;
                continue;
            }
            if ((flags & 2) && (occupied || height <= bottom - top + 1e-7) &&
                y + height - skipped > bottom + 1e-7) fresh(y);
            const paragraph = boxes[begin];
            const { values, pitch, first, rest = 0 } = paragraph;
            const [x, , width] = paragraph.rect;
            // §17.3.1.44. Reserve at least two lines on both sides of
            // a split unless widow control has explicitly been disabled.
            const minimum = minimumLines(block);
            for (let offset = 0; offset < values.length;) {
                const at = y + offset * pitch, remaining = values.length - offset;
                const take = () => {
                    const fit = Math.floor((bottom - (at - skipped) + 1e-7) / pitch);
                    return fit >= remaining ? remaining : Math.min(fit, remaining - minimum);
                };
                let count = take();
                if (count < minimum) {
                    fresh(at);
                    count = take();
                    requireValid(count >= minimum);
                }
                if (page === fragment) visible.set(begin, {
                    rect:[x, at - skipped, width, count * pitch],
                    values:values.slice(offset, offset + count), first:offset ? rest : first, rest, pitch,
                });
                occupied = true;
                offset += count;
                if (offset < values.length) fresh(y + offset * pitch);
            }
        }
        return {visible, fragments:page};
    }
}

interface WordBlock {
    id: number;
    begin: number;
    end: number;
    flags: number;
    y: number;
    height: number;
}

// A28-10. The textBox viewport already reserves a full line for each
// soft break. Offsets count source scalars, never UTF-16 units or the break.
type SlideRun = Pick<RichItem, "px" | "bold" | "italic" | "ink" | "text"> & {
    underline: "none" | "sng";
};

function slideRunLines(item: SlideItem): SlideRun[][] {
    const {runs, text} = item;
    requireValid(item.preset?.[0] === "textBox" && !item.underline && !item.underlines &&
        Array.isArray(runs) && runs.length >= 12 && runs.length <= itemLimit * 6 && runs.length % 6 === 0);
    const parts = text.split("\n");
    const source = parts.join("");
    const chars = Array.from(source);
    const split = Array.from(parts[0]).length;
    const rows: SlideRun[][] = parts.map(() => []);
    // A formatting boundary must not fragment a grapheme (e.g. a combining
    // mark or a ZWJ sequence), even if the scalar count is internally valid.
    const segments = new Intl.Segmenter("ja", {granularity:"grapheme"}).segment(source);
    let start = 0, offset = 0, max = 0;
    for (let i=0; i<runs.length; i+=6) {
        const [end,px,bold,italic,ink,underline] = runs.slice(i,i+6);
        requireValid(typeof end === "number" && Number.isSafeInteger(end) && end > start && end <= chars.length &&
            typeof px === "number" && Number.isFinite(px) && px >= 1 && px <= 512 &&
            typeof bold === "boolean" && typeof italic === "boolean" &&
            typeof ink === "string" && color(ink) && (underline === "none" || underline === "sng"));
        if (!i) requireValid(bold === item.bold && italic === item.italic && ink === item.ink);
        max = Math.max(max,px);
        while (start < end) {
            const first = start < split;
            const stop = first ? Math.min(split,end) : end;
            const part = chars.slice(start,stop).join("");
            offset += part.length;
            requireValid(offset === source.length || segments.containing(offset)?.index === offset);
            rows[first ? 0 : 1].push({text:part,px,bold,italic,ink,underline});
            start = stop;
        }
    }
    requireValid(start === chars.length && max === item.px);
    return rows;
}

function slideRunLayout(item: SlideItem, ctx: CanvasRenderingContext2D) {
    const [left,,right] = item.insets;
    const w = item.rect[2], line = item.px * 1.25;
    const available = w - left - right;
    return slideRunLines(item).map((runs,i) => {
        let ascent = 0, descent = 0, width = 0, minX = 0, maxX = 0;
        for (const run of runs) {
            setFont(ctx,run);
            const m = ctx.measureText(run.text);
            // Stacked combining marks can extend beyond the nominal font box.
            ascent = Math.max(ascent,m.fontBoundingBoxAscent,m.actualBoundingBoxAscent);
            descent = Math.max(descent,m.fontBoundingBoxDescent,m.actualBoundingBoxDescent);
            minX = Math.min(minX,width - m.actualBoundingBoxLeft);
            maxX = Math.max(maxX,width + m.actualBoundingBoxRight);
            width += m.width;
        }
        const x = left + (available-width) * item.align / 2;
        requireValid(width <= available + 1e-7 && x+minX >= -1e-7 && x+maxX <= w+1e-7 &&
            Number.isFinite(ascent+descent) && ascent+descent > 0);
        // One baseline for all sizes. Match the existing vertical line-fit
        // transform; never alter horizontal advances or individual baselines.
        const scale = Math.min(1,line/(ascent+descent));
        const y = (i+.5)*line/scale + (ascent-descent)/2;
        return {runs, x, y, scale};
    });
}

function richText(box: SVGSVGElement, item: RichItem, ctx: CanvasRenderingContext2D,
                  sheet?: SheetLines, word?: WordBox) {
    const { text, align, bold, italic, ink, px } = item;
    const [, , w, h] = word?.rect ?? item.rect;
    const line = word?.pitch ?? (item.line || px * 1.25);
    const slide = Object.hasOwn(item, "insets") ? item as SlideItem : undefined;
    if (slide?.runs) {
        for (const {runs,x,y,scale} of slideRunLayout(slide,ctx)) {
            const node = element("text", {
                x: String(x), y: String(y), "font-family": japanese, "white-space": "pre",
            });
            if (scale < 1) node.setAttribute("transform", "scale(1 " + scale + ")");
            node.setAttributeNS("http://www.w3.org/XML/1998/namespace", "xml:space", "preserve");
            for (const run of runs) {
                const span = element("tspan", {
                    "font-size": String(run.px), "font-weight": run.bold ? "700" : "400",
                    "font-style": run.italic ? "italic" : "normal", fill: "#" + run.ink,
                    "text-decoration": run.underline === "sng" ? "underline" : "none",
                });
                span.textContent = run.text;
                node.append(span);
            }
            box.append(node);
        }
        return;
    }
    const direct = word && (item as WordItem).wordCell;
    const pad = word && !item.row ? 0 : 4;
    const [padding, top, right, bottom] = slide?.insets ??
        (direct ? [direct[7], direct[4], direct[5], direct[6]] : [pad, 0, pad, 0]);
    const cell = sheet ? item as SheetItem : undefined;
    // ISO/IEC 29500-1 §18.8.1. The workbook default font supplies the space advance.
    // Reserve a left gutter even for centered and compressed numbers.
    let left = padding + (cell?.conditional?.[0] === "light" ? 16 : 0);
    if (cell?.indent) {
        const [px, bold, italic] = cell.indent;
        setFont(ctx, {px, bold, italic});
        left += ctx.measureText("   ").width;
        requireValid(left + right < w);
    }
    const available = w - (left + right);
    setFont(ctx, item);
    const values = word?.values ?? (sheet && cell ? sheet.layout(ctx, cell, available, line) : text.split("\n"));
    if (cell?.missing) {
        box.setAttribute("data-missing", "true");
        box.setAttribute("role", "group");
        box.setAttribute("aria-label", "未計算（保存値なし）");
    }
    const inner = h - top - bottom;
    const room = Math.min(item.line || px * 1.25, inner - line * (values.length - 1));
    const half = line * values.length / 2;
    const center = top + [half, inner / 2, inner - half][slide?.anchor ?? (direct && !direct[9] ? 0 : 1)];
    values.forEach((value, i) => {
        const inset = left + (word ? (i === 0 ? word.first : word.rest ?? 0) : 0);
        const x = [inset, (w + (inset - right)) / 2, w - right][align];
        const metrics = ctx.measureText(value);
        const ascent = metrics.fontBoundingBoxAscent;
        const descent = metrics.fontBoundingBoxDescent;
        const scale = Math.min(1, room / (ascent + descent));
        const middle = center + line * (i - (values.length - 1) / 2);
        const node = element("text", {
            x: String(x), y: String(middle / scale + (ascent - descent) / 2),
            "text-anchor": ["start", "middle", "end"][align],
            "font-size": String(px), "font-weight": bold ? "700" : "400",
            "font-style": italic ? "italic" : "normal", "font-family": japanese,
            "white-space": "pre", fill: "#" + (cell?.missing ? markerInk(item.fill) : ink),
        });
        if (scale < 1) node.setAttribute("transform", "scale(1 " + scale + ")");
        if (cell?.missing) node.setAttribute("text-decoration", "underline");
        if (cell?.conditional?.[0] === "bar") {
            // Keep the number legible even if the bar and ink colors coincide.
            node.setAttribute("paint-order", "stroke fill");
            node.setAttribute("stroke", "#" + markerInk(ink));
            node.setAttribute("stroke-width", "2");
            node.setAttribute("stroke-linejoin", "round");
        }
        if (cell?.rotation) {
            // §18.8.1. Keep the text as one selectable node within the cell clip.
            const upright = cell.rotation === 255;
            const height = ascent + descent;
            const extent = (metrics.width + height) / Math.SQRT2;
            const factor = upright ? Math.min(1, w / height, h / (Array.from(value).length * px * 1.25)) :
                Math.min(1, w / extent, h / extent);
            requireValid(Number.isFinite(factor) && factor >= 0.5);
            node.setAttribute("text-anchor", "middle");
            node.setAttribute("x", "0");
            node.setAttribute("y", upright ? "0" : String((ascent - descent) / 2));
            node.setAttribute("transform", `translate(${w / 2} ${h / 2}) rotate(${upright ? 0 : -45}) scale(${factor})`);
            if (upright) {
                node.setAttribute("writing-mode", "vertical-rl");
                node.setAttribute("text-orientation", "upright");
                node.setAttribute("dominant-baseline", "central");
            }
        } else if (direct?.[8]) {
            node.removeAttribute("transform");
            node.setAttribute("writing-mode", "vertical-rl");
            node.setAttribute("dominant-baseline", "central");
            node.setAttribute("x", String(left + (direct[9] ? (available + line * (values.length - 1)) / 2 :
                available - line / 2) - i * line));
            node.setAttribute("y", String(top + [0,inner / 2,inner][align]));
        } else if (word) {
            requireValid(metrics.width <= w - (inset + right) + 1e-7);
        } else if (slide?.cellBorder || slide?.preset?.[0] === "textBox") {
            // A soft break is already part of Rust's validated paint area.
            // Never squeeze or clip an unmeasured run to make it fit.
            requireValid(metrics.width <= available + 1e-7);
        } else if (metrics.width > available) {
            requireValid(!cell?.wrap && !cell?.missing);
            // 元の文字と選択順は保つ。極端な圧縮で読めなくなる場合は未対応。
            requireValid(metrics.width <= available * 2);
            node.setAttribute("textLength", String(available));
            node.setAttribute("lengthAdjust", "spacingAndGlyphs");
        }
        node.setAttributeNS("http://www.w3.org/XML/1998/namespace", "xml:space", "preserve");
        if (slide?.underlines) {
            const chars = Array.from(value);
            let start = 0;
            for (let k = 0; k < slide.underlines.length; k += 2) {
                const end = slide.underlines[k] as number;
                const part = element("tspan", {
                    "text-decoration": slide.underlines[k+1] === "sng" ? "underline" : "none"
                });
                part.textContent = chars.slice(start, end).join("");
                node.append(part);
                start = end;
            }
        } else {
            if (slide?.underline === "sng") node.setAttribute("text-decoration", "underline");
            node.textContent = value;
        }
        box.append(node);
    });
}

// A17-2. The wire format is a flat array, retaining the existing JSON depth
// and size limits. One header per series, followed by literal (category|x,y).
type ChartSeries = {
    axis?: {min:number; step:number; grouped:boolean};
    label?: string;
    titles?: string[];
    kind: string;
    xmax: number;
    ymax: number;
    points: [string | number, number][];
};
// Cached series are accepted only after the native reader checked the source cells.
const cacheEncoder = new TextEncoder();
function cacheText(value: unknown, limit: number): string {
    requireValid(typeof value === "string" && cacheEncoder.encode(value).length <= limit &&
        !/[\x00-\x1f\x7f-\x9f\uD800-\uDFFF\uFFFE\uFFFF]/u.test(value));
    return value;
}
function cachedSeries(raw: unknown[], slide = false): ChartSeries[] {
    requireValid(raw.length <= 219);
    const titles = raw.slice(1,4).map(v => cacheText(v,128));
    const donut = raw[4] === "doughnut";
    const series: ChartSeries[] = [];
    const ids = new Set<number>(), axes = new Set<number>();
    let at = 4;
    do {
        const [kind,id,order,xId,yId,grouped,step,ymin,ymax,count,label] = raw.slice(at,at+11) as
            [string,number,number,number,number,number,number,number,number,number,string];
        at += 11;
        requireValid([id,order,xId,yId,count].every(v => Number.isInteger(v) && v>=0 && v<=0xffffffff) &&
            id === order && !ids.has(id) && order === series.length && count >= 2 && count <= 16 &&
            (grouped === 0 || grouped === 1) && [step,ymin,ymax].every(Number.isFinite));
        ids.add(id);
        if (donut) requireValid(order === 0 && !xId && !yId && !grouped && step === 0 && ymin === 0 && ymax === 0 && !titles[1] && !titles[2]);
        else {
            requireValid(order < 5 && (kind === "bar" || (kind === "line" && order>0)) &&
                xId !== yId && ymin >= 0 && ymin < ymax && ymax <= 2e12 &&
                step > 0 && step >= ymax*1e-14 && ymin+step > ymin && step <= 2e12 && (ymax-ymin)/step <= 32 + 1e-10 && (!order || series[order-1].kind === "bar"));
            if (kind === "bar" && order) {
                requireValid(xId === raw[7] && yId === raw[8] && grouped === raw[9] &&
                    step === raw[10] && ymin === raw[11] && ymax === raw[12]);
            } else {
                requireValid(!axes.has(xId) && !axes.has(yId));
                axes.add(xId); axes.add(yId);
            }
        }
        const points: ChartSeries["points"] = [];
        for (let i=0;i<count;i++) {
            const x = cacheText(raw[at++],64), y = raw[at++];
            requireValid(typeof y === "number" && Number.isFinite(y) && y<=1e12 && !Object.is(y,-0) &&
                (donut ? y>0 : y>=ymin && y<=ymax) && (!order || series[0].points[i]?.[0] === x));
            points.push([x,y]);
        }
        if (donut) {
            const sum = points.reduce((a,p)=>a+p[1],0);
            requireValid(Number.isFinite(sum) && points.every(p=>p[1]<sum));
        }
        requireValid(!order || count===series[0].points.length);
        series.push({kind,xmax:0,ymax,axis:{min:ymin,step,grouped:!!grouped},points,label:cacheText(label,64),titles});
    } while (at<raw.length);
    requireValid(at===raw.length && (donut || (slide ? series.every(s => s.kind === "bar") : series.at(-1)?.kind === "line")));
    return series;
}

// A28-3. A separate envelope prevents a cached slide plot from being used
// as a worksheet chart. The shared series validator still checks all axes,
// references to category indices, bounds, strings and finite numbers.
// A28-26. Two primary lines share a single category/value pair and scale.
// A compact record keeps the previous per-chart item limit intact.
function slideLines(raw: unknown[]) {
    const [,x,y,step,min,max,a,b,left,right] = raw as
        [string,number,number,number,number,number,string,string,string,string];
    requireValid(raw.length===25 && [x,y].every(v=>Number.isInteger(v) && v>=0 && v<=0xffffffff) &&
        x!==y && [step,min,max].every(Number.isFinite) && min>=0 && min<max && max<=2e12 &&
        step>0 && step>=max*1e-14 && min+step>min && step<=2e12 &&
        (max-min)/step<=32+1e-10 && Math.abs((max-min)/step-Math.round((max-min)/step))<1e-8 &&
        step<=max-min+step*1e-10 && [a,b].every(c=>color(c) && c!=="12141C") && a!==b);
    const series: ChartSeries[] = [left,right].map((name,i)=>{
        const label = cacheText(name,64);
        requireValid(!!label);
        const points: ChartSeries["points"] = [];
        for(let j=10;j<25;j+=3){
            const category = cacheText(raw[j],64), value = raw[j+1+i];
            requireValid(!!category && typeof value==="number" && Number.isSafeInteger(value) &&
                !Object.is(value,-0) && value>=min && value<=max && value<=1e12);
            points.push([category,value]);
        }
        return {kind:"line",label,points,xmax:0,ymax:max,axis:{min,step,grouped:false},titles:["","",""]};
    });
    return {series,palette:["#"+a,"#"+b]};
}

function slideChart(raw: unknown) {
    if (Array.isArray(raw) && raw[0]==="ppt-line") return slideLines(raw);
    requireValid(Array.isArray(raw) && raw.length <= 46 && raw[0] === "ppt-cache");
    const n = raw[1];
    requireValid(n === 2 || n === 4);
    const palette = raw.slice(2, 2+n);
    requireValid(palette.length === n && palette.every(color));
    const cache = raw.slice(2+n);
    requireValid(cache[0] === "cache" && cache[2] === "" && cache[3] === "");
    const series = cachedSeries(cache, true);
    requireValid(series[0].titles![0].length > 0 &&
        series.every(s => !s.axis?.grouped && !!s.label && s.points.length === 4 &&
            s.points.every(([category]) => typeof category === "string" && category.length > 0)));
    if (n === 2) {
        requireValid(series.length === 2 && series.every(s => s.kind === "bar" &&
            s.axis?.min === 0 && s.points.every(([,y]) => Number.isInteger(y))));
    } else {
        requireValid(series.length === 1 && series[0].kind === "doughnut");
    }
    return { series, palette: palette.map(v => "#" + v) };
}

// ISO/IEC 29500-1 §21.2.2. The accepted profile has a transparent frame,
// a bottom legend and either clustered columns or a single 55% ring.
function drawSlideChart(box: SVGSVGElement, raw: unknown, w: number, h: number, ctx: CanvasRenderingContext2D | null) {
    const { series, palette } = slideChart(raw);
    function text(parent: SVGElement, label: string, x: number, y: number, size: number,
                  fill = "#000000", anchor = "middle") {
        const node = element("text", {x:String(x), y:String(y), fill,
            "text-anchor":anchor, "font-family":japanese, "font-size":String(size)});
        node.textContent = label;
        parent.append(node);
    }
    function legend(group: SVGElement, index: number, label: string) {
        const cx = (index+0.5)*w/palette.length;
        group.append(element("rect", {x:String(cx-22), y:String(h-20),
            width:"10", height:"10", fill:palette[index]}));
        text(group,label,cx-8,h-10,12,"#000000","start");
    }
    if (series[0].kind==="line") {
        const {min,step}=series[0].axis!, max=series[0].ymax;
        const x=(i:number)=>72+(i+0.5)*(w-88)/5;
        const y=(value:number)=>h-36-(value-min)*(h-80)/(max-min);
        // Fonts are ready here. Check ink and advance before creating any chart nodes.
        requireValid(!!ctx);
        const check = (label:string, size:number, cx:number, baseline:number, anchor:number,
                       left:number, right:number, top:number, bottom:number) => {
            ctx.font = size+"px "+japanese;
            const m = ctx.measureText(label), start = cx-anchor*m.width;
            requireValid(start-Math.max(0,m.actualBoundingBoxLeft) >= left &&
                start+Math.max(m.width,m.actualBoundingBoxRight) <= right &&
                baseline-m.actualBoundingBoxAscent >= top && baseline+m.actualBoundingBoxDescent <= bottom);
        };
        ctx.save();
        ctx.textAlign = "left";
        ctx.textBaseline = "alphabetic";
        series.forEach(({label},i)=>{
            const cx=(i+0.5)*w/2;
            check(label!,16,cx-23,25,0,cx-29,(i+1)*w/2-1,0,34);
        });
        const band=(w-88)/5;
        series[0].points.forEach(([name],j)=>
            check(String(name),16,x(j),h-12,0.5,x(j)-band/2+1,x(j)+band/2-1,h-30,h));
        const half=(h-80)*step/(max-min)/2;
        const tick=(v:number)=>String(+v.toPrecision(12));
        for(let i=0;i<=Math.round((max-min)/step);i++){
            const v=min+i*step;
            check(tick(v),12,64,y(v)+4,1,0,70,Math.max(35,y(v)-half+0.5),Math.min(h-29,y(v)+half-0.5));
        }
        ctx.restore();
        box.append(element("rect",{x:"72",y:"44",width:String(w-88),height:String(h-80),fill:"#12141C"}));
        for(let i=0;i<=Math.round((max-min)/step);i++){
            const v=min+i*step;
            box.append(element("path",{d:`M72 ${y(v)}H${w-16}`,stroke:"#2E3245",fill:"none"}));
            text(box,tick(v),64,y(v)+4,12,"#9AA0B4","end");
        }
        box.append(element("path",{d:`M72 44V${h-36}H${w-16}`,stroke:"#888888",fill:"none"}));
        series[0].points.forEach(([name],j)=>text(box,String(name),x(j),h-12,16,"#9AA0B4"));
        series.forEach(({label,points},i)=>{
            const group=element("g",{"data-chart":"line",role:"img",
                "aria-label":label+" "+points.map(p=>p.join(": ")).join(", ")});
            box.append(group);
            const ink=palette[i], cx=(i+0.5)*w/2;
            group.append(element("path",{d:`M${cx-54} 20h24`,stroke:ink,"stroke-width":"4"}));
            text(group,label!,cx-23,25,16,"#E6E6F0","start");
            const d=points.map(([,v],j)=>(j?"L":"M")+x(j)+" "+y(v)).join(" ");
            group.append(element("path",{d,stroke:ink,"stroke-width":"4","stroke-linejoin":"round",fill:"none"}));
            points.forEach(([,v],j)=>group.append(element("circle",{cx:String(x(j)),cy:String(y(v)),
                r:String(8*96/144),fill:ink,stroke:ink})));
        });
        return;
    }
    text(box,series[0].titles![0],w/2,24,14*96/72);
    series.forEach(({kind, label, points, axis, ymax}, order) => {
        const group = element("g", {"data-chart":kind, role:"img", "aria-label":
            label+" "+points.map(p=>p.join(": ")).join(", ")});
        box.append(group);
        if (kind === "doughnut") {
            const r = Math.min(w-12,h-68)/2, hole = r*0.55;
            const polar = (rad:number,a:number) => [w/2+rad*Math.sin(a),h/2+2-rad*Math.cos(a)];
            const total = points.reduce((sum,[,v]) => sum+v,0);
            let start = 0;
            points.forEach(([category,v],i) => {
                const fraction = v/total, end = start+fraction*2*Math.PI, large = fraction>0.5?1:0;
                const d = "M"+polar(r,start)+" A"+[r,r,0,large,1,...polar(r,end)]+
                    " L"+polar(hole,end)+" A"+[hole,hole,0,large,0,...polar(hole,start)]+" Z";
                group.append(element("path",{d,fill:palette[i],stroke:"#F9F9F9"}));
                const [x,y] = polar((r+hole)/2,(start+end)/2);
                text(group,Math.round(fraction*100)+"%",x,y+5,16,"#FFFFFF");
                legend(group,i,String(category));
                start = end;
            });
            return;
        }
        const left = 48, right = w-10, bottom = h-56, top = 48;
        const band = (right-left)/points.length;
        // gapWidth=150 is a gap of 1.5 bar widths. overlap=0.
        const bar = band/(series.length+1.5);
        const position = (v:number) => bottom-(bottom-top)*v/ymax;
        if (!order) {
            const intervals = Math.floor(ymax/axis!.step+1e-10);
            for (let i=0; i<=intervals; i++) {
                const tick = i*axis!.step, y = position(tick);
                group.append(element("path",{d:"M"+left+" "+y+"H"+right,stroke:"#E5E7EB"}));
                text(group,String(Number(tick.toPrecision(15))),left-6,y+5,16,"#000000","end");
            }
            group.append(element("path",{d:"M"+left+" "+top+"V"+bottom+"H"+right,
                stroke:"#888888",fill:"none"}));
        }
        points.forEach(([category,v],i) => {
            const cx = left+(i+0.5)*band, x = cx+(order-series.length/2)*bar, y = position(v);
            group.append(element("rect",{x:String(x),y:String(y),width:String(bar),
                height:String(bottom-y),fill:palette[order]}));
            text(group,v.toLocaleString("en-US"),x+bar/2,y-4,11*96/72);
            if (!order) text(group,String(category),cx,bottom+20,16);
        });
        legend(group, order, label!);
    });
}

function drawCachedChart(box: SVGSVGElement, series: ChartSeries[], w:number, h:number) {
    const colors = ["#4472C4","#ED7D31","#A5A5A5","#FFC000","#5B9BD5","#70AD47","#264478","#9E480E"];
    const titles = series[0].titles!;
    function text(parent: SVGElement, value:string,x:number,y:number, size=11,anchor="middle") {
        const node = element("text",{x:String(x),y:String(y),"font-size":String(size),
            "text-anchor":anchor,fill:"#334155","font-family":latin});
        node.textContent=value;
        parent.append(node);
        return node;
    }
    text(box,titles[0],w/2,23,16);
    function key(group: SVGElement, x:number,y:number,paint:string,name:string) {
        group.append(element("rect",{x:String(x),y:String(y-9),width:"9",height:"9",fill:paint}));
        text(group,name,x+13,y,11,"start");
    }
    series.forEach(({kind,points,label,ymax,axis},order)=>{
        const group=element("g",{"data-chart":kind,role:"img","aria-label":label+" "+points.map(p=>p.join(": ")).join(", ")});
        box.append(group);
        if (kind==="doughnut") {
            const cx=w*0.36,cy=h/2+12,r=Math.min(cx-10,cy-36);
            const total=points.reduce((a,p)=>a+p[1],0);
            const polar=(rad:number,a:number)=>[cx+rad*Math.sin(a),cy-rad*Math.cos(a)];
            let start=0;
            points.forEach(([x,y],i)=>{
                const fraction=y/total,end=start+fraction*2*Math.PI,large=fraction>0.5?1:0;
                const d="M"+polar(r,start)+" A"+[r,r,0,large,1,...polar(r,end)]+" L"+polar(r/2,end)+
                    " A"+[r/2,r/2,0,large,0,...polar(r/2,start)]+" Z";
                const color=colors[i%colors.length];
                group.append(element("path",{d,fill:color,stroke:"white"}));
                const [tx,ty]=polar(r*0.75,(start+end)/2);
                const pct=text(group,Math.round(fraction*100)+"%",tx,ty+4);
                pct.setAttribute("paint-order","stroke");pct.setAttribute("stroke","white");pct.setAttribute("stroke-width","2");
                key(group,w*0.73,cy+(i-(points.length-1)/2)*19,color,String(x));
                start=end;
            });
            return;
        }
        const width=w-116,height=h-94,band=width/points.length;
        const {min,step,grouped}=axis!;
        const position=(value:number)=>40+height*(1-(value-min)/(ymax-min));
        const line=kind==="line", color=line?"#C00000":colors[order];
        const bars=series.length-1,bar=band*0.72/bars;
        if (!order || line) {
            const edge=line?w-58:58;
            // The validator caps the number of intervals before drawing.
            const intervals=Math.floor((ymax-min)/step+1e-10);
            for(let j=0;j<=intervals;j++){
                const value=min+step*j;
                const y=position(value);
                if(!line)group.append(element("path",{d:"M58 "+y+"h"+width,stroke:"#D9D9D9"}));
                const tick=grouped ? Math.round(value).toLocaleString("en-US") : String(Number(value.toPrecision(15)));
                text(group,tick,edge+(line?5:-5),y+4,10,line?"start":"end");
            }
            const title=text(group,titles[line?2:1],0,0);
            title.setAttribute("transform","translate("+(line?w-9:13)+" "+(40+height/2)+") rotate(-90)");
        }
        const coords=points.map(([,y],i)=>[58+(i+0.5)*band,position(y)]);
        if(line)group.append(element("path",{d:"M"+coords.join(" L"),fill:"none",stroke:color,"stroke-width":"3"}));
        coords.forEach(([x,y],i)=>{
            if(line)group.append(element("circle",{cx:String(x),cy:String(y),r:"3",fill:color}));
            else group.append(element("rect",{x:String(x+bar*(order-bars/2)),y:String(y),
                width:String(bar),height:String(40+height-y),fill:color}));
            if(!order)text(group,String(points[i][0]),x,h-37);
        });
        key(group,58+order*width/series.length,h-12,color,label!);
    });
}

function chartSeries(raw: unknown): ChartSeries[] {
    if (Array.isArray(raw) && raw[0] === "cache") return cachedSeries(raw);
    requireValid(Array.isArray(raw) && raw.length <= 84);
    const result: ChartSeries[] = [];
    const axes = new Set<number>(), ids = new Set<number>();
    let at = 0;
    while (at < raw.length) {
        const [kind, id, order, xId, yId, xmin, xmax, ymin, ymax, count] = raw.slice(at, at + 10);
        at += 10;
        requireValid(["bar", "line", "scatter", "doughnut"].includes(kind) &&
            (!result.length || (result.length === 1 && result[0].kind === "bar" && kind === "line")));
        requireValid([id, order, xId, yId, count].every(n => Number.isInteger(n) && n >= 0 && n <= 0xffffffff)
            && order === result.length && !ids.has(id) && count >= 2 && count <= 16);
        ids.add(id);
        requireValid(xmin === 0 && ymin === 0 && Number.isFinite(xmax) && Number.isFinite(ymax));
        if (kind === "doughnut") requireValid(!xId && !yId && xmax === 0 && ymax === 0);
        else {
            requireValid((kind === "scatter" ? xmax > 0 : xmax === 0) && ymax > 0 && xId !== yId && !axes.has(xId) && !axes.has(yId));
            axes.add(xId); axes.add(yId);
        }
        const points: ChartSeries["points"] = [];
        for (let i = 0; i < count; i++) {
            const x = raw[at++], y = raw[at++];
            requireValid(kind === "scatter" ? Number.isFinite(x) && x >= 0 && x <= xmax :
                typeof x === "string" && /^[a-zA-Z0-9]{1,8}$/.test(x));
            requireValid(Number.isFinite(y) && (kind === "doughnut" ? y > 0 : y >= 0 && y <= ymax));
            points.push([x,y]);
        }
        if (kind === "doughnut") {
            const sum = points.reduce((a, p) => a + p[1], 0);
            requireValid(Number.isFinite(sum) && points.every(p => p[1] < sum));
        }
        result.push({kind, xmax, ymax, points});
    }
    requireValid(result.length > 0 && result.at(-1)?.kind !== "bar");
    return result;
}

function drawChart(box: SVGSVGElement, series: ChartSeries[], w: number, h: number) {
    const colors = ["#2570AB", "#DE6221", "#147C68", "#8A539D"];
    const pad = 24, width = w - 2*pad, height = h - 2*pad;
    box.append(element("rect", {x:"0", y:"0", width:String(w), height:String(h),
        fill:"#FFFFFF", stroke:"#334155", "stroke-width":"2"}));
    if (series[0].titles) return drawCachedChart(box,series,w,h);
    series.forEach(({kind,xmax,ymax,points}, order) => {
        const group = element("g", {"data-chart":kind, role:"img", "aria-label":
            kind + " " + points.map(([x,y])=>x + ": " + y).join(", ")});
        box.append(group);
        if (kind === "doughnut") {
            const r = Math.min(width,height)/2;
            const sum = points.reduce((a,p)=>a+p[1],0);
            const polar = (radius:number, angle:number) =>
                (w/2 + radius*Math.sin(angle)) + " " + (h/2 - radius*Math.cos(angle));
            let start = 0;
            points.forEach(([,y],i)=>{
                const end = start + y/sum * 2*Math.PI;
                const large = end-start > Math.PI ? 1 : 0;
                const d = "M"+polar(r,start)+" A"+r+" "+r+" 0 "+large+" 1 "+polar(r,end)
                    +" L"+polar(r/2,end)+" A"+r/2+" "+r/2+" 0 "+large+" 0 "+polar(r/2,start)+" Z";
                group.append(element("path",{d, fill:colors[i%colors.length]}));
                start = end;
            });
            return;
        }
        const stroke = kind === "bar" ? colors[0] : colors[1];
        const axes = order ? "M24 24h"+width+"v"+height : "M24 24v"+height+"h"+width;
        group.append(element("path",{d:axes, fill:"none", stroke:"#64748B"}));
        const band = width/points.length;
        const xy = points.map(([x,y],i)=>[
            pad + (typeof x === "number" ? x/xmax*width : (i+0.5)*band),
            pad + (1-y/ymax)*height
        ]);
        if (kind === "line") group.append(element("path", {d:"M"+xy.join(" L"), stroke, fill:"none","stroke-width":"2"}));
        xy.forEach(([x,y],i)=>{
            if (kind === "bar") group.append(element("rect", {
                x:String(x-band*0.25), y:String(y), width:String(band/2),
                height:String(h-pad-y), fill:stroke}));
            else group.append(element("circle",{cx:String(x),cy:String(y),r:"4", fill:stroke}));
            const label = element("text",{x:String(x),y:order ? "16" : String(h-7),
                "font-family":latin, "font-size":"12", "text-anchor":"middle",fill:"#334155"});
            label.textContent=String(points[i][0]);
            group.append(label);
        });
    });
}

interface DisplayResult {
    status: "partial" | "complete";
    displayedImages: number;
    faithfulImages: null;
    frames: {order: number; reason: string}[];
}

// A23. DrawingML unadjusted presets, ISO/IEC 29500-1 §§20.1.9.18, 20.1.10.56.
// No document path commands or URL-valued paints cross this boundary.
type Preset = [string, number, number, number, number, number, boolean, boolean,
               (number|null)?, (string|null)?, (boolean|null)?, (boolean|null)?, number?];

// At 1:1 Chromium rasterizes fractional CSS shadow offsets unevenly.
// Keep the original DrawingML values for layout, rotation and diagnostics.
function shadowOffset(item: SlideItem, radius:number, value:number):number {
    return item.preset && !item.angle && !item.turn && radius>0
        ? Math.sign(value)*Math.round(Math.abs(value)) : value;
}

// Charge repeated dashes in addition to the item itself. Only straight
// axis-aligned lines have a verified path length here.
function validatePreset(item: SlideItem, width: number, height: number): number {
    const p = item.preset;
    requireValid(Array.isArray(p) && (p.length === 8 || p.length === 12 || p.length === 13));
    const [kind, x, y, w, h, opacity, fx, fy, weight, rgb, dash, arrow] = p;
    requireValid(typeof kind === "string" && [x,y,w,h,opacity].every(Number.isFinite) &&
        opacity > 0 && opacity <= 1 && typeof fx === "boolean" && typeof fy === "boolean" &&
        w >= 0 && h >= 0 && w <= 4096 && h <= 4096 && w*h <= 8*mib &&
        x < width && y < height && x+w >= 0 && y+h >= 0 && item.image === null);
    if (p.length === 13) {
        const adj = p[12];
        requireValid(kind === "roundRect" && typeof adj === "number" &&
            Number.isInteger(adj) && adj >= 0 && adj <= 50000);
    }
    const noStroke = p.length === 13 && weight === null && rgb === null && dash === null && arrow === null;
    if (p.length !== 8 && !noStroke) {
        requireValid(typeof weight === "number" && weight > 0 && weight <= 128 && color(rgb) &&
            typeof dash === "boolean" && typeof arrow === "boolean" && (!(dash || arrow) || kind === "line" ||
                (kind === "ellipse" && dash && !arrow && weight >= 1 && weight <= 2 && w === h && w <= 512 && opacity <= .125)));
    }
    const [left,top,boxWidth,boxHeight] = item.rect;
    const same = (a: number, b: number) => Math.abs(a-b) <= 1e-7;
    if (kind === "textBox") {
        const trim = Math.max(0,-x,x+w-width);
        requireValid(!fx && !fy && !weight && !item.angle && opacity === 1 &&
            /^[^\n\r\t]+(?:\n[^\n\r\t]+)?$/.test(item.text) && !item.fill &&
            same(boxHeight,item.px*1.25*item.text.split("\n").length) &&
            same(x+trim,left) && same(w-2*trim,boxWidth) &&
            top >= y-1e-7 && top+boxHeight <= y+h+1e-7);
        return 0;
    }
    requireValid(!item.text && !item.underline && !item.underlines);
    if (kind === "line") {
        requireValid(!!weight && !item.angle && opacity === 1 && !item.fill &&
            (w === 0) !== (h === 0) && same(left,x-weight/2) && same(top,y-weight/2) &&
            same(boxWidth,w+weight) && same(boxHeight,h+weight));
        if (!dash) return 0;
        // The wire uses px. Recover exact integer EMU before division so that
        // rounding never grants an extra dash at the 4-on, 3-off boundary.
        const pen = Math.round(weight*9525), length = Math.round((w+h)*9525);
        requireValid(pen > 0 && pen/9525 === weight && length > 0 && length/9525 === w+h);
        return Math.ceil(length / (7*pen));
    }
    requireValid(["rect","ellipse","cloud","wave","can","chevron","cube","diamond","donut","flowChartDecision",
        "heart","hexagon","homePlate","lightningBolt","rightArrow","roundRect","star5","triangle",
        "wedgeRoundRectCallout"].includes(kind) && !fx && !fy && !!item.fill && w > 0 && h > 0);
    const clip = !weight && !item.shadow && item.angle === undefined;
    requireValid(same(left,clip ? Math.max(x,0) : x) && same(top,clip ? Math.max(y,0) : y) &&
        same(left+boxWidth,clip ? Math.min(width,x+w) : x+w) &&
        same(top+boxHeight,clip ? Math.min(height,y+h) : y+h));
    return 0;
}

// Match deck/preset.rs. Expand only the local clip, never the
// transformation origin. The callout's extra height is below the body.
function paintPadding(preset?: Preset): [number,number] {
    if (!preset) return [0,0];
    const margin = (preset[8] ?? 0) * (preset[11] ? 3 : preset[0] === "line" ? 0 : .5);
    return [margin, preset[0] === "wedgeRoundRectCallout" ? preset[4] / 8 : 0];
}

// CT-359. The notice covers the document, but a marker applies only to
// this adjacent background and label. Derive the adjustment from both frames.
function validateChevronInsets(section: Section) {
    const items = section.items as SlideItem[];
    const [width, height] = section.size!;
    const targets = section.chevronLabels ?? [];
    const close = (a:number,b:number) => Math.abs(a-b) < 1e-7;
    let pairs = 0;
    for (const [i, label] of items.entries()) {
        if (!Object.hasOwn(label,"chevronInset")) continue;
        const shape = items[i-1];
        requireValid(label.chevronInset === true && targets[pairs++] === i &&
            section.background?.length === 1 && section.background[0] === "FFFFFF" &&
            shape?.preset?.[0] === "chevron" && label.preset?.[0] === "textBox");
        for (const item of [shape,label]) {
            const p = item.preset!;
            requireValid(p.length === 8 && p[5] === 1 && !p[6] && !p[7] && !item.cellBorder &&
                !item.underline && !item.underlines && !item.runs);
        }
        const [,left,top,w,h] = shape.preset;
        const [,x,y,lw,lh] = label.preset;
        const gap = (w-lw)/2, inset = Math.min(w,h)/2-gap+1;
        requireValid(left >= 0 && top >= 0 && left+w <= width && top+h <= height &&
            shape.fill !== null && shape.fill !== "FFFFFF" && !shape.text &&
            label.fill === null && label.ink === "FFFFFF" && label.align === 0 &&
            label.anchor === 1 && label.bold && !label.italic && close(label.px,2000/75) &&
            /^[0-9][ぁ-ゖァ-ヶ一-鿿]{3}：[ぁ-ゖァ-ヶ一-鿿]{2}$/u.test(label.text) &&
            gap > 0 && close(x,left+gap) && y === top && lh === h &&
            close(label.rect[1],top+(h-label.rect[3])/2) && close(label.rect[0],x) &&
            inset > 10.6 && inset <= 20.6 && lw-2*inset >= 7*label.px &&
            label.insets.every((v,k)=>close(v,k%2 ? 0 : inset)));
        for (const other of items) {
            requireValid(!other.shadow && other.angle === undefined && !other.turn &&
                !other.chart && !other.image);
            if (other === shape || other === label) continue;
            const [a,b,c,d] = other.rect, [pad,tip] = paintPadding(other.preset);
            const box = other.preset?.[0] === "textBox";
            requireValid(a+c+(box ? -other.insets[2] : pad) <= left ||
                a+(box ? other.insets[0] : -pad) >= left+w || b+d+pad+tip <= top || b-pad >= top+h);
        }
    }
    requireValid(pairs === targets.length);
}

// Same line metrics, font and subpixel origin as richText. Probe at most
// three short lines before attaching anything to the host. Never scale to fit.
function checkChevronInk(shape: SlideItem, label: SlideItem) {
    const [x,y,w,h] = label.rect;
    const [sx,sy,sw,sh] = shape.rect;
    const font = "bold " + label.px + "px " + japanese;
    requireValid(document.fonts.check(font,label.text));
    const canvas = document.createElement("canvas");
    const left = Math.floor(x)-4, top = Math.floor(y)-4;
    canvas.width = Math.ceil(x + Math.min(256,w))-left+4;
    canvas.height = Math.ceil(y+h)-top+4;
    const ctx = canvas.getContext("2d", {willReadFrequently:true});
    requireValid(!!ctx);
    ctx.direction = "ltr";
    setFont(ctx,label);
    const m = ctx.measureText(label.text);
    const scale = Math.min(1, h / (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent));
    const baseline = (y-top+h/2)/scale + (m.fontBoundingBoxAscent-m.fontBoundingBoxDescent)/2;
    // A glyph could lie entirely beyond the probe, without touching its border.
    const limit = Math.min(w-label.insets[0],256)-label.insets[0];
    requireValid(scale > 0 && Number.isFinite(baseline) && m.width > 0 &&
        m.width <= limit+1e-7 && m.actualBoundingBoxRight <= limit &&
        m.actualBoundingBoxLeft <= 9.6);
    function ink(text:string, inset:number, face=font) {
        ctx!.resetTransform();
        ctx!.clearRect(0,0,canvas.width,canvas.height);
        ctx!.font = face;
        ctx!.scale(1,scale);
        ctx!.fillText(text,x-left+inset,baseline);
        return ctx!.getImageData(0,0,canvas.width,canvas.height).data;
    }
    const before = ink(label.text,9.6);
    const digit = ink(label.text[0],9.6);
    const after = ink(label.text,label.insets[0]);
    const probe = ink(label.text,9.6,"bold "+label.px+"px Noto Sans CJK JP, monospace");
    let visible = 0, solid = 0, body = 0, moved = 0;
    for (let i=3;i<before.length;i+=4) {
        requireValid(before[i] === probe[i]);
        if (!(before[i] || after[i] || digit[i])) continue;
        const col = (i>>2)%canvas.width, row = Math.floor((i>>2)/canvas.width);
        const a = left + col + .5, b = top + row + .5;
        requireValid(col > 0 && col+1 < canvas.width && row > 0 && row+1 < canvas.height &&
            b >= y && b <= y+h && a >= x && a <= x+w);
        const edge = Math.min(sw,sh) * Math.min(b-sy,sy+sh-b)/sh;
        const inside = a >= sx+edge && a <= sx+sw-Math.min(sw,sh)/2+edge;
        if (digit[i]) {
            requireValid(before[i] === digit[i]);
            if (digit[i] >= 224) {
                solid++;
                if (inside) visible++;
            }
        } else if (before[i]) {
            requireValid(inside);
            body++;
        }
        if (after[i]) {
            requireValid(inside);
            moved++;
        }
    }
    requireValid(visible >= 8 && visible*4 >= solid && body > 0 && moved > 0);
}

// Default preset guides, adapted from Apache POI 5.4.1 (assets/presets-LICENSE.txt).
// Compute in the uncut frame; the outer page clips off-slide portions.
function drawPreset(box: SVGSVGElement, item: SlideItem) {
    const [kind, x, y, w, h, opacity, fx, fy, weight, rgb, dash, arrow] = item.preset!;
    const [left,top] = item.rect;
    const group = element("g", {transform:`translate(${x-left} ${y-top})`});
    // The line viewport includes the pen but the triangle extends to both
    // sides. The placement checks reserve its full halo and the outline.
    const [margin,tip] = paintPadding(item.preset);
    if (margin || tip) {
        // Clip all curves at their validated paint bounds, including Bézier
        // overshoot. Preserve the uncut geometry with a local viewBox.
        const width = item.rect[2] + 2*margin, height = item.rect[3] + 2*margin + tip;
        box.setAttribute("x",String(left-margin));
        box.setAttribute("y",String(top-margin));
        box.setAttribute("width",String(width));
        box.setAttribute("height",String(height));
        box.setAttribute("viewBox",[-margin,-margin,width,height].join(" "));
    }
    box.append(group);
    const ink = rgb ? "#" + rgb : "none";
    const fill = item.fill ? "#" + item.fill : "none";
    function path(d: string, part = "body", paint = fill, stroke = ink) {
        const node = element("path", { d, "data-part":part, "fill-rule":"evenodd",
            fill:paint, "fill-opacity":String(opacity), stroke, "stroke-linejoin":"round",
            "stroke-width": String(weight ?? 0) });
        if (dash && weight) node.setAttribute("stroke-dasharray", `${weight*4} ${weight*3}`);
        group.append(node);
    }
    function tone(target:number, f:number) {
        return "#" + [1,3,5].map(i=>Math.round(target*f + (1-f) *
            parseInt(fill.slice(i,i+2),16)).toString(16).padStart(2,"0")).join("");
    }
    const a=w/2, b=h/2, s=Math.min(w,h), q=s/4;
    const oval = (rx:number, ry:number, cy=b) =>
        `M${a-rx} ${cy}a${rx} ${ry} 0 1 1 ${rx*2} 0a${rx} ${ry} 0 1 1 ${-rx*2} 0Z`;
    switch (kind) {
    case "line": {
        const x0=fx?w:0, y0=fy?h:0, x1=w-x0, y1=h-y0;
        if (arrow && weight) {
            const d = Math.min(3*weight,w+h);
            const dx = Math.sign(x1-x0)*d, dy = Math.sign(y1-y0)*d;
            // CT-337: overlap the base by 1/6 of the head length. Short
            // lines fit entirely inside the head. Keep the dash origin.
            if (d < w+h) {
                path(`M${x0} ${y0}L${x1-dx*5/6} ${y1-dy*5/6}`);
            }
            path(`M${x1} ${y1}L${x1-dx+dy/2} ${y1-dy-dx/2}L${x1-dx-dy/2} ${y1-dy+dx/2}Z`,
                "arrow",ink,"none");
        } else {
            path(`M${x0} ${y0}L${x1} ${y1}`);
        }
        break;
    }
    case "ellipse": path(oval(a,b)); break;
    case "donut": path(oval(a,b)+oval(a-q,b-q)); break;
    case "rect": path(`M0 0H${w}V${h}H0Z`); break;
    case "triangle": path(`M0 ${h}L${a} 0L${w} ${h}Z`); break;
    case "diamond": case "flowChartDecision":
        path(`M0 ${b}L${a} 0L${w} ${b}L${a} ${h}Z`); break;
    case "hexagon":
        path(`M0 ${b}L${q} 0H${w-q}L${w} ${b}L${w-q} ${h}H${q}Z`); break;
    // Default chevron adj=50000. The left notch and right tip share the same inset.
    case "chevron": path(`M0 0H${w-s/2}L${w} ${b}L${w-s/2} ${h}H0L${s/2} ${b}Z`); break;
    case "homePlate": path(`M0 0H${w-s/2}L${w} ${b}L${w-s/2} ${h}H0Z`); break;
    case "rightArrow":
        path(`M0 ${b/2}H${w-s/2}V0L${w} ${b}L${w-s/2} ${h}V${1.5*b}H0Z`); break;
    case "roundRect": case "wedgeRoundRectCallout": {
        const adj = item.preset![12];
        const r = adj === undefined ? s*.16667 : s*adj/100000;
        const arc=`A${r} ${r} 0 0 1 `;
        const tail = kind==="roundRect" ? "" : `H${w*5/12}L${w*.29167} ${h*1.125}L${w/6} ${h}`;
        path(`M0 ${r}${arc}${r} 0H${w-r}${arc}${w} ${r}V${h-r}${arc}${w-r} ${h}${tail}H${r}${arc}0 ${h-r}Z`);
        break;
    }
    case "cube":
        path(`M0 ${q}H${w-q}V${h}H0Z`,"body",fill,"none");
        path(`M${w-q} ${q}L${w} 0V${h-q}L${w-q} ${h}Z`,"shade",tone(0,.2),"none");
        path(`M0 ${q}L${q} 0H${w}L${w-q} ${q}Z`,"shade",tone(255,.2),"none");
        path(`M0 ${q}L${q} 0H${w}V${h-q}L${w-q} ${h}H0ZM0 ${q}H${w-q}L${w} 0M${w-q} ${q}V${h}`,
            "detail","none");
        break;
    case "can": {
        const c=q/2;
        const body=`M0 ${c}A${a} ${c} 0 0 0 ${w} ${c}V${h-c}A${a} ${c} 0 0 1 0 ${h-c}Z`;
        path(body,"body",fill,"none");
        path(oval(a,c,c),"shade",tone(255,.4),"none");
        path(body+`M0 ${c}A${a} ${c} 0 0 1 ${w} ${c}`,"detail","none");
        break;
    }
    case "heart":
        path(`M${a} ${b/2}C${a+w*10/48} ${-h/3} ${a+w*49/48} ${b/2} ${a} ${h}`+
             `C${a-w*49/48} ${b/2} ${a-w*10/48} ${-h/3} ${a} ${b/2}Z`); break;
    case "wave":
        path(`M0 ${h/8}C${w/3} ${-7*h/24} ${w*2/3} ${13*h/24} ${w} ${h/8}V${h*7/8}`+
            `C${w*2/3} ${31*h/24} ${w/3} ${11*h/24} 0 ${h*7/8}Z`); break;
    case "star5":
        path(Array.from({length:10}, (_,i)=>{
            const angle = i*Math.PI/5, k = i%2 ? .38196 : 1;
            return (i ? "L":"M")+(a+a*1.05146*k*Math.sin(angle))+" "+(b*1.10557*(1-k*Math.cos(angle)));
        }).join("")+"Z"); break;
    case "lightningBolt": {
        const points = [[8472,0],[12860,6080],[11050,6797],[16577,12007],[14767,12877],[21600,21600],
            [10012,14915],[12222,13987],[5022,9705],[7602,8382],[0,3890]];
        path("M"+points.map(([x,y])=>x*w/21600+" "+y*h/21600).join("L")+"Z"); break;
    }
    case "cloud":
        path(
            `M${3900*w/43200} ${14370*h/43200}` +
            `A${6753*w/43200} ${9190*h/43200} 0 0 1 ${14005.13041*w/43200} ${5202.04907*h/43200}` +
            `A${5333*w/43200} ${7267*h/43200} 0 0 1 ${22456.00665*w/43200} ${3432.08565*h/43200}` +
            `A${4365*w/43200} ${5945*h/43200} 0 0 1 ${29832.93713*w/43200} ${2480.87362*h/43200}` +
            `A${4857*w/43200} ${6595*h/43200} 0 0 1 ${38318.08162*w/43200} ${5575.99952*h/43200}` +
            `A${5333*w/43200} ${7273*h/43200} 0 0 1 ${41818.38520*w/43200} ${15459.72903*h/43200}` +
            `A${6775*w/43200} ${9220*h/43200} 0 0 1 ${37404.34357*w/43200} ${30203.04875*h/43200}` +
            `A${5785*w/43200} ${7867*h/43200} 0 0 1 ${28556.00888*w/43200} ${36813.28790*h/43200}` +
            `A${6752*w/43200} ${9215*h/43200} 0 0 1 ${16480.47061*w/43200} ${39264.18542*h/43200}` +
            `A${7720*w/43200} ${10543*h/43200} 0 0 1 ${5804.93918*w/43200} ${35470.02622*h/43200}` +
            `A${4360*w/43200} ${5918*h/43200} 0 0 1 ${2113.54104*w/43200} ${25548.24821*h/43200}` +
            `A${4345*w/43200} ${5945*h/43200} 0 0 1 ${3863.61087*w/43200} ${14504.55471*h/43200}` +
            "Z");
        path(
            `M${4693*w/43200} ${26177*h/43200}` +
            `A${4345*w/43200} ${5945*h/43200} 0 0 1 ${2159.88664*w/43200} ${25379.99668*h/43200}` +
            `M${6928*w/43200} ${34899*h/43200}` +
            `A${4360*w/43200} ${5918*h/43200} 0 0 1 ${5819.70933*w/43200} ${35280.44751*h/43200}` +
            `M${16478*w/43200} ${39090*h/43200}` +
            `A${6752*w/43200} ${9215*h/43200} 0 0 1 ${15810.21419*w/43200} ${37349.98042*h/43200}` +
            `M${28827*w/43200} ${34751*h/43200}` +
            `A${6752*w/43200} ${9215*h/43200} 0 0 1 ${28560.35229*w/43200} ${36660.26837*h/43200}` +
            `M${34129*w/43200} ${22954*h/43200}` +
            `A${5785*w/43200} ${7867*h/43200} 0 0 1 ${37380.41828*w/43200} ${30089.63061*h/43200}` +
            `M${41798*w/43200} ${15354*h/43200}` +
            `A${5333*w/43200} ${7273*h/43200} 0 0 1 ${40350.21791*w/43200} ${18029.69042*h/43200}` +
            `M${38324*w/43200} ${5426*h/43200}` +
            `A${4857*w/43200} ${6595*h/43200} 0 0 1 ${38400.43577*w/43200} ${6689.65834*h/43200}` +
            `M${29078*w/43200} ${3952*h/43200}` +
            `A${4857*w/43200} ${6595*h/43200} 0 0 1 ${29819.67734*w/43200} ${2340.45280*h/43200}` +
            `M${22141*w/43200} ${4720*h/43200}` +
            `A${4365*w/43200} ${5945*h/43200} 0 0 1 ${22500.22311*w/43200} ${3330.15707*h/43200}` +
            `M${14000*w/43200} ${5192*h/43200}` +
            `A${6753*w/43200} ${9190*h/43200} 0 0 1 ${15299.86830*w/43200} ${6540.38446*h/43200}` +
            `M${4127*w/43200} ${15789*h/43200}` +
            `A${6753*w/43200} ${9190*h/43200} 0 0 1 ${3900.15211*w/43200} ${14370.34549*h/43200}` +
            "","detail","none");
        break;
    default: throw new Error("unsupported preset");
    }
}

// A20. Paint inside the cell clip before its value. No URL or document SVG.
function drawConditional(box: SVGSVGElement, rule: Conditional, w: number, h: number) {
    if (rule[0] === "light") {
        const fill = ["#F8696B", "#FFEB84", "#63BE7B"][rule[1]];
        box.append(element("circle", {"data-conditional":"light", cx:"9", cy:String(h / 2),
            r:"5.5", fill, stroke:"#475569", "stroke-width":"1"}));
        return;
    }
    const [,fraction,rgb,gradient,border] = rule;
    const width = (w - 4) * fraction;
    if (!width) return;
    const size = {x:"2", y:"2", width:String(width), height:String(h - 4)};
    box.append(element("rect", {...size, "data-conditional":"bar", fill:"#"+rgb}));
    if (gradient) {
        // A fixed eight-band approximation avoids document IDs and paint servers.
        for (let i = 1; i < 8; i++) {
            box.append(element("rect", {...size, x:String(2 + width * i / 8), width:String(width / 8),
                fill:"#FFFFFF", "fill-opacity":String(i / 10), "shape-rendering":"crispEdges"}));
        }
    }
    if (border) box.append(element("rect", {...size, fill:"none", stroke:"#"+rgb, "stroke-width":"1"}));
}

// A28. The last translucent ellipse may highlight centered lines only if
// the measured ink clears even the solid envelope of its dashed stroke.
function checkHighlight(items: SlideItem[], ctx: CanvasRenderingContext2D) {
    const last=items[items.length-1], preset=last?.preset;
    if (preset?.[0] !== "ellipse" || !preset[10] || preset[5] > .125) return;
    const [,x,y,w,h,,,,weight]=preset;
    const mask=document.createElement("canvas");
    mask.width=Math.ceil(w)+4;
    mask.height=Math.ceil(h)+4;
    const probe=mask.getContext("2d",{willReadFrequently:true});
    requireValid(!!probe && !!weight);
    const left=Math.floor(x)-2, top=Math.floor(y)-2;
    const box=element("svg",{});
    drawPreset(box,last);
    const path=box.querySelector("path")?.getAttribute("d");
    requireValid(!!path);
    probe.translate(x-left,y-top);
    probe.lineWidth=weight;
    probe.setLineDash([weight*4,weight*3]);
    probe.stroke(new Path2D(path));
    const stroke=probe.getImageData(0,0,mask.width,mask.height).data;
    let checks=0;
    for (const label of items.slice(0,-1)) {
        const [a,b,c,d]=label.rect;
        if (!label.text || a!==x || w!==c || b<=y || b+d>=y+h) continue;
        requireValid(label.align===1 && !label.runs && !label.text.includes("\n") &&
            label.insets.every(v=>v===0) && !label.underline && !label.underlines);
        setFont(ctx,label);
        const m=ctx.measureText(label.text);
        const ascent=m.fontBoundingBoxAscent, descent=m.fontBoundingBoxDescent;
        const scale=Math.min(1,d/(ascent+descent));
        const baseline=b+d/2+scale*(ascent-descent)/2;
        const dx=Math.max(m.width/2+m.actualBoundingBoxLeft,m.actualBoundingBoxRight-m.width/2);
        const dy=Math.max(y+h/2-baseline+scale*m.actualBoundingBoxAscent,
            baseline+scale*m.actualBoundingBoxDescent-y-h/2);
        requireValid(m.width>0 && m.width<=c && ++checks<=2);
        if (Math.hypot(dx,dy)+2+weight/2 <= w/2) continue;
        // The corners of an advance box need not contain ink.
        probe.resetTransform();
        probe.clearRect(0,0,mask.width,mask.height);
        setFont(probe,label);
        probe.textAlign="center";
        probe.scale(1,scale);
        probe.fillText(label.text,a+c/2-left, (baseline-top)/scale);
        const ink=probe.getImageData(0,0,mask.width,mask.height).data;
        let solid=0;
        for(let i=3;i<ink.length;i+=4) {
            if(ink[i]) requireValid(stroke[i]===0);
            if(ink[i]>128) solid++;
        }
        requireValid(solid>0);
    }
}

function drawSection({ kind, items, size: dimensions, background: colors }: Section, rasters: ReturnType<typeof imagePaths>, fragment = 1) {
    const [width, height] = dimensions ?? [960, 720];
    if (kind === "pptx") {
        const slide = items as SlideItem[];
        slide.forEach((item,i) => { if (item.chevronInset) checkChevronInk(slide[i-1],item); });
    }
    const svg = element("svg", { width: String(width), height: String(height),
        viewBox: dimensions ? "0 0 " + width + " " + height : page });
    if (colors) {
        // Only six-digit RGBs accepted by validateSection, no document URLs or SVG fragments.
        svg.style.background = colors.length === 1 ? "#" + colors[0] :
            "linear-gradient(to right, #" + colors[0] + ", #" + colors[1] + ")";
    }
    const sheet = dimensions && kind === "excel" ? new SheetLines() : undefined;
    if (sheet) {
        svg.setAttribute("aria-description", "数式は再計算していません。保存値の鮮度は不明です。未保存の計算結果は「未計算」と表示します。");
    }
    const ctx = dimensions ? document.createElement("canvas").getContext("2d") : null;
    if (dimensions && kind==="pptx" && ctx) checkHighlight(items as SlideItem[],ctx);
    let plan: ReturnType<WordLines["paginate"]> | undefined;
    if (dimensions && kind === "word") {
        requireValid(!!ctx);
        plan = new WordLines().paginate(ctx, items as WordItem[], fragment);
    }
    const fragments = plan?.fragments ?? 1;
    requireValid(Number.isSafeInteger(fragment) && fragment >= 1 && fragment <= fragments);
    let imageIndex = 0;
    const outcome: DisplayResult = {status:"complete", displayedImages:0, faithfulImages:null, frames:[]};
    svg.setAttributeNS("http://www.w3.org/2000/xmlns/", "xmlns", svgNS);
    items.forEach(({ text, rect, px, bold, fill, ink, row, col, span, turn }, i) => {
        // Raster indices belong to the original item order, including images
        // from earlier and later fragments that have no SVG on this page.
        const image = (items[i] as RichItem).image;
        const gap = image && codec(image);
        const raster = image && !gap ? imageIndex++ : -1;
        const word = plan?.visible.get(i);
        if (plan && !word) return;
        const [x, y, w, h] = word?.rect ?? rect;
        const size = { width: String(w), height: String(h) };
        const box = element("svg", {
            x: String(x), y: String(y), ...size, overflow: "hidden",
            "data-order": String(i), "data-kind": kind, "data-row": String(row),
            "data-column": String(col), "data-span": String(span),
        });
        const rotation = slideRotation((items[i] as SlideItem).angle ?? turn * 5400000);
        if (rotation.degrees) box.setAttribute("transform", "rotate(" + rotation.degrees + " " + (x+w/2) + " " + (y+h/2) + ")");
        const background = element("rect", { x: "0", y: "0", ...size, fill: fill ? "#" + fill : "none" });
        const preset = (items[i] as SlideItem).preset;
        if (preset) {
            box.setAttribute("data-preset",preset[0]);
            if (preset[0] !== "textBox") drawPreset(box,items[i] as SlideItem);
        } else {
            box.append(background);
        }
        if (dimensions) {
            const item = items[i] as RichItem;
            box.setAttribute("data-row-span", String(item.rowSpan));
            if (kind === "pptx") {
                const { shadow, cellBorder } = item as SlideItem;
                if (cellBorder) {
                    // Each cell viewport contributes half of the shared stroke.
                    background.setAttribute("stroke", "#" + cellBorder);
                    background.setAttribute("stroke-width", String(((item as SlideItem).cellBorderEmu ?? 9525) / 9525));
                }
                if (shadow) {
                    const [sx, sy, radius, rgb, opacity] = shadow;
                    // The model stores slide-space shadows. CSS filters run before the box rotates.
                    const dx = shadowOffset(item as SlideItem,radius,sx * rotation.c + sy * rotation.s);
                    const dy = shadowOffset(item as SlideItem,radius,sy * rotation.c - sx * rotation.s);
                    const n = Number.parseInt(rgb, 16);
                    // DrawingML のぼかし半径を CSS の標準偏差へ近似。
                    const rgba = "rgba(" + [n >> 16, (n >> 8) & 255, n & 255, opacity].join(",") + ")";
                    box.setAttribute("filter", "drop-shadow(" + dx + "px " + dy + "px " + radius / 2 + "px " + rgba + ")");
                }
            }
            const rule = sheet && (item as SheetItem).conditional;
            if (rule) drawConditional(box, rule, w, h);
            const stripe = sheet && (item as SheetItem).stripe;
            if (stripe) {
                // One clipped stroke, independent of the number of stripe repeats.
                box.append(element("path", { d: "M0 " + h / 2 + "h" + w, stroke: "#" + stripe,
                    "stroke-width": String(h), "stroke-dasharray": "2 2", fill: "none" }));
            }
            const diagonal = sheet && (item as SheetItem).diagonal;
            if (diagonal) {
                const up = diagonal & 1 ? "M0 " + h + "L" + w + " 0" : "";
                const down = diagonal & 2 ? "M0 0L" + w + " " + h : "";
                box.append(element("path", { d: up + down, stroke: "#000000", fill: "none" }));
            }
            const cell = word && (item as WordItem).wordCell;
            if (cell) {
                for (let side = 0; side < 4; side++) {
                    const edge = cell[side] as number;
                    if (!edge) continue;
                    const stroke = Math.abs(edge) / 6;
                    const half = stroke / 2;
                    const d = ["M0 "+half+"H"+w, "M"+(w-half)+" 0V"+h,
                        "M0 "+(h-half)+"H"+w, "M"+half+" 0V"+h][side];
                    const path = element("path", {d, stroke:"#000000", "stroke-width":String(stroke), fill:"none"});
                    if (edge < 0) path.setAttribute("stroke-dasharray", stroke+" "+stroke);
                    box.append(path);
                }
            } else if (item.border) {
                background.setAttribute("stroke", sheet && (item as SheetItem).autoBorder ? "#000000" : "#64748B");
                background.setAttribute("stroke-width", "1");
                if (sheet && (item as SheetItem).mediumTop) box.append(element("path",
                    {d:"M0 1H"+w, stroke:"#000000","stroke-width":"2"}));
            }
            if (!image && (text || (sheet && (item as SheetItem).missing))) {
                requireValid(!!ctx);
                richText(box, item, ctx, sheet, word);
            }
        } else if (text) {
            const values = text.split("\n");
            // D1 の固定環境で Noto Sans CJK JP 16px の文字枠は基線の上19px・下5px。
            const baseline = (h - 24 * (values.length - 1)) / 2 + (kind === "word" ? 7 : px * 0.32);
            values.forEach((value, line) => {
                const node = element("text", {
                    x: "4", y: String(baseline + 24 * line), fill: "#" + ink,
                    "font-size": String(px), "font-weight": bold ? "700" : "400",
                    "font-family": kind === "word" ? japanese : latin, "white-space": "pre",
                });
                node.setAttributeNS("http://www.w3.org/XML/1998/namespace", "xml:space", "preserve");
                node.textContent = value;
                box.append(node);
            });
        }
        if (items[i].chart) {
            if (kind === "pptx") drawSlideChart(box, items[i].chart, w, h, ctx);
            else drawChart(box, chartSeries(items[i].chart), w, h);
        }
        if (image && gap) {
            outcome.status = "partial";
            outcome.frames.push({order:i, reason:image});
            box.setAttribute("role", "img");
            box.setAttribute("aria-label", "未対応画像 " + (i+1) + "（" + gap + "）");
            background.setAttribute("fill", "#FFF4D9");
            background.setAttribute("stroke", "#885110");
            background.setAttribute("stroke-width", "3");
            const label = element("text", {x:String(w/2),y:String(h/2), "text-anchor":"middle",
                "dominant-baseline":"central", fill:"#603600", "font-size":String(Math.min(16,w/6,h/2))});
            label.textContent = "未対応画像";
            box.append(label);
        } else if (image) {
            outcome.displayedImages++;
            const raw = rasters[raster];
            const group = element("g", {
                role: "img", "aria-label": "画像", "shape-rendering": "crispEdges",
                transform: "scale(" + w/raw.width + " " + h/raw.height + ")",
            });
            for (const [color, d] of raw.paths) {
                const fill = "#" + (color & 0xffffff).toString(16).padStart(6, "0").toUpperCase();
                const path = element("path", { fill, d });
                const opacity = color >>> 24;
                if (opacity !== 255) path.setAttribute("fill-opacity", String(opacity / 255));
                group.append(path);
            }
            box.append(group);
        }
        svg.append(box);
    });
    return {svg, fragments, outcome};
}

// R3 用。読み込みと描画を同じ一回限りの Worker で行う。
// 1 Reader につき最新の明示要求だけが待つ。全 Reader 間で FIFO に交替する。
type Load = "none" | "strict" | "trial" | "compatible" | "rejected";
interface Ticket extends Request {
    inputCharge: number;
    mode: "document" | "section" | "trial" | "display" | "compatible";
    outcome?: DisplayResult;
    trial?: TrialReport;
    compatibility?: SlideReport;
    digest?: Promise<string>;
    fonts?: string[];
    labels?: SlideItem[];
    draw?: () => ReturnType<typeof drawSection>;
    fragment: number;
    fragments: number;
    generation: number;
    position: number;
    cancelled: boolean;
    input?: ArrayBuffer;
    start(): void;
}
const waiting: Ticket[] = [];
let running: Ticket | undefined;
let managed = 0;
let peak = 0;
let executions = 0, releases = 0;

function adjust(amount: number) {
    managed += amount;
    peak = Math.max(peak, managed);
}

function dispatch() {
    if (running) return;
    const next = waiting.shift();
    if (!next) return;
    running = next;
    next.start();
}

export function validReceipt(data: any, generation: number, mode: Ticket["mode"]) {
    if (!data || data.generation !== generation ||
        !["none","strict","rejected","trial","compatible"].includes(data.load) ||
        typeof data.source !== "string" || !Number.isSafeInteger(data.capacity) ||
        data.capacity < 0 || data.capacity > 64 * mib ||
        (data.load !== "none" && !data.capacity)) return false;
    const hasPixels = Object.hasOwn(data, "pixels");
    const adjusted = data.load === "trial" || data.load === "compatible";
    if (adjusted && (mode !== data.load || typeof data.sourceSha256 !== "string" ||
            !/^[a-f0-9]{64}$/.test(data.sourceSha256) || failure.test(data.source)) ||
        !adjusted && Object.hasOwn(data,"sourceSha256") ||
        Array.isArray(data) || Object.keys(data).length !== (hasPixels ? 5 : 4) + Number(adjusted) ||
        (hasPixels && (mode === "document" || !Array.isArray(data.pixels) || failure.test(data.source)))) {
        return false;
    }
    return true;
}

// Shared presentation boundary. Each caller owns its scheduling and DOM lifetime.
export type Presentation = Pick<Ticket, "mode" | "position" | "fragment" | "trial" |
    "compatibility" | "draw" | "labels" | "fonts" | "outcome">;
export function prepareSection(t: Presentation, data: {
    source: string; load: Load; pixels?: unknown; sourceSha256?: string;
}) {
    const adjusted = data.load === "trial" || data.load === "compatible";
    const images: Raster[] = [];
    const section = validateSection(data.source, t.position, images,
        data.load === "trial", t.mode === "display", data.load === "compatible");
    requireValid(t.mode !== "compatible" || section.kind === "pptx");
    requireValid(!!(section.trial || section.compatibility) === adjusted);
    if (section.compatibility) t.compatibility = {rules: section.compatibility, sourceSha256: data.sourceSha256!};
    if (section.trial) t.trial = { ...section.trial, sourceSha256: data.sourceSha256! };
    const paths = imagePaths(images, data.pixels);
    t.draw = () => drawSection(section, paths, t.fragment);
    if (section.compatibility?.includes(chevronRule)) {
        t.labels = (section.items as SlideItem[]).filter(item=>item.chevronInset);
    }
    t.fonts = section.size || section.kind === "word" ? ['16px "Noto Sans CJK JP"', '16px "Noto Color Emoji"'] :
        section.items.some(item => item.bold) ? [font, "bold " + font] : [font];
    return section.kind;
}

export function partialNotice(t: Presentation) {
    let notice: HTMLDivElement | undefined;
    if (t.outcome?.status === "partial") {
        // Attach warning and frame together, then validate both in the same turn.
        notice = document.createElement("div");
        notice.setAttribute("role", "status");
        notice.setAttribute("aria-live","polite");
        notice.setAttribute("aria-atomic","true");
        notice.style.cssText = "padding:6px 10px;color:#603600;background:#fff4d9;font:14px/22px sans-serif;white-space:normal";
        notice.textContent = "部分表示 ・ 復号未対応の画像を枠で表示 " +
            t.outcome.frames.map(f => "要素" + (f.order+1) + "（" + codec(f.reason) + "）").join("、");
    }
    return notice;
}

export function reportNotice(t: Presentation, previous?: HTMLDivElement) {
    // 見える通知を確立してから文書を出す。画像や選択領域とは分ける。
    const partial = previous?.textContent;
    const notice = document.createElement("div");
    notice.setAttribute("role", "status");
    notice.setAttribute("aria-live", "polite");
    notice.setAttribute("aria-atomic", "true");
    notice.style.cssText = "box-sizing:border-box;padding:4px 8px;min-height:32px;" +
        "font:14px/24px sans-serif;color:#15344b;background:#fef3d4;white-space:normal";
    if (t.compatibility) notice.setAttribute("data-pptx-compatibility", "");
    notice.textContent = (t.compatibility ? slideMessage(t.compatibility) : trialMessage) +
        (partial ? "。 " + partial : "");
    return notice;
}

export function visibleNotice(notice: HTMLDivElement, svg?: SVGSVGElement) {
    requireValid(notice.isConnected && !notice.closest('[inert],[aria-hidden="true" i]') &&
        notice.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
        notice.clientWidth > 0 && notice.clientHeight > 0 &&
        notice.scrollHeight <= notice.clientHeight && notice.scrollWidth <= notice.clientWidth);
    if (svg) requireValid(notice.getBoundingClientRect().bottom <= svg.getBoundingClientRect().top);
}

export { budget, display, template, failure, font, japanese, requireValid, mib };

export class Reader {
    readonly #host: HTMLElement;
    #current?: Ticket;
    #disposed = false;
    #documentId: number | null = null;
    #requested: number | null = null;
    #position: number | null = null;
    #fragment = 0;
    #fragments = 0;
    #generation = 0;
    #committed = 0;
    #load: Load = "none";
    #optIn?: "trial" | "compatible";
    #compatibility?: SlideReport;
    #notice?: HTMLDivElement;
    #report?: TrialReport;
    #display?: DisplayResult;
    #history = 0;
    #shown?: SVGSVGElement;
    #template?: string;
    #capacity = 0;

    constructor(host: HTMLElement) { claim(host, "document"); this.#host = host; }

    get historyLength() { return this.#history; }

    snapshot() {
        return {
            ...(this.#display ? {display: structuredClone(this.#display)} : {}),
            ...(this.#compatibility ? { compatibility: structuredClone(this.#compatibility) } : {}),
            ...(this.#report ? { trial: { ...this.#report } } : {}),
            ...(this.#shown?.getAttribute("aria-description") ? { notice: "cached-values" } : {}),
            documentId: this.#documentId, position: this.#position, requested: this.#requested,
            fragment: this.#fragment, fragments: this.#fragments,
            generation: this.#generation, committed: this.#committed, load: this.#load,
            history: this.#history, live: Number(!!running), queue: waiting.length,
            reserved: managed, budget, peak, executions, releases, lastWasmBytes: this.#capacity,
        };
    }

    #alive() {
        return !this.#disposed && this.#host.isConnected && this.#host.ownerDocument === document;
    }

    open(bytes: Uint8Array, documentId: number, position: number): Promise<string> {
        return this.#open("document", bytes, documentId, position);
    }

    openDisplay(bytes: Uint8Array, documentId: number, position: number, fragment = 1): Promise<string> {
        return this.#open("display", bytes, documentId, position, fragment);
    }

    // Per-request PPTX opt-in. Strict display never retries through this method.
    openCompatible(bytes: Uint8Array, documentId: number, position: number): Promise<string> {
        return this.#open("compatible", bytes, documentId, position);
    }

    openSection(bytes: Uint8Array, documentId: number, position: number, fragment = 1): Promise<string> {
        return this.#open("section", bytes, documentId, position, fragment);
    }

    // 試験専用。明示的な要求の間だけ許可。通常の失敗からは移行しない。
    openTrial(bytes: Uint8Array, documentId: number, position: number, fragment = 1): Promise<string> {
        return this.#open("trial", bytes, documentId, position, fragment);
    }

    #open(mode: Ticket["mode"], bytes: Uint8Array, documentId: number, position: number, fragment = 1): Promise<string> {
        if (this.#disposed) return Promise.resolve("cancelled");
        // OPEN-005。同じ文書の待機中の更新では順番を継承する。
        const place = documentId === this.#documentId && this.#current ?
            waiting.indexOf(this.#current) : -1;
        const optIn = mode === "trial" || mode === "compatible" ? mode : undefined;
        if (documentId !== this.#documentId || optIn !== this.#optIn) this.clear();
        else this.cancel();
        this.#optIn = optIn;
        if (!this.#alive()) return Promise.resolve("cancelled");
        this.#load = "none";
        this.#capacity = 0;
        this.#generation++;
        if (!Number.isSafeInteger(fragment) || fragment < 1 || fragment > 64 ||
            ![documentId, position].every(n => Number.isSafeInteger(n) && n >= 0) ||
            (mode !== "document" && (position === 0 || position > 0xffffffff))) {
            return Promise.resolve("viewer:invalid");
        }
        this.#documentId = documentId;
        this.#requested = position;
        const limit = mode === "document" ? mib : sectionInputLimit;
        if (!(bytes instanceof Uint8Array) || !bytes.byteLength || bytes.byteLength > limit) {
            this.#load = "rejected";
            return Promise.resolve(bytes?.byteLength > limit ? "package:limit" : "package:invalid");
        }
        // 待機入力はコピー前に予約。実行時に同じ領域を再計上しない。
        const inputCharge = Math.max(mib, bytes.byteLength);
        if (managed + inputCharge > budget) return Promise.resolve("viewer:busy");
        adjust(inputCharge);
        let input: ArrayBuffer;
        try { input = new Uint8Array(bytes).buffer; }
        catch {
            adjust(-inputCharge);
            return Promise.resolve("viewer:failed");
        }
        return new Promise(resolve => {
            const ticket: Ticket = {
                mode, inputCharge, generation: this.#generation, position, fragment, fragments: 1, cancelled: false, input, resolve,
                start: () => this.#start(ticket),
            };
            this.#current = ticket;
            if (place < 0) waiting.push(ticket);
            else waiting.splice(place, 0, ticket);
            dispatch();
        });
    }

    #start(t: Ticket) {
        if (managed + reservation - mib > budget || !this.#alive()) {
            running = undefined;
            this.#current = undefined;
            t.input = undefined;
            adjust(-t.inputCharge);
            t.resolve(this.#alive() ? "viewer:busy" : "cancelled");
            dispatch();
            return;
        }
        // 起動前に Worker と新しい表示の共存ピーク分を一括確保。
        adjust(reservation - mib);
        executions++;
        try {
            const w = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
            t.worker = w;
            t.timer = window.setTimeout(() => this.#finish(t, t.worker ? "worker:timeout" : "viewer:timeout"), 30000);
            w.onerror = w.onmessageerror = () => {
                if (t.worker === w) this.#finish(t, "worker:failed");
            };
            w.onmessage = event => {
                if (t.worker !== w || running !== t) return;
                terminate(t);
                if (t.cancelled || !this.#alive()) return this.#finish(t, "cancelled");
                const data = event.data;
                if (!validReceipt(data, t.generation, t.mode)) return this.#finish(t, "worker:invalid");
                const adjusted = data.load === "trial" || data.load === "compatible";
                this.#capacity = data.capacity;
                // 互換の表示・通知は出所照合と明示的な確定の両方が必要。
                this.#load = adjusted ? "rejected" : data.load;
                if (failure.test(data.source)) return this.#finish(t, data.source);
                if (!adjusted && this.#load !== "strict") return this.#finish(t, "worker:invalid");
                try {
                    if (t.mode !== "document") {
                        prepareSection(t, data);
                    } else {
                        t.svg = parseSvg(data.source);
                    }
                    t.source = data.source;
                } catch {
                    return this.#finish(t, "viewer:invalid");
                }
                void this.#prepare(t);
            };
            const input = t.input!;
            t.input = undefined;
            const message = { mode: t.mode, input, generation: t.generation };
            // 転送前のコピーを WebCrypto が取り込む。待機中の複製は作らない。
            if (t.mode === "trial" || t.mode === "compatible") t.digest = sourceHash(input).catch(() => "");
            w.postMessage(t.mode !== "document" ? { ...message, position: t.position } : message, [input]);
        } catch {
            this.#finish(t, "worker:failed");
        }
    }

    async #prepare(t: Ticket) {
        const report = t.trial ?? t.compatibility;
        if (report) {
            const expected = await t.digest;
            if (running !== t) return;
            if (expected !== report.sourceSha256) return this.#finish(t, "worker:invalid");
        }
        try {
            const fonts = t.fonts ?? [font];
            await Promise.all(fonts.map(f => document.fonts.load(f)));
            for (const label of t.labels ?? []) {
                await document.fonts.load("bold "+label.px+"px "+japanese,label.text);
            }
            if (running !== t) return;
            await document.fonts.ready;
            if (running !== t) return;
            if (!fonts.every(f => document.fonts.check(f))) return this.#finish(t, "viewer:font");
        } catch {
            return this.#finish(t, "viewer:font");
        }
        if (t !== this.#current || !this.#alive()) return this.#finish(t, "cancelled");
        if (t.draw) {
            try {
                const drawn = t.draw();
                requireValid(t.fragment <= drawn.fragments && drawn.fragments <= 64);
                t.svg = drawn.svg;
                t.fragments = drawn.fragments;
                if (t.mode === "display" || t.mode === "compatible") t.outcome = drawn.outcome;
            }
            catch { return this.#finish(t, "viewer:invalid"); }
        }
        if (!t.svg) return this.#finish(t, "viewer:invalid");
        let notice = partialNotice(t);
        if (report) {
            try {
                notice = reportNotice(t, notice);
                this.#host.prepend(notice);
                visibleNotice(notice);
            } catch {
                notice?.remove();
                return this.#finish(t, "viewer:invalid");
            }
            if (running !== t || t !== this.#current || !this.#alive()) {
                notice.remove();
                return this.#finish(t, "cancelled");
            }
        }
        try {
            if (notice) this.#host.replaceChildren(notice,t.svg);
            else this.#host.replaceChildren(t.svg);
        } catch {
            notice?.remove();
            return this.#finish(t, "viewer:failed");
        }
        if (notice) {
            // 兄弟要素に依存する CSS も確定前に再検査。同一タスク内で差し戻す。
            try {
                visibleNotice(notice, t.svg);
            } catch {
                t.svg.remove();
                notice.remove();
                try {
                    if (this.#shown && this.#notice) this.#host.replaceChildren(this.#notice,this.#shown);
                    else if (this.#shown) this.#host.replaceChildren(this.#shown);
                    else this.#host.replaceChildren();
                } catch { return this.#finish(t, "viewer:failed"); }
                return this.#finish(t, "viewer:invalid");
            }
        }
        this.#display = t.outcome;
        this.#report = t.trial;
        this.#compatibility = t.compatibility;
        this.#notice = notice;
        if (t.trial) this.#load = "trial";
        if (t.compatibility) this.#load = "compatible";
        this.#position = t.position;
        this.#fragment = t.fragment;
        this.#fragments = t.fragments;
        this.#committed = t.generation;
        this.#history++;
        this.#finish(t, "ok");
    }

    #finish(t: Ticket, status: string) {
        if (running !== t) return;
        window.clearTimeout(t.timer);
        terminate(t);
        if (t.cancelled) status = "cancelled";
        let credit = reservation - mib + t.inputCharge;
        if (status === "ok") {
            if (!this.#shown) credit -= display;
            this.#shown = t.svg;
        }
        if (t.source && status === "ok") {
            if (!this.#template) credit -= template;
            this.#template = t.source;
        }
        t.input = undefined;
        t.draw = undefined;
        t.labels = undefined;
        t.source = undefined;
        t.svg = undefined;
        if (this.#current === t) this.#current = undefined;
        adjust(-credit);
        releases++;
        running = undefined;
        t.resolve(status);
        dispatch();
    }

    cancel() {
        const t = this.#current;
        if (!t) return;
        t.cancelled = true;
        this.#current = undefined;
        const index = waiting.indexOf(t);
        if (index !== -1) {
            waiting.splice(index, 1);
            t.input = undefined;
            adjust(-t.inputCharge);
            t.resolve("cancelled");
        } else if (!t.worker) {
            this.#finish(t, "cancelled");
        }
        // 開始済みの同期 WASM は終端通知まで実行枠・予約を返さない。
    }

    clear() {
        this.cancel();
        if (this.#shown) {
            const selection = this.#host.ownerDocument.getSelection?.();
            if (selection?.containsNode(this.#shown, true)) selection.removeAllRanges();
            this.#shown.remove();
            this.#shown = undefined;
            adjust(-display);
        }
        if (this.#template) {
            this.#template = undefined;
            adjust(-template);
        }
        this.#notice?.remove();
        this.#display = undefined;
        this.#notice = this.#report = undefined;
        this.#optIn = this.#compatibility = undefined;
        this.#requested = this.#position = this.#documentId = null;
        this.#fragment = this.#fragments = 0;
        this.#load = "none";
        this.#capacity = this.#committed = this.#history = 0;
    }

    destroy() {
        if (this.#disposed) return;
        this.#disposed = true;
        this.clear();
        owners.delete(this.#host);
    }
}
