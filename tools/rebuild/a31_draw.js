(async (pool, scene, fault) => {
    // Synthetic dimensions and digests are supplied by the trusted test runner.
    // No package bytes, URLs, CSS, or live DOM nodes enter this path.
    let peak = 0, lease = null, output, stage;
    const reply = (reason, hash = null) => ({reason, hash, peak});
    const positive = n => Number.isSafeInteger(n) && n > 0;
    const hashOf = async data => Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", data)),
        n => n.toString(16).padStart(2, "0")).join("");
    // Exactly the expected byte length, with canonical padding and zero pad bits.
    // Decode directly into the reserved plane without a second binary string.
    function plane(text, bytes) {
        const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        const data = new Uint8ClampedArray(bytes);
        const digits = Math.ceil(bytes*8/6);
        let bits = 0, word = 0, index = 0;
        for (let i=0; i<digits; ++i) {
            const value = alphabet.indexOf(text[i]);
            if (value < 0) return null;
            word = (word<<6) | value;
            bits += 6;
            if (bits >= 8) {
                bits -= 8;
                data[index++] = (word>>bits) & 255;
                word &= (1<<bits)-1;
            }
        }
        if (index !== bytes || word !== 0) return null;
        for (let i=digits; i<text.length; ++i) if (text[i] !== "=") return null;
        return data;
    }
    const releaseSurface = surface => {
        if (surface) surface.width = surface.height = 0;
    };
    try {
        if (![undefined, null, "", "throw", "late", "corrupt"].includes(fault) || !scene)
            return reply("invalid");
        const {width, height, layers} = scene;
        if (![width, height].every(positive) || !Array.isArray(layers) || !layers.length)
            return reply("invalid");
        if (width > 4096 || height > 4096 || width * height > 1048576 || layers.length > 4096)
            return reply("limit");

        // Snapshot all scalar values before yielding, and validate lengths before decoding.
        const items = [];
        let count = 0, total = 0, largest = 0;
        for (const layer of layers) {
            if (!layer) return reply("invalid");
            const {kind, x, y, w, h, color, rgba, sha} = layer;
            if (![w,h].every(positive) || !Number.isSafeInteger(x) || !Number.isSafeInteger(y) ||
                x < 0 || y < 0 || w > width-x || h > height-y) return reply("invalid");
            if (kind === "rect") {
                if (typeof color !== "string" || !/^#[a-f0-9]{6}$/i.test(color)) return reply("invalid");
            } else if (kind === "image") {
                const bytes = 4*w*h;
                total += bytes;
                largest = Math.max(largest, bytes);
                if (++count > 32 || total > 4194304) return reply("limit");
                if (typeof rgba !== "string" || rgba.length !== 4*Math.ceil(bytes/3) ||
                    typeof sha !== "string" || !/^[a-f0-9]{64}$/.test(sha)) return reply("invalid");
            } else return reply("invalid");
            items.push({kind, x, y, w, h, color, rgba, sha});
        }
        // Live total includes one copy of each image, one staging plane OR
        // its digest input copy, and the output, readback and final digest copy.
        const cost = total + largest + 12*width*height;
        lease = pool.acquire(cost);
        if (lease === null) return reply("budget");
        peak = cost;
        output = new OffscreenCanvas(width, height);
        const ctx = output.getContext("2d", {willReadFrequently:true});
        if (!ctx) return reply("exception");
        let corrupt = fault === "corrupt";
        for (const {kind, x, y, w, h, color, rgba, sha} of items) {
            if (kind === "rect") {
                ctx.fillStyle = color;
                ctx.fillRect(x,y,w,h);
            } else {
                const data = plane(rgba,4*w*h);
                if (!data) return reply("invalid");
                if (corrupt) {
                    data[0] ^= 1;
                    corrupt = false;
                }
                if (await hashOf(data) !== sha) return reply("invalid");
                for (let i=0; i<data.length; i+=4) {
                    if (data[i+3] === 0) {
                        if (data[i] | data[i+1] | data[i+2]) return reply("hidden");
                    } else if (data[i+3] !== 255) return reply("invalid");
                }
                // putImageData on the output itself would erase underlying layers.
                stage = new OffscreenCanvas(w,h);
                const src = stage.getContext("2d", {willReadFrequently:true});
                if (!src) return reply("exception");
                src.putImageData(new ImageData(data,w,h),0,0);
                ctx.drawImage(stage,x,y);
                releaseSurface(stage);
                stage = null;
            }
            if (fault === "throw") throw Error("injected failure");
        }
        if (corrupt) return reply("invalid");
        const hash = await hashOf(ctx.getImageData(0,0,width,height).data);
        if (fault === "late") return reply("late");
        return reply("ok", hash);
    } catch {
        return reply("exception");
    } finally {
        try {
            releaseSurface(stage);
            releaseSurface(output);
        } finally {
            if (lease !== null && !pool.release(lease)) return reply("release");
        }
    }
})
