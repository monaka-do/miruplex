"""Run the common release WASM on in-memory DOCX reductions. No source data in reports."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import glob
import json
import subprocess

from lxml import etree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
D, S, N = ("word/" + p + ".xml" for p in ("document", "styles", "numbering"))
WASM = "target/ooxml-release/site/engine.wasm"
JS = """
const fs=require('fs'), data=fs.readFileSync(0);
const w=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports;
const p=w.oo_input(data.length);
if(!p)process.exit(1);
new Uint8Array(w.memory.buffer,p,data.length).set(data);
const n=w.oo_read(1,0,0);
const out=JSON.parse(new TextDecoder().decode(new Uint8Array(w.memory.buffer,w.oo_result(),n)));
if (['broken','unsupported','limit'].includes(out.error)) console.log(out.error);
else if(out.kind===1 && Array.isArray(out.blocks)) {
  if (process.argv[2]!=='source' && JSON.stringify(out.blocks)!==JSON.stringify([{text:process.argv[2]==='list'?'1. X':'X'}]))
    console.log('mismatch');
  else console.log('accepted');
}
else process.exit(1);
"""


def measure(blob, mode="source"):
    result = subprocess.run(["node", "-e", JS, WASM, mode], input=blob, capture_output=True)
    status = result.stdout.decode().strip()
    if result.returncode or status not in ("broken", "unsupported", "limit", "accepted", "mismatch"):
        raise RuntimeError("WASM test failed")
    return status


def control(name):
    # Entirely synthetic, including the optional numbering relationship.
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/"
    ns = W[1:-1]
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    defs = {"document": "document.main", "styles": "styles"}
    props = {"caps": "<w:caps/>", "hidden": "<w:vanish/>", "unknown": "<w:unknown/>"}.get(name, "")
    extra = '<w:r><w:rPr><w:rStyle w:val="H"/></w:rPr><w:t>Y</w:t></w:r>' if name=="hidden" else ""
    paragraph = ""
    if name.startswith("list"):
        defs["numbering"]="numbering"
        paragraph = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        put = archive.writestr
        types = "".join(f'<Override PartName="/{k}.xml" ContentType="{mime}{v}+xml"/>' for k,v in defs.items())
        put("[Content_Types].xml", f'<Types xmlns="{pkg}content-types">{types}</Types>')
        put("_rels/.rels", f'<Relationships xmlns="{pkg}relationships"><Relationship Id="m" Type="{rel}/officeDocument" Target="document.xml"/></Relationships>')
        links = "".join(f'<Relationship Id="{k}" Type="{rel}/{k}" Target="{k}.xml"/>' for k in defs if k!="document")
        put("_rels/document.xml.rels", f'<Relationships xmlns="{pkg}relationships">{links}</Relationships>')
        put("document.xml", f'<w:document xmlns:w="{ns}"><w:body><w:p>{paragraph}<w:r><w:t>X</w:t></w:r>{extra}</w:p></w:body></w:document>')
        put("styles.xml", f'<w:styles xmlns:w="{ns}"><w:style w:type="character" w:styleId="H"><w:rPr>{props}</w:rPr></w:style></w:styles>')
        if "numbering" in defs:
            attr = 'mc:Ignorable="x"' if name=="list_ignorable" else ""
            put("numbering.xml", f'<w:numbering xmlns:w="{ns}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:x="urn:example" {attr}>'
                '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
                '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
    return measure(stream.getvalue(),"list" if name.startswith("list") else "synthetic")


def main():
    path, = glob.glob("/tmp/codex-remote-attachments/*/*/*/*docx")
    raw = Path(path).read_bytes()
    with ZipFile(BytesIO(raw)) as z:
        parts = {p: z.read(p) for p in z.namelist()}
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    body, styles, nums = (ET.fromstring(parts[k], parser) for k in (D, S, N))
    plain = ET.fromstring(f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:p><w:r><w:t>X</w:t></w:r></w:p></w:body></w:document>')
    empty = ET.fromstring(f'<w:styles xmlns:w="{W[1:-1]}"/>')

    def run(doc, style, num=nums):
        stream = BytesIO()
        replace = {D: doc, S: style, N: num}
        with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
            for name, data in parts.items():
                archive.writestr(name, ET.tostring(replace[name]) if name in replace else data)
        return measure(stream.getvalue())

    # Select paths statically, not from free-form document data. Preserve the
    # rest of the package, namespace bindings and the unsupported subtrees.
    style_paths = ["rPr/caps", "table-style/pPr/ind", "tblStylePr/trPr", "tcBorders/tl2br", "tcBorders/tr2bl",
                   "tblStylePr/pPr/wordWrap", "tblStylePr/pPr/ind", "tblStylePr/pPr/jc"]
    story_paths = ["rPr/noProof", "rPr/lang", "r/drawing", "rPr/rFonts", "pPr/rPr",
                   "tblPr/tblStyle", "tblPr/tblCaption", "trPr/cnfStyle", "tcPr/cnfStyle",
                   "pPr/cnfStyle", "sectPr/footerReference", "sectPr/titlePg"]

    def locate(root, path):
        if path.startswith("table-style/"):
            return [node for style in root.findall(W+"style") if style.get(W+"type") == "table"
                    for node in style.findall(W+"pPr/"+W+"ind")]
        return root.findall(".//" + "/".join(W + p for p in path.split("/")))

    def reduced(root, paths, restore=None, first=False):
        clone = deepcopy(root)
        for path in paths:
            nodes = locate(clone, path)
            if path == restore:
                nodes = nodes[1:] if first else []
            for node in nodes:
                node.getparent().remove(node)
        return clone

    def counts(root, clone, path):
        return dict(count=len(locate(root, path)), retained=len(locate(clone, path)))

    def restoration(root, paths, path, first=False):
        clone = reduced(root, paths, path, first)
        stats = counts(root, clone, path)
        if not stats["retained"] or (first and stats["retained"] != 1):
            raise ValueError("restored path missing or ambiguous")
        return clone, stats

    # A removed parent can erase the child even when the child path is exempt.
    nested = "<w:pPr><w:rPr><w:rFonts/></w:rPr></w:pPr>"
    separate = "<w:r><w:rPr><w:rFonts/></w:rPr></w:r>"
    overlap = {}
    for label, content, expected in [("mixed", nested+separate, (2,1)),
                                     ("nested", nested, (1,0)), ("separate", separate, (1,1))]:
        sample = ET.fromstring(f'<w:p xmlns:w="{W[1:-1]}">{content}</w:p>')
        target = "rPr/rFonts"
        stats = counts(sample, reduced(sample, story_paths, target), target)
        if (stats["count"], stats["retained"]) != expected:
            raise ValueError("incorrect restoration counts")
        try:
            restoration(sample, story_paths, target)
        except ValueError:
            eligible = False
        else:
            eligible = True
        if eligible != bool(expected[1]):
            raise ValueError("incorrect restoration eligibility")
        overlap[label] = dict(**stats, eligible=eligible)

    clean = reduced(styles, style_paths)
    simple = reduced(body, story_paths)
    # Disable only the style-to-list bindings, retaining the original pStyle references.
    stripped = reduced(clean, ["pPr/numPr"])
    caps, caps_counts = restoration(styles, style_paths, "rPr/caps", True)
    proof, proof_counts = restoration(body, story_paths, "rPr/noProof", True)
    result = dict(overlap_controls=overlap, first_counts={"caps":caps_counts, "noProof":proof_counts},
                  original=measure(raw), plain_original_styles=run(plain, styles),
                  plain_empty_styles=run(plain, empty), plain_reduced_styles=run(plain, clean),
                  first_caps_only=run(plain, caps),
                  original_story_reduced_styles=run(body, clean),
                  simplified_story_with_lists=run(simple, clean),
                  simplified_story_without_lists=run(simple, stripped))
    for label, paths, root in [("styles", style_paths, styles), ("story", story_paths, body)]:
        observations = {}
        for path in paths:
            clone, stats = restoration(root, paths, path)
            status = run(plain, clone) if label == "styles" else run(clone, stripped)
            observations[path] = dict(**stats, restored=status)
        result[label] = observations
    result["numbering"] = dict(root_attributes=len(nums.attrib),
        root_ignorable="{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable" in nums.attrib,
        definitions=len(nums.findall(W+"abstractNum")), levels=len(list(nums.iter(W+"lvl"))))
    # Reachability limited to direct references, defaults and basedOn.
    keys = {n.get(W+"val") for tag in ("pStyle","rStyle","tblStyle") for n in body.iter(W+tag)}
    definitions = styles.findall(W+"style")
    keys.update(n.get(W+"styleId") for n in definitions if n.get(W+"default") in ("1","true","on"))
    while True:
        reached = [n for n in definitions if n.get(W+"styleId") in keys]
        parents = {p.get(W+"val") for n in reached for p in n.findall(W+"basedOn")}
        if parents <= keys:
            break
        keys.update(parents)
    result["reachable_caps"] = sum(len(locate(n,"rPr/caps")) for n in reached)
    result["first_caps_position"] = list(styles.iter()).index(locate(styles,"rPr/caps")[0])+1
    list_keys = {n.get(W+"styleId") for n in definitions if locate(n,"pPr/numPr/numId")}
    result["direct_list_paragraphs"] = sum(n.get(W+"val") in list_keys for n in body.iter(W+"pStyle"))
    result["first_noProof_only"] = run(proof, stripped)
    result["controls"] = {name:control(name) for name in ("empty","caps","hidden","unknown","list","list_ignorable")}
    return result


if __name__ == "__main__":
    try:
        report = main()
    except Exception:
        raise SystemExit("Audit failed; input and diagnostics suppressed.") from None
    Path(__file__).with_suffix(".json").write_text(json.dumps(report, indent=2)+"\n")
