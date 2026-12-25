"""A28 fixed-PNG foreground probes. In-memory derivatives, aggregate output only."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

import a2819
from a28_raster_probe import check, inputs, pinned
from load_summary import OFFICE

BINARY = Path(os.environ.get("A28_OFFICE", OFFICE))
SHAPE = re.compile(rb'<p:(sp|graphicFrame)\b.*?</p:\1>')
PARA = re.compile(rb'<a:p>.*?</a:p>')
PARTS = (13, 17, 21, 25)


def pack(parts):
    buf = BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as z:
        for key, data in parts.items():
            z.writestr(key, data)
    return buf.getvalue()


def run(data, mode):
    result = subprocess.run([BINARY, mode], input=data, capture_output=True, timeout=30, check=True)
    return json.loads(result.stdout)


def without_images(raw):
    with ZipFile(BytesIO(raw)) as z:
        a2819.verify_xml(z, True)
        parts = {name: z.read(name) for name in z.namelist()}
    names = list(parts)
    for slide, image in ((13, 33), (25, 34)):
        owner, rel = names[slide-1:slide+1]
        parts[owner], count = re.subn(b'<p:bg>.*?</p:bg>', b'', parts[owner])
        check(count == 1)
        parts[rel], count = re.subn(b'<Relationship [^>]+/image" [^>]*/>', b'', parts[rel])
        check(count == 1)
        del parts[names[image-1]]
    # Leave the unused Default and the external hyperlink intact.
    return parts


def shapes(parts, part):
    return list(SHAPE.finditer(list(parts.values())[part-1]))


def edit(parts, part, index, replacement):
    key = list(parts)[part-1]
    match = shapes(parts, part)[index]
    return {**parts, key: parts[key][:match.start()] + replacement + parts[key][match.end():]}


def probe(parts):
    result = run(pack(parts), '--diagnose-compatible')
    check(not result['truncated'] and not result['fatal'])
    rows = []
    for f in result['findings']:
        part, at = f['errorPart'], f['errorByte']
        if f['phase'] == 'layout':
            rows.append([f['part'], 'layout', f['status']])
        else:
            check(part in PARTS)
            tag = re.match(rb'<([ap]:[A-Za-z]+)\b', list(parts.values())[part-1][at:])
            check(tag is not None)
            rows.append([part, at, tag[1].decode(), f['phase'], f['status']])
    return rows


def nospace(shape):
    return re.sub(rb'<a:spcAft>.*?</a:spcAft>(?=<a:buNone/>)', b'', shape)


def narrow(parts):
    # Destructive controls on copies only. Never used as a display oracle.
    for part, index in ((13, 0), (17, 2), (17, 3), (21, 2)):
        shape = nospace(shapes(parts, part)[index][0])
        start, *tail = list(PARA.finditer(shape))
        check(tail)
        parts = edit(parts, part, index, shape[:start.end()] + shape[tail[-1].end():])
    shape = shapes(parts, 25)[1][0]
    return edit(parts, 25, 1, re.sub(rb'<a:effectLst>.*?</a:effectLst>', b'', shape))


def structural(parts, reduced):
    text, bullets = [m[0] for m in shapes(parts, 17)[2:]]
    groups = [re.findall(rb'<a:pPr\b.*?</a:pPr>', p) for p in PARA.findall(text)]
    check(list(map(len, groups)) == [1, 9, 7, 4, 1, 1, 2, 1])
    check(len({p for g in groups for p in g}) == 1)
    trimmed, count = re.subn(rb'(?<=</a:r>)<a:pPr\b.*?</a:pPr>', b'', nospace(text))
    check(count == 18)
    out = {'duplicates': count}

    def only(part, index, shape):
        return probe(edit(reduced, part, index, shape))

    out['withoutNonBulletSpacing'] = probe(edit(edit(reduced, 17, 2, nospace(text)), 17, 3, nospace(bullets)))
    out['dedup'] = only(17, 2, trimmed)
    bullets = PARA.sub(b'', bullets, count=1)
    out['bulletOnly'] = only(17, 3, bullets)
    bullets = bullets.replace(b'<a:buSzPct val="100000"', b'<a:buSzPct val="100%"')
    out['percent'] = only(17, 3, bullets)
    bullets = re.sub(rb'<a:(?:latin|ea|cs)\b[^>]*/>', b'', bullets)
    out['withoutFont'] = only(17, 3, bullets)
    out['dot'] = only(17, 3, bullets.replace(b'&#x25B8;', '•'.encode()))
    shadow = shapes(parts, 25)[1][0]
    out['simpleShadow'] = only(25, 1, shadow.replace(b'sx="100000" sy="100000" kx="0" ky="0" algn="bl" ', b''))
    return out


def layout(parts):
    # Optical contrast control for white text after removing the background.
    parts = parts.copy()
    for part in (13, 25):
        key = list(parts)[part-1]
        bg = b'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="12141C"/></a:solidFill></p:bgPr></p:bg>'
        parts[key] = parts[key].replace(b'<p:spTree>', bg + b'<p:spTree>')
    result = {'dark': probe(parts)}
    combined = parts
    for part, index in ((13, 2), (17, 1), (21, 3), (25, 0)):
        rows = probe(edit(parts, part, index, b''))
        result[f'without-{part}-{index+1}'] = rows
        combined = edit(combined, part, index, b'')
    data = pack(combined)
    report = run(data, '--diagnose-compatible')
    reader = run(data, '--compatible')
    result['reducedControl'] = dict(coverage=report['coverage'], warnings=report['warnings'],
                                    pages=len(reader.get('pages', [])), status=reader.get('status'))
    return result


def main():
    docs = pinned(inputs())
    digest, = [h for h in docs if h.startswith('8042790f')]
    raw = docs[digest]
    check(sha256(raw).hexdigest() == digest)
    parts = without_images(raw)
    reduced = narrow(parts)
    original = run(raw, '--summary-compatible')
    report = dict(sha256=digest, original=[original.get(k) for k in ('part', 'stage', 'status')],
                  foreground=probe(parts), controls=structural(parts, reduced),
                  reduced=probe(reduced), layout=layout(reduced))
    print(json.dumps(report))


if __name__ == '__main__':
    main()
