"""Independent trial references for three pinned examples. No viewer import or output."""
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PINS = {
    'examples/plan.docx': 'b271bd8f62ff7f3e9506c9208bd0b9e6aaacbdf9c9b720e6e1734a5706793fbc',
    'examples/tracker.xlsx': '9460c0c5ea1dfc6f3896137d41a8ec42707d8f1802c24ca56e5c762dcbbd2b24',
    'examples/meeting.pptx': 'cdb9188e2920673e41d877c95d3223610e0964b6677cbe2d8cb880b9e53045f6',
}
BASE = 'http://schemas.openxmlformats.org/'
NS = {k: BASE + v + '/2006/main' for k,v in
      [('w','wordprocessingml'),('x','spreadsheetml'),('p','presentationml'),('a','drawingml')]}
W = '{'+NS['w']+'}'


def require(test, reason):
    if not test:
        raise ValueError(reason)


def one(parent, path):
    matches = parent.findall(path,NS)
    require(len(matches)==1,path)
    return matches[0]


def xy(node, names, unit=1):
    return [int(node.attrib[key])/unit for key in names.split()]


def word(part):
    body = one(part('word/document.xml'),'w:body')
    sect = one(body,'w:sectPr')
    width,height = xy(one(sect,'w:pgSz'), W+'w '+W+'h',15)
    left,top,right,bottom = [int(one(sect,'w:pgMar').attrib[W+a])/15 for a in ('left','top','right','bottom')]
    content = [left,top,width-left-right,height-top-bottom]
    rows = {}
    page = 1
    for index,p in enumerate(body.findall('w:p',NS),1):
        prop = one(p,'w:pPr')
        br = prop.find('w:pageBreakBefore',NS) is not None
        page += int(br)
        spacing = one(prop,'w:spacing')
        require(spacing.attrib[W+'lineRule']=='auto','line rule')
        line = int(spacing.attrib[W+'line'])/240
        run = one(p,'w:r')
        rp = one(run,'w:rPr')
        text = one(run,'w:t').text
        ink = one(rp,'w:color').attrib[W+'val']
        size = int(one(rp,'w:sz').attrib[W+'val'])
        align = one(prop,'w:jc').attrib[W+'val']
        bold = one(rp,'w:b').get(W+'val','1')=='1'
        before,after = [int(spacing.attrib[W+k])/15 for k in ('before','after')]
        indent = int(one(prop,'w:ind').attrib[W+'firstLine'])/15
        rows[f'{page}/body/p{index}'] = dict(page=page,kind='paragraph',text=text,
            px=size*2/3,halfPoints=size,fill=None,ink=ink,bold=bold,align=align,
            breakBefore=br,firstLine=indent,before=before,after=after,lineFactor=line,
            explicitLines=[text],rect=None,content=content)
    require([k for k,r in rows.items() if r['breakBefore']]==['2/body/p10'] and len(rows)==16,'breaks')
    return dict(size=[width,height],visible=rows)


def excel(part):
    ws = part('xl/worksheets/sheet1.xml')
    styles = part('xl/styles.xml')
    strings = [one(s,'x:t').text for s in part('xl/sharedStrings.xml').findall('x:si',NS)]
    mdw = 7  # Calibri 11 at 96 dpi per the worked example in §18.3.1.13.
    cols = {}
    for col in one(ws,'x:cols'):
        units = float(col.attrib['width'])
        pixels = int(((256*units+int(128/mdw))/256)*mdw)
        for n in range(int(col.attrib['min']),int(col.attrib['max'])+1):
            cols[n] = pixels
    data = one(ws,'x:sheetData')
    heights = {int(row.attrib['r']):float(row.attrib['ht'])*4/3 for row in data}
    rows = {}
    for addr in ('B3','B4','B5','B6','B7','E8'):
        r,c = int(addr[1:]),ord(addr[0])-64
        cell = one(data,f'x:row/x:c[@r="{addr}"]')
        style = int(cell.attrib['s'])
        xf = one(styles,'x:cellXfs')[style]
        require(all(xf.get('apply'+k)=='1' for k in ['Font','Fill','Alignment']),addr)
        font = one(styles,'x:fonts')[int(xf.attrib['fontId'])]
        align = one(xf,'x:alignment')
        fill = one(one(styles,'x:fills')[int(xf.attrib['fillId'])],'x:patternFill')
        require(fill.get('patternType')=='solid' and align.get('vertical')=='center',addr)
        stored = one(cell,'x:v').text
        shared = cell.get('t')=='s'
        formula = cell.find('x:f',NS) is not None
        require((shared,formula)==(c==2,c==5),addr)
        text = strings[int(stored)] if shared else stored
        rect = [sum(cols[i] for i in range(1,c)),sum(heights[i] for i in range(1,r)),cols[c],heights[r]]
        rows['準備状況/'+addr] = dict(page=1,kind='cell',text=text,chars=len(text),row=r,col=c,
            px=float(one(font,'x:sz').attrib['val'])*4/3,bold=font.find('x:b',NS) is not None,
            ink=one(font,'x:color').attrib['rgb'][2:],fill=one(fill,'x:fgColor').attrib['rgb'][2:],
            align='left' if shared else 'right',vertical='center',rect=rect,style=style,
            explicitLines=text.split('\n'),wrap=align.get('wrapText','0')=='1',
            stored=stored,formula=formula,cache=stored if formula else None)
    require(rows['準備状況/E8']['cache']=='18','formula cache')
    return dict(size=[sum(cols[i] for i in range(1,7)),sum(heights.values())],visible=rows)


