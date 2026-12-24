"""A17-2. Literal Excel charts. No cached worksheet formulas or external data."""
from hashlib import sha256
from io import BytesIO
import json
import re
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_excel as x
from audit_stops import inputs, pinned
from a8_controls import drop

DRAW = 'xl/drawings/drawing1.xml'
PART = 'xl/charts/chart1.xml'
LINKS = 'xl/drawings/_rels/drawing1.xml.rels'
SHEET = 'xl/worksheets/sheet1.xml'
NS = 'http://schemas.openxmlformats.org/drawingml/2006/'
CASES = ('combo', 'doughnut', 'scatter', 'line')


def zip_parts(parts):
    out = BytesIO()
    with ZipFile(out, 'w') as z:
        for path, body in parts.items():
            z.writestr(ZipInfo(path), body, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def marker(name, col, row):
    return (f'<xdr:{name}><xdr:col>{col}</xdr:col><xdr:colOff>38100</xdr:colOff>'
            f'<xdr:row>{row}</xdr:row><xdr:rowOff>19050</xdr:rowOff></xdr:{name}>')


def literal(name, values):
    typ = 'str' if name == 'cat' else 'num'
    data = ''.join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i,v in enumerate(values))
    return (f'<c:{name}><c:{typ}Lit><c:ptCount val="{len(values)}"/>{data}'
            f'</c:{typ}Lit></c:{name}>')


def axis(n, pair, pos, cat=False):
    scale = '' if cat else '<c:max val="10"/><c:min val="0"/>'
    tag = 'catAx' if cat else 'valAx'
    return (f'<c:{tag}><c:axId val="{n}"/><c:scaling>{scale}</c:scaling>'
            f'<c:axPos val="{pos}"/><c:crossAx val="{pair}"/></c:{tag}>')


def series(tag, n, values):
    attrs = {'bar':'<c:barDir val="col"/><c:grouping val="clustered"/>',
             'line':'<c:grouping val="standard"/>', 'scatter':'<c:scatterStyle val="marker"/>',
             'doughnut':''}
    points = (literal('xVal', [1,4,9]) + literal('yVal', values) if tag == 'scatter'
              else literal('cat', ['A','B','C']) + literal('val', values))
    axes = ('<c:firstSliceAng val="0"/><c:holeSize val="50"/>' if tag == 'doughnut'
            else f'<c:axId val="{11+n*2}"/><c:axId val="{12+n*2}"/>')
    return (f'<c:{tag}Chart>{attrs[tag]}<c:ser><c:idx val="{5+n}"/><c:order val="{n}"/>'
            f'{points}</c:ser>{axes}</c:{tag}Chart>')


