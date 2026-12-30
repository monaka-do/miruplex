// A23 only. The parent supplies the trusted, locally compiled view module.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readSync} from "node:fs";
import {isAbsolute} from "node:path";
import {pathToFileURL} from "node:url";

const [view, mode] = process.argv.slice(2);
assert(process.argv.length === 4 && isAbsolute(view) && ["controls", "A", "B"].includes(mode));
const {imagePaths} = await import(pathToFileURL(view));

function receive(size) {
    const data = new Uint8Array(size);
    for (let pos = 0; pos < size;) {
        const n = readSync(0, data, pos, size - pos, null);
        assert(n > 0, "short input");
        pos += n;
    }
    assert.equal(readSync(0, new Uint8Array(1), 0, 1, null), 0, "trailing input");
    return data;
}

// Independent full counts, even where the actual view will stop early.
const seen = new Uint8Array(1 << 21); // one bit per RGB triplet
function assess(width, height, rgba) {
    assert.equal(rgba.length, width * height * 4);
    seen.fill(0);
    let colors = 0, runs = 0, previous = -1;
    for (let i = 0; i < rgba.length; i += 4) {
        assert.equal(rgba[i + 3], 255);
        const rgb = (rgba[i] << 16) | (rgba[i + 1] << 8) | rgba[i + 2];
        if (i % (4 * width) === 0 || rgb !== previous) runs++;
        previous = rgb;
        const index = rgb >>> 3, mask = 1 << (rgb & 7);
        if (!(seen[index] & mask)) {
            seen[index] |= mask;
            colors++;
        }
    }
    const sha256 = createHash("sha256").update(rgba).digest("hex");
    let accepted = true;
    try {
        const result = imagePaths([{width, height, alpha: true}], [rgba]);
        assert.equal(result.length, 1);
        assert.equal(result[0].paths.size, colors);
    } catch (error) {
        if (!(error instanceof RangeError && error.message === "image limit")) throw error;
        accepted = false;
    }
    assert.equal(accepted, runs <= 32768 && colors <= 4096);
    return {runs, colors, accepted, sha256};
}

function controls() {
    function check(width, height, sample, expected) {
        const data = new Uint8Array(width * height * 4);
        for (let i = 0; i < width * height; i++) {
            const c = sample(i);
            data[4*i] = c >>> 16;
            data[4*i + 1] = c >>> 8;
            data[4*i + 2] = c;
            data[4*i + 3] = 255;
        }
        const result = assess(width, height, data);
        assert.deepEqual([result.runs, result.colors, result.accepted], expected);
        return result;
    }
    const normal = () => check(2, 2, () => 0xffffff, [2, 1, true]);
    const rows = i => i < 32768 ? i % 2 : 1;
    const cases = {
        normal: normal(),
        runsAt: check(256, 128, rows, [32768, 2, true]),
        runsOver: check(256, 129, rows, [32769, 2, false]),
        colorsAt: check(4096, 1, i => i, [4096, 4096, true]),
        colorsOver: check(2049, 2, i => Math.min(i, 4096), [4097, 4097, false]),
        recovered: normal(),
    };
    assert.deepEqual(cases.normal, cases.recovered);
    return cases;
}

const [width, height] = mode === "A" ? [750, 1000] : [431, 574];
const report = mode === "controls" ? controls() : assess(width, height, receive(width * height * 4));
process.stdout.write(JSON.stringify(report) + "\n");
