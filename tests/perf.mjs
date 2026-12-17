// Release A/B timings and a separate, instrumented diagnostic pass.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {join} from "node:path";
import {performance} from "node:perf_hooks";

const [base, current, instrumented, out] = process.argv.slice(2);
const now = () => performance.now();
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const builds = [base, current, instrumented].map(path => {
    const bytes = readFileSync(path);
    return {module: new WebAssembly.Module(bytes), hash: sha(bytes), size: bytes.length};
});
for (const build of builds.slice(0, 2)) {
    assert.deepEqual(WebAssembly.Module.imports(build.module), [], "Unexpected release imports");
}

// Charge elapsed time only to the innermost scope. Recursive shape trees and
// nested ZIP/XML operations must not also count towards the enclosing scope.
function recorder(module) {
    const stack = [], profile = {};
    let last = 0, ms, calls;
    for (const entry of WebAssembly.Module.imports(module)) {
        assert.equal(entry.module, "profile");
        const name = entry.name;
        profile[name] = enter => {
            const end = now();
            if (stack.length) ms[stack.at(-1)] += end - last;
            if (enter) {
                stack.push(name);
                calls[name]++;
            } else {
                assert.equal(stack.pop(), name);
            }
            last = end;
        };
    }
    assert.ok(Object.keys(profile).length, "No stage imports");
    return {
        profile,
        start() {
            ms = Object.fromEntries(Object.keys(profile).map(key => [key, 0]));
            calls = {...ms};
        },
        finish() {
            assert.equal(stack.length, 0);
            return {ms, calls};
        }
    };
}

const trace = recorder(builds[2].module);
const inputs = JSON.parse(readFileSync(join(out, "cases.json"), "utf8")).map(c => {
    const data = readFileSync(join(out, c.name + ".pptx"));
    return {...c, data, hash: sha(data)};
});

function run(index, deck, verify = false) {
    const api = new WebAssembly.Instance(builds[index].module, {profile: trace.profile}).exports;
    const digest = verify ? createHash("sha256") : null;
    const ms = {};
    const read = len => {
        const buf = Buffer.from(api.memory.buffer, api.output_buffer(), len);
        digest?.update(buf);
        const reply = JSON.parse(buf.toString("utf8"));
        assert.ok(!reply.error, reply.error);
        return reply;
    };
    let start = now();
    const ptr = api.input_buffer(deck.data.length);
    assert.ok(ptr);
    new Uint8Array(api.memory.buffer, ptr, deck.data.length).set(deck.data);
    ms.copy = now() - start;
    start = now();
    const length = api.open_deck();
    ms.open = now() - start;
    assert.equal(read(length).count, deck.slides.length);
    ms.json_decode = 0;
    ms.media = 0;
    for (const [i, scene] of deck.slides.entries()) {
        start = now();
        const len = api.inspect_slide(i);
        ms[scene] = now() - start;
        start = now();
        const slide = read(len);
        ms.json_decode += now() - start;
        assert.ok(slide.svg?.startsWith("<svg"));
        for (let id = 0; id < slide.media; ++id) {
            start = now();
            const size = api.image_bytes(id);
            ms.media += now() - start;
            assert.ok(size > 0);
            if (digest) digest.update(Buffer.from(api.memory.buffer, api.output_buffer(), size));
        }
    }
    ms.total = Object.values(ms).reduce((a, b) => a + b, 0);
    return {ms, capacity: api.memory.buffer.byteLength, hash: digest?.digest("hex")};
}

const results = {node: process.version, builds: builds.map(({hash, size}) => ({hash, size})), cases: {}};
for (const deck of inputs) {
    const a = run(0, deck, true), b = run(1, deck, true);
    trace.start();
    const profiled = run(2, deck, true);
    const {calls} = trace.finish();
    assert.equal(profiled.hash, b.hash, "Profiling changed the response or media");
    for (const name of deck.required) assert.ok(calls[name] > 0, "Missing stage " + name);
    // These fixed decks reuse one layout, master and theme. Guard the work
    // itself even when a noisy timing sample would hide repeated parsing.
    assert.ok(calls.xml_parse <= deck.maxXmlParses,
        deck.name + ": XML parses " + calls.xml_parse + " exceed " + deck.maxXmlParses);
    const rows = [], stages = [];
    // AB, BA, AB, BA. Warm all three modules, discard those samples.
    for (let i = -6; i < 32; ++i) {
        const pair = [];
        for (const k of (i % 2 ? [1, 0] : [0, 1])) pair[k] = run(k, deck);
        if (i >= 0) rows.push(pair);
    }
    for (let i = -4; i < 16; ++i) {
        trace.start();
        run(2, deck);
        const sample = trace.finish();
        if (i >= 0) stages.push(sample);
    }
    results.cases[deck.name] = {input: deck.hash, outputs: [a.hash, b.hash], rows, stages};
}
writeFileSync(join(out, "wasm.json"), JSON.stringify(results));
