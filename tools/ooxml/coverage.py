"""Measure explicit XSD paths in fixed synthetic inputs. This is not a conformance score."""
import argparse
import csv
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/ooxml"))
from office import body_image, chart, directional, documents

MODULES = dict(w="wml", x="sml", p="pml", a="dml-main", c="dml-chart",
               wp="dml-wordprocessingDrawing", pic="dml-picture", xdr="dml-spreadsheetDrawing")
XML = "http://www.w3.org/XML/1998/namespace"
XSD = "http://www.w3.org/2001/XMLSchema"
KINDS = ("elements", "attrs", "edges", "triples")


def extract(folder):
    """Resolve ref, type, extension and groups. Keep the child's actual type for triples."""
    roots, fingerprints = {}, {}
    for path in sorted(folder.glob("*.xsd")):
        node = ET.parse(str(path), ET.XMLParser(no_network=True, resolve_entities=False)).getroot()
        uri = node.get("targetNamespace")
        if not uri or uri in roots:
            raise ValueError(path)
        roots[uri] = node
        fingerprints[path.stem] = hashlib.sha256(path.read_bytes()).hexdigest()
    by_uri = {root.get("targetNamespace"): key for key, name in MODULES.items()
              for root in [roots_by_file(roots, name)]}
    labels = {uri: Path(root.base).stem for uri, root in roots.items()}
    labels.update(by_uri)
    labels[XML] = "xml"
    index = {(ET.QName(child).localname, (uri, child.get("name"))): child
             for uri, root in roots.items() for child in root if child.get("name")}

    def ref(n, value):
        prefix, _, name = value.rpartition(":")
        return (XML if prefix == "xml" else n.nsmap[prefix or None]), name

    def label(key):
        uri, name = key
        return f"{labels[uri]}:{name}" if uri else name

    def elem(n):
        if n.get("ref"):
            n = index["element", ref(n, n.get("ref"))]
        schema = n.getroottree().getroot()
        uri = schema.get("targetNamespace")
        if n.getparent() != schema and n.get("form", schema.get("elementFormDefault")) != "qualified":
            uri = None
        ct = n.find(f"{{{XSD}}}complexType")
        if n.get("type"):
            key = ref(n, n.get("type"))
            ct = index.get(("complexType", key))
            if ct is None and key[0] != XSD and ("simpleType", key) not in index:
                raise ValueError(key)
        return label((uri, n.get("name"))), ct

    @lru_cache(None)
    def expand(ct):
        children, attrs = set(), set()

        def walk(node):
            for k in node:
                if not isinstance(k.tag, str) or k.get("maxOccurs") == "0":
                    continue
                tag = ET.QName(k).localname
                if tag == "element":
                    children.add(elem(k))
                elif tag == "attribute" and k.get("use") != "prohibited":
                    schema = k.getroottree().getroot()
                    qualified = k.get("form", schema.get("attributeFormDefault")) == "qualified"
                    attrs.add(label(ref(k, k.get("ref")) if k.get("ref") else
                                    (schema.get("targetNamespace") if qualified else None, k.get("name"))))
                elif tag in ("group", "attributeGroup") and k.get("ref"):
                    walk(index[tag, ref(k, k.get("ref"))])
                elif tag == "extension":
                    base = ref(k, k.get("base"))
                    if base[0] != XSD and ("simpleType", base) not in index:
                        ch, at = expand(index["complexType", base])
                        children.update(ch)
                        attrs.update(at)
                    walk(k)
                elif tag in ("complexContent", "simpleContent", "choice", "sequence", "all",
                             "group", "attributeGroup", "restriction"):
                    walk(k)
                elif tag not in ("any", "anyAttribute", "annotation", "attribute"):
                    raise ValueError(tag)
        if ct is not None:
            walk(ct)
        return children, attrs

    universe = set()
    for uri in by_uri:
        for el in roots[uri].iter(f"{{{XSD}}}element"):
            if not el.get("name") or el.get("maxOccurs") == "0":
                continue
            name, typ = elem(el)
            universe.add(("elements", name))
            children, attrs = expand(typ)
            universe.update(("attrs", name, attr) for attr in attrs)
            for child, ctype in children:
                universe.add(("edges", name, child))
                universe.update(("triples", name, child, g) for g, _ in expand(ctype)[0])
    return universe, labels, fingerprints


def roots_by_file(roots, stem):
    return next(root for root in roots.values() if Path(root.base).stem == stem)


def observe(inputs, labels):
    result = set()

    def name(q):
        uri, local = ET.QName(q).namespace, ET.QName(q).localname
        return f"{labels.get(uri, '?')}:{local}" if uri else local

    for blob in inputs:
        with ZipFile(io.BytesIO(blob)) as doc:
            for part in doc.namelist():
                if not part.endswith(".xml"):
                    continue
                root = ET.fromstring(doc.read(part), ET.XMLParser(no_network=True, resolve_entities=False,
                                                                    remove_comments=True, remove_pis=True))
                for n in root.iter():
                    tag = name(n.tag)
                    result.add(("elements", tag))
                    result.update(("attrs", tag, name(attr)) for attr in n.attrib)
                    for child in n:
                        ct = name(child.tag)
                        result.add(("edges", tag, ct))
                        result.update(("triples", tag, ct, name(g.tag)) for g in child)
    return result


def run(schemas, out):
    out.mkdir(exist_ok=True, parents=True)
    docs = documents()
    report = {}
    with (out / "paths.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t")
        writer.writerow(["edition", "module", "kind", "path", "in_input"])
        for ed in ("Strict", "Transitional"):
            strict = ed == "Strict"
            universe, labels, files = extract(schemas / ("OfficeOpenXML-XMLSchema-" + ed))
            inputs = [] if strict else list(docs.values())
            inputs.extend(body_image(strict, m) for m in ("alone", "same-id", "hidden"))
            inputs.append(directional(strict))
            inputs.extend(chart(docs["sample.pptx"], strict, m) for m in ("visible", "no-key", "no-ticks"))
            observed = observe(inputs, labels)
            counts = {m: {k: [0, 0] for k in KINDS} for m in MODULES}
            for path in sorted(universe):
                module = path[1].split(":")[0]
                present = int(path in observed)
                pair = counts[module][path[0]]
                pair[0] += present
                pair[1] += 1
                writer.writerow([ed, module, path[0], "/".join(path[1:]), present])
            report[ed] = dict(files=files, inputs=len(inputs), counts=counts)
            print(ed, len(files), len(universe), len(observed & universe))
    (out / "structure.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("schemas", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    run(args.schemas, args.out)
