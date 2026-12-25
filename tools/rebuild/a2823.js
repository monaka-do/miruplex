// Isolated experiment: the precomputed RGBA planes are pinned synthetic inputs.
// The only output path under test is from the Worker to the display.
async ([events, png, planes, fault]) => {
    // Same function runs the property checks and the Worker admission decision.
    function step(cap, held, closed, n) {
        if (closed || n<=0 || n>cap-held) return [0,1];
        return [held+n,0];
    }
    if (events) return events.map(e=>step(...e));
    function entry(step) {
        self.onmessage = e=>prepare(e.data).catch(()=>self.postMessage({error:"invalid"}));
        async function prepare({png,inputs,fault}) {
            const buffers=[];
            let held=0, closed=0, attempted=0;
            const start=performance.now();
            try {
                for (const [i,{rgba,w,h}] of inputs.entries()) {
                    if (fault==="partial" && i===1) throw Error("partial");
                    for (let j=0;j<rgba.length;j+=4) {
                        if (rgba[j+3]===0 ? (rgba[j]||rgba[j+1]||rgba[j+2]) : rgba[j+3]!==255)
                            throw Error("hidden");
                    }
                    let data=rgba.buffer;
                    if (png) {
                        const surface=new OffscreenCanvas(w,h);
                        try {
                            surface.getContext("2d").putImageData(new ImageData(rgba,w,h),0,0);
                            data=await (await surface.convertToBlob({type:"image/png"})).arrayBuffer();
                        } finally {
                            surface.width=surface.height=0;
                        }
                    }
                    attempted+=data.byteLength;
                    [held,closed]=step(524288,held,closed,data.byteLength);
                    if (closed) throw Error("limit");
                    buffers.push(data);
                }
                self.postMessage({buffers,held,attempted,ms:performance.now()-start},buffers);
            } catch (e) {
                buffers.length=0;
                [held,closed]=step(524288,held,closed,0);
                self.postMessage({error:["hidden","partial","limit"].includes(e.message) ?
                    e.message : "invalid",held,closed,attempted,ms:performance.now()-start});
            }
        }
    }
    const start=performance.now();
    const assert=ok=>{ if (!ok) throw Error("partial display"); };
    planes=window.templates;
    const inputs=planes.map(([data,w,h])=>{
        const rgba=data.slice();
        if (w*h*4!==rgba.length) throw Error("length");
        return {rgba,w,h};
    });
    if (inputs.length>32 || inputs.reduce((n,t)=>n+t.w*t.h,0)>1048576) throw Error("pixels");
    if (fault==="hidden") inputs[0].rgba.set([1,0,0,0],0);
    const url=URL.createObjectURL(new Blob(["("+entry.toString()+")("+step.toString()+")"],
        {type:"text/javascript"}));
    const worker=new Worker(url);
    URL.revokeObjectURL(url);
    const pending=[];
    let timer;
    let retained=false;
    let ledger=[0,0];
    window.settled=null;
    const release=()=>{
        clearTimeout(timer);
        worker.terminate();
        window.settled=step(524288,...ledger,0);
        for (const canvas of pending) {
            canvas.remove();
            canvas.width=canvas.height=0;
        }
        window.retained=null;
    };
    try {
        const result=await new Promise((resolve,reject)=>{
            timer=setTimeout(()=>reject(Error("deadline")),10000);
            worker.onmessage=e=>resolve(e.data);
            worker.onerror=worker.onmessageerror=()=>reject(Error("worker"));
            worker.postMessage({png,inputs,fault},inputs.map(t=>t.rgba.buffer));
        });
        const {buffers,held,closed,attempted,error,ms}=result;
        ledger=[held,closed||0];
        if (error) {
            const total=performance.now()-start;

            if (buffers || held!==0 || closed!==1 || document.body.childElementCount!==0)
                throw Error("residual");
            return {error,held,attempted,ms,total};
        }
        if (buffers.length!==planes.length || held!==buffers.reduce((n,b)=>n+b.byteLength,0)
            || held>524288) throw Error("overshoot");
        for (const [i,buffer] of buffers.entries()) {
            if (fault==="draw" && i===1) {
                assert(pending.length===1 && document.body.childElementCount===0);
                return {error:"draw",attempted,ms,total:performance.now()-start,
                        held:step(524288,...ledger,0)[0]};
            }
            const [,w,h,sha]=planes[i];
            const canvas=document.createElement("canvas");
            pending.push(canvas);
            canvas.width=w;
            canvas.height=h;
            const ctx=canvas.getContext("2d",{willReadFrequently:true});
            if (png) {
                const bitmap=await createImageBitmap(new Blob([buffer],{type:"image/png"}));
                try {
                    if (bitmap.width!==w || bitmap.height!==h) throw Error("size");
                    ctx.drawImage(bitmap,0,0);
                } finally {bitmap.close();}
            } else ctx.putImageData(new ImageData(new Uint8ClampedArray(buffer),w,h),0,0);
            const hash=await crypto.subtle.digest("SHA-256",ctx.getImageData(0,0,w,h).data);
            if (Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("")!==sha)
                throw Error("pixels");
        }
        document.body.replaceChildren(...pending);
        const total=performance.now()-start;
        window.retained={release,buffers};
        retained=true;
        return {held,attempted,ms,total,canvas:pending.reduce((n,c)=>n+c.width*c.height*4,0)};
    } finally {
        if (!retained) release();
    }
}
