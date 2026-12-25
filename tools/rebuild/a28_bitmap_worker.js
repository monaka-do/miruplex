// Served only by the isolated benchmark. One request, one checked surface.
const boot = performance.timeOrigin + performance.now();
let sequence = 0;
self.onmessage = async function render({data: {mode, id, rgba, fault, reuse}}) {
    const start = performance.now();
    let surface, bitmap, png;
    let created = 0, closed = 0;
    const send = (status, value) => {
        const reply = {id, boot, sequence:sequence+1, status, rgba, value, created, closed,
                       worker: performance.now() - start};
        const transfers = [rgba.buffer];
        if (value) transfers.push(value);
        if (fault === "send" && value) transfers.push(value); // DataCloneError
        self.postMessage(reply, transfers);
        sequence++;
    };
    try {
        if (!["image","bitmap"].includes(mode) || !(rgba instanceof Uint8Array) ||
            rgba.byteLength !== 960*540*4 || rgba.byteLength !== rgba.buffer.byteLength)
            throw Error("invalid");
        if (typeof OffscreenCanvas === "undefined") return send("unsupported");
        surface = new OffscreenCanvas(960,540);
        const ctx = surface.getContext("2d");
        if (!ctx || !(mode === "image" ? surface.convertToBlob : surface.transferToImageBitmap))
            return send("unsupported");
        // Input validated before ownership transfer. The clamped view aliases it.
        ctx.putImageData(new ImageData(new Uint8ClampedArray(rgba.buffer),960,540),0,0);
        if (mode === "image") {
            const blob = fault === "limit" ?
                new Blob([new Uint8Array(524289)],{type:"image/png"}) :
                await surface.convertToBlob({type:"image/png"});
            if (blob.type !== "image/png" || !blob.size || blob.size > 524288)
                throw Error("limit");
            png = await blob.arrayBuffer();
        } else {
            bitmap = surface.transferToImageBitmap();
            created++;
        }
        if (fault === "cancel") {
            // Force a real cancellation message while the result is still owned here.
            const cancel = await new Promise(resolve => {
                self.onmessage = event => resolve(event.data);
                self.postMessage({id,status:"pending"});
            });
            if (cancel.id !== id || !cancel.cancel) throw Error("protocol");
            throw Error("cancel");
        }
        send("ok", bitmap || png);
        bitmap = null; // receiver owns it
    } catch (err) {
        if (bitmap) { bitmap.close(); closed++; }
        send(["cancel","limit"].includes(err.message) ? err.message : "failed");
    } finally {
        if (surface) surface.width = surface.height = 0;
        if (reuse === true) self.onmessage = render;
        else self.close();
    }
};
