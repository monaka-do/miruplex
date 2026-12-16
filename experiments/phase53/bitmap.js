// Synthetic deck only. Called after the original strict SVG input validation.
// Do not import into the production viewer. Lifetime is tied to its URL list.
const surfaces=new WeakMap();
function releaseSurfaces(urls) {
    for (const canvas of surfaces.get(urls) ?? []) canvas.width=canvas.height=0;
    surfaces.delete(urls);
}
async function placeBitmap(data,type,plan,nodes,urls,current) {
    if(type!=="image/jpeg" || !plan.resize || nodes.length!==1 ||
       nodes[0].getAttribute("preserveAspectRatio")!=="none" ||
       nodes[0].hasAttribute("transform")) throw Error("OutsideTrial");
    const node=nodes[0];
    const kept=sum(4096,4*plan.w*plan.h);
    if(kept>plan.kept) throw Error("BudgetExceeded");
    const bitmap=await createImageBitmap(new Blob([data],{type}),{
        resizeWidth:plan.w,resizeHeight:plan.h,resizeQuality:"high"
    });
    try {
        if (!current()) return 0;
        if(bitmap.width!==plan.w || bitmap.height!==plan.h) throw Error("InvalidImage");
        const slot=document.createElementNS("http://www.w3.org/2000/svg","foreignObject");
        // CT-49: CSS layout may round a fractional slide rectangle before
        // painting. Keep the HTML canvas at 1:1 and position it in SVG space.
        const [x,y,w,h]=["x","y","width","height"].map(key=>{
            const value=node.getAttribute(key);
            if(value===null || !Number.isFinite(Number(value))) throw Error("InvalidSVG");
            return Number(value);
        });
        if(w<=0 || h<=0) throw Error("InvalidSVG");
        slot.setAttribute("width",String(plan.w));
        slot.setAttribute("height",String(plan.h));
        slot.setAttribute("transform",`translate(${x} ${y}) scale(${w/plan.w} ${h/plan.h})`);
        const canvas=document.createElement("canvas");
        if(!surfaces.has(urls)) surfaces.set(urls,[]);
        surfaces.get(urls).push(canvas);
        canvas.width=plan.w;
        canvas.height=plan.h;
        canvas.style.cssText="display:block";
        const sink=canvas.getContext("bitmaprenderer");
        if(!sink || sink.isContextLost?.()) throw Error("InvalidImage");
        sink.transferFromImageBitmap(bitmap);
        slot.append(canvas);
        node.replaceWith(slot);
        nodes.length=0;
        return kept;
    } finally { bitmap.close(); }
}
