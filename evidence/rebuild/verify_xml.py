"""Offline independent L1a acceptance. No Office files, no actual text in test output."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "docs/rebuild/fixtures.json"
CORPUS_HASH = "b5999ce991f065d52a67e8be7bb45fa4774b2a8902937b86318f1dcd860fdd0d"
XML = "http://www.w3.org/XML/1998/namespace"
XMLNS = "http://www.w3.org/2000/xmlns/"


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def probe(binary, part):
    source = part if isinstance(part, bytes) else part.encode()
    p = subprocess.run([binary], input=source, capture_output=True, timeout=4)
    allowed = (b"ok", b"invalid", b"forbidden", b"unsupported", b"limit")
    if p.returncode or p.stderr or p.stdout.strip() not in allowed:
        raise ValueError("unexpected process output or failure")
    return p.stdout.strip().decode()


def extras():
    valid = {
        "prefix": '<x:a xmlns:x="urn:a"><x:b/></x:a>',
        "rebind": '<x:a xmlns:x="urn:a"><x:b xmlns:x="urn:b"/><x:c/></x:a>',
        "reset-default": '<a xmlns="urn:a"><b xmlns=""><c/></b></a>',
        "implicit-xml": '<a xml:space="preserve"/>',
        "xml-bound": f'<a xmlns:xml="{XML}" xml:lang="ja"/>',
        "two-attrs": '<a xmlns="urn:a" xmlns:b="urn:a" k="1" b:k="2"/>',
        "literal-dtd": '<r><!-- <!DOCTYPE a> --><![CDATA[<!DOCTYPE a>]]></r>',
        "bom": '\ufeff<?xml version="1.0" encoding="UTF-8"?><r>あ</r>',
        "leading-pi": '<?xml-stylesheet type="x"?><r/>',
        "comment-tail": '<r/><!-- ok -->',
        "char-ref": '<r>&#9;&amp;lt;&#x1F600;</r>',
        "whitespace": '<r a="x\ty&#x9;">\r\nあ</r>',
        "xml-unicode": '<文:要素 xmlns:文="urn:doc" 文:属性="値"/>',
    }
    invalid = {
        "dup-attr": '<r a="0" a="0"/>',
        "dup-expanded": '<r xmlns:x="urn:a" xmlns:y="urn:a" x:k="0" y:k="1"/>',
        "dup-default": '<r xmlns="urn:a" xmlns="urn:a"/>',
        "dup-prefix": '<r xmlns:p="urn:a" xmlns:p="urn:a"/>',
        "unbound-attr": '<r p:a="a"/>',
        "unbound-after-exit": '<r><a xmlns:p="urn:p"/><p:b/></r>',
        "prefix-empty": '<r xmlns:x=""/>',
        "wrong-xml": '<r xmlns:xml="urn:x"/>',
        "reserved-xml": f'<r xmlns:x="{XML}"/>',
        "reserved-xml-default": f'<r xmlns="{XML}"/>',
        "reserved-xmlns": f'<r xmlns:x="{XMLNS}"/>',
        "reserved-prefix": '<xmlns:r/>',
        "colon": '<r:x:y xmlns:r="urn:r"/>',
        "unequal-qname": '<x:a xmlns:x="urn:x" xmlns:y="urn:x"></y:a>',
        "unknown-entity": '<r>&unused;</r>',
        "bad-ref": '<r>&#0;</r>',
        "surrogate-ref": '<r>&#xD800;</r>',
        "bad-utf8": b'<r>\xff</r>',
        "invalid-char": '<r>\x01</r>',
        "declaration-after-ws": ' <?xml version="1.0"?><r/>',
        "no-root": '<!-- empty -->',
        "multiple": '<r/><s/>',
        "tail": '<r/>bad',
        "bad-cdata": '<a><![CDATA[abc</a>',
        "no-end": '<r><x/>',
    }
    forbidden = {"internal": '<!DOCTYPE r [<!ENTITY e "ok">]><r>&e;</r>',
                 "external": '<!DOCTYPE r SYSTEM "urn:never-read"><r/>'}
    unsupported = {"utf16": '<r/>'.encode("utf-16"),
                   "other-version": '<?xml version="1.1"?><r/>',
                   "latin1": '<?xml version="1.0" encoding="ISO-8859-1"?><r/>'}
    for expected, rows in (("ok", valid), ("invalid", invalid), ("forbidden", forbidden),
                           ("unsupported", unsupported)):
        for name, xml in rows.items():
            yield name, xml, expected


def main():
    binary = Path(sys.argv[1]).resolve()
    raw = FIXTURES.read_bytes()
    if sha256(raw).hexdigest() != CORPUS_HASH:
        raise ValueError("unreviewed inputs")
    data = json.loads(raw, object_pairs_hook=unique)
    observations = {}
    problems = []
    for key, case in data.items():
        got = [probe(binary, part) for part in case["parts"]]
        # In all two-part negative examples only the first (slide) is malformed.
        if got != [case["expected"]["xml"]] + ["ok"] * (len(got) - 1):
            problems.append(key)
        observations[key] = got
    supplemental = {}
    for name, xml, expected in extras():
        observed = probe(binary, xml)
        supplemental[name] = observed
        if observed != expected:
            problems.append(name)
    result = dict(corpus=CORPUS_HASH, binary=sha256(binary.read_bytes()).hexdigest(),
                  groups=len(data), parts=Counter(x for xs in observations.values() for x in xs),
                  supplemental=Counter(supplemental.values()), failures=problems,
                  observations=observations, extra=supplemental)
    print(json.dumps(result, indent=2))
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
