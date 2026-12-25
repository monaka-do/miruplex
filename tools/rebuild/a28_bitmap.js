// Playwright-only. No arbitrary input, worker URLs or fallback renderer.
() => {
    const {validate, canvas, insertImage, release} = a28Tools;
    const now = () => performance.now();
    let generation = 0;
    const counts = window.bitmapCounts = {created:0, transferred:0, workerClosed:0, closed:0, consumed:0};
    // One serial worker per persistent condition. No planes stored in the pool.
    const pool = new Map();
    window.stopBitmap = () => {
        for (const slot of pool.values()) slot.worker.terminate();
        pool.clear();
    };
    window.runBitmap = async ([mode,pos,fault="",reuse=false]) => {
        const key = mode + pos;
        let startup = null, sequence = 0;
        if (![1,4].includes(pos) || !["bitmap","image","rgba"].includes(mode))
            throw Error("unknown trial");
        const id = ++generation;
        const [frame,svg] = prepare(pos);
        frame.style.visibility = "hidden";
        host.append(frame);
        let worker, bitmap, node, timer, committed = false;
        const start = now();
        let bytes = null, workerMs = 0, roundTrip = 0;
        try {
            if (mode === "rgba") {
                // Keep the original slice + structuredClone speed control.
                const result = await paint(mode, samples[pos], svg);
                if (result.rejected) throw Error("control rejected");
                bytes = result.bytes;
            } else {
                const rgba = samples[pos];
                validate("image", rgba, svg);
                let renderer;
                if (mode === "bitmap") {
                    node = canvas();
                    renderer = node.getContext("bitmaprenderer");
                    if (!renderer?.transferFromImageBitmap || fault === "unsupported")
                        return {status:"unsupported"};
                }
                const sent = now();
                const prior = reuse && pool.get(key);
                worker = prior ? prior.worker : new Worker("/a28_bitmap_worker.js");
                const reply = await new Promise((resolve,reject) => {
                    worker.onerror = worker.onmessageerror = () => reject(Error("worker failure"));
                    timer = setTimeout(()=>reject(Error("timeout")),30000);
                    worker.onmessage = ({data}) => {
                        if (fault === "cancel" && data?.status === "pending" && data.id === id) {
                            worker.postMessage({id,cancel:true});
                        } else resolve(data);
                    };
                    worker.postMessage({mode,id,rgba,fault,reuse},[rgba.buffer]);
                    if (rgba.byteLength) throw Error("not detached");
                    if (fault === "late") generation++;
                });
                roundTrip = now()-sent;
                clearTimeout(timer);
                worker.onmessage = worker.onerror = worker.onmessageerror = null;
                if (typeof ImageBitmap !== "undefined" && reply.value instanceof ImageBitmap) {
                    bitmap = reply.value;
                    counts.transferred++;
                }
                sequence = reply.sequence;
                if (sequence !== (prior ? prior.sequence+1 : 1)) throw Error("worker reuse");
                if (!prior) startup = reply.boot - (performance.timeOrigin+sent);
                if (reply.id !== id || !(reply.rgba instanceof Uint8Array) ||
                    reply.rgba.byteLength !== 2073600 || reply.rgba.buffer.byteLength !== 2073600)
                    throw Error("bad reply");
                samples[pos] = reply.rgba; // return the same backing buffer to the fixture
                counts.created += reply.created;
                counts.workerClosed += reply.closed;
                if (id !== generation) return {status:"late", sequence};
                if (reply.status !== "ok") {
                    if (reply.value) throw Error("partial transfer");
                    return {status:reply.status, sequence};
                }
                if (fault || !Number.isFinite(reply.worker) || reply.worker < 0)
                    throw Error("unexpected result");
                workerMs = reply.worker;
                if (mode === "image") {
                    if (!(reply.value instanceof ArrayBuffer) || !reply.value.byteLength ||
                        reply.value.byteLength > 524288) throw Error("PNG size");
                    bytes = reply.value.byteLength;
                    node = document.createElementNS(svg.namespaceURI,"image");
                    await insertImage(svg,node,new Uint8Array(reply.value));
                } else {
                    if (!bitmap || bitmap.width !== 960 || bitmap.height !== 540)
                        throw Error("bitmap size");
                    renderer.transferFromImageBitmap(bitmap);
                    counts.consumed++;
                    bitmap = null;
                    node.style.cssText="position:absolute;left:0;top:0;pointer-events:none";
                    svg.before(node);
                }
                node.setAttribute("data-test-bg","");
                if (reuse) pool.set(key,{worker,sequence});
            }
            if (!frame.isConnected || id !== generation || urls.size) throw Error("stale");
            frame.style.visibility = "visible";
            host.replaceChildren(frame);
            const ready = now()-start;
            await tick();
            committed = true;
            return {status:"ok", startup, sequence, ready, elapsed:now()-start, workerMs, roundTrip, bytes,
                    inputEachWay:mode === "rgba" ? 0 : samples[pos].byteLength};
        } finally {
            clearTimeout(timer);
            if (!committed || !reuse) {
                (worker ?? pool.get(key)?.worker)?.terminate();
                if (reuse) pool.delete(key);
            }
            if (bitmap) { bitmap.close(); counts.closed++; }
            if (!committed) { release(node); frame.remove(); }
        }
    };
    window.clearBitmap = () => {
        host.querySelectorAll("[data-test-bg]").forEach(release);
        host.replaceChildren();
    };
}
