// Isolated synthetic Chromium trial. No OOXML or application inputs.
async ({png, w, h, count, cap, live, fault}) => {
    function worker() {
        self.onmessage = async ({data}) => {
            const {input, png, count, w, h, cap, live, fault} = data;
            const out = [], dst = 4*w*h, src = 1920*1080*4;
            let held = input.size, peak = held, sent = 0, decoded = 0;
            const reserve = bytes => {
                if (bytes > live-held) throw Error("memory");
                held += bytes;
                peak = Math.max(peak,held);
            };
            try {
                for (let i=0; i<count; ++i) {
                    if (fault==="cancel" && i===1) throw Error("cancel");
                    // The source dimensions are fixed in the Python generator.
                    reserve(src+dst);
                    const bmp = await createImageBitmap(input);
                    const frame = new OffscreenCanvas(w,h);
                    const ctx = frame.getContext("2d",{willReadFrequently:true});
                    try {
                        if (bmp.width!==1920 || bmp.height!==1080) throw Error("dimensions");
                        ctx.drawImage(bmp,0,0,w,h);
                    } finally {
                        bmp.close();
                        held -= src;
                    }
                    ++decoded;
                    try {
                        // The encoder allocates its Blob before the size check.
                        // This trial measures logical surfaces, not a hard RSS cap.
                        const blob = png ? await frame.convertToBlob({type:"image/png"}) : null;
                        const bytes = png ? blob.size : dst;
                        if (bytes > cap-sent) throw Error("limit");
                        reserve(png ? 2*bytes : bytes);
                        const buffer = png ? await blob.arrayBuffer() :
                            ctx.getImageData(0,0,w,h).data.buffer;
                        if (buffer.byteLength!==bytes) throw Error("length");
                        if (png) held -= bytes;
                        out.push(buffer);
                        sent += bytes;
                    } finally {
                        frame.width = frame.height = 0;
                        held -= dst;
                    }
                }
                if (held!==input.size+sent) throw Error("ledger");
                self.postMessage({out,peak,sent,decoded},out);
            } catch (e) {
                out.length=0;
                const code = e.name==="InvalidStateError" ? "invalid" : e.message;
                self.postMessage({error:code,peak,decoded,sent:0});
            }
        };
    }
    const begin=performance.now();
    const url=URL.createObjectURL(new Blob(["("+worker.toString()+")()"],{type:"text/javascript"}));
    const task=new Worker(url);
    URL.revokeObjectURL(url);
    const input=fault==="corrupt" ? window.sample.slice(0,12) : window.sample;
    const pending=[];
    let timer, committed=false;
    function release() {
        clearTimeout(timer);
        task.terminate();
        for (const frame of pending) {
            frame.remove();
            frame.width=frame.height=0;
        }
        window.transaction=null;
    }
    try {
        const report=await new Promise((resolve,reject)=>{
            timer=setTimeout(()=>reject(Error("timeout")),15000);
            task.onerror=task.onmessageerror=()=>reject(Error("worker"));
            task.onmessage=e=>resolve(e.data);
            task.postMessage({input,png,w,h,count,cap,live,fault});
        });
        clearTimeout(timer);
        task.terminate();
        const {out,error,decoded,sent}=report;
        let peak=report.peak;
        const transferMs=performance.now()-begin;
        const result=status=>({status,decoded,sent,peak,transferMs,ms:performance.now()-begin});
        if (error) {
            if (out || sent || document.body.childElementCount) throw Error("partial transfer");
            return result(error);
        }
        if (out.length!==count || sent!==out.reduce((n,b)=>n+b.byteLength,0) || sent>cap)
            throw Error("transfer");
        const dst=w*h*4;
        for (const buffer of out) {
            if (fault==="draw" && pending.length===1) return result("draw");
            // All transfer buffers are retained until the RSS sample, alongside
            // the original input and staged display surfaces. Include readback.
            const extra=png ? buffer.byteLength+dst : dst;
            const needed=input.size+sent+(pending.length+1)*dst+extra;
            if (needed>live) return result("memory");
            peak=Math.max(peak,needed);
            const canvas=document.createElement("canvas");
            canvas.width=w;
            canvas.height=h;
            pending.push(canvas);
            const ctx=canvas.getContext("2d",{willReadFrequently:true});
            if (png) {
                const bmp=await createImageBitmap(new Blob([buffer],{type:"image/png"}));
                try {
                    if (bmp.width!==w || bmp.height!==h) throw Error("dimensions");
                    ctx.drawImage(bmp,0,0);
                } finally {bmp.close();}
            } else ctx.putImageData(new ImageData(new Uint8ClampedArray(buffer),w,h),0,0);
            const hash=await crypto.subtle.digest("SHA-256",ctx.getImageData(0,0,w,h).data);
            if (String(new Uint8Array(hash))!==window.expected) throw Error("pixels");
        }
        document.body.replaceChildren(...pending);
        window.transaction={release,out};
        committed=true;
        return result("ok");
    } finally {
        if (!committed) release();
    }
}
