async (experiment) => {
    // Diagnostic only. Import the same build as the foreground Reader.
    const {imagePaths} = await import("/view.js");
    const width = 960, height = 540;
    const namespace = "http://www.w3.org/2000/svg";
    const previous = new WeakMap();
    const active = new WeakSet();
    const modes = new Set(["svg", "rect", "png", "rgba", "image"]);

    function validate(mode, rgba, svg) {
        if (!modes.has(mode) || !(svg instanceof SVGSVGElement) || !svg.isConnected ||
            !svg.parentElement || svg.width.baseVal.value !== width ||
            svg.height.baseVal.value !== height || !(rgba instanceof Uint8Array) ||
            !(rgba.buffer instanceof ArrayBuffer) || rgba.byteLength !== width * height * 4 ||
            rgba.byteLength !== rgba.buffer.byteLength) throw Error("invalid trial");
        const box = svg.viewBox.baseVal;
        if (svg.hasAttribute("viewBox") && (box.x || box.y || box.width !== width ||
            box.height !== height)) throw Error("invalid viewBox");
        if (active.has(svg)) throw Error("overlapping trial");
        for (let i = 0; i < rgba.length; i += 4) {
            const alpha = rgba[i+3];
            if (alpha !== 255 && (alpha !== 0 || rgba[i] || rgba[i+1] || rgba[i+2]))
                throw Error("invalid visibility");
        }
        for (const node of svg.querySelectorAll("*")) {
            if (node === previous.get(svg)) continue;
            if (node.hasAttribute("href") ||
                node.hasAttributeNS("http://www.w3.org/1999/xlink", "href"))
                throw Error("unexpected reference");
        }
    }

    function canvas() {
        const element = document.createElement("canvas");
        element.width = width;
        element.height = height;
        return element;
    }

    function put(element, bytes) {
        const data = new ImageData(new Uint8ClampedArray(bytes.buffer), width, height);
        element.getContext("2d").putImageData(data, 0, 0);
    }

    async function encode(bytes) {
        const surface = canvas();
        try {
            put(surface, bytes);
            const blob = await new Promise(resolve => surface.toBlob(resolve, "image/png"));
            if (!blob || blob.type !== "image/png" || !blob.size) throw Error("PNG encoding");
            if (blob.size > 512 * 1024) return null;
            return new Uint8Array(await blob.arrayBuffer());
        } finally {
            surface.width = surface.height = 0;
        }
    }

    function rectangles(data) {
        // Only continue an exact horizontal span of the same color on the next row.
        const colors = new Map();
        let prior = new Map(), count = 0;
        for (let y = 0; y < height; ++y) {
            const row = new Map();
            for (let x = 0; x < width;) {
                const start = x, i = (y * width + x) * 4;
                const r = data[i], g = data[i+1], b = data[i+2], a = data[i+3];
                const color = (a << 24) | (r << 16) | (g << 8) | b;
                let j = i;
                do { ++x; j += 4; }
                while (x < width && data[j] === r && data[j+1] === g &&
                       data[j+2] === b && data[j+3] === a);
                const key = start * (width + 1) + x;
                let span = prior.get(key);
                if (span && span.color === color) {
                    span.h++;
                } else {
                    if (++count > 32768 || (!colors.has(color) && colors.size >= 4096))
                        throw new RangeError("image limit");
                    span = {x:start, y, w:x-start, h:1, color};
                    if (!colors.has(color)) colors.set(color, []);
                    colors.get(color).push(span);
                }
                row.set(key, span);
            }
            prior = row;
        }
        const paths = new Map();
        for (const [color, spans] of colors) {
            paths.set(color, spans.map(s =>
                "M" + s.x + " " + s.y + "h" + s.w + "v" + s.h + "H" + s.x + "z").join(""));
        }
        return paths;
    }

    function drawPaths(group, paths) {
        let count = 0, pathLength = 0;
        group.setAttribute("shape-rendering", "crispEdges");
        for (const [color, d] of paths) {
            const path = document.createElementNS(namespace, "path");
            path.setAttribute("fill", "#" + (color & 0xffffff).toString(16).padStart(6,"0"));
            if ((color >>> 24) === 0) path.setAttribute("fill-opacity", "0");
            path.setAttribute("d", d);
            pathLength += d.length;
            count += d.match(/M/g).length;
            group.append(path);
        }
        return {count, pathLength};
    }

    async function insertImage(svg, node, bytes) {
        node.setAttribute("width", String(width));
        node.setAttribute("height", String(height));
        const url = URL.createObjectURL(new Blob([bytes], {type:"image/png"}));
        let timer;
        try {
            await new Promise((resolve, reject) => {
                node.onload = () => resolve();
                node.onerror = () => reject(Error("SVG PNG load"));
                timer = setTimeout(() => reject(Error("SVG PNG timeout")), 10000);
                node.setAttribute("href", url);
                svg.prepend(node);
            });
            if (!node.isConnected || node.parentNode !== svg) throw Error("detached image");
        } finally {
            clearTimeout(timer);
            node.onload = node.onerror = null;
            URL.revokeObjectURL(url);
        }
    }

    function release(node) {
        if (!node) return;
        node.remove();
        if (node instanceof HTMLCanvasElement) node.width = node.height = 0;
        if (node instanceof SVGImageElement) node.removeAttribute("href");
    }

    if (experiment === "a28-worker") window.a28Tools = {validate, canvas, insertImage, release};

    window.paint = async (mode, rgba, svg) => {
        validate(mode, rgba, svg);
        active.add(svg);
        let node;
        try {
            release(previous.get(svg));
            previous.delete(svg);
            const encoded = mode === "png" || mode === "image";
            const start = performance.now();
            // Give each trial an owned transfer buffer. Preserve the shared test input.
            const payload = encoded ? await encode(rgba) : rgba.slice();
            if (!payload) return {rejected:true};
            const encodeMs = encoded ? performance.now() - start : 0;
            const bytes = payload.byteLength;
            const received = structuredClone(payload, {transfer:[payload.buffer]});
            if (payload.byteLength || received.byteLength !== bytes) throw Error("transfer");
            const begin = performance.now();
            if (!svg.isConnected) throw Error("cancelled trial");
            let rects = null, pathLength = null;
            if (mode === "svg" || mode === "rect") {
                let paths;
                try {
                    paths = mode === "svg" ?
                        imagePaths([{width,height,alpha:true}], [received])[0].paths :
                        rectangles(received);
                } catch (error) {
                    if (error instanceof RangeError && error.message === "image limit")
                        return {rejected:true};
                    throw error;
                }
                node = document.createElementNS(namespace, "g");
                ({count:rects, pathLength} = drawPaths(node, paths));
                svg.prepend(node);
            } else if (mode === "image") {
                node = document.createElementNS(namespace, "image");
                await insertImage(svg, node, received);
            } else {
                node = canvas();
                if (mode === "rgba") {
                    put(node, received);
                } else {
                    const bitmap = await createImageBitmap(new Blob([received], {type:"image/png"}));
                    try {
                        if (bitmap.width !== width || bitmap.height !== height) throw Error("size");
                        node.getContext("2d").drawImage(bitmap,0,0);
                    } finally {
                        bitmap.close();
                    }
                }
                Object.assign(svg.parentElement.style, {position:"relative",width:"960px",height:"540px"});
                Object.assign(node.style, {position:"absolute",left:"0",top:"0",pointerEvents:"none"});
                svg.style.position = "relative";
                svg.before(node);
            }
            if (!node.isConnected) throw Error("detached trial");
            svg.style.background = "transparent";
            node.setAttribute("aria-hidden","true");
            node.setAttribute("data-test-bg","");
            previous.set(svg, node);
            node = null;
            return {bytes, encodeMs, buildMs:performance.now()-begin, rects, pathLength};
        } finally {
            release(node);
            active.delete(svg);
        }
    };
}
