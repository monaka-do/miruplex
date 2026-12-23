"""PPTX R0 controls. Mutate the pinned originals, never an earlier mutation."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from formats import require, run, unpack


def slides(inputs):
    title = unpack(inputs['CT-176/title.pptx'])
    meeting = unpack(inputs['examples/meeting.pptx'])
    first = 'ppt/slides/slide1.xml'
    second = 'ppt/slides/slide2.xml'
    master = 'ppt/slideMasters/slideMaster1.xml'
    layout = 'ppt/slideLayouts/slideLayout1.xml'
    unused = 'ppt/slideLayouts/slideLayout2.xml'
    checks = {}

    def trial(name, *changes, base=title, status='strict', stage=None):
        key = 'pptx/' + name
        require(key not in checks, key)
        parts = base.copy()
        for path, before, after in changes:
            require(before.encode() in parts[path], key, path, before)
            parts[path] = parts[path].replace(before.encode(), after.encode(), 1)
        data = BytesIO()
        with ZipFile(data, 'w', ZIP_DEFLATED) as archive:
            for path, raw in parts.items():
                archive.writestr(path, raw)
        result = run(data.getvalue())
        require((result['status'], result.get('stage')) == (status, stage),
                key, result['status'], result.get('stage'))
        if stage:
            require(not result.get('pages'), key, 'partial projection')
        checks[key] = f'{stage}/{status}' if stage else status
        return result.get('pages')

    # §19.3.1.36. Check unused layouts, hidden shapes and later slides too.
    for name, edit, expected in (
        ('unused-index', (unused, 'idx="1"', 'idx="4294967296"'), 'invalid'),
        ('unused-duplicate-id', (unused, 'id="3"', 'id="2"'), 'invalid'),
        ('unused-unknown-attr', (unused, '<a:bodyPr', '<a:bodyPr typo="1"'), 'unsupported'),
        ('unused-duplicate-shape-props', (unused, '<p:spPr/>', '<p:spPr/><p:spPr/>'), 'invalid'),
        ('master-index', (master, 'type="title"', 'type="title" idx="9"'), 'unsupported'),
        ('layout-role', (layout, 'type="ctrTitle"', 'type="title"'), 'unsupported'),
        ('slide-role', (first, 'type="subTitle"', 'type="body"'), 'unsupported'),
        ('duplicate-index', (first, 'idx="1"', 'idx="0"'), 'unsupported'),
        ('hidden-index', (second, 'idx="1"', 'idx="77"'), 'unsupported'),
        ('hidden-parent', (layout, 'id="3"', 'id="3" hidden="1"'), 'unsupported'),
        ('hidden-bool', (first, 'id="3"', 'id="3" hidden="maybe"'), 'invalid'),
        ('nbsp-bool', (first, 'id="3"', 'id="3" hidden="&#xA0;false"'), 'invalid'),
        ('nbsp-uint', (first, 'idx="1"', 'idx="&#xA0;1"'), 'invalid'),
        ('tab-overflow', (master, 'defTabSz="457200"', 'defTabSz="2147483648"'), 'invalid'),
    ):
        extra = [(second, 'id="3"', 'id="3" hidden="true"')] if name == 'hidden-index' else []
        trial(name, edit, *extra, status=expected, stage='Structure')

    trial('fill-ref', (first, 'idx="3"', 'idx="4"'), base=meeting,
          status='invalid', stage='Structure')
    # A field on the slide is dynamic content. Keep XML well formed and check
    # that the cached text cannot leak into a partial projection.
    field = '<a:fld id="{12345678-1234-1234-1234-123456789ABC}" type="slidenum"><a:t>2</a:t></a:fld>'
    trial('dynamic-field', (second, '<a:r><a:t>今後の計画</a:t></a:r>', field),
          status='unsupported', stage='Structure')
    # CT-261. ISO/IEC 29500-1 §21.1.2.2.4. CT_TextField has optional
    # rPr, pPr, t and type. CT_RegularTextRun still requires t.
    run_xml = '<a:r><a:t>今後の計画</a:t></a:r>'
    for name, replacement, expected in (
        ('field-ppr', field.replace('<a:t>2', '<a:rPr/><a:pPr/><a:t>1'), 'unsupported'),
        ('field-no-text', field.replace('<a:t>2</a:t>', ''), 'unsupported'),
        ('field-no-type', field.replace(' type="slidenum"', ''), 'unsupported'),
        ('field-token', field.replace('id="{', 'id="&#x9;{'), 'unsupported'),
        ('field-no-id', '<a:fld type="slidenum"/>', 'invalid'),
        ('field-bad-id', '<a:fld id="bad" type="slidenum"/>', 'invalid'),
        ('run-no-text', '<a:r><a:rPr/></a:r>', 'invalid'),
        ('run-unknown-middle', '<a:r><a:rPr/><a:extLst/><a:t>1</a:t></a:r>', 'unsupported'),
        ('run-unknown-tail', '<a:r><a:t>1</a:t><a:extLst/></a:r>', 'unsupported'),
    ):
        trial(name, (second, run_xml, replacement), status=expected, stage='Structure')

    # CT-262. Missing XSD requirements vs. narrower renderer patterns.
    for name, edit, expected in (
        ('no-paragraph', (second, '<a:lstStyle/><a:p>'+run_xml+'</a:p>', ''), 'invalid'),
        ('no-spacing', (second, '<a:p>', '<a:p><a:pPr><a:spcBef/></a:pPr>'), 'invalid'),
        ('no-shadow-color', (second, '<p:spPr/>',
                             '<p:spPr><a:effectLst><a:outerShdw/></a:effectLst></p:spPr>'), 'invalid'),
        ('shadow-alternative', (second, '<p:spPr/>',
                                '<p:spPr><a:effectLst><a:outerShdw><a:schemeClr val="accent1"/>'
                                '</a:outerShdw></a:effectLst></p:spPr>'), 'unsupported'),
        ('no-body-pr', (second, '<a:bodyPr/>', ''), 'invalid'),
        ('no-list-style', (second, '<a:lstStyle/>', ''), 'unsupported'),
        ('reverse-body', (second, '<a:bodyPr/><a:lstStyle/>', '<a:lstStyle/><a:bodyPr/>'), 'unsupported'),
        ('no-shape-props', (second, '<p:spPr/>', ''), 'invalid'),
        ('coordinate-invalid', (layout, 'x="685800"', 'x="1.5px"'), 'invalid'),
        ('coordinate-overflow', (layout, 'x="685800"', 'x="27273042316901"'), 'invalid'),
    ):
        trial(name, edit, status=expected, stage='Structure')
    outside = layout, 'x="685800"', 'x="-1"'
    trial('negative-position', outside, status='unsupported', stage='Layout')
    trial('validate-before-placement', outside, (second, 'id="2"', 'id="bad"'),
          status='invalid', stage='Structure')

    def visible(name, *changes, texts=('月次報告', '営業チーム')):
        pages = trial(name, *changes)
        require(len(pages) == 2 and [i['text'] for i in pages[1]['items']] == ['今後の計画', '第 2 四半期'],
                name, 'second slide changed')
        items = pages[0]['items']
        require([i['text'] for i in items] == list(texts), name, 'visible text')
        return items

    visible('tab-int-max', (master, 'defTabSz="457200"', 'defTabSz="2147483647"'))
    visible('xml-whitespace-uint', (first, 'idx="1"', 'idx="&#xD;1&#xA;"'))
    visible('xml-whitespace-bool', (first, 'id="3"', 'id="3" hidden="&#xD;&#x20;true&#x9;"'),
            texts=('月次報告',))
    visible('hidden-title', (first, 'id="2"', 'id="2" hidden="true"'), texts=('営業チーム',))
    pages = trial('hidden-slide', (first, '<p:sld ', '<p:sld show="0" '))
    require(pages[0]['hidden'] and not pages[0]['items'] and len(pages[1]['items']) == 2,
            'hidden slide')

    # Empty placeholders with no paint leave no visible object. A painted
    # rectangle with an empty run remains a visible part of the composition.
    empty = first, '<a:t>月次報告</a:t>', '<a:t/>'
    visible('empty-placeholder', empty, texts=('営業チーム',))
    visible('empty-no-fill', empty, (first, '<p:spPr/>', '<p:spPr><a:noFill/></p:spPr>'),
            texts=('営業チーム',))
    paint = '<p:spPr><a:solidFill><a:srgbClr val="00FF00"/></a:solidFill></p:spPr>'
    items = visible('empty-painted', empty, (first, '<p:spPr/>', paint), texts=('', '営業チーム'))
    require(items[0]['fill'] == '00FF00', 'painted placeholder')

    # H2/H3 hypotheses. Presence, origin and effective value are independent.
    item = visible('index-presence', (first, 'type="ctrTitle"', 'type="ctrTitle" idx="0"'))[0]
    require(item['origin']['slideIdx'][2] and not item['origin']['layoutIdx'][2], 'explicit zero')
    item = visible('layout-zero', (layout, 'x="685800"', 'x="0"'))[0]
    require(item['rect'][0] == 0, 'layout zero lost')
    position = '<p:spPr><a:xfrm><a:off x="0" y="0"/></a:xfrm></p:spPr>'
    item = visible('split-transform', (first, '<p:spPr/>', position))[0]
    ids = {path: i for i, path in enumerate(title, 1)}
    # A15: ST_Coordinate allows a length. Keep the other axis and the layout origin.
    unit = visible('coordinate-unit', (layout, 'x="685800"', 'x="1.5cm"'))[0]
    offset = title[layout].index(b'<a:off x="685800"')
    require(unit['origin']['off'] == [ids[layout], offset, True]
            and abs(unit['rect'][0] - 1.5 * 96 / 2.54) <= .01
            and abs(unit['rect'][1] - 2130425 / 9525) <= .01, 'coordinate-unit')
    require(item['origin']['off'][0] == ids[first] and item['origin']['ext'][0] == ids[layout]
            and [round(x * 9525) for x in item['rect']] == [0, 0, 7772400, 1470025],
            'inherited size with explicit position')
    item = visible('remap', (master, 'tx1="dk1"', 'tx1="accent2"'))[0]
    require(item['ink'] == 'C0504D' and item['origin']['inkMap'][0] == ids[master], 'remap')
    resized = master, 'sz="3200"', 'sz="2700"'
    item = visible('master-size', resized)[1]
    require(item['px'] == 36 and item['origin']['size'][0] == ids[master], 'body style')
    item = visible('run-size', resized,
                   (first, '<a:r><a:t>営業チーム', '<a:r><a:rPr sz="3600"/><a:t>営業チーム'))[1]
    require(item['px'] == 48 and item['origin']['size'][0] == ids[first], 'run override')
    return checks
