"""Additional P1 controls for transformed boundaries and owner-scoped references."""
from copy import deepcopy
from pathlib import Path
import sys

from runpy import run_path

from lxml import etree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rebuild'))
from fixture_layout import fixture_dir
_p = run_path(str(fixture_dir('entry') / 'p.py'))
package, pack = _p['package'], _p['pack']


def change(files, path, old, new):
    if files[path].count(old.encode()) != 1:
        raise ValueError((path, old))
    files[path] = files[path].replace(old.encode(), new.encode())


def grouped(profile, y):
    files = package(profile, 'base')
    # One title nested in a 960px square. The parent relays the effective
    # position from the layout. The group rotates it, then translates it.
    group = ('<p:grpSp><p:nvGrpSpPr><p:cNvPr id="4" name="group"/>'
             '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr>'
             f'<a:xfrm rot="10800000"><a:off x="0" y="{y}"/>'
             '<a:ext cx="9144000" cy="9144000"/><a:chOff x="0" y="0"/>'
             '<a:chExt cx="9144000" cy="9144000"/></a:xfrm></p:grpSpPr>')
    change(files, 's1.xml', '<p:grpSpPr/>', '<p:grpSpPr/>' + group)
    change(files, 's1.xml', '</p:sp><p:sp>', '</p:sp></p:grpSp><p:sp>')
    return files


def groups(base):
    for case, dy in [('group-in', -1905000), ('group-out', 0), ('group-cross', -1524000)]:
        key = 'P1/Strict/' + case
        data = pack(grouped('Strict', dy))
        if case == 'group-cross':
            yield key, data, 'unsupported', []
            continue
        pages = deepcopy(base)
        for page in pages:
            for item in page:
                item['id'] = item['id'].replace('P1/Strict/base', key)
        if case == 'group-in':
            # 180° around (480,480), then -200px.
            pages[1][0].update(rect=[480, 616, 384, 96], turn=2)
        else:
            pages[1].pop(0)
        yield key, data, 'strict', pages


def split_parent(profile):
    files = package(profile, 'base')
    for path in ['m.xml', '_rels/m.xml.rels', 't.xml']:
        files[path.replace('m.xml', 'm2.xml').replace('t.xml', 't2.xml')] = files[path]
    for part, kind in [('m2.xml', 'presentationml.slideMaster'), ('t2.xml', 'theme')]:
        change(files, '[Content_Types].xml', '</Types>',
               f'<Override PartName="/{part}" ContentType="{_p["MIME"]}{kind}+xml"/></Types>')
    change(files, 'p.xml', '</p:sldMasterIdLst>',
           '<p:sldMasterId id="2147483651" r:id="D"/></p:sldMasterIdLst>')
    # Use r:id="A" for the layout of *each* master. Both themes use "C".
    def rels(path, keep, replacements):
        root = ET.fromstring(files[path])
        for row in list(root):
            if row.get('Id') not in keep:
                root.remove(row)
                continue
            if row.get('Id') in replacements:
                row.set('Id', replacements[row.get('Id')])
        files[path] = ET.tostring(root)

    main = ET.fromstring(files['_rels/p.xml.rels'])
    extra = deepcopy(main[0])
    extra.attrib.update({'Id': 'D', 'Target': 'm2.xml'})
    main.append(extra)
    files['_rels/p.xml.rels'] = ET.tostring(main)
    rels('_rels/m.xml.rels', {'B', 'C'}, {'B': 'A'})
    rels('_rels/m2.xml.rels', {'A', 'C'}, {})
    change(files, '_rels/m2.xml.rels', 'Target="t.xml"', 'Target="t2.xml"')
    change(files, '_rels/l1.xml.rels', 'Target="m.xml"', 'Target="m2.xml"')
    change(files, 'm.xml', '<p:sldLayoutId id="2147483649" r:id="A"/>', '')
    change(files, 'm.xml', 'r:id="B"', 'r:id="A"')
    change(files, 'm2.xml', '<p:sldLayoutId id="2147483650" r:id="B"/>', '')
    change(files, 'm2.xml', 'sz="4400"', 'sz="3600"')
    change(files, 'm2.xml', 'accent1="accent1"', 'accent1="accent2"')
    change(files, 't2.xml', '<a:accent2><a:srgbClr val="CC0000"/>',
           '<a:accent2><a:srgbClr val="006600"/>')
    for layout, rgb in [('l1.xml', 'CC0000'), ('l2.xml', '0000CC')]:
        change(files, layout, f'<a:srgbClr val="{rgb}"/>', '<a:schemeClr val="accent1"/>')
    return files


def verify_origins(profile, run, results):
    for case in ['base', 'layout-zero', 'implicit']:
        docs = package(profile, 'base' if case == 'implicit' else case)
        if case == 'implicit':
            for name in ['s1.xml', 'm.xml']:
                change(docs, name, ' idx="0"', '')
        got = run(pack(docs))
        title = got['pages'][1]['items'][0]
        def at(name, fragment, explicit=True):
            return [list(docs).index(name)+1, docs[name].index(fragment), explicit]
        expected = {
            'off': at('l1.xml', b'<a:off'),
            'ext': at('l1.xml', b'<a:ext'),
            'size': at('m.xml', b'sz="4400"'),
            'fill': at('l1.xml', b'val="CC0000"'),
            'bold': at('s1.xml', b'<a:rPr', False),
            'latin': at('s1.xml', b'typeface='),
        }
        for field, name, explicit in [
                ('slideIdx', 's1.xml', case != 'implicit'),
                ('layoutIdx', 'l1.xml', case == 'layout-zero'),
                ('masterIdx', 'm.xml', case != 'implicit')]:
            expected[field] = at(name, b'idx="0"' if explicit else b'<p:ph', explicit)
        if any(title['origin'].get(k) != v for k, v in expected.items()):
            raise AssertionError((profile, case, 'origin'))
        results[profile + '/origin-' + case] = got['status']


