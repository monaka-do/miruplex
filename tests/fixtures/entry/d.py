"""Independent D1 part controls. Print a deterministic UTF-8 ledger, without using the engine."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from lxml import etree as et

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'docs/rebuild'))
from contracts import schemas, VOCAB

MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
HIDE = '<w:vanish/>'
SHOW = '<w:vanish w:val="false"/>'
RUN = '<w:rStyle w:val="Child"/>'
REV = 'w:author="QA" w:id="1"'


def paragraph(body):
    return '<w:p>'+body+'</w:p>'


def run(text, props=''):
    properties = f'<w:rPr>{props}</w:rPr>' if props else ''
    return f'<w:r>{properties}<w:t>{text}</w:t></w:r>'


def sdt(content):
    return f'<w:sdt><w:sdtContent>{content}</w:sdtContent></w:sdt>'


def style(key, props='', parent='', kind='character'):
    base = f'<w:basedOn w:val="{parent}"/>' if parent else ''
    return f'<w:style w:type="{kind}" w:styleId="{key}">{base}<w:rPr>{props}</w:rPr></w:style>'


def controls(ns, schema):
    cases = {}

    def add(key, rule, body, expected, source, *, styles='', comments='', selected=None,
            stop=None, forbidden=()):
        if key in cases or (stop is None) != bool(expected):
            raise ValueError(key)
        def wrap(name, content):
            return f'<w:{name} xmlns:w="{ns}">{content}</w:{name}>'
        files = {'document': wrap('document', '<w:body>'+body+'</w:body>')}
        if styles:
            files['styles'] = wrap('styles', styles)
        if comments:
            files['comments'] = wrap('comments', comments)
        parts = {}
        for name, raw in files.items():
            xml = et.fromstring(raw.encode())
            data = dict(xml=raw, sha256=sha256(raw.encode()).hexdigest())
            if selected is not None and name == 'document':
                # Predetermined result of MCE. Do not use the parser being evaluated.
                projected = wrap('document', '<w:body>'+selected+'</w:body>')
                xml = et.fromstring(projected.encode())
                data['afterMce'] = projected
            valid = schema.validate(xml)
            if valid != (stop != 'XSD'):
                raise ValueError((key, name, schema.error_log.last_error))
            data['xsd'] = valid
            parts['word/'+name+'.xml'] = data
        if any(value in ''.join(expected) or not any(value in s for s in files.values())
               for value in forbidden):
            raise ValueError('marker '+key)
        cases[key] = dict(rule=rule, parts=parts, expected=dict(paragraphs=expected,
            forbidden=forbidden, stop=stop, source=source))

    left, right = run('前'), run('後')
    add('space', 'W01', paragraph('<w:r><w:t xml:space="preserve"> 😀  A </w:t><w:br/>'+
        '<w:t>B</w:t></w:r>')+'<w:p/>'+paragraph(right), [' 😀  A \nB','','後'], 't,br,p,p')
    add('inline', 'W23', paragraph(left+sdt(run('欄'))+right), ['前欄後'], 'p/sdt/sdtContent/r')
    add('block', 'W33', paragraph(left)+sdt(paragraph(run('欄')))+paragraph(right),
        ['前','欄','後'], 'body/sdt/sdtContent/p')
    duplicate = sdt(paragraph(run('欄'))).replace('</w:sdt>', '<w:sdtContent/></w:sdt>')
    add('duplicate-content', 'W33', paragraph(left)+duplicate, [], 'sdtContent ×2', stop='XSD')

    def visibility(key, props, show, source, styles='', ppr='', selected=None):
        def body(fmt):
            return paragraph(ppr+run('前', SHOW)+run('検体',fmt))
        add(key, 'W18', body(props), ['前検体' if show else '前'], source, styles=styles,
            selected=body(selected) if selected is not None else None,
            forbidden=[] if show else ['検体'])

    visibility('direct', HIDE, False, 'rPr/vanish')
    base = style('Base', HIDE)
    child = style('Child',parent='Base')
    visibility('inherit', RUN, False, 'Child → Base',base+child)
    visibility('near-true', RUN, False, 'Child',base+style('Child',HIDE,'Base'))
    visibility('near-false', RUN, True, 'Child',base+style('Child',SHOW,'Base'))
    visibility('override', RUN+SHOW, True, 'rPr/vanish=false',base+child)
    visibility('absent-parent', RUN, True, 'Child → absent',child)
    para = style('Para',HIDE,kind='paragraph')
    ppr = '<w:pPr><w:pStyle w:val="Para"/></w:pPr>'
    visibility('levels', RUN, True, 'Para XOR Base',para+base+child,ppr)
    defaults = '<w:docDefaults><w:rPrDefault><w:rPr>'+HIDE+'</w:rPr></w:rPrDefault></w:docDefaults>'
    visibility('defaults', RUN, False, 'docDefaults',defaults+para+base+child,ppr)
    add('cycle', 'W18', paragraph(left+run('検体',RUN)), [], 'Child → Base → Child',
        styles=style('Base',parent='Child')+child, stop='unsupported', forbidden=['検体'])
    mc = (f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:u="urn:d1:unsupported">'
          '<mc:Choice Requires="u">'+SHOW+'</mc:Choice><mc:Fallback>'+HIDE+
          '</mc:Fallback></mc:AlternateContent>')
    visibility('fallback', mc, False, 'Fallback/vanish',selected=HIDE)

    revision = (run('期限')+f'<w:del {REV}><w:r><w:delText>昨日</w:delText></w:r></w:del>'+
                '<w:ins w:author="QA" w:id="2">'+run('明日')+'</w:ins>')
    add('revision', 'W29', paragraph(revision), ['期限明日'], 'r,ins/r', forbidden=['昨日'])
    row = '<w:tr><w:tc>'+paragraph(left)+'</w:tc></w:tr>'
    deleted = f'<w:tr><w:trPr><w:del {REV}/></w:trPr><w:tc>'+paragraph(run('旧行'))+'</w:tc></w:tr>'
    add('row', 'CT-162', '<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="1000"/></w:tblGrid>'+
        row+deleted+'</w:tbl>', ['前'], 'tr[1]/tc/p', forbidden=['旧行'])
    table = '<w:tbl><w:tblPr/><w:tblGrid>'+'<w:gridCol w:w="1000"/>'*2+'</w:tblGrid>'
    cell = '<w:tc>'+paragraph(left)+'</w:tc>'
    add('cell', 'CT-164', table+'<w:tr>'+sdt(cell)+'<w:tc>'+paragraph(right)+
        '</w:tc></w:tr></w:tbl>', ['前','後'], 'tr/sdt/sdtContent/tc → col1, tr/tc → col2')
    add('cell-in-body', 'W33', sdt(cell), [], 'body/sdt/sdtContent/tc', stop='XSD')
    add('comment', 'D1', paragraph(left+'<w:r><w:commentReference w:id="1"/></w:r>'+right),
        ['前後'], 'document/p', comments=f'<w:comment {REV}>'+paragraph(run('注記'))+
        '</w:comment>', forbidden=['注記'])

    begin, sep, end = [f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'
                       for kind in ('begin','separate','end')]
    code = '<w:r><w:instrText>AUTHOR</w:instrText></w:r>'
    value = run('保存')
    for key, content, expected, source in (
            ('field',code+sep+value+end, ['前保存後'], 'separate → end'),
            ('no-result',code+end, ['前後'], 'no separator'),
            ('unclosed',code+sep+value, ['前保存後'], 'literal result at story end'),
            ('two-separators',code+sep+value+sep+end, [], 'ambiguous separator'),
            ('code-text',code+run('命令部')+end, [], 't in field code')):
        add(key, 'W30', paragraph(left+begin+content+right), expected, source,
            stop=None if expected else 'unsupported',
            forbidden=['AUTHOR']+(['命令部'] if key=='code-text' else []))
    return cases


def main(xsd):
    pins = json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text())
    if len(pins)!=47 or any(sha256((xsd/name).read_bytes()).hexdigest()!=h for name,h in pins.items()):
        raise ValueError('unreviewed schemas')
    result = {profile:controls(uri.format('wordprocessingml'),
              schemas((xsd/('OfficeOpenXML-XMLSchema-'+profile)).resolve())['w'])
              for profile,uri in VOCAB.items()}
    if len(result['Strict'])!=24 or result['Strict'].keys()!=result['Transitional'].keys():
        raise ValueError('control count')
    ids = set()
    for profile,group in result.items():
        totals = dict(cell=0, paragraph=0, empty=0)
        for name,case in group.items():
            expected = case['expected']
            expected['elements'] = []
            for i,text in enumerate(expected['paragraphs'],1):
                cell = name in ('row', 'cell')
                path = 'tbl1/row1/cell'+str(i) if cell else 'p'+str(i)
                uid = f'{profile}/{name}/word/document.xml/{path}'
                kind = 'cell' if cell else ('paragraph' if text else 'empty')
                if uid in ids or (kind=='empty' and (name,i)!=('space',2)):
                    raise ValueError('invalid occurrence '+uid)
                ids.add(uid)
                totals[kind] += 1
                expected['elements'].append(dict(id=uid, kind=kind, text=text, visible=kind!='empty'))
        if totals != dict(cell=3,paragraph=20,empty=1):
            raise ValueError('D1 denominator changed')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__=='__main__':
    main(Path(sys.argv[1]) if len(sys.argv)>1 else Path('/workspace/scratch/ecma/ECMA-376'))
