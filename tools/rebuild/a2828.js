(async ([view,rows,tests]) => {
    async function digest(bytes) {
        const hash = await crypto.subtle.digest("SHA-256",bytes);
        return Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,"0")).join("");
    }
    const run = async ({data: {planes, expected, generation, fault}}) => {
        if (fault === "silent") return;
        if (fault === "exception") throw Error("control");
        function stop(reason) {
            self.postMessage({reason, generation});
        }
        if (planes.length !== expected.length || !planes.length || planes.length > 32)
            return stop("count");
        let sent = 0;
        const images = [], buffers = [];
        for (const [i, {width,height,mode,part,bytes}] of planes.entries()) {
            const ref = expected[i];
            if (mode !== ref.mode || part !== ref.part || width !== ref.width || height !== ref.height)
                return stop("binding");
            const size = width * height * 4;
            if (![width,height].every(d => Number.isInteger(d) && d > 0 && d <= 4096)
                || size > 4194304 - sent) return stop("budget");
            if (!(bytes instanceof Uint8Array) || bytes.byteLength !== size ||
                bytes.buffer.byteLength !== size) return stop("length");
            sent += size;
            for (let p=0; p<size; p+=4) {
                const a = bytes[p+3];
                if (a !== 255 && (a || bytes[p] || bytes[p+1] || bytes[p+2])) return stop("hidden");
            }
            if (await digest(bytes) !== ref.hash) return stop("digest");
            images.push({width,height,alpha:true});
            buffers.push(bytes);
        }
        try {
            imagePaths(images, buffers);
        } catch (error) {
            if (error instanceof RangeError && error.message === "image limit") return stop("paths");
            throw error;
        }
        if (fault === "cancel") return stop("cancel");
        const entries = buffers.map((bytes,i)=>({bytes,mode:planes[i].mode,part:planes[i].part}));
        if (fault === "reverse") entries.reverse();
        self.postMessage({generation, entries, sent}, buffers.map(b=>b.buffer));
    };
    const url = URL.createObjectURL(new Blob([view,"\n",digest.toString(),"\nconst handle=",run.toString(),
        ";self.onmessage=e=>handle(e).catch(()=>self.postMessage({reason:'exception'}));"],
                                           {type:"text/javascript"}));
    const results = [];
    try {
        for (const fault of tests) {
            const expected = rows.map(({encoded,...ref})=>ref);
            const planes = rows.map(({encoded,...ref})=>({...ref,
                bytes:Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))}));
            const last = planes.at(-1);
            switch (fault) {
                case "order": [planes[1],planes[2]]=[planes[2],planes[1]]; break;
                case "target": last.part++; break;
                case "hidden": last.bytes.set([1,0,0,0]); break;
                case "missing": planes.pop(); break;
                case "broken": last.bytes=last.bytes.slice(1); break;
                case "pixel": {
                    const alpha = last.bytes.findIndex((v,i)=>i%4===3 && v===255);
                    if (alpha<0) throw Error("no visible pixel");
                    last.bytes[alpha-3]^=1; break;
                }
            }
            const task = new Worker(url,{type:"module"});
            let current = 1, timer;
            try {
                const answer = await new Promise((resolve,reject)=>{
                    timer = setTimeout(()=>resolve({reason:"timeout"}),fault==="silent" ? 250 : 10000);
                    task.onmessageerror=()=>reject(Error("message"));
                    task.onerror=e=>reject(new Error(e.message));
                    task.onmessage=e=>resolve(e.data);
                    task.postMessage({planes,expected,generation:current,fault},
                                     planes.map(p=>p.bytes.buffer));
                    if (fault==="late") current++;
                });
                if (answer.reason) {
                    if ("entries" in answer || "buffers" in answer || "sent" in answer) throw Error("partial transfer");
                    results.push([answer.reason,0,0]);
                    continue;
                }
                if (answer.generation!==current) {
                    results.push(["late",answer.sent,0]);
                    continue;
                }
                if (answer.entries.length!==expected.length) throw Error("count");
                if (answer.entries.some(({mode,part},i)=>mode!==expected[i].mode || part!==expected[i].part)) {
                    results.push(["reordered",answer.sent,0]);
                    continue;
                }
                const staged=[];
                for (const [i,{bytes}] of answer.entries.entries()) {
                    const {width,height,hash}=expected[i];
                    const ctx=new OffscreenCanvas(width,height).getContext("2d");
                    ctx.putImageData(new ImageData(new Uint8ClampedArray(bytes.buffer),width,height),0,0);
                    if (await digest(ctx.getImageData(0,0,width,height).data)!==hash)
                        throw Error("canvas");
                    if (fault==="during" && i===0) current++;
                    staged.push(ctx.canvas);
                }
                results.push(current===answer.generation ? ["ok",answer.sent,staged.length]
                                                        : ["late",answer.sent,0]);
            } finally { clearTimeout(timer); task.terminate(); }
        }
        return results;
    } finally { URL.revokeObjectURL(url); }
}
)
