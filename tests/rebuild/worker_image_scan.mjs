// Chromium module Worker and main thread, same synthetic placements in both realms.
function check(value, label) {
    if (!value) throw Error(label);
}

function raster(width, height, alpha, color) {
    const bytes = new Uint8Array(width * height * (alpha ? 4 : 3));
    for (let i = 0; i < width * height; i++) {
        const n = color(i);
        bytes.set([n & 255, n >>> 8 & 255, n >>> 16 & 255], i * (alpha ? 4 : 3));
        if (alpha) bytes[4*i+3] = n >>> 24;
    }
    return [{width, height, alpha}, bytes];
}

// Independent count by comparing adjacent samples, with separate sets per placement.
function count(rows) {
    let colors = 0, runs = 0;
    for (const [{width, alpha}, bytes] of rows) {
        const step = alpha ? 4 : 3, seen = new Set();
        let last;
        for (let i = 0; i < bytes.length; i += step) {
            const key = bytes.subarray(i, i + step).join(',');
            if (i % (width * step) === 0 || key !== last) runs++;
            last = key;
            seen.add(key);
        }
        colors += seen.size;
    }
    return {runs, colors};
}

export async function controls() {
    const {imagePaths, checkImagePixels} = await import('./view.js');
    const scan = checkImagePixels ?? imagePaths;
    const one = raster(1, 1, false, () => 0);
    const cases = [[one], [raster(4, 2, true, i => [0,0,0x80000000,0xff000000][i%4])],
        [raster(4, 2, false, () => 1), one, one], [raster(2,1,true,i=>i)]];
    for (const colors of [true,false]) {
        const w = 256, h = colors ? 16 : 128;
        const value = i => colors ? i : i%2;
        const exact = raster(w,h,false,value);
        cases.push([raster(w,h-1,false,value),raster(w-1,1,false,value)], [exact], [exact,one]);
    }
    function result(fn, images, pixels) {
        try {
            const out = fn(images,pixels);
            return out ? out.map(x=>Array.from(x.paths)) : 'ok';
        } catch (e) { return e.name + '/' + e.message; }
    }
    const manifest = [];
    for (const rows of cases) {
        const {runs, colors} = count(rows);
        const images = rows.map(r=>r[0]), pixels = rows.map(r=>r[1]);
        const limit = runs > 32768 || colors > 4096;
        globalThis.pathWrites = 0;
        const r = result(scan,images,pixels);
        const writes = globalThis.pathWrites;
        if (limit) check(r === 'RangeError/image limit', 'limit');
        else {
            check(checkImagePixels ? r === 'ok' : Array.isArray(r), 'accepted');
            check(writes === (checkImagePixels ? 0 : runs), 'Worker path generation');
        }
        if (checkImagePixels) check(!writes, 'rejected path generation');
        const drawing = result(imagePaths,images,pixels);
        check(limit ? drawing === r : Array.isArray(drawing), 'drawing');
        manifest.push([runs,colors,drawing]);
    }
    const p = one[1], img = one[0];
    for (const [images,pixels] of [[[],[]],[[img],[]],[[img],null],[[img],[new Uint8Array(2)]],
        [[img],[new Uint8Array(4)]],[[img],[new Uint8Array(4).subarray(1)]],[[img],[[1,2,3]]]]) {
        const error = result(scan,images,pixels);
        check(typeof error === 'string' && error.includes('/') && error === result(imagePaths,images,pixels), 'invalid');
        manifest.push(error);
    }
    check(result(scan,[img],[p]) instanceof Array || checkImagePixels && result(scan,[img],[p])==='ok','recovery');
    check(result(imagePaths,[],undefined).length===0,'empty');
    const hash = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(manifest)));
    return {digest:Array.from(new Uint8Array(hash)).join('.'), mode:checkImagePixels?'check':'paths'};
}

export async function timer(worker) {
    const m = await import('./view.js');
    const fn = worker && m.checkImagePixels || m.imagePaths;
    const [image,bytes] = raster(256,128,false,i=>i%2);
    const images=[image], pixels=[bytes];
    return n=>{
        const start=performance.now();
        for(let i=0;i<n;i++) fn(images,pixels);
        return (performance.now()-start)/n;
    };
}
if (typeof document === 'undefined') {
    const run=await timer(true);
    self.onmessage=e=>postMessage(run(e.data));
    postMessage('ready');
}
