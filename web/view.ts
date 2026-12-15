const tags = new Set("svg rect ellipse text image line path g".split(" "));
const numbers = new Set("x y x1 x2 y1 y2 width height cx cy rx ry stroke-width font-size font-weight".split(" "));
function check(name:string, value:string) {
  if (numbers.has(name)) return /^-?\d+(\.\d+)?$/.test(value) && Number.isFinite(Number(value));
  switch (name) {
    case "xmlns": return value === "http://www.w3.org/2000/svg";
    case "fill": case "stroke": return /^(none|#[a-fA-F0-9]{6})$/.test(value);
    case "viewBox": return /^0 0 [0-9.]+ [0-9.]+$/.test(value);
    case "d": return /^[MLAZ0-9. -]+$/.test(value);
    case "transform": return /^(?:(?:rotate|translate|scale)\([0-9. -]+\) *)+$/.test(value);
    case "data-image": return /^\d+$/.test(value);
    case "preserveAspectRatio": return value === "none";
    default: return false;
  }
}
// Standard trial source limit. Check before creating a browser decoder.
function mime(data:ArrayBuffer) {
  const b = new Uint8Array(data);
  const v = new DataView(data);
  function checked(type:string, w:number, h:number) {
    if (!w || !h) throw Error("InvalidImage");
    if (w*h > 40_000_000) throw Error("LimitExceeded");
    return type;
  }
  if (b.length>=24 && [137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82].every((n,i)=>b[i]===n))
    return checked("image/png",v.getUint32(16),v.getUint32(20));
  if (b[0]===255 && b[1]===216) {
    let pos=2;
    while (b[pos]===255) {
      while (b[pos]===255) pos++;
      const marker=b[pos++];
      if (marker===0xda || marker===0xd9 || pos+2>b.length) break;
      const length=v.getUint16(pos);
      if (length<2 || pos+length>b.length) break;
      if ([0xc0,0xc1,0xc2].includes(marker) && length>=8)
        return checked("image/jpeg",v.getUint16(pos+5),v.getUint16(pos+3));
      pos+=length;
    }
  }
  throw Error("InvalidImage");
}
let shown:string[] = [];
const revoke = (urls:string[]) => urls.forEach(url=>URL.revokeObjectURL(url));
export function clear(host:HTMLElement) {
  host.replaceChildren();
  revoke(shown);
  shown = [];
  delete host.dataset.page;
}
export async function publish(host:HTMLElement, svg:string, images:ArrayBuffer[], index:number,
                              current:()=>boolean) {
  const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
  if (doc.documentElement.localName !== "svg" || doc.doctype) throw Error("InvalidSVG");
  for (const el of doc.querySelectorAll("*")) {
    if (el.namespaceURI !== "http://www.w3.org/2000/svg" || !tags.has(el.localName))
      throw Error("InvalidSVG");
    for (const a of Array.from(el.attributes))
      if (!check(a.name,a.value)) throw Error("InvalidSVG");
  }
  const candidate = document.importNode(doc.documentElement,true);
  const urls:string[] = [];
  try {
    for (const bytes of images) {
      const url=URL.createObjectURL(new Blob([bytes],{type:mime(bytes)}));
      urls.push(url);
      const img=new Image();
      img.src=url;
      await img.decode();
      if (!current()) return;
    }
    // Bind detached nodes before waiting. Repeated placements can then
    // share the same load, with a bounded number of pending decode checks.
    const nodes=candidate.querySelectorAll("image");
    for (const node of nodes) {
      const id=node.getAttribute("data-image");
      if (id===null || !urls[+id]) throw Error("InvalidImage");
      node.setAttribute("href",urls[+id]);
    }
    const batchSize=16;
    for (let start=0; start<nodes.length; start+=batchSize) {
      const pending:Promise<void>[]=[];
      for (let i=start; i<Math.min(start+batchSize,nodes.length); i++) {
        pending.push((nodes[i] as SVGImageElement & {decode():Promise<void>}).decode());
      }
      await Promise.all(pending);
      if (!current()) return;
    }
    if (!current()) return;
    host.replaceChildren(candidate);
    host.dataset.page=String(index+1);
    revoke(shown);
    shown=urls;
  } finally {
    if (shown !== urls) revoke(urls);
  }
}
