// R3 合成対照。Worker の通知順を制御する。描画そのものはブラウザで別に照合する。
import assert from "node:assert/strict";
import { crc32, deflateSync, inflateSync } from "node:zlib";
import { Reader, validateSvg, Viewer } from "../../target/rebuild-next/site/view.js";

function svg(value) {
    const box = ' x="0.0000" y="0.0000" width="100.0000" height="32.0000"';
    return '<svg xmlns="http://www.w3.org/2000/svg" width="960.0000" height="720.0000" viewBox="0.0000 0.0000 960.0000 720.0000">' +
        '<svg' + box + ' viewBox="0.0000 0.0000 100.0000 32.0000" overflow="hidden" data-order="0" data-kind="word" data-row="1" data-column="1" data-span="1">' +
        '<rect' + box + ' fill="none"/><text x="4.0000" y="21.0000" font-size="16.0000" font-family="Liberation Sans" fill="#000000" xml:space="preserve">' +
        value + '</text></svg></svg>';
}
validateSvg(svg("title"));
const unsafe = [
    svg("<script/>"), svg("&#x4A;"), svg("A").replace("none","url(#copy)"),
    svg("A").replace("<rect",'<rect onload="x"'), svg("A") + "\n",
    svg("A").replace("<rect",'<image href="https://example.invalid/"/> <rect'),
];
for (const s of unsafe) assert.throws(() => validateSvg(s));