def parts(case, changed=False):
    with ZipFile(BytesIO(x.book(False, suffix=f'<drawing xmlns:r="{x.REL}" r:id="rId1"/>'))) as z:
        p = {k:z.read(k).decode() for k in z.namelist()}
    p['xl/worksheets/_rels/sheet1.xml.rels'] = x.rels(x.link('drawing','../drawings/drawing1.xml'))
    p[LINKS] = x.rels(x.link('chart','../charts/chart1.xml'))
    for path,kind in [(DRAW,'drawing'),(PART,'drawingml.chart')]:
        p['[Content_Types].xml'] = p['[Content_Types].xml'].replace('</Types>',
            f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.{kind}+xml"/></Types>')
    p[DRAW] = (f'<xdr:wsDr xmlns:xdr="{NS}spreadsheetDrawing" xmlns:a="{NS}main" '
               f'xmlns:c="{NS}chart" xmlns:r="{x.REL}"><xdr:twoCellAnchor>'
               + marker('from',1,2) + marker('to',6,12) +
               '<xdr:graphicFrame><xdr:nvGraphicFramePr><xdr:cNvPr id="2" name="Chart"/>'
               '<xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr><xdr:xfrm>'
               '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
               f'<a:graphic><a:graphicData uri="{NS}chart"><c:chart r:id="rId1"/>'
               '</a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/>'
               '</xdr:twoCellAnchor></xdr:wsDr>')
    values = [2,6 if changed else 8,3]
    if case == 'combo':
        plot = series('bar',0,[4,1,7])+series('line',1,values)
    else:
        plot = series(case,0,values)
    if case != 'doughnut':
        plot += axis(11,12,'b',case!='scatter')+axis(12,11,'l')
        if case == 'combo':
            plot += axis(13,14,'t',True)+axis(14,13,'r')
    p[PART] = (f'<c:chartSpace xmlns:c="{NS}chart"><c:chart><c:plotArea>{plot}'
               '</c:plotArea></c:chart></c:chartSpace>')
    return p


def negatives():
    p=parts('line')
    p[DRAW]=re.sub(r'<xdr:graphicFrame>.*?</xdr:graphicFrame>','',p[DRAW])
    yield 'missing-frame',zip_parts(p)
    for name,part,old,new in [
        ('edge', LINKS, 'Id="rId1"', 'Id="rId2"'),
        ('type','[Content_Types].xml','drawingml.chart+xml','drawing+xml'),
        ('row-pitch',SHEET,'<sheetData>','<sheetFormatPr defaultRowHeight="12"/><sheetData>'),
        ('axis',PART,'crossAx val="11"','crossAx val="25"'),
        ('order',PART,'order val="0"','order val="2"'),
        ('external',PART,'</c:chartSpace>',f'<c:externalData xmlns:r="{x.REL}" r:id="rId9"/></c:chartSpace>'),
        ('outside',LINKS,'Target="../charts/chart1.xml"','TargetMode="External" Target="https://example.invalid/"'),
        ('cache',PART,'numLit','numRef'),
        ('macro',DRAW,'<xdr:graphicFrame>','<xdr:graphicFrame macro="bad">'),
        ('hidden',DRAW,'name="Chart"', 'name="Chart" hidden="1"'),
        ('bad-anchor',DRAW,'<xdr:col>6','<xdr:col>0'),
        ('xml-limit',PART,'</c:plotArea>','<c:layout/>'*4097+'</c:plotArea>')]:
        p=parts('line')
        assert old in p[part]
        p[part]=p[part].replace(old,new)
        yield name, zip_parts(p)


def invoke(binary, data, flag=None):
    return json.loads(subprocess.check_output([binary]+([flag] if flag else []),input=data,timeout=10))


def originals(binary):
    found = set()
    for h,data in pinned(inputs()).items():
        key = h[:8]
        if key not in ('28e617cd','31dd0f6c'):
            continue
        found.add(key)
        with ZipFile(BytesIO(data)) as z:
            p={k:z.read(k) for k in z.namelist()}
        drawing=p[DRAW]
        ref=[m.start() for m in re.finditer(b'<xdr:twoCellAnchor>',drawing)]
        assert len(ref)==2
        frames=[[list(p).index(DRAW)+1,at,list(p).index(f'xl/charts/chart{i}.xml')+1]
                for i,at in enumerate(ref,1)]
        before=invoke(binary,data,'--chart-diagnostics')
        assert before.pop('office_diagnostics')==frames
        assert before==invoke(binary,data)==invoke(binary,data,'--compatible')
        if key=='28e617cd':
            assert before==dict(stage='Xml',status='limit',part=7,byte=106344)
        else:
            assert before['status']=='strict' and before['retained']
            charts=[c for c in before['pages'][0]['items'] if 'chart' in c]
            assert [c['chart'][4] for c in charts]==['bar','doughnut']
            assert [c['origin']['anchor'][:2] for c in charts]==[frame[:2] for frame in frames]
            assert [c['origin']['cache'][0] for c in charts]==[frame[2] for frame in frames]
            for c,rect in zip(charts,([0,914/3,720,340],[511,914/3,417,340]),strict=True):
                assert all(abs(a-b)<1e-6 for a,b in zip(c['rect'],rect,strict=True))
            # A17-1 requires comments and VML to be paired. Verify the
            # broken edge independently before removing its dependents.
            original_parts=list(p)
            drop(p,'vmlDrawing')
            assert invoke(binary,zip_parts(p))['status']=='invalid'
            drop(p,'comments')
            p[SHEET],n=re.subn(b'<legacyDrawing [^>]+/>',lambda m:b' '*len(m[0]),p[SHEET])
            assert n==1 and p[DRAW]==drawing
            contrast=zip_parts(p)
            result=invoke(binary,contrast,'--chart-diagnostics')
            assert result.pop('office_diagnostics')==frames
            # Removing two parts changes ordinals. Match original names before
            # comparing the complete projection, including all source offsets.
            ids=[0]+[original_parts.index(name)+1 for name in p]
            for page in result['pages']:
                for item in page['items']:
                    item['sources']=[ids[k] for k in item['sources']]
                    for origin in item['origin'].values():
                        origin[0]=ids[origin[0]]
            assert result['status']=='strict' and result['pages']==before['pages']
        print(key,frames,before.get('stage','Read'),before['status'])
    assert len(found)==2


def run(binary):
    failed = []
    for case in CASES:
        for changed in (False,True):
            p=parts(case,changed)
            data=zip_parts(p)
            doc=invoke(binary,data)
            if doc['status'] != 'strict':
                failed.append((case,changed,doc))
                continue
            assert invoke(binary,data,'--compatible') == doc
            cell,item = doc['pages'][0]['items']
            assert cell['text']=='7' and item['rect']==[84,50,400,240]
            assert item['sources']==[5,8,9]
            assert item['origin']['anchor']==[8,p[DRAW].index('<xdr:twoCellAnchor>'),True]
            assert item['origin']['plot']==[9,p[PART].index('<c:plotArea>'),True]
            y=6 if changed else 8
            xy=[1,2,4,y,9,3] if case=='scatter' else ['A',2,'B',y,'C',3]
            expected = (['bar',5,0,11,12,0,0,0,10,3,'A',4,'B',1,'C',7,
                         'line',6,1,13,14,0,0,0,10,3] if case=='combo'
                        else [case,5,0,0,0,0,0,0,0,3] if case=='doughnut'
                        else [case,5,0,11,12,0,10 if case=='scatter' else 0,0,10,3])
            assert item['chart']==expected+xy, item
    assert not failed, failed[:2]
    for name,data in negatives():
        for mode in (None,'--compatible'):
            doc=invoke(binary,data,mode)
            if name=='row-pitch':
                assert doc['status']=='strict'
                cell,chart=doc['pages'][0]['items']
                assert cell['rect']==[0,0,61,16] and cell['text']=='7'
                assert chart['rect']==[65,34,305,160] and chart['chart'][0]=='line'
                continue
            assert 'pages' not in doc, (name,doc)
            if name=='xml-limit':
                assert (doc['stage'],doc['status'])==('Xml','limit'),doc
            if name=='missing-frame':
                assert (doc['stage'],doc['status'])==('Structure','unsupported'),doc
            if name=='outside':
                assert doc['status']=='forbidden',doc
    originals(binary)
    print('A17-2: 4 charts, 4 mutations, 1 variable pitch, 12 rejections in both modes')


if __name__=='__main__':
    if not __debug__:
        sys.exit('A17-2 requires assertions')
    run(sys.argv[1] if len(sys.argv)>1 else ROOT/'target/rebuild-vertical/debug/examples/office')
