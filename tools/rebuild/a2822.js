// Offline diagnostic, no untrusted code or documents. Hold Worker and Canvas concurrently.
async ([module64, mode, width, height, copies, silent=false]) => {
    const assert = ok => {if (!ok) throw Error("probe rejected");};
    function workerEntry() {
        async function execute([bytes, mode, width, height, copies]) {
            const module = await WebAssembly.compile(bytes);
            if (WebAssembly.Module.imports(module).length) throw Error("imports");
            const {memory,run,result,budget} = (await WebAssembly.instantiate(module)).exports;
            if (run(0,0)!==2 || result(1)!==0 || run(mode,1)!==1 || result(1)!==0)
                throw Error("preflight");
            for (const n of [4,5]) {
                if (budget(1024,1024,n,1,1,0,0,0)!==Number(n===4)) throw Error("document");
            }
            const start = performance.now();
            if (run(mode,0)!==0 || result(2)!==copies || result(1)!==width*height*3 ||
                result(3)>524288 || memory.buffer.byteLength>67108864) throw Error("budget");
            const elapsed = performance.now()-start;
            const rgb = new Uint8Array(memory.buffer,result(0),result(1));
            // Hold the decoder's memory while the main thread draws one RGBA surface per placement.
            self.held = {module, memory, rgb};
            const planes = Array.from({length:copies},()=>rgb.slice());
            self.postMessage({planes, elapsed, linear:memory.buffer.byteLength, png:result(3)},
                planes.map(p=>p.buffer));
        }
        self.onmessage = ({data}) => {
            if (!data.silent) execute(data.args).catch(()=>self.postMessage({failed:true}));
        };
    }
    assert(width*height*copies<=1048576 && copies<=32);
    const url = URL.createObjectURL(new Blob(["("+workerEntry.toString()+")()"],{type:"text/javascript"}));
    const worker = new Worker(url);
    URL.revokeObjectURL(url);
    let timer;
    const response = new Promise((resolve,reject)=>{
        timer = setTimeout(()=>reject(Error("worker timeout")),silent ? 150 : 10000);
        worker.onmessage = e=>e.data?.failed ? reject(Error("worker failed")) : resolve(e.data);
        worker.onerror = worker.onmessageerror = ()=>reject(Error("worker error"));
        const bytes = Uint8Array.from(atob(module64), c=>c.charCodeAt(0));
        worker.postMessage({silent,args:[bytes,mode,width,height,copies]});
    });
    const {planes,elapsed,linear,png} = await response.catch(error=>{
        worker.terminate();
        window.stopped = true;
        throw error;
    }).finally(()=>clearTimeout(timer));
    const band = new ImageData(width,16);
    for (const plane of planes) {
        const canvas = document.createElement("canvas");
        canvas.width=width;
        canvas.height=height;
        const ctx = canvas.getContext("2d",{willReadFrequently:true});
        for (let y=0;y<height;y+=16) {
            const rows = Math.min(16,height-y);
            for (let i=0,s=y*width*3;i<rows*width*4;i+=4) {
                band.data[i]=plane[s++];
                band.data[i+1]=plane[s++];
                band.data[i+2]=plane[s++];
                band.data[i+3]=255;
            }
            ctx.putImageData(band,0,y,0,0,width,rows);
        }
        assert(ctx.getImageData(0,0,1,1).data[3]===255);
        document.body.append(canvas);
    }
    window.held={worker,planes,band};
    return {linear,png,workerMs:elapsed,rgb:planes.reduce((s,p)=>s+p.byteLength,0),
            canvas:width*height*document.body.childElementCount*4,band:band.data.byteLength};
}
