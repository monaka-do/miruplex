"""A13: twenty Transitional deck observations in native 96 dpi model units.

The two pinned synthetic sources are controls, not scored cases.
No baseline measurements are imported by this module.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
from typing import Callable, NamedTuple
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from measure_live import run as run_cli

FIXTURES = Path(__file__).resolve().parents[2] / 'tests/fixtures'
S = 'ppt/slides/slide1.xml'
L = 'ppt/slideLayouts/slideLayout1.xml'
M = 'ppt/slideMasters/slideMaster1.xml'
P = 'ppt/presentation.xml'


class Case(NamedTuple):
    axis: str
    rule: str
    clause: str
    subject: str
    expected: str
    parts: dict
    observe: Callable
    location: str


def parts(data):
    with ZipFile(BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def package(source):
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        for name, data in source.items():
            info = ZipInfo(name)  # fixed epoch
            info.create_system = 3
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def edit(source, part, old, new):
    old = old.encode()
    if old not in source[part]:
        raise ValueError('PPTX fixture drift')
    return {**source, part: source[part].replace(old, new.encode(), 1)}


def rotation(source):
    # In this square the bounds alone cannot distinguish any quarter turn.
    part = list(source).index(S) + 1
    byte = source[S].index(b'rot="5400000"')

    def observe(page, items):
        item = items[0]
        origin = item.get('origin', {}).get('rot')
        if (part not in item.get('sources', []) or origin != [part, byte, True]
                or origin[2] is not True):
            return '出典不一致'
        turn = item.get('turn')
        if type(turn) is not int or not 0 <= turn <= 3:
            return '角度不明'
        return ('0度', '時計回り90度', '180度', '反時計回り90度')[turn]
    return observe


def base():
    data = runpy.run_path(str(FIXTURES / 'rc0/truth.py'))['inputs']
    return parts(data['examples/meeting.pptx']), parts(data['CT-176/title.pptx'])


def inner(source):
    return edit(source, S, '<a:off x="0" y="0"/><a:ext cx="12192000" cy="6858000"/>',
                '<a:off x="1905000" y="1905000"/><a:ext cx="762000" cy="762000"/>')


def size(page, items):
    return '%gx%gpx' % tuple(page['size'])


def offset(page, items):
    return '%gpx' % items[0]['rect'][0]


def box(page, items):
    return '%gx%gpx' % tuple(items[0]['rect'][2:])


def unchanged(page, items):
    actual = size(page, items), offset(page, items), box(page, items)
    return '不変' if actual == ('960x720px', '72px', '816x154.333px') else '変化'


def accepted(page, items):
    return '受理'


def cases():
    A, B = base()
    run = A[S].split(b'<a:rPr sz="2800" b="1"/><a:t>')[1].split(b'</a:t>')[0].decode()
    rotated = edit(inner(A), S, '<a:xfrm>', '<a:xfrm rot="5400000">')
    return [
        Case('iso', 'show', '19.3.1.38', '先頭スライドに show=0', '非表示・要素0',
             edit(B, S, '<p:sld ', '<p:sld show="0" '),
             lambda p, i: '非表示・要素0' if p['hidden'] and (not i) else '表示または要素残存', 'deck.rs:170'),
        Case('iso', 'fontSize', '21.1.2.3.10', '文字サイズ sz=1800（18pt）', '24px',
             edit(A, S, 'sz="2800"', 'sz="1800"'),
             lambda p, i: '%gpx' % i[1]['px'], 'deck.rs:369'),
        Case('iso', 'bold', '21.1.2.3.10', '太字の解除 b=0', 'False',
             edit(A, S, 'sz="2800" b="1"', 'sz="2800" b="0"'),
             lambda p, i: str(i[1]['bold']), 'deck.rs:372'),
        Case('iso', 'break', '21.1.2.2.1', '同じ書式の2つのラン間に a:br', '改行1個',
             edit(A, S, '<a:t>' + run + '</a:t>', '<a:t>A</a:t></a:r><a:br/><a:r><a:rPr sz="2800" b="1"/><a:t>B</a:t>'),
             lambda p, i: '改行1個' if i[1]['text'] == 'A\nB' else '不一致', 'deck.rs:337'),
        Case('iso', 'solid', '20.1.2.3.32', '単色塗りに sRGB 123456', '123456',
             edit(A, S, 'val="F0F6F6"', 'val="123456"'),
             lambda p, i: i[0]['fill'], 'deck.rs:258'),
        Case('iso', 'leftInset', '21.1.2.1.1', '文字の左余白 lIns=190500 EMU', '20px',
             edit(A, S, 'lIns="533400"', 'lIns="190500"'),
             lambda p, i: '%gpx' % i[1]['insets'][0], 'deck/effects.rs:47'),
        Case('iso', 'xOffset', '20.1.7.4', 'タイトル左端 x=914400 EMU', '96px',
             edit(B, L, 'x="685800"', 'x="914400"'),
             offset, 'deck.rs:243'),
        Case('iso', 'underline', '21.1.2.3.10', 'ランに u=sng を明示', '単一下線',
             edit(A, S, 'sz="2800"', 'sz="2800" u="sng"'),
             lambda p, i: '単一下線' if i[1].get('underline') == 'sng' else '単一下線なし', 'deck/grammar.rs:200'),
        Case('iso', 'sizeLimit', '19.7.17', 'スライド寸法 cx=51206400 EMU（読込のみ。配置はLayout.limit）', '構造受理',
             edit(B, P, 'cx="9144000"', 'cx="51206400"'),
             accepted, 'deck/grammar.rs:96'),
        Case('iso', 'unit', '20.1.10.16', 'タイトル左端 x=1in（単位付き）', '96px',
             edit(B, L, 'x="685800"', 'x="1in"'),
             offset, 'deck/grammar.rs:93'),
        Case('office', 'explicitSize', '2.1.1110', 'b,c 幅を10668000、縦6858000 EMUとする', '1120x720px',
             edit(B, P, 'cx="9144000"', 'cx="10668000"'),
             size, 'deck.rs:127'),
        Case('office', 'defaultSize', '2.1.1110', 'd sldSz 省略時の寸法', '960x720px',
             edit(B, P, '<p:sldSz cx="9144000" cy="6858000" type="screen4x3"/>', ''),
             size, 'deck.rs:126'),
        Case('office', 'firstSlide', '2.1.1108', 'a 許容上限 firstSlideNum=9999 の読込', '受理',
             edit(B, P, 'saveSubsetFonts=', 'firstSlideNum="9999" saveSubsetFonts='),
             accepted, 'deck/grammar.rs:150'),
        Case('office', 'conformance', '2.1.1108', 'e conformance=transitional で先頭ページ寸法と表題の横位置・大きさが不変', '不変',
             edit(B, P, 'saveSubsetFonts=', 'conformance="transitional" saveSubsetFonts='),
             unchanged, 'deck/grammar.rs:150'),
        Case('office', 'layoutIdx', '2.1.1127', 'b idx=1 の副題がレイアウトの左端を継承', '160px',
             edit(B, L, 'x="1371600"', 'x="1524000"'),
             lambda p, i: '%gpx' % i[1]['rect'][0], 'deck.rs:209'),
        Case('office', 'reservedIdx', '2.1.1127', 'a レイアウトの日付用 idx に禁止値4294967295（文書制約のみ）', '禁止値',
             edit(B, L, 'idx="10"', 'idx="4294967295"'),
             accepted, 'deck.rs:90'),
        Case('office', 'masterInset', '2.1.1379', 'b テーマ等に指定のないタイトルの左余白をマスターから継承', '30px',
             edit(B, M, 'lIns="91440"', 'lIns="285750"'),
             lambda p, i: '%gpx' % i[0]['insets'][0], 'deck/effects.rs:40'),
        Case('office', 'extent', '2.1.1280', 'a タイトルの幅と高さをレイアウトで指定', '800x150px',
             edit(B, L, 'cx="7772400" cy="1470025"', 'cx="7620000" cy="1428750"'),
             box, 'deck.rs:243'),
        Case('office', 'rotate', '2.1.1283', 'a 長方形に rot=5400000 を指定', '時計回り90度',
             rotated,
             rotation(rotated), 'deck/grammar.rs:184'),
        Case('office', 'unit', '2.1.1319', 'b 位置を単位付きの x=72pt で指定', '96px',
             edit(B, L, 'x="685800"', 'x="72pt"'),
             offset, 'deck/grammar.rs:93'),
    ]


def invoke(office, axis, data):
    flags = ('--compatible',) if axis == 'office' else ()
    return run_cli(office, data, *flags)


def controls(office, reverse):
    a, b = base()
    for axis in (('office', 'iso') if reverse else ('iso', 'office')):
        expected = [
            (a, '1280x720px'), (b, '960x720px'),
            (edit(b, L, 'idx="10"', 'idx="4294967294"'), '960x720px'),
            (inner(a), '1280x720px'),
        ]
        for doc, pixels in (reversed(expected) if reverse else expected):
            result = invoke(office, axis, package(doc))
            if result['status'] != 'strict':
                raise ValueError('PPTX positive control rejected')
            page = result['pages'][0]
            items = page['items']
            if page['hidden'] or size(page, items) != pixels:
                raise ValueError('PPTX page control failed')
            if doc is a and (round(items[1]['px'], 4), items[1]['bold'], items[0]['fill'],
                             items[1]['insets'][0]) != (37.3333, True, 'F0F6F6', 56):
                raise ValueError('PPTX style control failed')
            if doc is b and (unchanged(page, items), items[0]['insets'][0]) != ('不変', 9.6):
                raise ValueError('PPTX layout control failed')


def observe(case, result):
    if case.rule == 'sizeLimit' and result.get('load') == 'strict':
        # Scored only for structural acceptance. Layout.limit remains separate.
        if (result.get('stage'), result.get('status')) != ('Layout', 'limit'):
            raise ValueError('PPTX layout budget drift')
        return '構造受理'
    if case.rule == 'reservedIdx':
        if result.get('load') == 'strict':
            return '範囲内として受理'
        if (result.get('stage'), result['status']) == ('Structure', 'invalid'):
            return '禁止値'
    if not result.get('pages'):
        return result['stage'] + '.' + result['status']
    page = result['pages'][0]
    return case.observe(page, page['items'])


def measure(office, reverse=False):
    if not reverse:
        controls(office, False)
    probes = cases()
    rows = []
    for case in (reversed(probes) if reverse else probes):
        data = package(case.parts)
        actual = observe(case, invoke(office, case.axis, data))
        rows.append(dict(path='pptx', axis=case.axis, rule=case.rule, clause=case.clause,
                         subject=case.subject, expected=case.expected, observed=actual,
                         result='pass' if actual == case.expected else 'gap',
                         location='src/rebuild/src/package/office/' + case.location,
                         inputs=[sha256(data).hexdigest()]))
    if reverse:
        controls(office, True)
        rows.reverse()
    return rows
