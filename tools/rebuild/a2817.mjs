// Node harness. Only the fixed test module is instantiated. No browser imports.
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {pathToFileURL} from "node:url";
import assert from "node:assert/strict";

const [modulePath, viewPath, format] = process.argv.slice(2);
const {imagePaths} = await import(pathToFileURL(viewPath));
const module = await WebAssembly.compile(readFileSync(modulePath));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const {memory, run, result, budget} = (await WebAssembly.instantiate(module)).exports;
const initial = memory.buffer.byteLength;
const png = format === "png";
const P = 1048576, B = 524288;
const sample = [1024,1024,4,1,B,P,0,0];
const checks = [
    [{},1], [{0:0},0], [{1:0},0], [{0:1025},0], [{0:4096,1:256},1],
    [{0:4097,1:1},0], [{1:4097,0:1},0], [{2:0},0], [{2:5},0],
    [{0:512,3:2,4:B/2},1], [{0:513,3:2,4:B/2},0], [{0:512,3:2,4:B/2+1},0],
    [{0:1,3:32,4:1},1], [{0:1,3:33,4:1},0], [{3:0},0],
    [{4:B+1},0], [{4:0},0], [{2:0xffffffff},0], [{4:0xffffffff,3:2},0],
    [{7:1,5:P-1,6:1},1], [{7:1,6:1},0], [{7:1,5:0},0],
    [{7:1,5:0xffffffff,6:1},0], [{7:1,5:0x80000000,3:2,4:1},0],
    [{7:1,5:120000,6:106929,3:4,4:66194},1], [{7:2},0]
];
for (const [changes, expected] of checks)
    assert.equal(budget(...Object.assign([...sample],changes)), expected);

function paths(rgb, width, height, count) {
    const distinct = new Set();
    let runs = 0;
    for (let i=0; i<rgb.length; i+=3) {
        const color = (rgb[i]<<16) | (rgb[i+1]<<8) | rgb[i+2];
        distinct.add(color);
        if (i%(width*3)===0 || rgb[i]!==rgb[i-3] || rgb[i+1]!==rgb[i-2] || rgb[i+2]!==rgb[i-1]) runs++;
    }
    // Count colors independently in each placement, just as the product does.
    runs *= count;
    const colors = distinct.size * count;
    let accepted = true;
    try {
        imagePaths(Array.from({length:count},()=>({width,height,alpha:false})),
                   Array.from({length:count},()=>rgb.slice()));
    } catch (e) {
        if (!(e instanceof RangeError && e.message==="image limit")) throw e;
        accepted = false;
    }
    assert.equal(accepted, runs<=32768 && colors<=4096);
    return {runs,colors,accepted};
}

const observations = {};
let refused=0, successes=0;
function reject(mode, mutation, code) {
    assert.equal(run(mode,mutation),code);
    for (let i=0;i<4;i++) assert.equal(result(i),0);
    refused++;
}
function success(mode, width, height, n) {
    assert.equal(run(mode,0),0);
    const ptr=result(0), length=result(1);
    assert.ok(ptr>0 && ptr+length<=memory.buffer.byteLength);
    assert.equal(length,width*height*3);
    assert.equal(result(2),n);
    const rgb=new Uint8Array(memory.buffer,ptr,length);
    const hash=createHash("sha256").update(rgb).digest("hex");
    const encoded=result(3);
    assert.ok(encoded>0 && encoded<=B);
    if (!observations[mode]) observations[mode] = {
        hash, encoded, pngBudget:encoded<=B,
        paths:paths(rgb,width,height,n), bytes:memory.buffer.byteLength
    };
    assert.equal(observations[mode].hash,hash);
    assert.equal(observations[mode].paths.accepted, png);
    assert.equal(observations[mode].encoded,encoded);
    successes++;
}
const mode=png?1:2;
reject(0,0,2); // original dimension rule, before decoding
let stable;
for (let pass=0; pass<5; pass++) {
    if (png) success(1,960,540,1);
    else success(2,794,596,1);
    reject(0,0,2);
    for (let j=1;j<=4;j++) reject(mode,j,1);
    reject(99,0,3);
    if (!png) {
        success(3,327,327,4);
        reject(4,0,2);
    }
    if (pass===1) stable=memory.buffer.byteLength;
    if (pass>1) assert.equal(memory.buffer.byteLength,stable);
}
const high=memory.buffer.byteLength;
assert.ok(high<=64*P);
// On a separate instance prove that the configured maximum is exactly 1024 pages.
const other=(await WebAssembly.instantiate(module)).exports.memory;
other.grow(1024-other.buffer.byteLength/65536);
assert.equal(other.buffer.byteLength,64*P);
assert.throws(()=>other.grow(1), RangeError);
console.log(JSON.stringify({initial,high,checks:checks.length,refused,successes,observations}));
