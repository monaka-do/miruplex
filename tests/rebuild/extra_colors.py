"""P1 H3. Independent 3-by-3 selection and provenance check for each vocabulary."""
from itertools import product
from pathlib import Path
import sys

from runpy import run_path


sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rebuild'))
from fixture_layout import fixture_dir
_fixture = run_path(str(fixture_dir('entry') / 'p.py'))
# Rows are slide absent, explicit master, override. Columns are the same for layout.
_EXPECTED = (
    ('m.xml', 'm.xml', 'l1.xml'),
    ('m.xml', 'm.xml', 'm.xml'),
    ('s1.xml', 's1.xml', 's1.xml'),
)
_MODES = ('absent', 'master', 'override')
_COLORS = {'m.xml': ('accent1', 'CC0000'), 'l1.xml': ('accent2', '006600'),
           's1.xml': ('accent3', '0000CC')}


def _replace(files, part, old, new):
    if files[part].count(old.encode()) != 1:
        raise AssertionError((part, old))
    files[part] = files[part].replace(old.encode(), new.encode())


def _files(profile, slide, layout):
    files = _fixture['package'](profile, 'base')
    attrs = files['m.xml'].split(b'<p:clrMap ', 1)[1].split(b'/>', 1)[0].decode()
    _replace(files, 'l1.xml', '<a:srgbClr val="CC0000"/>', '<a:schemeClr val="accent1"/>')
    for part, tag, mode in [('s1.xml', 'sld', slide), ('l1.xml', 'sldLayout', layout)]:
        slot, rgb = _COLORS[part]
        _replace(files, 't.xml', f'<a:{slot}><a:srgbClr val="CC0000"/>',
                 f'<a:{slot}><a:srgbClr val="{rgb}"/>')
        if mode == 'absent':
            continue
        values = attrs.replace('accent1="accent1"', f'accent1="{slot}"')
        mapping = ('<a:masterClrMapping/>' if mode == 'master'
                   else f'<a:overrideClrMapping {values}/>')
        end = f'</p:{tag}>'
        _replace(files, part, end, f'<p:clrMapOvr>{mapping}</p:clrMapOvr>{end}')
    return files


def check(run):
    results = {}
    for profile, i, j in product(('Strict', 'Transitional'), range(3), range(3)):
        slide, layout = _MODES[i], _MODES[j]
        key = f'{profile}/slide-{slide}/layout-{layout}'
        files = _files(profile, slide, layout)
        ids = {path: idx for idx, path in enumerate(files, 1)}
        owner = _EXPECTED[i][j]
        slot, rgb = _COLORS[owner]
        expected = {
            'fill': [ids['l1.xml'], files['l1.xml'].index(b'val="accent1"'), True],
            'map': [ids[owner], files[owner].index(f'accent1="{slot}"'.encode()), True],
            'theme': [ids['t.xml'], files['t.xml'].index(f'val="{rgb}"'.encode()), True],
        }
        for field, name, mode in [('slideMapChoice', 's1.xml', slide),
                                  ('layoutMapChoice', 'l1.xml', layout)]:
            if field == 'layoutMapChoice' and slide != 'absent':
                continue
            prefix = {'master': b'<a:masterClrMapping', 'override': b'<a:overrideClrMapping',
                      'absent': b'<p:sld'}[mode]
            expected[field] = [ids[name], files[name].index(prefix), mode != 'absent']
        got = run(_fixture['pack'](files))
        if got['status'] != 'strict' or len(got['pages']) != 2:
            raise AssertionError((key, got['status']))
        other, page = got['pages']
        title, subtitle = page['items']
        origin = {name: title['origin'][name] for name in expected}
        if slide != 'absent' and 'layoutMapChoice' in title['origin']:
            raise AssertionError((key, 'unused layout choice'))
        if not (other['items'][0]['text'] == 'HEAD2' and other['items'][0]['fill'] == '0000CC'
                and subtitle['text'] == 'SUB1' and subtitle['fill'] == 'FFFFFF'
                and title['text'] == 'HEAD1' and title['fill'] == rgb and origin == expected
                and title['sources'] == [ids[name] for name in
                    ('s1.xml', 'l1.xml', 'l1.xml', 'm.xml', owner, 't.xml')]):
            raise AssertionError((key, title['fill'], origin, expected))
        results[key] = {'fill': title['fill'], 'origin': origin}
    return results