def check(run):
    results = {}
    for profile in ['Strict', 'Transitional']:
        verify_origins(profile, run, results)
        files = split_parent(profile)
        ids = {name: i for i, name in enumerate(files, start=1)}
        def valid():
            got = run(pack(files))
            if got['status'] != 'strict' or len(got['pages']) != 2:
                raise AssertionError((profile, 'split', got['status']))
            for page, names, title, fill, pt in zip(
                    got['pages'],
                    [('s2.xml', 'l2.xml', 'm.xml', 't.xml'),
                     ('s1.xml', 'l1.xml', 'm2.xml', 't2.xml')],
                    ['HEAD2', 'HEAD1'], ['CC0000', '006600'], [44, 36], strict=True):
                s, l, m, t = (ids[name] for name in names)
                item, sub = page['items']
                if not (page['part'] == s and not page['hidden']
                        and item['text'] == title and item['fill'] == fill
                        and abs(item['px'] - pt * 4 / 3) < 1e-6
                        and item['sources'] == [s, l, l, m, m, t]
                        and item['origin']['map'] == [m, files[names[2]].index(b'accent1='), True]
                        and item['origin']['theme'] == [t, files[names[3]].index(
                            b'val="' + fill.encode() + b'"'), True]
                        and sub['text'] == 'SUB' + title[-1]):
                    raise AssertionError((profile, 'parent resolution', names))
            return got['status']
        results[profile + '/split'] = valid()
        for name, path, old, new in [
                ('duplicate-layout-id', 'm2.xml', 'id="2147483649"', 'id="2147483650"'),
                ('wrong-parent', '_rels/l1.xml.rels', 'Target="m2.xml"', 'Target="m.xml"'),
                ('bad-layout-key', 'm2.xml', 'r:id="A"', 'r:id="missing"'),
                ('wrong-theme-type', '_rels/m2.xml.rels', 'Target="t2.xml"', 'Target="m.xml"')]:
            broken = files.copy()
            change(broken, path, old, new)
            got = run(pack(broken))
            if got['status'] != 'invalid' or got.get('pages'):
                raise AssertionError((profile, name, got['status']))
            if name in ('duplicate-layout-id', 'bad-layout-key') and (
                    got['part'] != ids['m2.xml'] or got['byte'] != broken['m2.xml'].index(b'<p:sldLayoutId ')):
                raise AssertionError((profile, name, 'wrong failure location'))
            results[profile + '/' + name] = got['status']
            results[profile + '/' + name + '-recovery'] = valid()
        # A layout failure on the first slide must not conceal later ambiguity.
        docs = package(profile, 'layout-wrong')
        change(docs, 's2.xml', 'HEAD2', 'WWWWWWWWWW')
        got = run(pack(docs))
        if got['status'] != 'unsupported' or got.get('load') == 'strict' or got.get('pages'):
            raise AssertionError((profile, 'layout before meaning'))
        results[profile + '/later-ambiguity'] = got['status']
        # A complete overlap, even one after rotation, and clipped or invisible
        # text must never be reported as a successful slide.
        for name, docs, path, old, new in [
                ('overlap', package(profile, 'base'), 'l1.xml', 'y="457200"', 'y="2743200"'),
                ('rotated-overlap', grouped(profile, -5029200), 's1.xml', 'x="0" y="-5029200"', 'x="-3657600" y="-5029200"'),
                ('overflow', package(profile, 'base'), 's1.xml', 'HEAD1', 'WWWWWWWWWW'),
                ('same-color', package(profile, 'base'), 'l1.xml', 'CC0000', 'FFFFFF'),
                ('no-fill-white', package(profile, 'base'), 'l1.xml',
                 '<a:solidFill><a:srgbClr val="CC0000"/></a:solidFill>', '<a:noFill/>')]:
            change(docs, path, old, new)
            got = run(pack(docs))
            if (got['status'] != 'unsupported' or got['stage'] != 'Layout'
                    or got['load'] != 'strict' or got['pages']):
                raise AssertionError((profile, name, got['status']))
            results[profile + '/' + name] = got['status']
            results[profile + '/' + name + '-recovery'] = valid()
        docs = package(profile, 'run-24')
        change(docs, 's1.xml', ' b="1"', '')
        change(docs, 'm.xml', 'sz="4400"', 'sz="4400" b="1"')
        got = run(pack(docs))
        title = got['pages'][1]['items'][0]
        master = list(docs).index('m.xml')+1
        if not (title['bold'] and title['px'] == 32 and title['sources'][-1] == master
                and title['origin']['bold'] == [master, docs['m.xml'].index(b'b="1"'), True]):
            raise AssertionError((profile, 'inherited bold'))
        results[profile + '/inherited-bold'] = got['status']
    return results
