"""既存WASMを合成DOCXで観測。製品コード、既存出力や台帳は更新しない。"""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/word"))
from boundaries import NS, SITE, docx, read, with_part


def styled(style, body):
    return with_part(body, "styles", f'<w:styles xmlns:w="{NS}">{style}</w:styles>')


def cases():
    run = '<w:r><w:t>A</w:t></w:r>'
    marker = '<w:r><w:t>MASK</w:t></w:r>'
    chain = ('<w:style w:type="character" w:styleId="P"><w:rPr><w:vanish/></w:rPr></w:style>'
             '<w:style w:type="character" w:styleId="C"><w:basedOn w:val="P"/><w:rPr>{}</w:rPr></w:style>')
    child = '<w:p>' + run + '<w:r><w:rPr><w:rStyle w:val="C"/></w:rPr><w:t>MASK</w:t></w:r></w:p>'
    for key, flag, expected in [('inherit', '', 'A'), ('both_true', '<w:vanish/>', 'A'),
                                ('child_false', '<w:vanish w:val="0"/>', 'AMASK')]:
        yield key, styled(chain.format(flag), child), expected
    base = ('<w:docDefaults><w:rPrDefault><w:rPr><w:vanish/></w:rPr></w:rPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="N"><w:rPr><w:vanish/></w:rPr></w:style>')
    yield 'default_true', styled(base, '<w:p>'+marker+'</w:p>'), ''
    for key, suffix, expected in [('space', 'space', '3. A4. B'), ('nothing', 'nothing', '3.A4.B')]:
        nums = f'''<w:numbering xmlns:w="{NS}"><w:abstractNum w:abstractNumId="0">
        <w:lvl w:ilvl="0"><w:start w:val="3"/><w:numFmt w:val="decimal"/>
        <w:suff w:val="{suffix}"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
        <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'''
        body = ''.join(f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>{x}</w:t></w:r></w:p>' for x in 'AB')
        yield key, with_part(body,'numbering',nums), expected
    yield 'outline_0', docx('<w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr>'+run+'</w:p>'), 1
    style = '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="Custom"/></w:style>'
    yield 'outline_9', styled(style, '<w:p><w:pPr><w:pStyle w:val="Heading1"/><w:outlineLvl w:val="9"/></w:pPr>'+run+'</w:p>'), 0
    table = '<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid>{}</w:tbl>'
    para = '<w:p>'+run+'</w:p>'
    wrap = '<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>'
    for depth in range(3):
        yield 'cell_sdt_'+str(depth), docx(table.format('<w:tr><w:tc>'+para+'</w:tc></w:tr>')), 'A'
        para = wrap.format(para)
    rows = ''.join(f'<w:tr><w:tc><w:tcPr><w:vMerge w:val="{v}"/></w:tcPr><w:p>{r}</w:p></w:tc></w:tr>' for v,r in [('restart',run),('continue','')])
    yield 'vertical', docx(table.format(rows)), 'A'


def text(obj):
    if isinstance(obj, list):
        return ''.join(map(text, obj))
    if isinstance(obj, dict):
        return obj.get('text','') + ''.join(text(v) for v in obj.values())
    return ''


def main():
    rows = []
    for name, blob, expected in cases():
        result = read(blob)
        actual = None if 'error' in result else (result['blocks'][0]['heading'] if isinstance(expected,int) else text(result['blocks']))
        rows.append(dict(case=name, expected=expected, actual=actual, result=result))
    report = dict(wasm_sha256=hashlib.sha256((SITE/'word.wasm').read_bytes()).hexdigest(), cases=rows)
    Path(__file__).with_name('legacy.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')
    print([(r['case'],r['actual'],r['result'].get('partial',r['result'].get('error'))) for r in rows])


if __name__ == '__main__':
    main()
