// R2 synthetic loader only. One active worker, including its shutdown interval.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {once} from 'node:events';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {Worker, isMainThread, parentPort, workerData} from 'node:worker_threads';

const cap = 64 << 20;
if (isMainThread) {
    const bytes = readFileSync('target/rebuild-vertical/wasm32-unknown-unknown/release/examples/wasm.wasm');
    const wasm = createHash('sha256').update(bytes).digest('hex');
    const module = new WebAssembly.Module(bytes);
    assert.deepEqual(WebAssembly.Module.imports(module), []);
    const cases = [];
    const summary = {strict:0, rejected:0, cancelled:0, exited:0};
    for (const {name, expected, size} of JSON.parse(readFileSync(0, 'utf8'))) {
        const worker = new Worker(new URL(import.meta.url), {
            workerData: {module, path:join(process.argv[2], name), size, cancel:expected === 'cancelled'}
        });
        const exit = once(worker,'exit');
        const messages = [];
        worker.on('message', message => {
            messages.push(message);
            if (message.status === 'cancelled') void worker.terminate();
        });
        const [code] = await exit;
        assert.equal(code, expected === 'cancelled' ? 1 : 0, name);
        assert.equal(messages.length, 1, name);
        const [{status, linear}] = messages;
        assert.equal(status, expected, name);
        assert(linear > 0 && linear <= cap);
        summary[status]++;
        summary.exited++;
        cases.push({name, status, size, linear, exit:code});
    }
    console.log(JSON.stringify({
        wasm, cases, summary, peakLinearBytes:Math.max(...cases.map(row => row.linear)),
        // Linux ru_maxrss is process-wide, includes the harness and all workers.
        peakRssBytes:process.resourceUsage().maxRSS * 1024
    }, null, 2));
} else {
    const {module, path, size, cancel} = workerData;
    const e = new WebAssembly.Instance(module).exports;
    const report = status => parentPort.postMessage({status, linear:e.memory.buffer.byteLength});
    assert.throws(() => e.memory.grow(1025 - e.memory.buffer.byteLength/65536), RangeError);
    assert.equal(e.mp_load(), 0);
    const offset = e.mp_input(size);
    if (size > 1 << 20) {
        assert.equal(offset, 0);
        assert.equal(e.mp_load(), 0);
        report('rejected');
    } else {
        assert(offset > 0);
        const input = readFileSync(path);
        assert.equal(input.length, size);
        new Uint8Array(e.memory.buffer, offset, size).set(input);
        assert.equal(e.mp_input(1), 0);
        if (cancel) {
            // Deterministic cancellation point after input allocation, before synchronous parsing.
            parentPort.once('message', () => assert.fail('cancelled request resumed'));
            report('cancelled');
        } else {
            const result = e.mp_load();
            assert([1,2].includes(result));
            assert.equal(e.mp_load(), 0);
            assert.equal(e.mp_input(1), 0);
            assert.equal(e.mp_output(), 0);
            report(result === 1 ? 'strict' : 'rejected');
        }
    }
}
