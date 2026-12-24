"""A23. Check both sides of the explicit PPTX opt-in, including notification failure."""
from hashlib import sha256

from a19 import A21_DECK
from audit_stops import inputs, pack, pinned, unpack


def check_boundary(page):
    check_dash_budget(page)
    originals = pinned(inputs())
    raw = originals[A21_DECK]
    page.evaluate("""async () => {
        const hash = async d => Array.from(new Uint8Array(
            await crypto.subtle.digest("SHA-256", d)),n=>n.toString(16).padStart(2,"0")).join("");
        const original = await hash(source);
        const clear = () => {
            if (document.querySelector("#page svg, [data-pptx-compatibility]") ||
                reader.snapshot().compatibility) throw Error("prior slide retained");
        };
        if (await reader.openCompatible(source,100,1)!=="ok" ||
            reader.snapshot().compatibility.sourceSha256!==original ||
            original!==await hash(source)) throw Error("source identity");
        if (await reader.openDisplay(source,100,1)!=="package:invalid") throw Error("mode leak");
        clear();
        const style = document.createElement("style");
        style.textContent = "[data-pptx-compatibility]{display:none!important}";
        document.head.append(style);
        try {
            if (await reader.openCompatible(source,101,1)!=="viewer:invalid")
                throw Error("invisible notice");
            clear();
        } finally { style.remove(); }

        // Intercept the Reader's copy only, after Worker validation.
        const Original = Worker;
        try {
            for (const change of [
                d=>{d.sourceSha256="0".repeat(64)},
                d=>{d.load="trial"},
                d=>{const s=JSON.parse(d.source);s.compatibility.reverse();d.source=JSON.stringify(s)},
                d=>{const s=JSON.parse(d.source);delete s.compatibility;d.source=JSON.stringify(s)},
            ]) {
                window.Worker = class extends Original {
                    constructor(...args) {
                        super(...args);
                        this.addEventListener("message",e=>change(e.data));
                    }
                };
                const result=await reader.openCompatible(source,102,1);
                if (!["worker:invalid","viewer:invalid"].includes(result)) throw Error("altered reply");
                clear();
            }
        } finally { window.Worker=Original; }
    }""")
    assert sha256(bytes(page.evaluate("Array.from(source)"))).hexdigest() == A21_DECK
    parts = unpack(raw)

    def edit(path, before, after):
        assert before in parts[path]
        return pack({**parts, path: parts[path].replace(before, after, 1)})

    def request(data):
        return page.evaluate("""async b=>{
            const w=new Worker("./worker.js",{type:"module"});
            try {
                const result=new Promise((resolve,reject)=>{
                    w.onmessage=e=>resolve(e.data);w.onerror=reject;
                });
                w.postMessage({mode:"compatible",position:1,generation:1,input:new Uint8Array(b).buffer});
                return await result;
            } finally {w.terminate();}
        }""", list(data))

    notes = edit('ppt/notesSlides/notesSlide1.xml', b'<a:t></a:t>', b'<a:t>PRIVATE_NOTE</a:t>')
    note = request(notes)
    assert note['load'] == 'compatible' and 'PRIVATE_NOTE' not in note['source']
    assert note['sourceSha256'] == sha256(notes).hexdigest()
    slide = 'ppt/slides/slide1.xml'
    for data, stop in (
        (edit(slide, b'<p:sld ', b'<p:sld show="0" '), 'meaning:suppressed'),
        (edit(slide, b'</p:sld>', b'<script/></p:sld>'), 'structure:unsupported'),
        (originals['8042790fd584d8ab29f4db2f6120d5da7998e3d77816ad2bca0090365c4b3916'], 'package:forbidden'),
        (originals['b0b9c633ebbc077a81969257270a51d52ac9cfd26e5971854f4ee1388078bf79'], 'structure:unsupported'),
    ):
        message = request(data)
        assert message['load'] == 'rejected' and set(message) == {'load','generation','capacity','source'}
        assert message['source'] == stop, message['source'][:60]


def check_dash_budget(page):
    # Validation only. Never send the stress controls to the SVG renderer.
    page.evaluate("""async () => {
        const {validateSection} = await import('./view.js');
        const shape = {fill:null, ink:"000000", text:"", px:1, bold:false, italic:false,
            align:0, border:false, line:0, image:null, row:0, col:0, rowSpan:0, span:0,
            turn:0, insets:[0,0,0,0], anchor:0, shadow:null};
        const line = (length, weight=100, dash=true) => {
            const h=length/9525, pen=weight/9525;
            return {...shape,rect:[10-pen/2,10-pen/2,pen,h+pen],
                preset:["line",10,10,0,h,1,false,false,pen,"445566",dash,false]};
        };
        const check = (...items) => validateSection(JSON.stringify({
            position:1,kind:"pptx",size:[960,720],items}),1);
        const accepted = [];
        function reject(label,...items) {
            try { check(...items); } catch { return; }
            accepted.push(label);
        }
        // Lengths and weights are in EMU. Each period is 7 pen widths.
        check(line(4095*700));
        reject("single+1",line(4095*700+1));
        check(line(2047*700),line(2047*700));
        reject("combined+1",line(2047*700),line(2047*700+1));
        check(line(4094*700),line(2377440,1,false));
        reject("solid item",line(4095*700),line(2377440,1,false));
        reject("one EMU",line(2377440,1));
        reject("fractional EMU",line(20000,0.1));
        reject("curved", {...shape,rect:[10,10,50,50],fill:"AABBCC",
            preset:["ellipse",10,10,50,50,1,false,false,2,"445566",true,false]});
        if (accepted.length) throw Error("dash budget: "+accepted.join(", "));
    }""")
