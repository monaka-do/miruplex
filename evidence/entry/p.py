"""P1 reference inputs and explicit expectations. No engine or user files."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo
from lxml import etree as E

ROOT = Path(__file__).resolve().parents[2]
PINS = json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text())
CASES = ('base','layout-zero','master-one','master-duplicate','master-type',
         'layout-duplicate','layout-wrong','master-36','run-24','parent-color',
         'direct-color','hide-slide','hide-title','outside','missing-spPr','late-key')
NS = 'http://schemas.openxmlformats.org/package/2006/'
MIME = 'application/vnd.openxmlformats-officedocument.'
COLOR_KEYS = 'dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink'.split()
FILL = {'red':'CC0000', 'blue':'0000CC', 'green':'006600'}


def theme():
    colors = ''.join(f'<a:{key}><a:srgbClr val="{value}"/></a:{key}>'
                     for key,value in zip(COLOR_KEYS,['000000','FFFFFF']*2+['CC0000']*8))
    fonts = ''.join(f'<a:{key}Font><a:latin typeface="Liberation Sans"/><a:ea typeface=""/>'
                    f'<a:cs typeface=""/></a:{key}Font>' for key in ('major','minor'))
    styles = ''.join(f'<a:{key}StyleLst>{item*3}</a:{key}StyleLst>'
                     for key,item in [('fill','<a:noFill/>'),('ln','<a:ln/>'),
                        ('effect','<a:effectStyle><a:effectLst/></a:effectStyle>'),
                        ('bgFill','<a:noFill/>')])
    return (f'<a:themeElements><a:clrScheme name="colors">{colors}</a:clrScheme>'
            f'<a:fontScheme name="fonts">{fonts}</a:fontScheme>'
            f'<a:fmtScheme>{styles}</a:fmtScheme></a:themeElements>')


def shape(role, idx, text, id_, y=None, color=None, size=None, hidden=False, omit=False):
    key = '' if idx is None else f' idx="{idx}"'
    flag = ' hidden="1"' if hidden else ''
    pos = '' if y is None else (
        f'<a:xfrm><a:off x="914400" y="{y*9525}"/><a:ext cx="3657600" cy="914400"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>')
    paint = '' if color is None else f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
    sp = '' if omit else f'<p:spPr>{pos}{paint}</p:spPr>'
    attrs = '' if size is None else f' sz="{size*100}"'
    if size==24:
        attrs += ' b="1"'
    rgb = 'FFFFFF' if text.startswith('HEAD') else '000000'
    direct = (f'<a:rPr{attrs}><a:solidFill><a:srgbClr val="{rgb}"/></a:solidFill>'
              '<a:latin typeface="Liberation Sans"/></a:rPr>')
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{id_}" name="shape{id_}"{flag}/><p:cNvSpPr/>'
            f'<p:nvPr><p:ph type="{role}"{key}/></p:nvPr></p:nvSpPr>{sp}'
            f'<p:txBody><a:bodyPr/><a:p><a:r>{direct}<a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def tree(shapes):
    return ('<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name="tree"/><p:cNvGrpSpPr/>'
            f'<p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{shapes}</p:spTree></p:cSld>')


def package(profile, case):
    prefix = ('http://purl.oclc.org/ooxml/' if profile=='Strict'
              else 'http://schemas.openxmlformats.org/')
    version = '' if profile=='Strict' else '/2006'
    r = prefix+'officeDocument'+version+'/relationships'
    ns = (f'xmlns:p="{prefix}presentationml{version}/main" '
          f'xmlns:a="{prefix}drawingml{version}/main" xmlns:r="{r}"')
    files, types = {}, {}

    def part(name, root, subtype, body, attr=''):
        files[name] = f'<{root} {ns}{attr}>{body}</{root}>'
        types[name] = MIME+subtype+'+xml'

    def rels(owner,*items):
        rows = ''.join(f'<Relationship Id="{id_}" Type="{r}/{kind}" Target="{target}"/>'
                       for id_,kind,target in items)
        files[f'_rels/{owner}.rels'] = f'<Relationships xmlns="{NS}relationships">{rows}</Relationships>'

    rels('',('A','officeDocument','p.xml'))
    rels('p.xml',('A','slideMaster','m.xml'),('B','slide','s1.xml'),('C','slide','s2.xml'))
    # Deliberately different slide order, ZIP order and relationship order.
    last = 'missing' if case=='late-key' else 'B'
    part('p.xml','p:presentation','presentationml.presentation.main',
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="A"/></p:sldMasterIdLst>'
        '<p:sldIdLst><p:sldId id="257" r:id="C"/>'
        f'<p:sldId id="256" r:id="{last}"/></p:sldIdLst>'
        '<p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>')
    for i in (1,2):
        c = case if i==1 else ''
        title = shape('ctrTitle',0,'HEAD'+str(i),2,
                      color=FILL['green'] if c=='direct-color' else None,
                      size=24 if c=='run-24' else None,hidden=c=='hide-title',omit=c=='missing-spPr')
        sub = shape('subTitle',2,'SUB'+str(i),3,size=18)
        part(f's{i}.xml','p:sld','presentationml.slide',tree(title+sub),
             ' show="0"' if c=='hide-slide' else '')
        rels(f's{i}.xml',('A','slideLayout',f'l{i}.xml'))
        key = {'layout-zero':0,'layout-wrong':4}.get(c)
        y = 800 if c=='outside' else 48*i
        title = shape('ctrTitle',key,'LAYOUT',2,y,
                      FILL['blue'] if i==2 or c=='parent-color' else FILL['red'])
        sub = shape('subTitle',2,'PROMPT',3,288,'FFFFFF')
        extra = shape('ctrTitle',0,'DUP',4,190,'FFFFFF') if c=='layout-duplicate' else ''
        part(f'l{i}.xml','p:sldLayout','presentationml.slideLayout',tree(title+sub+extra))
        rels(f'l{i}.xml',('A','slideMaster','m.xml'))

    role = 'ctrTitle' if case=='master-type' else 'title'
    master = shape(role,int(case=='master-one'),'MASTER',2,12,'BBBBBB')
    if case=='master-duplicate':
        master += shape('title',1,'MASTER2',3,160,'AAAAAA')
    cmap = ' '.join(f'{key}="{key}"' for key in COLOR_KEYS[4:])
    size = 3600 if case=='master-36' else 4400
    part('m.xml','p:sldMaster','presentationml.slideMaster',tree(master)+
        f'<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" {cmap}/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="A"/>'
        '<p:sldLayoutId id="2147483650" r:id="B"/></p:sldLayoutIdLst>'
        f'<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="{size}"/></a:lvl1pPr>'
        '</p:titleStyle></p:txStyles>')
    rels('m.xml',('A','slideLayout','l1.xml'),('B','slideLayout','l2.xml'),('C','theme','t.xml'))
    part('t.xml','a:theme','theme',theme())
    overrides = ''.join(f'<Override PartName="/{name}" ContentType="{value}"/>'
                        for name,value in types.items())
    files['[Content_Types].xml'] = (f'<Types xmlns="{NS}content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'{overrides}</Types>')
    return {name:body.encode() for name,body in files.items()}


def pack(files):
    stream = BytesIO()
    with ZipFile(stream,'w') as archive:
        for name,body in files.items():
            archive.writestr(ZipInfo(name),body)
    return stream.getvalue()


def expected(case):
    if case in ('missing-spPr','master-type','late-key'):
        return dict(load='reject',layer={'missing-spPr':'XSD','master-type':'role','late-key':'reference'}[case])
    if case in ('layout-duplicate','master-duplicate','layout-wrong'):
        return dict(load='stop',layer='ambiguous-or-unmatched')
    if case=='master-one':
        return dict(load='hold',layer='master-key',candidate='title role only')
    # Literal reference values in CSS pixels and points. No XML or engine lookup.
    pt = 36 if case=='master-36' else 44
    second = [['HEAD2',[96,96,384,96],'0000CC',pt,'l2.xml','m.xml'],
              ['SUB2',[96,288,384,96],'FFFFFF',18,'l2.xml','s2.xml']]
    first = [['SUB1',[96,288,384,96],'FFFFFF',18,'l1.xml','s1.xml']]
    if case=='hide-slide':
        first=[]
    elif case not in ('hide-title','outside'):
        color={'parent-color':'0000CC','direct-color':'006600'}.get(case,'CC0000')
        first.insert(0,['HEAD1',[96,48,384,96],color,24 if case=='run-24' else pt,
                        's1.xml' if case=='direct-color' else 'l1.xml',
                        's1.xml' if case=='run-24' else 'm.xml'])
    return dict(load='strict',slides=[second,first],N=len(first)+len(second))


def main(folder):
    rows={}
    for profile in ('Strict','Transitional'):
        dirname='OfficeOpenXML-XMLSchema-'+profile
        for path,sha in PINS.items():
            if path.startswith(dirname+'/') and sha256((folder/path).read_bytes()).hexdigest()!=sha:
                raise ValueError(path)
        schema = E.XMLSchema(E.parse(str(folder/dirname/'pml.xsd')))
        for case in CASES:
            files=package(profile,case)
            errors=[]
            for path,data in files.items():
                xml=E.fromstring(data)
                if path.endswith('.xml') and path!='[Content_Types].xml' and not schema.validate(xml):
                    errors.append(path)
            if errors != (['s1.xml'] if case=='missing-spPr' else []):
                raise ValueError((profile,case,errors,str(schema.error_log)))
            rows[profile+'/'+case]=dict(sha256=sha256(pack(files)).hexdigest(),
                                       invalidXsd=errors,**expected(case))
    if len({v['sha256'] for v in rows.values()})!=len(rows):
        raise ValueError('duplicate package')
    print(json.dumps(rows,indent=2))


if __name__=='__main__':
    main(Path(sys.argv[1] if len(sys.argv)>1 else '/workspace/scratch/ecma/ECMA-376'))