const mib = 1 << 20, tasks = [], timers = new Set();
let live = 0;
globalThis.Worker = class {
    constructor(url) {
        assert.equal(url.pathname.split("/").at(-1),"worker.js");
        assert.equal(++live, 1);
        tasks.push(this);
    }
    postMessage(msg, transfer) {
        if (msg.mode === "section" || msg.mode === "trial") assert(Number.isSafeInteger(msg.position) && msg.position > 0);
        else assert.equal(msg.mode,"document");
        assert.deepEqual(transfer, [msg.input]);
        this.input = structuredClone(msg, {transfer});
    }
    answer(source, load = "strict", generation = this.input.generation) {
        this.onmessage({data: {source, load, generation, capacity: 2*mib}});
    }
    terminate() {
        assert(!this.closed);
        this.closed = true;
        assert.equal(--live, 0);
    }
};
class Element {
    children = [];
    attrs = {};
    constructor(name) { this.name = name; }
    getAttribute(key) { return this.attrs[key]; }
    setAttribute(key, value) { this.attrs[key] = value; }
    setAttributeNS(ns, key, value) { this.setAttribute(key, value); }
    append(node) { this.children.push(node); }
    remove() { this.removed = true; }
    getBoundingClientRect() { return {top:32,bottom:32}; }
}
let selection = null;
globalThis.document = {
    createElement(name) {
        assert.equal(name, "canvas");
        return { getContext: () => ({ measureText: text => ({
            width: text.length * 16, fontBoundingBoxAscent: 19, fontBoundingBoxDescent: 5,
        }) }) };
    },
    createElementNS: (ns, name) => new Element(name),
    fonts: { load() {}, check: () => true },
    getSelection: () => ({ containsNode: node => node === selection, removeAllRanges() { selection = null; } }),
};
globalThis.window = {
    setTimeout(fn) { timers.add(fn); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
};
const host = () => ({isConnected:true, ownerDocument:document, replaceChildren(svg){ this.svg=svg; }});
const input = Uint8Array.of(42), slot = host(), reader = new Reader(slot);
assert.throws(()=>new Viewer(slot),/ownership/);
assert.throws(()=>new Viewer(host()),/ownership/);
assert.throws(()=>new Reader(slot),/ownership/);
const open = (page, doc = 1, owner = reader) => owner.open(input, doc, page);
const current = () => tasks.at(-1);
const state = () => reader.snapshot();
const text = () => slot.svg?.removed ? "" : slot.svg?.children[0].children[1].textContent;
const check = (pos, value, history) => {
    assert.equal(state().position, pos);
    assert.equal(text(), value);
    assert.equal(reader.historyLength, history);
    assert.equal(state().live, 0);
    assert.equal(state().queue, 0);
    assert.equal(state().reserved, value ? 34*mib : 0);
    assert.equal(state().executions, state().releases);
};

const first = open(5);
current().answer(svg("five"));
assert.equal(await first,"ok");
check(5,"five",1);
const failed = open(6);
current().answer("layout:unsupported");
assert.equal(await failed,"layout:unsupported");
assert.equal(state().load,"strict");
assert.equal(state().requested,6);
assert.equal(state().committed,1);
check(5,"five",1);

// 取消時は処理中の予約と位置を保持。待機中の入力も受付時の内容を固定。
const retry = open(6), late = current(), seventh = open(7);
input[0] = 9;
assert.equal(current(), late);
assert.equal(state().queue,1);
assert.equal(state().reserved,(34+122+1)*mib);
late.answer(svg("six"));
assert.equal(await retry,"cancelled");
assert.equal(new Uint8Array(current().input.input)[0],42);
current().answer(svg("seven"));
assert.equal(await seventh,"ok");
late.answer(svg("late"));
late.onerror();
check(7,"seven",2);
assert.equal(state().generation,state().committed);

const stale = open(8), old = current();
selection = slot.svg;
const changed = open(1,2);
assert.equal(selection,null);
assert.equal(text(),"");
assert.equal(state().position,null);
assert.equal(state().history,0);
old.answer(svg("old"));
assert.equal(await stale,"cancelled");
current().answer("package:unsupported","rejected");
assert.equal(await changed,"package:unsupported");
assert.equal(state().load,"rejected");
check(null,"",0);

const pending = open(2,2), old2 = current();
reader.clear();
assert.equal(state().reserved,122*mib);
old2.answer(svg("late"));
assert.equal(await pending,"cancelled");
check(null,"",0);

const good = open(1);
current().answer(svg("valid"));
assert.equal(await good,"ok");
for (const s of unsafe) {
    const result = open(2);
    current().answer(s);
    assert.equal(await result,"viewer:invalid");
    check(1,"valid",1);
}
for (const [load,gen] of [["rejected",undefined],["strict",0]]) {
    const result = open(2);
    current().answer(svg("bad"),load,gen);
    assert.equal(await result,"worker:invalid");
    check(1,"valid",1);
}

const deferred = Promise.withResolvers();
document.fonts.load = () => deferred.promise;
const delayed = open(2);
current().answer(svg("not ready"));
reader.cancel();
deferred.resolve();
assert.equal(await delayed,"cancelled");
check(1,"valid",1);
document.fonts.load = () => Promise.reject(Error("missing"));
const missing = open(2);
current().answer(svg("undisplayed"));
assert.equal(await missing,"viewer:font");
check(1,"valid",1);
document.fonts.load = () => Promise.resolve();

const timeout = open(2), expired = current();
assert.equal(timers.size,1);
[...timers][0]();
expired.answer(svg("expired"));
assert.equal(await timeout,"worker:timeout");
check(1,"valid",1);

// 別文書の明示要求を先着順に処理。待機中の取消は Worker を作らず精算。
const other = new Reader(host()), queued = new Reader(host());
const a = open(3), b = open(1,3,other), c = open(1,4,queued), d = open(4);
assert.equal(state().queue,3);
const b2 = open(2,3,other);
assert.equal(await b,"cancelled");
assert.equal(state().queue,3);
queued.destroy();
assert.equal(await c,"cancelled");
assert.equal(state().queue,2);
current().answer(svg("three"));
assert.equal(await a,"cancelled");
current().answer(svg("other"));
assert.equal(await b2,"ok");
assert.equal(other.historyLength,1);
current().answer(svg("four"));
assert.equal(await d,"ok");
other.destroy();
check(4,"four",2);

const many = Array.from({length:3},() => new Reader(host()));
for (const r of many) {
    const result = open(1,5,r);
    current().answer(svg("retained"));
    assert.equal(await result,"ok");
}
assert.equal(state().reserved,4*34*mib);
const before = tasks.length;
assert.equal(await open(5),"viewer:busy");
assert.equal(tasks.length,before);
for (const r of many) r.destroy();
check(4,"four",2);

// P1/X1/D1 は R3 と世代・終端を共有。通知の経路、位置、JSON の各境界を個別に検査する。
const section = p => reader.openSection(input, 1, p);
const shape = {text:"HEAD", rect:[96,288,384,96], px:32, bold:true, fill:"12ABEF",
               ink:"FFFFFF", row:0, col:0, span:0, turn:1};
const encode = (item={}, kind="pptx", position=2) =>
    JSON.stringify({kind,position,items:[{...shape,...item}]});
const valid = encode();
for (const p of [0, -1, 1.5, NaN, 2**32, "1", undefined]) {
    assert.equal(await section(p),"viewer:invalid");
    check(4,"four",2);
}
const pendingDoc = open(3), selected = section(2);
current().answer(svg("stale"));
assert.equal(await pendingDoc,"cancelled");
assert.equal(current().input.mode,"section");
assert.equal(current().input.position,2);
current().answer(valid);
assert.equal(await selected,"ok");
check(2,"HEAD",3);
const panel = slot.svg.children[0];
assert.equal(panel.attrs.transform,"rotate(90 288 336)");
assert.equal(panel.children[0].attrs.fill,"#12ABEF");
assert.equal(panel.children[1].attrs["font-weight"],"700");
assert.equal(panel.children[1].attrs.fill,"#FFFFFF");
const suppressed = section(1);
current().answer("meaning:suppressed");
assert.equal(await suppressed,"meaning:suppressed");
assert.equal(state().load,"strict");
check(2,"HEAD",3);
const unsafeSections = [
    svg("wrong route"), valid + "x", valid.replace("{", '{"position":1,'),
    valid.replace('"text"', '"te\\u0078t":"hidden","text"'),
    valid.replace('"items"', '"more":1,"items"'), encode({href:"x"}), encode({ink:undefined}),
    encode({}, "word", 1), encode({}, "unknown"), encode({turn:0, row:1}, "word"),
    encode({turn:0, row:1, col:16385}, "excel"), encode({turn:0, row:1048577, col:1}, "excel"),
    encode({row:1}), encode({bold:1}), encode({ink:"#AAAAAA"}), encode({fill:"abc123"}),
    encode({fill:"url(#a)"}), encode({text:[]}), encode({text:"\x01"}), encode({text:"\uD800"}),
    encode({px:0}), encode({px:97}), valid.replace('"px":32','"px":1e999'),
    encode({rect:[0,0,10]}), encode({rect:[0,0,"30",40]}), encode({rect:[0,0,0,96]}),
    encode({rect:[0,0,384,96]}), encode({turn:4}), encode({turn:0.5}), encode({},"word"),
    encode({text:"x".repeat(256*1024+1)}), encode({text:"😀".repeat(65537)}),
    encode({text:"\n".repeat(4096), turn:0},"word"), valid + " ".repeat(mib),
    JSON.stringify({kind:"pptx", position:2, items:Array(4097).fill(shape)}),
];
for (const s of unsafeSections) {
    const result = section(2);
    current().answer(s);
    assert.equal(await result,"viewer:invalid");
    check(2,"HEAD",3);
}
const literal = ' 😀  "<script /> :,[]\\ ';
const paragraph = {...shape, text:literal+"\n\n後", rect:[0,0,960,72], turn:0, fill:null,
                   px:16, ink:"000000", bold:false};
const word = section(2);
current().answer(JSON.stringify({kind:"word", position:2, items:[
    paragraph, {...paragraph,text:"",rect:[0,72,960,24]},
]}));
assert.equal(await word,"ok");
check(2,literal,4);
const [para,empty] = slot.svg.children;
assert.deepEqual(para.children.map(n => n.name),["rect","text","text","text"]);
assert.deepEqual(para.children.slice(1).map(n => n.textContent),[literal,"","後"]);
assert.deepEqual(para.children.slice(1).map(n => n.attrs.y),["19","43","67"]);
assert.equal(para.children[1].attrs["xml:space"],"preserve");
assert.equal(para.children[1].attrs["white-space"],"pre");
assert.equal(empty.children.length,1);
const staleSection = section(2), back = open(4);
current().answer(valid);
assert.equal(await staleSection,"cancelled");
assert.equal(current().input.mode,"document");
current().answer(svg("four"));
assert.equal(await back,"ok");
check(4,"four",5);

// 可変面の閉じた書式。画像は 2×1 の RGB PNG と同順の画素配列。
const rich = {...paragraph, rect:[0,0,100,72], text:"文字列\n二行目のテスト",
              line:24, italic:true, align:2, border:true, rowSpan:0, image:null};
const bodyWord = {...rich, text:"文字列", line:0, border:false, flow:[1,0,900], paging:[0,1,0,72,1,0]};
const richSource = (item={}, kind="word", size=[780,1024]) =>
    JSON.stringify({kind,position:2,size,items:[{...(kind==="word" ? bodyWord : rich),...item}]});
const png = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGMQWv3+/z8GAAx/A6oA1RltAAAAAElFTkSuQmCC";
const rgb = Uint8Array.of(18,171,239,255,254,0);
const picture = {...bodyWord,flow:[2,0,900],px:8,text:"",image:png};
// Distinct positions keep image-budget tests independent of group validation.
const imageSlot = (i,image=png) => ({...picture,image,rect:[0,16*i,32,16],
    paging:[0,i+1,16*i,16,1,0]});
const combined = JSON.stringify({kind:"word",position:2,size:[780,1024],items:[
    {...rich,flow:[2,0,900],paging:[0,1,0,72,0,0],row:1,col:1,span:1,rowSpan:1,rect:[0,0,144,72]},
    {...picture,rect:[20,100,20,10],paging:[0,2,100,10,1,0]},
]});
const cellFields = {col:3,row:2,span:2,rowSpan:3,wrap:false,missing:false};
const book = richSource(cellFields,"excel");
const table = section(2);
current().answer(book);
assert.equal(await table,"ok");
assert.equal(state().notice,"cached-values");
assert.equal(slot.svg.attrs["aria-description"],"数式は再計算していません。保存値の鮮度は不明です。未保存の計算結果は「未計算」と表示します。");
assert.equal(slot.svg.attrs.viewBox,"0 0 780 1024");
const cell = slot.svg.children[0];
assert.equal(cell.attrs["data-row-span"],"3");
assert.equal(cell.children[0].attrs.stroke,"#64748B");
assert.equal(cell.children[1].attrs["font-style"],"italic");
assert.equal(cell.children[1].attrs["text-anchor"],"end");
assert.equal(cell.children[2].attrs.textLength,"92");
assert.equal(cell.children[2].attrs.lengthAdjust,"spacingAndGlyphs");
const slide = {...rich, text:"ABCDE", px:20, line:0, border:false, fill:"FFFFFF", insets:[10,8,20,4],
    anchor:0, shadow:[-2,4.5,7,"12ABEF",0.35]};
const badRich = [
    richSource({}, "word", null), richSource({}, "word",[24]), richSource({}, "word",[780,1024,0]),
    richSource({}, "word",[780,4097]), richSource({}, "word",[4096,4096]),
    richSource({}, "word",[90,1024]), richSource({}, "word",[780,"1024"]),
    richSource({image:undefined}), richSource({image:""}), richSource({image:png}),
    richSource({align:-1}), richSource({align:"0"}), richSource({align:3}), richSource({italic:1}),
    richSource({border:"true"}), richSource({rowSpan:1}), richSource({line:13}),
    richSource({line:"18"}), richSource({line:70}), richSource({px:0.5}),
    richSource({...cellFields,row:1048576,col:1,span:1,rowSpan:2},"excel"),
    richSource({...cellFields,row:1,col:16384,span:2},"excel"), richSource({...cellFields,row:1,col:1,span:0},"excel"),
    richSource({...slide, image:png, text:""}, "pptx"), richSource({...picture, col:1,row:1,span:1}),
    richSource({...picture, image:"data:image/png;base64,"+png}),
    richSource({...picture, image:"https://example.invalid/"}),
    richSource({...picture, image:png+"\n"}), richSource({...picture, image:png+"AAAA"}),
    richSource({...picture, image:png.replace("A1Rlt","A1Rlb")}),
    richSource({...picture, image:png.replace("AIAAAABCAIAAAB7QOjd","AIAABOICAIAAAAUySue")}),
    richSource({...picture, image:png.replace("AIAAAABCAIAAAB7QOjd","CAAAAAQACAIAAAD6ZS4T")}),
    JSON.stringify({kind:"word",position:2,size:[780,1024],items:Array.from({length:33},(_,i)=>imageSlot(i))}),
    combined.replace('"image":null', '"im\\u0061ge":null,"image":null'),
];
async function readRich(source, extra, expected) {
    const result = section(2);
    const task = current();
    task.onmessage({data:{generation:task.input.generation,capacity:mib,load:"strict",source,...extra}});
    assert.equal(await result,expected);
}
for (const source of badRich) await readRich(source,{},"viewer:invalid");
for (const pixels of [undefined, [], [rgb,rgb], [rgb.slice(1)], [Array.from(rgb)],
    [new Uint8Array(7).subarray(1)], [new Uint8ClampedArray(rgb)]]) {
    await readRich(combined, pixels ? {pixels} : {}, "viewer:invalid");
}
await readRich(valid,{pixels:[rgb]},"viewer:invalid");
await readRich(combined,{pixels:[rgb],extra:true},"worker:invalid");
await readRich("meaning:suppressed",{pixels:[rgb]},"worker:invalid");
await readRich(richSource({text:"x".repeat(24)}),{},"viewer:invalid");
assert.equal(state().notice,"cached-values");
check(2,"文字列",6);
await readRich(combined,{pixels:[rgb]},"ok");
assert(!("notice" in state()));
const group = slot.svg.children[1].children[1];
assert.equal(group.name,"g");
assert.deepEqual(group.attrs,{role:"img","aria-label":"画像","shape-rendering":"crispEdges",transform:"scale(10 10)"});
assert.deepEqual(group.children.map(n=>[n.name,n.attrs]),[
    ["path",{fill:"#12ABEF",d:"M0 0h1v1H0z"}],["path",{fill:"#FFFE00",d:"M1 0h1v1H1z"}],
]);
const staleImage = section(2), newPage = section(3), oldImage = current();
oldImage.onmessage({data:{generation:oldImage.input.generation,capacity:mib,load:"strict",source:combined,pixels:[rgb]}});
assert.equal(await staleImage,"cancelled");
current().answer("meaning:suppressed");
assert.equal(await newPage,"meaning:suppressed");
assert.equal(slot.svg.children[1].children[1],group);
check(2,"文字列",7);
const final = open(5);
reader.destroy();
current().answer(svg("discard"));
assert.equal(await final,"cancelled");
assert.equal(await open(1),"cancelled");
reader.destroy();
check(null,"",0);
assert.equal(timers.size,0);
assert.equal(live,0);
assert.equal(tasks.length,state().executions);
assert(state().peak <= state().budget);
console.log("R3 requests",JSON.stringify(state()));

const again = new Reader(slot);
reader.destroy();
assert.throws(()=>new Reader(slot),/ownership/);
again.destroy();
// Section inputs reserve their full copy, including while queued or cancelled.
{
    const large = new Uint8Array(16*mib);
    const reader = new Reader(host()), second = new Reader(host());
    assert.equal(await reader.open(large, 0, 1), "package:limit");
    assert.equal(await reader.openSection(new Uint8Array(large.length+1),0,1), "package:limit");
    const pending = reader.openSection(large,0,1);
    assert.equal(state().reserved,137*mib);
    const waiting = second.openSection(large,0,1);
    assert.equal(state().reserved,153*mib);
    second.destroy();
    assert.equal(await waiting,"cancelled");
    assert.equal(state().reserved,137*mib);
    current().answer("package:invalid", "rejected");
    assert.equal(await pending,"package:invalid");
    assert.equal(state().reserved,0);
    reader.destroy();
}

const reverse = await import("../../target/rebuild-next/site/view.js?legacy");
const legacy = new reverse.Viewer(slot);
assert.throws(()=>new reverse.Reader(slot),/ownership/);
legacy.destroy();

// Worker の実際の入口も同じ変異群で検査。モジュール読込と ABI だけを置換する。
let receive, reply, loaded, output, seenPosition, seenTrial, closed = 0;
globalThis.self = {
    addEventListener(name, listener) { assert.equal(name,"message"); receive=listener; },
    postMessage(value, options) {
        if (value.pixels) {
            assert.deepEqual(options.transfer, value.pixels.map(p=>p.buffer));
            reply=structuredClone(value, options);
            assert(value.pixels.every(p=>p.byteLength===0));
        } else reply=value;
    },
    close() { closed++; },
};
globalThis.fetch = async () => new Response(Uint8Array.of(1),{headers:{"Content-Length":"1"}});
const memory = new WebAssembly.Memory({initial:32});
WebAssembly.instantiate = async () => ({instance:{exports:{
    memory, mp_input: () => 16, mp_section_input: () => 16, mp_loaded: () => loaded, mp_output: () => 32,
    mp_trial(position) { seenTrial = position; return this.mp_section(position); },
    mp_section(position) {
        seenPosition=position;
        const bytes = new TextEncoder().encode(output);
        new Uint8Array(memory.buffer,32).set(bytes);
        return bytes.length;
    },
}}});
await import("../../target/rebuild-next/site/worker.js");
async function worker(source, expected, position=2, load=1) {
    const before=closed;
    output=source; loaded=load; reply=seenPosition=undefined;
    await receive({data:{mode:"section",generation:1,position,input:input.buffer}});
    assert.equal(closed,before+1);
    assert.equal(seenPosition,position === 2 ? 2 : undefined);
    assert.equal(reply.generation,1);
    assert.equal(reply.source,expected);
}
await worker(valid,valid);
await worker(valid,"worker:invalid",2,0);
await worker(valid,"worker:invalid",0);
await worker(valid,"worker:invalid",2**32+2);
await worker('{"meaning":"suppressed"}',"meaning:suppressed");
for (const s of unsafeSections)
    await worker(s,Buffer.byteLength(s)>mib ? "drawing:limit" : "worker:invalid");
console.log("P1/X1/D1 worker + reader",unsafeSections.length,"negative controls each");

for (const source of badRich) await worker(source,"worker:invalid");
await worker(book,book);
let bitmapClosed = 0;
globalThis.createImageBitmap = async (blob, options) => {
    assert.equal(blob.type,"image/png");
    assert.equal(Buffer.from(await blob.arrayBuffer()).toString("base64"),png);
    assert.equal(options.colorSpaceConversion,"none");
    return {width:2,height:1,close(){ bitmapClosed++; }};
};
let alpha = 255;
globalThis.OffscreenCanvas = class {
    constructor(w,h) { assert.deepEqual([w,h],[2,1]); }
    getContext() {
        return {drawImage(){}, getImageData:()=>({
            data:Uint8ClampedArray.of(18,171,239,255,255,254,0,alpha),
        })};
    }
};
await worker(combined,combined);
assert.deepEqual(reply.pixels,[rgb]);
alpha = 254;
await worker(combined,"drawing:invalid");
assert(!("pixels" in reply));
await worker(combined,"worker:invalid",2,0);
assert.equal(bitmapClosed,2);
console.log("rich worker + reader",badRich.length,"negative controls each");

// PPTX の可変面では、Worker の結果がすり替わっていても表示直前に同じ制約を課す。
const slideHost = host(), slideReader = new Reader(slideHost);
const slideSource = (changes={}) => richSource({...slide,...changes},"pptx");
async function checkSlide(source, invalid=false) {
    await worker(source,invalid ? "worker:invalid" : source);
    const old = slideHost.svg;
    const result = slideReader.openSection(input,28,2);
    current().answer(source);
    assert.equal(await result,invalid ? "viewer:invalid" : "ok");
    if (invalid) assert.equal(slideHost.svg,old);
    return slideHost.svg.children[0];
}
for (const [anchor,x,y] of [[0,"10","27.5"],[1,"45","45"],[2,"80","62.5"]]) {
    const box = await checkSlide(slideSource({anchor,align:anchor}));
    assert.equal(box.attrs.filter,"drop-shadow(-2px 4.5px 3.5px rgba(18,171,239,0.35))");
    assert.equal(box.children.length,2);
    const text = box.children[1].attrs;
    assert.deepEqual([text.x,text.y,text.textLength],[x,y,"70"]);
}
const multiline = await checkSlide(slideSource({text:"A\nB",insets:[0,0,0,22],shadow:null,fill:null}));
assert.equal(multiline.attrs.filter,undefined);
assert.deepEqual(multiline.children.slice(1).map(t=>[t.attrs.x,t.attrs.y]),[["100","19.5"],["100","44.5"]]);
await checkSlide(slideSource({text:"",insets:[4096,4096,4096,4096],shadow:[256,-256,64,"ABCDEF",1]}));
const slideGroup = items => JSON.stringify({kind:"pptx",position:2,size:[4096,2048],items});
await checkSlide(slideGroup(Array(64).fill(slide)));
const full = {...slide,text:"",rect:[0,0,4096,2048],shadow:[0,0,0,"000000",0]};
await checkSlide(slideGroup([full,full]));
const badSlides = [
    ...[{insets:undefined},{anchor:undefined},{shadow:undefined},{insets:null},{insets:[0,0,0]},
        {insets:["0",0,0,0]},{insets:[0,-1,0,0]},{text:"",insets:[0,0,4097,0]},
        {insets:[20,0,80,0]},{insets:[0,20,0,28]},{text:"A\nB",insets:[0,0,0,22.01]},
        {anchor:-1},{anchor:3},{anchor:"1"},{fill:null},{line:25},{border:true},{turn:2},
    ].map(slideSource),
    ...[false,[],[0,0,0,"AABBCC"],[0,0,0,"AABBCC",1,0],["0",0,0,"AABBCC",1],
        [-257,0,0,"AABBCC",1],[0,257,0,"AABBCC",1],[0,0,-1,"AABBCC",1],[0,0,65,"AABBCC",1],
        [0,0,0,"ffffff",1],[0,0,0,"AAAAAA) url(x)",1],[0,0,0,"AABBCC","1"],[0,0,0,"AABBCC",1.01],
        [0,0,0,"AABBCC",-0.01]].map(shadow=>slideSource({shadow})),
    richSource(slide),richSource({...slide,...cellFields,col:1,row:1,span:1},"excel"),
    slideSource().replace('"anchor":0','"anch\\u006fr":1,"anchor":0'),
    slideGroup(Array(65).fill(slide)),slideGroup([full,{...full,shadow:[-1,0,0,"000000",1]}]),
    slideGroup([full,{...full,shadow:[0,0,0.01,"000000",1]}]),
];
for (const source of badSlides) await checkSlide(source,true);
slideReader.destroy();
assert.equal(slideReader.snapshot().reserved,0);
assert.equal(live+timers.size,0);
console.log("PPTX insets + shadows",badSlides.length,"negative controls each, worker + reader");

// SpreadsheetML §18.8.1。可変面のみ実効折返し・保存値状態を受ける。
// ここでの幅は UTF-16 1単位 16px の計測器。実フォントはブラウザで検査。
const sheetHost = host(), sheetReader = new Reader(sheetHost);
const sheetItem = {...rich, ...cellFields, align:0, italic:false, wrap:true};
const sheetSource = (changes={}) => richSource({...sheetItem,...changes},"excel");
async function checkSheet(source,stage="ok") {
    await worker(source,stage==="wire" ? "worker:invalid" : source);
    const old = sheetHost.svg;
    const task = sheetReader.openSection(input,29,2);
    current().answer(source);
    assert.equal(await task,stage==="ok" ? "ok" : "viewer:invalid");
    if (stage!=="ok") assert.equal(sheetHost.svg,old);
    return sheetHost.svg.children[0];
}
const marker = await checkSheet(sheetSource({text:"",missing:true,fill:"000000"}));
assert.equal(marker.attrs["data-missing"],"true");
assert.equal(marker.attrs["aria-label"],"未計算（保存値なし）");
assert.equal(marker.attrs.role,"group");
assert.equal(marker.children[1].textContent,"未計算");
assert.equal(marker.children[1].attrs["text-decoration"],"underline");
assert.equal(marker.children[1].attrs.fill,"#FFFFFF");
assert.equal(marker.children[0].attrs.stroke,"#64748B");
const lightMarker = await checkSheet(sheetSource({text:"",missing:true,wrap:false,ink:"FFFFFF"}));
assert.equal(lightMarker.children[1].attrs.fill,"#000000");
const storedMarker = await checkSheet(sheetSource({text:"未計算"}));
assert.equal(storedMarker.attrs["data-missing"],undefined);
assert.equal(storedMarker.attrs["aria-label"],undefined);
assert.equal(storedMarker.children[1].attrs["text-decoration"],undefined);
assert.equal(storedMarker.children[1].textContent,"未計算");
assert.equal((await checkSheet(sheetSource({text:""}))).children.length,1);
for (const [value,width,expected] of [
    ["あいうえおか",5,["あいうえお","か"]],
    ["   abc  d ",4,["   a","bc  ","d "]],
    ["ab\n\ncd",4,["ab","","cd"]],
    ["\na\n",3,["","a",""]],
    ["ab👩‍💻cd",5,["ab","👩‍💻","cd"]],
    ["abか\u3099c",3,["ab","か\u3099c"]],
    ["a🇯🇵b",4,["a","🇯🇵","b"]],
]) {
    const item = await checkSheet(sheetSource({text:value,rect:[0,0,8+16*width,72]}));
    const nodes = item.children.slice(1);
    assert.deepEqual(nodes.map(n=>n.textContent),expected);
    for (const node of nodes) {
        assert.equal(node.attrs.x,"4");
        assert.equal(node.attrs.textLength,undefined);
        assert.equal(node.attrs["xml:space"],"preserve");
    }
}
const badSheets = [
    ...[{wrap:undefined},{missing:undefined},{missing:1},{wrap:0},{wrap:null},{missing:null},
        {wrap:"true"},{missing:"false"},{missing:true},{missing:true,text:"",rect:[0,0,8,50]},
        {missing:false,formula:"=1"},{image:png,text:""}].map(sheetSource),
    sheetSource().replace('"wrap":true','"wr\\u0061p":false,"wrap":true'),
    richSource({wrap:false,missing:false}),slideSource({wrap:true,missing:false}),
    encode({turn:0,col:1,row:1,wrap:false,missing:false},"excel"),
];
for (const source of badSheets) await checkSheet(source,"wire");
for (const edit of [
    {missing:true,text:"",rect:[0,0,55,24]}, {missing:true,text:"",rect:[0,0,55,24],wrap:false},
    {text:"AB",rect:[0,0,24,39]}, {text:"か\u3099",rect:[0,0,24,80]},
    {text:"👩‍💻",rect:[0,0,72,80]}, {text:"a".repeat(256*1024),rect:[0,0,24,40]},
]) await checkSheet(sheetSource(edit),"layout");
// 明示改行を含まない分割も、未保存の注記も、頁全体で同じ行数上限。
const limitItem = {...sheetItem,px:1,line:1,text:"a".repeat(2048),rect:[0,0,24,2048]};
const fullSheet = (tail=[]) => JSON.stringify({kind:"excel",position:2,size:[120,4096],
    items:[limitItem,{...limitItem,rect:[0,2048,24,2048]},...tail]});
assert.equal((await checkSheet(fullSheet())).children.length,2049);
await checkSheet(fullSheet([{...sheetItem,text:"",missing:true,rect:[24,0,96,24]}]),"layout");
await checkSheet(sheetSource({text:"再表示"}));
sheetReader.destroy();
assert.equal(sheetReader.snapshot().reserved,0);
assert.equal(live+timers.size,0);
console.log("Excel wrap + cache",badSheets.length,"wire, 7 layout negatives, worker + reader");

// CT-213. Test both section validators, then the Reader's metric-dependent layout.
// The mock advances each UTF-16 unit by 16 px; the browser suite measures real glyphs.
const flowHost = host(), flowReader = new Reader(flowHost);
const flowPage = (items,size=[200,220]) => JSON.stringify({kind:"word",position:2,size,items});
const bodyLine = {...bodyWord, rect:[32,30,64,30],flow:[1,16,190],paging:[30,1,30,30,1,0],align:0,text:"あいうえおかきくけ"};
const header = {...bodyLine,text:"上",rect:[16,0,80,20],flow:[0,0,190],paging:[30,0,0,0,0,0]};
const footer = {...header,text:"下",align:2,rect:[16,190,80,20],flow:[3,0,190]};
const flowCell = {...bodyLine, row:1, col:1, span:1, rowSpan:1, border:true, text:"表",
    rect:[16,70,80,20],flow:[2,0,190],paging:[30,2,70,20,0,0]};
const afterText = {...bodyLine,text:"次",rect:[16,100,80,30],flow:[1,0,190],paging:[30,3,100,30,1,0]};
async function checkFlow(source, stage="ok", fragment=1) {
    await worker(source,stage==="wire" ? "worker:invalid" : source);
    const old = flowHost.svg;
    const previous=flowReader.snapshot();
    const result = flowReader.openSection(input,37,2,fragment);
    assert.equal(current().input.position,2);
    current().answer(source);
    assert.equal(await result,stage==="ok" ? "ok" : "viewer:invalid");
    const snapshot=flowReader.snapshot();
    if (stage!=="ok") {
        assert.equal(flowHost.svg,old);
        for (const key of ["position","fragment","fragments","committed","history","reserved"])
            assert.equal(snapshot[key],previous[key],key);
    } else {
        assert.equal(snapshot.fragment,fragment);
        assert.equal(snapshot.position,2);
        assert(snapshot.fragments>=fragment && snapshot.fragments<=64);
    }
    return flowHost.svg.children;
}
for (const [align,first,next] of [[0,16,0],[1,48,40],[2,80,80]]) {
    const nodes = await checkFlow(flowPage([header,{...bodyLine,align},flowCell,afterText,footer]));
    assert.deepEqual(nodes.map(g=>Number(g.attrs.y)),[0,30,100,130,190]);
    assert.deepEqual(nodes.map(g=>Number(g.children[1].attrs.x)),[0,first,4,0,80]);
    const p=nodes[1];
    assert.deepEqual([p.attrs.x,p.attrs.width,p.attrs.height],["16","80","60"]);
    assert.deepEqual(p.children.slice(1).map(t=>t.textContent),["あいうえ","おかきくけ"]);
    assert.equal(Number(p.children[2].attrs.x),next);
    for (const g of nodes) for (const t of g.children.slice(1)) {
        assert.equal(t.attrs.textLength,undefined);
        assert.equal(t.attrs.lengthAdjust,undefined);
        assert.equal(t.attrs["xml:space"],"preserve");
    }
}
const flowText = (text,units,edits={}) => flowPage([{
    ...bodyLine,text,rect:[16,20,16*units,24],flow:[1,0,190],paging:[20,1,20,24,1,0],...edits
}]);
for (const [text,units,lines] of [
    ["甲乙丙。丁",3,["甲乙","丙。丁"]], ["甲乙「丙」丁",3,["甲乙","「丙」","丁"]],
    ["甲乙（丙）",3,["甲乙","（丙）"]], ["甲abc de",4,["甲abc"," de"]],
    [" 甲乙  丙 ",4,[" 甲乙 "," 丙 "]], ["甲乙か\u3099丙",3,["甲乙","か\u3099丙"]],
    ["甲乙👩‍💻丙",5,["甲乙","👩‍💻","丙"]], ["甲乙🇯🇵",4,["甲乙","🇯🇵"]],
    ...["can't","don’t","3.25","10,000","αβγδ","фраза"].map(s=>["一二三"+s+"終",s.length+1,["一二三",s+"終"]]),
]) {
    const [group]=await checkFlow(flowText(text,units));
    assert.deepEqual(group.children.slice(1).map(n=>n.textContent),lines);
}
const invalidFlow = [
    ...[undefined,null,{},[30,1,30,30,1],[30,1,30,30,1,0,0],
        ...[[-1,190,31],[0,-1,1.5,4097],[29,31],[0,-1,31,29],[8,-1,1.5],[-1,1]].flatMap(
            (bad,j)=>[...bad,null,"1",true].map(v=>bodyLine.paging.map((x,i)=>i===j?v:x)))
    ].map(paging=>flowPage([{...bodyLine,paging}])),
    flowPage([bodyLine]).replace('"paging":','"pa\\u0067ing":[30,1,30,30,1,0],"paging":'),
    flowPage([{...header,paging:[30,1,0,0,0,0]}]),
    flowPage([{...footer,paging:[30,0,0,0,1,0]}]),
    flowPage([{...header,rect:[16,11,80,20]}]),
    flowPage([header,{...bodyLine,paging:[29,1,30,30,1,0]}]),
    flowPage([bodyLine,{...afterText,paging:[30,1,100,30,1,0]}]),
    flowPage([bodyLine,{...afterText,paging:[30,3,100,30,1,41]}]),
    flowPage([{...flowCell,paging:[30,2,70,20,1,0]}]),
    flowPage([{...flowCell,paging:[30,2,70,20,0,1]}]),
    flowPage([{...flowCell,paging:[30,2,70,40,0,0]}, {...flowCell,row:2,rect:[16,90,80,20],
        paging:[30,2,90,20,0,0]}]),
    flowPage([{...flowCell,rect:[16,30,80,161],paging:[30,2,30,161,0,0]}]),
    flowPage([{...bodyLine,rect:[32,14051,64,30],paging:[30,1,14051,30,1,0]}]),
    sheetSource({paging:bodyLine.paging}), slideSource({paging:bodyLine.paging}),
    encode({paging:bodyLine.paging,turn:0},"word"),
    ...[undefined,null,{},[1,0],[1,0,190,1],["1",0,190],[true,0,190],[4,0,190],[1.25,0,190],
        [1,null,190],[1,"0",190],[1,-1,190],[1,33,190],[0,1,190],[2,1,190],[3,1,190],
        [1,0,null],[1,0,221],[1,0,59],[1,0,0],[3,0,31]].map(flow=>flowPage([{...bodyLine,flow}])),
    flowPage([bodyLine]).replace('"flow":','"fl\\u006fw":[1,0,190],"flow":'),
    flowPage([header,footer,bodyLine]),flowPage([bodyLine,header]),flowPage([bodyLine,bodyLine]),
    flowPage([bodyLine,{...flowCell,rect:[16,59,80,20],paging:[30,2,59,20,0,0]}]),
    flowPage([{...flowCell,flow:[1,0,190]}]),flowPage([{...flowCell,flow:[0,0,190]}]),
    flowPage([{...bodyLine,line:24}]),flowPage([{...bodyLine,text:""}]),
    flowPage([bodyLine,{...afterText,flow:[1,0,191]}]),
    flowPage([{...bodyLine,text:"x".repeat(16385)}]),
    sheetSource({flow:[1,0,190]}),slideSource({flow:[1,0,190]}),encode({flow:[1,0,190],turn:0},"word"),
];
for (const source of invalidFlow) await checkFlow(source,"wire");
for (const source of [
    flowText("Latin",4),flowText("a\u00a0b",2),flowText("👩‍💻",4),flowText("あ、",1),
    flowPage([{...flowCell,text:"表表表表表"}]),flowPage([{...header,text:"あ".repeat(6)}]),
    flowPage([{...bodyLine,flow:[1,16,89]}]),
    // A second page must not hide an impossible final block.
    flowPage([bodyLine,{...flowCell,rect:[16,141,80,20],paging:[30,2,141,20,0,0],text:"表表表表表"}]),
]) await checkFlow(source,"layout");
const tallWord = n => flowPage([{...bodyLine,text:"あ".repeat(n),px:1,rect:[0,0,16,1],
    flow:[1,0,4096],paging:[0,1,0,1,1,0]}],[120,4096]);
assert.equal((await checkFlow(tallWord(4096)))[0].children.length,4097);
await checkFlow(tallWord(4097),"layout");
// §17.3.1.44. 3 lines per page. The first line holds one glyph after
// indentation, all continuations hold two, including across physical pages.
const pagedParagraph = (flags=1) => flowPage([
    {...header,flow:[0,0,120]},
    {...bodyLine,text:"甲乙丙丁戊己庚辛壬癸子丑寅",rect:[32,30,16,30],
        flow:[1,16,120],paging:[30,1,30,30,flags,0]},
    {...footer,flow:[3,0,120]},
]);
async function verifyBreaks(flags,counts) {
    const expected = ["甲","乙丙","丁戊","己庚","辛壬","癸子","丑寅"];
    const all = [];
    for (let i=0; i<counts.length; i++) {
        const nodes = await checkFlow(pagedParagraph(flags),"ok",i+1);
        assert.equal(flowReader.snapshot().fragments,counts.length);
        assert.deepEqual(nodes.map(n=>n.attrs.y),["0","30","190"]);
        assert.equal(nodes[0].children[1].textContent,"上");
        assert.equal(nodes[2].children[1].textContent,"下");
        const lines = nodes[1].children.slice(1);
        assert.equal(lines.length,counts[i]);
        assert.equal(Number(nodes[1].attrs.height),counts[i]*30);
        for (const line of lines) {
            assert.equal(Number(nodes[1].attrs.x)+Number(line.attrs.x),all.length ? 16 : 32);
            assert.equal(line.attrs.textLength,undefined);
            all.push(line.textContent);
        }
    }
    assert.deepEqual(all,expected);
}
await verifyBreaks(0,[3,3,1]);
await verifyBreaks(1,[3,2,2]);
await verifyBreaks(3,[3,2,2]); // keepLines longer than a fresh page
const twoBlocks = flowPage([bodyLine,{...flowCell,rect:[16,141,80,20],paging:[30,2,141,20,0,0]}]);
assert.equal((await checkFlow(twoBlocks)).length,1);
assert.equal(flowReader.snapshot().fragments,2);
const [movedCell] = await checkFlow(twoBlocks,"ok",2);
assert.equal(movedCell.attrs.y,"30");
assert.equal(movedCell.children[1].textContent,"表");

// Paragraph + remainder on a page with room for exactly four lines.
const paragraphAt = (block,y,text,flags=1) => ({...bodyLine,text,rect:[16,y,16,30],
    flow:[1,0,150],paging:[30,block,y,30,flags,0]});
for (const [flags,firstLines,secondLines] of [[1,"一二三四","五六"],[3,"一二","三四五六"]]) {
    const parts=flowPage([paragraphAt(1,30,"一二"),paragraphAt(2,60,"三四五六",flags)]);
    for (const [i,expected] of [firstLines,secondLines].entries()) {
        const boxes=await checkFlow(parts,"ok",i+1);
        assert.equal(boxes.flatMap(n=>n.children.slice(1)).map(t=>t.textContent).join(""),expected);
    }
}
for (const [tail,counts] of [["丁", [1,3]],["丁戊己",[1,2,1]]]) {
    const chain=flowPage([paragraphAt(1,30,"甲乙"),paragraphAt(2,60,"丙",5),
        paragraphAt(3,90,"四",5),paragraphAt(4,120,tail)]);
    const result=[];
    for (const [i,count] of counts.entries()) {
        const boxes=await checkFlow(chain,"ok",i+1);
        assert.equal(boxes.length,count);
        assert.equal(boxes[0].attrs.y,"30");
        assert.equal(flowReader.snapshot().fragments,counts.length);
        result.push(...boxes.flatMap(n=>n.children.slice(1).map(t=>t.textContent)));
    }
    assert.equal(result.join(""),"甲乙丙四"+tail);
}
// §§17.3.1.15, .33, .44. A heading and three lines fit a fresh body of
// 40 px if the leading 10 px gap is dropped. With 50 px preserve the gap.
for (const [limit,start] of [[50,10],[60,20]]) {
    const block = (id,y,text,flags,before) => ({...bodyLine,px:8,text,
        rect:[10,y,16,10],flow:[1,0,limit],paging:[10,id,y,10,flags,before]});
    const lead=flowPage([block(1,20,"題",5,10),block(2,30,"甲乙丙",1,0)],[40,limit+10]);
    const boxes=await checkFlow(lead);
    assert.equal(flowReader.snapshot().fragments,1);
    assert.deepEqual(boxes.map(n=>[Number(n.attrs.y),Number(n.attrs.height)]),
        [[start,10],[start+10,30]]);
    assert.deepEqual(boxes.flatMap(n=>n.children.slice(1).map(t=>t.textContent)),["題","甲","乙","丙"]);
}
// The full plan must fit the budget even if only fragment 1 is requested.
const pageLimit = count=>flowPage([paragraphAt(1,30,"甲".repeat(count*4))]);
await checkFlow(pageLimit(64),"ok",64);
assert.equal(flowReader.snapshot().fragments,64);
await checkFlow(pageLimit(65),"layout");
await checkFlow(pagedParagraph(),"ok",2);
await checkFlow(pagedParagraph(),"layout",4);
for (const s of [book,valid,encode({turn:0},"word")]) await checkFlow(s,"layout",2);
const stable=flowReader.snapshot(), stableSVG=flowHost.svg;
for (const bad of [0,65,-1,1.5,NaN,"2",null,true]) {
    assert.equal(await flowReader.openSection(input,37,2,bad),"viewer:invalid");
}
assert.equal(flowHost.svg,stableSVG);
// Cancel after the worker has finished but before the font promise resolves.
// Even an out-of-range successor must leave the last successful fragment intact.
const saveFont=document.fonts.load;
let releaseFont;
const pendingFont=new Promise(resolve=>{ releaseFont=resolve; });
document.fonts.load=()=>pendingFont;
const interrupted=flowReader.openSection(input,37,2,3);
current().answer(pagedParagraph());
document.fonts.load=saveFont;
const successor=flowReader.openSection(input,37,2,4);
assert.equal(await interrupted,"cancelled");
current().answer(pagedParagraph());
assert.equal(await successor,"viewer:invalid");
releaseFont();
await Promise.resolve();
await Promise.resolve();
assert.equal(flowHost.svg,stableSVG);
for (const key of ["position","fragment","fragments","committed","history","reserved"])
    assert.equal(flowReader.snapshot()[key],stable[key],key);
assert.equal(flowReader.snapshot().executions,flowReader.snapshot().releases);
const [recovered] = await checkFlow(flowPage([{...bodyLine,text:"復帰"}]));
assert.deepEqual([recovered.attrs.x,recovered.attrs.y,recovered.attrs.height],["32","30","30"]);
assert.equal(flowReader.snapshot().fragments,1);
flowReader.destroy();
assert.equal(flowReader.snapshot().fragment+flowReader.snapshot().fragments,0);
assert.equal(flowReader.snapshot().reserved+live+timers.size,0);
console.log("Word flow",invalidFlow.length,"wire negatives, page breaks, 64-page budget, cancel + restore");

// 画像予算の境界。実データから PNG を生成し、各上限と 1 超過を同じ二つの入口に通す。
function u32(n) {
    const value = Buffer.alloc(4);
    value.writeUInt32BE(n);
    return value;
}
function chunk(type, bytes) {
    const body = Buffer.concat([Buffer.from(type),bytes]);
    return Buffer.concat([u32(bytes.length),body,u32(crc32(body))]);
}
// 単色黒の場合、無圧縮 DEFLATE ブロック数を指定して PNG サイズを固定する。
function storedZeros(raw, blocks) {
    assert(raw.every(n=>n===0));
    const parts = [Buffer.from([0x78,1])];
    for (let offset=0; blocks>0; blocks--) {
        const n = Math.ceil((raw.length-offset)/blocks);
        assert(n<=65535);
        parts.push(Buffer.from([Number(blocks===1),n,n>>8,~n,~n>>8]),raw.subarray(offset,offset+n));
        offset+=n;
    }
    parts.push(u32((raw.length%65521)*65536+1));
    return Buffer.concat(parts);
}
function raster(width, height, pixel=()=>0, blocks=0) {
    const packed = Buffer.alloc(3*width*height);
    for (let p=0; p<width*height; p++) packed.writeUIntBE(pixel(p),3*p,3);
    const rows = Buffer.alloc((width*3+1)*height);
    for (let y=0; y<height; y++) packed.copy(rows,y*(width*3+1)+1,y*width*3,(y+1)*width*3);
    const deflated = blocks ? storedZeros(rows,blocks) : deflateSync(rows);
    assert.deepEqual(inflateSync(deflated),rows);
    const bytes = Buffer.concat([
        Buffer.from("89504e470d0a1a0a","hex"),
        chunk("IHDR",Buffer.concat([u32(width),u32(height),Buffer.from([8,2,0,0,0])])),
        chunk("IDAT",deflated),chunk("IEND",Buffer.alloc(0)),
    ]);
    return {width,height,bytes,pixels:new Uint8Array(packed)};
}
const limitHost = host(), budgetReader = new Reader(limitHost);
let pendingBitmaps, openedImages = 0;
globalThis.createImageBitmap = async blob => {
    const expected = pendingBitmaps.shift();
    assert.deepEqual(Buffer.from(await blob.arrayBuffer()),expected.bytes);
    openedImages++;
    return {...expected,close(){ openedImages--; }};
};
globalThis.OffscreenCanvas = class {
    constructor(width, height) {
        assert(height<=16 && width*height*4<=256*1024);
        this.width=width;
    }
    getContext() {
        let data;
        return {
            drawImage(image,x,y,w,h,dx,dy,dw,dh) {
                assert.deepEqual([x,w,dx,dy,dw,dh],[0,image.width,0,0,w,h]);
                assert(y+h<=image.height);
                data = new Uint8ClampedArray(w*h*4);
                for (let i=0,j=y*w*3;i<data.length;i+=4) {
                    data[i]=image.pixels[j++]; data[i+1]=image.pixels[j++]; data[i+2]=image.pixels[j++]; data[i+3]=255;
                }
            },
            getImageData() { return {data}; },
        };
    }
};
// Distinct image payloads for a body picture and a repeated footer. On page 1
// the body picture is skipped, but the footer must still use the second raster.
const bodyBitmap=raster(1,1,()=>0x123456), footerBitmap=raster(1,1,()=>0xABCDEF);
const picturesPage=flowPage([
    paragraphAt(1,30,"甲乙丙丁"),
    {...bodyLine,text:"絵",flow:[2,0,150],rect:[40,60,60,30],paging:[30,2,60,30,1,0]},
    {...picture,image:bodyBitmap.bytes.toString("base64"),rect:[16,65,20,20],
        flow:[2,0,150],paging:[30,2,60,30,1,0]},
    {...picture,image:footerBitmap.bytes.toString("base64"),rect:[16,180,20,20],
        flow:[3,0,150],paging:[30,0,0,0,0,0]},
]);
for (const fragment of [2,1]) {
    pendingBitmaps=[bodyBitmap,footerBitmap];
    await worker(picturesPage,picturesPage);
    assert.equal(openedImages+pendingBitmaps.length,0);
    const result=budgetReader.openSection(input,12,2,fragment);
    current().onmessage({data:{...reply,generation:current().input.generation}});
    assert.equal(await result,"ok");
    assert.equal(budgetReader.snapshot().fragments,2);
    const boxes=limitHost.svg.children;
    assert.deepEqual(boxes.map(n=>n.attrs.y),fragment===1 ? ["30","180"] : ["30","35","180"]);
    assert.equal(boxes[0].children[1].textContent,fragment===1 ? "甲":"絵");
    const fills=boxes.slice(1).map(n=>n.children[1].children[0].attrs.fill);
    assert.deepEqual(fills,fragment===1 ? ["#ABCDEF"] : ["#123456","#ABCDEF"]);
}
let pairs = 0;
async function bound(images, failure) {
    const source = JSON.stringify({kind:"word",position:2,size:[780,1024],
        items:images.map((im,i)=>imageSlot(i,im.bytes.toString("base64")))});
    pendingBitmaps = images.slice();
    await worker(source,failure ?? source);
    assert.equal(openedImages,0);
    if (failure) assert(!("pixels" in reply));
    else assert.deepEqual(reply.pixels,images.map(im=>im.pixels));
    const previous = limitHost.svg;
    const result = budgetReader.openSection(input,12,2);
    // 表示側は Worker の拒否を迂回して同じ不正な値を与え、独立に遮断する。
    current().onmessage({data:{...reply,source,pixels:reply.pixels ?? images.map(im=>im.pixels),
        generation:current().input.generation}});
    assert.equal(await result,failure ? "viewer:invalid" : "ok");
    if (failure) assert.equal(limitHost.svg,previous);
    else assert.equal(limitHost.svg.children.length,images.length);
    const snapshot = budgetReader.snapshot();
    assert.equal(snapshot.live+snapshot.queue,0);
    assert.equal(snapshot.executions,snapshot.releases);
    assert.equal(snapshot.reserved,34*mib);
    pairs++;
}
const unit = raster(1,1,()=>0xffffff);
await bound(Array(32).fill(unit));
await bound(Array(33).fill(unit),"worker:invalid");
const edge = raster(4096,256);
await bound([edge]);
await bound([edge,unit],"worker:invalid");
await bound([raster(1,4096)]);
await bound([raster(1,4097)],"worker:invalid");
const half = raster(801,109,undefined,9), over = raster(3970,22,undefined,8);
assert.equal(half.bytes.length,mib/4);
assert.equal(over.bytes.length,mib/4+1);
await bound([half,half]);
await bound([half,over],"worker:invalid");
const stripes = raster(256,128,p=>p%2);
await bound([stripes]);
await bound([stripes,unit],"drawing:limit");
const palette = raster(64,64,p=>p);
await bound([palette]);
await bound([palette,unit],"drawing:limit");
budgetReader.destroy();
const released = budgetReader.snapshot();
assert.equal(released.reserved,0);
assert.equal(live+timers.size,0);
assert(released.peak<=released.budget);
console.log("rich image budgets",pairs,"worker + reader cases",JSON.stringify(released));

// 試験呼び出しだけが通知付きの応答を扱う。通常の経路と変更IDの一覧は混ぜない。
const adjustInfo = {rule:"W-DRAW-ID-01/0.2",count:4};
const adjusted = (trial = adjustInfo) => JSON.stringify({...JSON.parse(richSource()),trial});
const expectedDigest = Buffer.from(await crypto.subtle.digest("SHA-256",input)).toString("hex");
const unsafeTrial = [
    adjusted(null),adjusted({}),adjusted({...adjustInfo,rule:"W-DRAW-ID-01/0.1"}),
    ...[0,5,2.5,"2",-1,true].map(count=>adjusted({...adjustInfo,count})),
    adjusted({...adjustInfo, changes:[]}),
    adjusted().replace('"count":4','"count":2,"count":4'),
    adjusted().replace('"count":4','"c\\u006funt":2,"count":4'),
    adjusted().replace('"word"','"pptx"'),
    JSON.stringify({...JSON.parse(valid),trial:adjustInfo}),
];
async function workerTrial(source, state=2) {
    seenTrial=undefined;
    output=source;
    loaded=state;
    await receive({data:{mode:"trial",generation:2,position:2,input:input.buffer}});
    assert.equal(seenTrial,2);
    return reply;
}
assert.deepEqual(await workerTrial(adjusted()),{source:adjusted(),generation:2,
    load:"trial",capacity:2*mib,sourceSha256:expectedDigest});
assert.deepEqual(await workerTrial(valid,1),{source:valid,generation:2,load:"strict",capacity:2*mib});
assert.deepEqual(await workerTrial('{"structure":"invalid"}',0),
    {source:"structure:invalid",generation:2,load:"rejected",capacity:2*mib});
for (const s of [...unsafeTrial,adjusted()]) {
    seenTrial=undefined;
    await worker(s,"worker:invalid");
    assert.equal(seenTrial,undefined);
}
for (const s of unsafeTrial) {
    const r = await workerTrial(s);
    assert.equal(r.source,"worker:invalid");
    assert(!("sourceSha256" in r));
}
assert.equal((await workerTrial(adjusted(),0)).source,"worker:invalid");
assert.equal((await workerTrial(adjusted(),1)).source,"worker:invalid");
await worker(adjusted(),"worker:invalid",2,2);
assert.equal((await workerTrial(valid)).source,"worker:invalid");
assert.equal((await workerTrial('{"layout":"invalid"}')).load,"rejected");
const incompatiblePicture = JSON.stringify({...JSON.parse(combined),trial:adjustInfo});
pendingBitmaps=[];
assert.equal((await workerTrial(incompatiblePicture)).source,"drawing:invalid");
assert.equal(reply.load,"rejected");
assert(!("sourceSha256" in reply));
const normalCreate = document.createElement;
let showNotice=true;
document.createElement = name => {
    if (name !== "div") return normalCreate(name);
    return Object.assign(new Element(name),{isConnected:true,style:{},closest(){return null;},
        checkVisibility(){return showNotice===true || (showNotice==="first" && !this.checked++);},checked:0,clientWidth:960,scrollWidth:960,clientHeight:32,scrollHeight:32});
};
const trialHost = {...host(),prepend(n){this.prepared=n;},replaceChildren(...nodes){
    this.svg=nodes.at(-1);
    this.notice=nodes.length===2?nodes[0]:undefined;
}};
const trialReader = new Reader(trialHost);
function askTrial(source=adjusted(),extra={},fragment=1) {
    const t = trialReader.openTrial(input,42,2,fragment), task=current();
    assert.equal(task.input.mode,"trial");
    task.onmessage({data:{source,generation:task.input.generation,capacity:mib,
        load:"trial",sourceSha256:expectedDigest,...extra}});
    return t;
}
for (const p of [0,-1,0.5,2**32]) {
    assert.equal(await trialReader.openTrial(input,42,p),"viewer:invalid");
}
for (const s of [...unsafeTrial,valid]) assert.equal(await askTrial(s),"viewer:invalid");
assert.equal(await askTrial(adjusted(),{sourceSha256:"0".repeat(64)}),"worker:invalid");
assert.equal(await askTrial(adjusted(),{sourceSha256:""}),"worker:invalid");
assert.equal(await askTrial(adjusted(),{load:"strict"}),"worker:invalid");
assert.equal(await askTrial("structure:invalid"),"worker:invalid");
assert.equal(await askTrial(adjusted(),{generation:1}),"worker:invalid");
assert.equal(await askTrial(adjusted(),{changes:[]}),"worker:invalid");
const forged = trialReader.openSection(input,42,2);
current().answer(adjusted(),"trial");
assert.equal(await forged,"worker:invalid");
const fakeStrict = trialReader.openTrial(input,42,2);
current().answer(adjusted(),"strict");
assert.equal(await fakeStrict,"viewer:invalid");
showNotice=false;
assert.equal(await askTrial(),"viewer:invalid");
assert(trialHost.prepared.removed);
assert(!trialHost.svg && !trialHost.notice);
showNotice="first";
assert.equal(await askTrial(),"viewer:invalid");
assert(!trialHost.svg && !trialHost.notice);
showNotice=true;
const lateTrial = askTrial();
trialReader.cancel();
assert.equal(await lateTrial,"cancelled");
const failedTrial = askTrial();
[...timers][0]();
assert.equal(await failedTrial,"viewer:timeout");
assert.equal(trialReader.historyLength,0);
assert(!("trial" in trialReader.snapshot()));
const okTrial = askTrial();
input[0] ^= 1;
assert.equal(await okTrial,"ok");
input[0] ^= 1;
assert.equal(trialReader.historyLength,1);
assert.equal(trialReader.snapshot().load,"trial");
assert.deepEqual(trialReader.snapshot().trial,{...adjustInfo,sourceSha256:expectedDigest});
trialReader.snapshot().trial.count=0;
assert.equal(trialReader.snapshot().trial.count,4);
const notice = trialHost.notice;
assert.equal(notice.attrs.role,"status");
assert.equal(notice.attrs["aria-live"],"polite");
assert.equal(notice.textContent,"描画番号の重複を閲覧中だけ調整しました。原本は変更していません");
const pagedTrial=JSON.stringify({...JSON.parse(pagedParagraph()),trial:adjustInfo});
assert.equal(await askTrial(pagedTrial,{},2),"ok");
assert.equal(trialReader.snapshot().fragment,2);
assert.equal(trialReader.snapshot().fragments,3);
assert.equal(trialHost.svg.children[1].children[1].textContent,"己庚");
assert.equal(trialHost.notice.textContent,notice.textContent);
const pagedNotice=trialHost.notice, pagedSVG=trialHost.svg;
assert.equal(await askTrial(pagedTrial,{},4),"viewer:invalid");
assert.equal(trialHost.notice,pagedNotice);
assert.equal(trialHost.svg,pagedSVG);
assert.equal(trialReader.snapshot().fragment,2);
const backStrict = trialReader.openSection(input,42,2);
assert(pagedNotice.removed && pagedSVG.removed);
current().answer("structure:invalid","rejected");
assert.equal(await backStrict,"structure:invalid");
assert.equal(trialReader.historyLength,0);
assert(!("trial" in trialReader.snapshot()));
const passThrough = trialReader.openTrial(input,42,2);
current().answer(valid);
assert.equal(await passThrough,"ok");
assert.equal(trialReader.snapshot().load,"strict");
assert(!trialHost.notice && !("trial" in trialReader.snapshot()));
trialReader.destroy();
const trialDone = trialReader.snapshot();
assert.equal(trialDone.executions,trialDone.releases);
assert.equal(trialDone.reserved+live+timers.size,0);
assert(trialDone.peak<=trialDone.budget);
console.log("trial Worker + Reader",unsafeTrial.length,"invalid sections each",JSON.stringify(trialDone));
