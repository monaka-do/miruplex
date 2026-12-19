import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

test("配布用 WASM が単独で起動し、整数を受け渡せる", async () => {
  const bytes = await readFile(new URL("../dist/miruplex.wasm", import.meta.url));
  const { instance } = await WebAssembly.instantiate(bytes);
  assert.equal(instance.exports.miruplex_probe(41), 42);
  assert.equal(instance.exports.miruplex_probe(0xffffffff), 0);
});

test("WASM rejects oversized input before allocation and invalid slide access", async () => {
  const bytes = await readFile(new URL("../dist/miruplex.wasm", import.meta.url));
  const { instance: { exports: api } } = await WebAssembly.instantiate(bytes);
  const start = api.memory.buffer.byteLength;
  assert.equal(api.document_kind(), 0);
  assert.equal(api.input_buffer(64 * 1024 ** 2 + 1), 0);
  assert.equal(api.memory.buffer.byteLength, start);
  const length = api.inspect_slide(0);
  const error = JSON.parse(new TextDecoder().decode(new Uint8Array(api.memory.buffer, api.output_buffer(), length)));
  assert.equal(error.error, "NoDocument");
  assert.throws(() => api.memory.grow(4096), RangeError);
});

test("Workerの失効応答を破棄し、別の要求への応答で展開予算を戻さない", async t => {
  const {engine} = await import("../dist/engine.js");
  const {ledger, MiB} = await import("../dist/budget.js");
  const before = ledger.snapshot().owners;
  const source = {file: {}, expanded: 100};
  let active = true;
  const commands = [];
  const priorWorker = globalThis.Worker;
  t.after(() => {
    if (priorWorker === undefined) delete globalThis.Worker;
    else globalThis.Worker = priorWorker;
  });
  globalThis.Worker = class {
    constructor() {
      queueMicrotask(() => this.onmessage({data:{kind:"ready", result:42, capacity:MiB}}));
    }
    postMessage(data) {
      commands.push(data.kind);
      if (data.kind === "open") {
        assert.equal(data.prior, 100);
        this.onmessage({data:{kind:"open", capacity:MiB, info:{kind:"presentation", count:1,width:100,height:100, expanded:200}}});
      } else if (data.kind === "slide") {
        active = false;
        this.onmessage({data:{kind:"slide", index:data.index, capacity:MiB,
          requestId:1, expanded:data.requestId === 1 ? 300 : 0}});
      } else {
        this.onmessage({data:{kind:"stopped"}});
      }
    }
    terminate() { commands.push("terminated"); }
  };
  const run = id => engine.run(source, () => active, info => assert.equal(info.kind,"presentation"),
    info => { assert.equal(info.kind,"presentation"); return {kind:"slide", index:0}; }, id, () => assert.fail("stale reply published"));
  await run(1);
  assert.equal(source.expanded, 300);
  active = true;
  await assert.rejects(run(2), /EngineStopped/);
  assert.equal(source.expanded, 512*MiB);
  assert.deepEqual(commands, ["open", "slide", "slide", "terminated"]);
  assert.equal(ledger.snapshot().owners, before);
});
