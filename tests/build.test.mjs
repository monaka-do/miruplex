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
  assert.equal(api.input_buffer(64 * 1024 ** 2 + 1), 0);
  assert.equal(api.memory.buffer.byteLength, start);
  const length = api.inspect_slide(0);
  const error = JSON.parse(new TextDecoder().decode(new Uint8Array(api.memory.buffer, api.output_buffer(), length)));
  assert.equal(error.error, "NoDocument");
  assert.throws(() => api.memory.grow(4096), RangeError);
});
