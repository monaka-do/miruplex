// Fixed normalized PNGs only. Keep the decoded surfaces private until all pass.
async entries => {
    const check = ok => { if (!ok) throw Error("A28-19 comparison"); };
    const pending = [];
    try {
        check(entries.length===1 || entries.length===4);
        let bytes = 0, pixels = 0;
        const items = entries.map(([encoded,w,h,hash]) => {
            check(entries.length===1 ? w===960 && h===540 : w===327 && h===327);
            const png = Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
            bytes += png.length;
            pixels += w*h;
            return {png,w,h,hash};
        });
        check(bytes<=524288 && pixels<=1048576);
        for (const {png,w,h,hash} of items) {
            const canvas = document.createElement("canvas");
            pending.push(canvas);
            canvas.width=w;
            canvas.height=h;
            const ctx = canvas.getContext("2d",{willReadFrequently:true});
            const bitmap = await createImageBitmap(new Blob([png],{type:"image/png"}));
            try {
                check(bitmap.width===w && bitmap.height===h);
                ctx.drawImage(bitmap,0,0);
            } finally {
                bitmap.close();
            }
            const digest = await crypto.subtle.digest("SHA-256",ctx.getImageData(0,0,w,h).data);
            check(Array.from(new Uint8Array(digest), b=>b.toString(16).padStart(2,"0")).join("")===hash);
        }
        document.body.replaceChildren(...pending);
        return document.body.childElementCount;
    } finally {
        for (const canvas of pending) {
            canvas.remove();
            canvas.width=canvas.height=0;
        }
    }
}
