"""Exercise the built WASM directly, independently of HTML and Worker filtering."""
import json
import subprocess

from check import NS, SITE, docx
from preflight import alternate_docx, with_part


def read(blob):
    code = """
    const fs = require('node:fs');
    const wasm = new WebAssembly.Module(fs.readFileSync(process.argv[1]));
    const api = new WebAssembly.Instance(wasm).exports;
    const data = fs.readFileSync(0);
    const ptr = api.allocate(data.length);
    if (!ptr) throw Error('allocation');
    new Uint8Array(api.memory.buffer, ptr, data.length).set(data);
    const n = api.parse_docx();
    process.stdout.write(Buffer.from(api.memory.buffer, api.output(), n));
    """
    return json.loads(subprocess.check_output(
        ["node", "-e", code, SITE/"word.wasm"], input=blob, timeout=10))


def text(result):
    return "".join(run["text"] for p in result["blocks"] for run in p["runs"])


def check():
    run = '<w:r><w:rPr>{}</w:rPr><w:t>{}</w:t></w:r>'
    hidden = run.format('<w:vanish/>', 'SECRET')
    visible = run.format('<w:vanish w:val="off"/>', 'A')
    result = read(docx(f'<w:p><w:ins>{hidden}{visible}</w:ins><w:del>{visible}</w:del></w:p>'))
    assert text(result) == "A" and "SECRET" not in str(result)

    # CT-156: visibility must be decided for each run inside a hyperlink.
    flags = (("on", "SECRET1"), ("off", "A"), ("true", "SECRET2"),
             ("false", "B"), ("1", "SECRET3"), ("0", "C"))
    runs = "".join(run.format(f'<w:vanish w:val="{flag}"/>', value) for flag, value in flags)
    result = read(docx(f'<w:p><w:hyperlink r:id="r2">{runs}</w:hyperlink></w:p>'))
    assert text(result) == "ABC" and "SECRET" not in str(result)

    # CT-158: revisions nested in a hyperlink must preserve final reading order.
    result = read(docx("""<w:p><w:r><w:t>期限</w:t></w:r><w:hyperlink r:id="r2">
      <w:del w:id="1" w:author="A"><w:r><w:delText>昨日</w:delText></w:r></w:del>
      <w:ins w:id="2" w:author="B"><w:r><w:t>明日</w:t></w:r></w:ins>
      </w:hyperlink><w:r><w:t>まで</w:t></w:r></w:p>"""))
    assert text(result) == "期限明日まで" and "昨日" not in str(result)

    styles = f"""<w:styles xmlns:w="{NS}">
      <w:style w:type="character" w:styleId="Parent"><w:rPr><w:vanish/></w:rPr></w:style>
      <w:style w:type="character" w:styleId="Child"><w:basedOn w:val="Parent"/></w:style></w:styles>"""
    ref = '<w:rStyle w:val="Child"/>'
    body = '<w:p>' + run.format(ref, 'SECRET') + run.format(ref+'<w:vanish w:val="0"/>', 'B') + '</w:p>'
    result = read(with_part(body, 'styles', styles))
    assert text(result) == 'B' and 'SECRET' not in str(result)
    assert 'error' in read(with_part(body, 'styles', styles.replace('val="Parent"', 'val="Child"')))

    # CT-157: the default character style inherits vanish through two basedOn links.
    inherited = styles.replace('</w:styles>', """
      <w:style w:type="character" w:styleId="Leaf" w:default="1"><w:basedOn w:val="Child"/></w:style>
      <w:style w:type="character" w:styleId="Public"/></w:styles>""")
    public = '<w:rStyle w:val="Public"/>'
    body = '<w:p>' + run.format('', 'SECRET1') + run.format(public, 'C') + run.format(
        '<w:rStyle w:val="Leaf"/>', 'SECRET2') + run.format(public, 'D') + '</w:p>'
    result = read(with_part(body, 'styles', inherited))
    assert text(result) == 'CD' and 'SECRET' not in str(result)

    numbering = f"""<w:numbering xmlns:w="{NS}">
      <w:abstractNum w:abstractNumId="5"><w:lvl w:ilvl="0"><w:start w:val="8"/>
      <w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
      <w:num w:numId="7"><w:abstractNumId w:val="5"/></w:num>
      <w:num w:numId="9"><w:abstractNumId w:val="5"/></w:num></w:numbering>"""
    body = ''.join(f'<w:p><w:pPr><w:numPr><w:numId w:val="{i}"/></w:numPr></w:pPr>{visible}</w:p>'
                   for i in (7, 9, 7))
    assert text(read(with_part(body, 'numbering', numbering))).replace(' ', '') == "8.A8.A9.A"

    # CT-159: overriding numId 7 must leave the shared definition and numId 9 intact.
    override = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="3"/></w:lvlOverride>'
    overridden = numbering.replace('</w:num>', override + '</w:num>', 1)
    body = ''.join(f'<w:p><w:pPr><w:numPr><w:numId w:val="{i}"/></w:numPr></w:pPr>'
                   f'<w:r><w:t>{label}</w:t></w:r></w:p>'
                   for i, label in ((7, '確認'), (9, '東'), (7, '承認'), (9, '西')))
    result = read(with_part(body, 'numbering', overridden))
    assert [''.join(r['text'] for r in p['runs']).replace(' ', '') for p in result['blocks']] == [
        '3.確認', '8.東', '4.承認', '9.西']

    # CT-160: the heading after the merged cell and its value occupy column three.
    table = """<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>
      <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>担当</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>金額</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p/></w:tc><w:tc><w:p/></w:tc>
      <w:tc><w:p><w:r><w:t>50円</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"""
    rows = read(docx(table))['blocks'][0]['rows']
    assert [[(cell['span'], text({'blocks': cell['paragraphs']})) for cell in row] for row in rows] == [
        [(2, '担当'), (1, '金額')], [(1, ''), (1, ''), (1, '50円')]]
    assert 'error' in read(docx(table.replace('w:val="2"', 'w:val="1"')))

    for span in (0, 65):
        assert 'error' in read(docx(f'<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="{span}"/>'
                                    '</w:tcPr><w:p/></w:tc></w:tr></w:tbl>'))

    numbered_style = f"""<w:styles xmlns:w="{NS}"><w:style w:type="paragraph" w:styleId="List">
      <w:pPr><w:numPr><w:numId w:val="7"/></w:numPr></w:pPr></w:style></w:styles>"""
    p = f'<w:p><w:pPr><w:pStyle w:val="List"/></w:pPr>{visible}</w:p>'
    assert 'error' in read(with_part(p, 'styles', numbered_style))

    result = read(alternate_docx())
    assert 'SECRET' not in str(result), 'CT-161 alternate formatting exposed hidden text'
    assert 'error' in result

    # CT-161: fallback may hide via Child -> Parent, while bold alone is harmless.
    alternate = """<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
      xmlns:x="urn:unknown"><mc:Choice Requires="x"><x:prop/></mc:Choice>
      <mc:Fallback>{}</mc:Fallback></mc:AlternateContent>"""
    body = '<w:p>' + run.format(alternate.format(ref), 'SECRET') + '</w:p>'
    result = read(with_part(body, 'styles', styles))
    assert 'error' in result and 'SECRET' not in str(result)
    assert text(read(with_part(body.replace(ref, '<w:b/>'), 'styles', styles))) == 'SECRET'
    # CT-162: row deletion is expressed on properties, not on the runs.
    row = '<w:tr>{}<w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc></w:tr>'
    deleted = row.format('<w:trPr><w:del w:id="1" w:author="A"/></w:trPr>', 'SECRET')
    result = read(docx('<w:tbl>' + deleted + row.format('', '公開') + '</w:tbl>'))
    assert len(result['blocks'][0]['rows']) == 1 and '公開' in str(result) and 'SECRET' not in str(result)

    # CT-163: suppress instructions even in w:t and in nested field results.
    mark = '<w:r><w:fldChar w:fldCharType="{}"/></w:r>'
    begin, separate, end = (mark.format(t) for t in ('begin', 'separate', 'end'))
    code = run.format('', 'SECRET')
    field = begin + code + begin + separate + code + end + separate + visible + end
    result = read(docx('<w:p/>' + '<w:p>' + field + '</w:p>'))
    assert text(result) == 'A' and 'SECRET' not in str(result)
    assert result['partial'] and result['omissions'] == [{'block': 2, 'kind': 'field'}]
    for bad in (begin, end, separate, begin + separate + separate + end):
        assert read(docx('<w:p>' + bad + code + '</w:p>')) == {'error': 'UnsupportedDocument'}
    assert read(docx('<w:p>' + run.format('<w:webHidden/>', 'SECRET') + '</w:p>')) == {
        'error': 'UnsupportedDocument'}

    image = '<w:p><w:r><w:drawing/><w:pict/></w:r></w:p>'
    assert read(docx('<w:p/>'))['omissions'] == []
    assert read(docx(image * 256))['omissions'] == [
        {'block': n, 'kind': 'image'} for n in range(1, 257)]
    assert read(docx(image * 257)) == {'error': 'LimitExceeded'}
    print('PASS Word WASM boundaries')


if __name__ == "__main__":
    check()