def pptx(part):
    main = part('ppt/presentation.xml')
    size = xy(one(main,'p:sldSz'),'cx cy',9525)
    tree = one(part('ppt/slides/slide1.xml'),'p:cSld/p:spTree')
    effects = one(part('ppt/theme/theme1.xml'),'a:themeElements/a:fmtScheme/a:effectStyleLst')
    rows = {}
    for sp in tree.findall('p:sp',NS):
        uid = '1/shape'+one(sp,'p:nvSpPr/p:cNvPr').attrib['id']
        props = one(sp,'p:spPr')
        xfrm = one(props,'a:xfrm')
        emu = [int(v) for v in xy(one(xfrm,'a:off'),'x y')+xy(one(xfrm,'a:ext'),'cx cy')]
        rect = [v/9525 for v in emu]
        fill = one(props,'a:solidFill/a:srgbClr').attrib['val']
        one(props,'a:ln/a:noFill')
        tx = one(sp,'p:txBody')
        body = one(tx,'a:bodyPr')
        defaults = {'lIns':91440,'tIns':45720,'rIns':91440,'bIns':45720}
        raw = [int(body.get(k,default)) for k,default in defaults.items()]
        ins = [v/9525 for v in raw]
        par = one(tx,'a:p')
        runs = par.findall('a:r',NS)
        text = ''.join(one(ch,'a:t').text if ch.tag=='{'+NS['a']+'}r' else '\n'
                       for ch in par if ch.tag in ('{'+NS['a']+'}r','{'+NS['a']+'}br'))
        ink = bold = px = align = None
        if runs:
            ink = one(sp,'p:style/a:fontRef/a:srgbClr').attrib['val']
            align = {'l':'left','ctr':'center','r':'right'}[one(par,'a:pPr').attrib['algn']]
            formats = {(int(one(r,'a:rPr').attrib['sz']),one(r,'a:rPr').attrib['b']) for r in runs}
            require(len(formats)==1,uid)
            sz,b = formats.pop()
            bold,px = b=='1',sz/75
        idx = int(one(sp,'p:style/a:effectRef').attrib['idx'])
        require(idx==2 and props.find('a:effectLst',NS) is None,uid)
        out = one(effects[idx-1],'a:effectLst/a:outerShdw')
        rgb = one(out,'a:srgbClr')
        angle = int(out.attrib['dir'])
        dist,blur = int(out.attrib['dist']),int(out.attrib['blurRad'])
        require(angle==90*60000 and out.attrib['rotWithShape']=='0','shadow direction')
        shadow = dict(idx=idx,dir=angle,dist=dist,blurRad=blur,color=rgb.attrib['val'],
                      opacity=int(one(rgb,'a:alpha').attrib['val'])/100000,
                      dx=0,dy=dist/9525,blurRadius=blur/9525)
        rows[uid] = dict(page=1,kind='shape',text=text,ink=ink,bold=bold,px=px,fill=fill,
            align=align,anchor=body.get('anchor','t'),emu=emu,rect=rect,insets=ins,insetsEmu=raw,
            explicitInsets=[k in body.attrib for k in defaults],shadow=shadow,
            explicitLines=text.split('\n') if text else [])
    require(len(rows)==12 and rows['1/shape3']['insets'][0]==56,'shape inventory')
    return dict(size=size,visible=rows)


def reference():
    truth = {d['id']:d for d in json.loads((HERE.parent/'rc0/truth.json').read_text())}
    docs = {}
    for key,expected in PINS.items():
        path = HERE.parent/'iso-refresh'/key
        require(sha256(path.read_bytes()).hexdigest()==expected==truth[key]['sha256'],key)
        with ZipFile(path) as z:
            fn = {'.docx':word,'.xlsx':excel,'.pptx':pptx}[path.suffix]
            doc = fn(lambda name:ET.fromstring(z.read(name)))
        for uid,row in doc['visible'].items():
            original = truth[key]['visible'][uid]
            require(row['text']==original['text'] and row['kind']==original['kind'],uid)
            if row['kind']=='shape':
                require(row['emu']==original['emu'],uid)
        docs[key] = dict(sha256=expected,**doc)
    return dict(version=1,dpi=96,documents=docs)


if __name__=='__main__':
    print(json.dumps(reference(),ensure_ascii=False,indent=2,allow_nan=False))
