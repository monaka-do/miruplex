// Negative control of the verifier, independent of the production Wasm instance.
import assert from 'node:assert/strict';
const inspect = maximum => {
  const memory = new WebAssembly.Memory({initial:20, maximum});
  const pages = memory.buffer.byteLength / 65536;
  try {
    memory.grow(4097 - pages);
    return 'excess allowed';
  } catch (e) {
    if (!(e instanceof RangeError)) throw e;
    return 'bounded';
  }
};
const result = {4096:inspect(4096), 4097:inspect(4097)};
assert.deepEqual(result,{4096:'bounded',4097:'excess allowed'});
console.log(JSON.stringify(result));
