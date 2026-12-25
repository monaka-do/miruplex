// Offline Playwright diagnostic. No document-controlled URLs or canvas sizes.
async ([data, records]) => {
    const check = ok => { if (!ok) throw Error("canvas invariant"); };
    const module = await WebAssembly.compile(Uint8Array.from(atob(data), c => c.charCodeAt(0)));
    check(WebAssembly.Module.imports(module).length === 0);
    const {run, result, memory} = (await WebAssembly.instantiate(module)).exports;
    const sizes = {1:[960,540,1], 2:[794,596,1], 3:[327,327,4]};
    const modes = Object.keys(records).map(Number);
    check(["1","2,3"].includes(modes.join()));
    const fits = (w,h,n) => [w,h,n].every(v => Number.isSafeInteger(v) && v>0) &&
        w<=4096 && h<=4096 && n<=32 && w*h*n<=1048576;
    check(fits(1024,1024,1) && fits(512,512,4) && !fits(513,512,4));
    check(!fits(4097,1,1) && !fits(1,1,33) && !fits(0,1,1) && !fits(1,1,1.5));
    const dispose = canvases => {
        for (const c of canvases) {
            c.remove();
            c.width = c.height = 0;
        }
    };
    let allocations = 0;
    const stats = {};
    async function draw(mode, fault) {
        const previous = [...document.body.children];
        dispose(previous);
        const pending = [];
        const [w,h,n] = sizes[mode];
        const before = allocations;
        try {
            if (!fits(w,h,fault==="over" ? 33 : n)) throw Error("over");
            const status = run(fault==="raw" ? 0 : mode, fault==="damage" ? 1 : 0);
            if (status) {
                check(status === (fault==="raw" ? 2 : 1));
                check([0,1,2,3].every(i=>result(i)===0));
                throw Error(status===2 ? "raw" : "damage");
            }
            const ptr = result(0), len = result(1);
            check(ptr>0 && len===w*h*3 && ptr+len<=memory.buffer.byteLength);
            check(result(2)===n && result(3)===records[mode].encoded && result(3)<=524288);
            const rgb = new Uint8Array(memory.buffer,ptr,len);
            const digest = await crypto.subtle.digest("SHA-256",rgb);
            check(Array.from(new Uint8Array(digest), b=>b.toString(16).padStart(2,"0")).join("")===records[mode].hash);
            const band = new ImageData(w,16);
            for (let k=0;k<n;k++) {
                const canvas = document.createElement("canvas");
                pending.push(canvas);
                allocations++;
                canvas.width=w;
                canvas.height=h;
                const ctx = canvas.getContext("2d",{willReadFrequently:true});
                for (let y=0;y<h;y+=16) {
                    const rows = Math.min(16,h-y);
                    for (let i=0,s=y*w*3;i<rows*w*4;i+=4) {
                        band.data[i]=rgb[s++];
                        band.data[i+1]=rgb[s++];
                        band.data[i+2]=rgb[s++];
                        band.data[i+3]=255;
                    }
                    ctx.putImageData(band,0,y,0,0,w,rows);
                    if (fault==="partial" && k===n-1) throw Error("partial");
                    const pixels = ctx.getImageData(0,y,w,rows).data;
                    for (let i=0,s=y*w*3;i<pixels.length;i+=4)
                        check(pixels[i]===rgb[s++] && pixels[i+1]===rgb[s++] &&
                            pixels[i+2]===rgb[s++] && pixels[i+3]===255);
                }
            }
            check(!document.body.childElementCount);
            document.body.replaceChildren(...pending);
            check(document.body.childElementCount===n);
            stats[mode] = {pixels:w*h*n, rgbaBytes:w*h*n*4, bandBytes:band.data.length,
                           wasmBytes:memory.buffer.byteLength};
        } catch (e) {
            dispose(pending);
            if (!fault || e.message!==fault) throw e;
            check(allocations-before===(fault==="partial" ? n : 0));
            check(!document.body.childElementCount);
            check([...previous,...pending].every(c=>!c.isConnected && !c.width && !c.height));
            return;
        }
        check(!fault);
    }
    for (const mode of modes) {
        for (const fault of ["over","raw","damage","partial"]) {
            await draw(mode);
            await draw(mode,fault);
        }
        await draw(mode);
    }
    dispose([...document.body.children]);
    return {stats,successes:modes.length*5,refusals:modes.length*4};
}
