"""R3. Check source IDs, byte anchors, omission and placement against synthetic source bytes."""
import json
from pathlib import Path
import re
import subprocess

from load import (CLI, DOCUMENT, ROOT, SLIDE, WORKSHEET, build, change, digest, ensure,
                  fixed_controls, pack, unique)

OUT = ROOT / 'target/rc3/origins.json'
MASTER = 'ppt/slideMasters/slideMaster1.xml'
THEME = 'ppt/theme/theme1.xml'
LAYOUT = 'ppt/slideLayouts/slideLayout{}.xml'
RELS = 'ppt/slides/_rels/slide1.xml.rels'
MEETING = 'early/meeting.pptx'


def run(files):
    data = pack(files)
    result = subprocess.run([CLI, '--origins'], input=data, capture_output=True, timeout=10,
                            check=True)
    ensure(not result.stderr and len(result.stdout.splitlines()) == 1, 'unexpected trace')
    return dict(sha256=digest(data), **json.loads(result.stdout, object_pairs_hook=unique))


def part_id(files, name):
    return list(files).index(name) + 1


def source(files, part, token, rule='explicit', dependencies=(), occurrence=0):
    positions = list(re.finditer(re.escape(token), files[part]))
    return dict(part=part_id(files, part), byte=positions[occurrence].start(), rule=rule,
                dependencies=[{k: v for k, v in ref.items() if k != 'dependencies'}
                              for ref in dependencies])


def word(files):
    def at(*args, **kwargs):
        return source(files, DOCUMENT, *args, **kwargs)
    return dict(widths=[at(b'w:w="1000"', occurrence=i) for i in range(3)],
                cells=[dict(text=at(b'<w:t>', occurrence=i),
                            span=at(b'<w:tc>', 'default', occurrence=i)) for i in range(2)])


def sheet(files):
    def at(*args):
        return source(files, WORKSHEET, *args)
    row, col = at(b'r="7"'), at(b'r="C7"')
    return [dict(row=row, column=col, number=None),
            dict(row=row, column=at(b'<c><v>0', 'next', [col]), number=at(b'<v>0')),
            dict(row=at(b'<row>', 'next', [row]), column=at(b'<c><v>9', 'default'),
                 number=at(b'<v>9'))]


def slide(files, layout, x):
    child = source(files, SLIDE, b'idx="4"')
    parent = source(files, layout, b'idx="4"')
    def inherited(token):
        return source(files, layout, token, 'inherited', [child, parent])
    return dict(index=child, layout_index=parent, text=source(files, SLIDE, b'<a:t>TITLE'),
                geometry=inherited(b'prst="rect"'), fill=inherited(b'val="'),
                x=inherited(f'x="{x}"'.encode()),
                y=inherited(b'y="457200"'), cx=inherited(b'cx="3657600"'),
                cy=inherited(b'cy="914400"'))


def checked(files, display, number, prefix='rId', color='CC0000'):
    item = run(files)
    parts = [0] * 4
    key = None
    if DOCUMENT in files:
        parts[0] = part_id(files, DOCUMENT)
        expected = word(files)
        origins = [dict(row=1, column=i, span=1) for i in (1, 2)]
    elif WORKSHEET in files:
        parts[0] = part_id(files, WORKSHEET)
        expected = sheet(files)
        # C7 has no number. Keep its location without counting an extra visible value.
        display = [['Sheet1/C7', '', [160, 144, 80, 24]], *display]
        origins = [dict(row=r, column=c) for r, c in [(7, 3), (7, 4), (8, 1)]]
    else:
        layout = LAYOUT.format(number)
        parts = [part_id(files, part) for part in [SLIDE, layout, MASTER]]
        parts.append(part_id(files, THEME) if THEME in files else 0)
        key = prefix + str(number)
        emu = [v * 9525 for v in display[0][2]]
        expected = slide(files, layout, emu[0])
        origins = [dict(boxEmu=emu)]
    ensure(item['parts'] == parts and item['layoutKey'] == key, 'wrong part selection')
    ensure(item['sources'] == expected, 'wrong source part, offset, rule or dependency')
    commands = [dict(bounds=box, clip=box, order=i, text=text, origin=origins[i],
                     fill=color if key else None) for i, (_, text, box) in enumerate(display)]
    ensure(item['drawing'] == 'ok' and item['commands'] == commands, 'wrong command trace')
    return item


def reordered(files):
    # Rename only attribute values in XML. Do not rewrite binary data or displayed strings.
    return {name: re.sub(rb'((?:Id|r:id)=")rId([0-9]+)"', rb'\1Relation_\2"', body)
            if name.endswith(('.xml', '.rels')) else body
            for name, body in reversed(files.items())}


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.unlink(missing_ok=True)
    build('--example', 'load')
    samples, controls = fixed_controls()
    rows = {}
    for name, files in samples.items():
        display = controls[name]['display']
        number = 7 if name == MEETING else 1
        rows[name] = checked(files, display, number)
        rows[name+'/reversed'] = checked(reordered(files), display, number, 'Relation_')
        ensure(rows[name]['sha256'] == controls[name]['sha256'], name)

    # Distinct geometry and paint for every possible master → layout → master cycle.
    variants = reordered(samples[MEETING])
    for i in range(1, 12):
        path = LAYOUT.format(i)
        variants = change(variants, path, b'x="914400"', f'x="{i * 9525}"'.encode())
        variants = change(variants, path, b'CC0000', f'CC00{i:02X}'.encode())
    for i in range(1, 12):
        files = variants if i == 7 else change(variants, RELS, b'slideLayout7.xml',
                                                f'slideLayout{i}.xml'.encode())
        display = [['slide1/shape2', 'TITLE', [i, 48, 384, 96]]]
        rows[f'layout/{i}'] = checked(files, display, i, 'Relation_', f'CC00{i:02X}')

    selected = LAYOUT.format(7)
    wrong = change(variants, selected, b'idx="4"', b'idx="5"')
    item = run(wrong)
    ensure(item.get('meaning') == 'unsupported' and 'commands' not in item
           and item['diagnostic']['part'] == part_id(wrong, selected), 'wrong mismatch origin')
    rows['wrong-index'] = item
    wrong = change(variants, MASTER, b'r:id="Relation_7"', b'r:id="Relation_77"')
    item = run(wrong)
    ensure(item.get('status') == 'invalid' and item.get('stage') == 'structure' and
           item['part'] == part_id(wrong, MASTER) and 'commands' not in item, 'dangling key')
    rows['wrong-layout-key'] = item
    ensure(len(rows) == len({row['sha256'] for row in rows.values()}) == 31, 'incomplete trials')
    report = dict(loader=digest(CLI.read_bytes()), controls=9, reversed=9, layouts=11,
                  rejected=2, measurements=rows)
    OUT.write_text(json.dumps(report, separators=(',', ':')) + '\n')
    print('R3 origins: 9 fixed, 9 reversed/renamed, 11 distinct layout selections, 2 rejected')


if __name__ == '__main__':
    main()
