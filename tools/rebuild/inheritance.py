"""Independent, editable synthetic OOXML inputs. No expected results in the package."""
from verify import components, MIME
from xml.sax.saxutils import quoteattr

S = 'ppt/slides/slide1.xml'
L = 'ppt/slideLayouts/slideLayout1.xml'
M = 'ppt/slideMasters/slideMaster1.xml'
T = 'ppt/theme/theme1.xml'
MR = 'ppt/slideMasters/_rels/slideMaster1.xml.rels'
CT = '[Content_Types].xml'
PROFILES = ('Strict', 'Transitional')
PALETTE = dict(dk1='111111', lt1='FFFFFF', dk2='223344', lt2='DADADA',
               accent1='B32435', accent2='1859AE', accent3='008060',
               accent4='69419F', accent5='905011', accent6='9F1759',
               hlink='0000EE', folHlink='770077')


def scheme(a, colors):
    slots = ''.join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k,v in colors.items())
    fonts = '<a:latin typeface="Liberation Sans"/><a:ea typeface=""/><a:cs typeface=""/>'
    fills = '<a:noFill/>' * 3
    lines = '<a:ln/>' * 3
    effects = '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
    return (f'<a:theme xmlns:a="{a}" name="Synthetic"><a:themeElements>'
            f'<a:clrScheme name="Colors">{slots}</a:clrScheme>'
            f'<a:fontScheme name="Fonts"><a:majorFont>{fonts}</a:majorFont>'
            f'<a:minorFont>{fonts}</a:minorFont></a:fontScheme><a:fmtScheme name="Styles">'
            f'<a:fillStyleLst>{fills}</a:fillStyleLst><a:lnStyleLst>{lines}</a:lnStyleLst>'
            f'<a:effectStyleLst>{effects}</a:effectStyleLst>'
            f'<a:bgFillStyleLst>{fills}</a:bgFillStyleLst>'
            '</a:fmtScheme></a:themeElements></a:theme>')


def color_map(mapping):
    base = dict(bg1='lt1', tx1='dk1', bg2='lt2', tx2='dk2')
    base.update((k,k) for k in list(PALETTE)[4:])
    base.update(mapping)
    return ' '.join(f'{key}={quoteattr(value)}' for key,value in base.items())


def override(mapping):
    if mapping is None:
        return ''
    value = ('<a:masterClrMapping/>' if mapping=='master'
             else f'<a:overrideClrMapping {color_map(mapping)}/>')
    return f'<p:clrMapOvr>{value}</p:clrMapOvr>'


def shape(text, kind='title', idx=None, fill=None, off=None, ext=None, rect=False):
    tag = '' if kind is None else f' type="{kind}"'
    if idx is not None:
        tag += f' idx="{idx}"'
    transform = ''
    if off:
        transform += f'<a:off x="{off[0]}" y="{off[1]}"/>'
    if ext:
        transform += f'<a:ext cx="{ext[0]}" cy="{ext[1]}"/>'
    if transform:
        transform = f'<a:xfrm>{transform}</a:xfrm>'
    if rect:
        transform += '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    if fill == 'none':
        transform += '<a:noFill/>'
    elif fill is not None:
        name = 'srgbClr' if fill.startswith('#') else 'schemeClr'
        transform += f'<a:solidFill><a:{name} val="{fill.lstrip("#")}"/></a:solidFill>'
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="sample"/><p:cNvSpPr/>'
            f'<p:nvPr><p:ph{tag}/></p:nvPr></p:nvSpPr><p:spPr>{transform}</p:spPr>'
            f'<p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def document(profile, *, slide=None, layout=None, master=None,
             smap=None, lmap=None, mmap=None, theme=True, palette=None):
    assert profile in PROFILES
    prefix, suffix = (('http://purl.oclc.org/ooxml/', '') if profile=='Strict'
                      else ('http://schemas.openxmlformats.org/', '/2006'))
    p = prefix+'presentationml'+suffix+'/main'
    a = prefix+'drawingml'+suffix+'/main'
    r = prefix+'officeDocument'+suffix+'/relationships'
    ns = f'xmlns:p="{p}" xmlns:a="{a}" xmlns:r="{r}"'
    def tree(content):
        return ('<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
                '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                +content+'</p:spTree></p:cSld>')
    s = tree(shape('TITLE', **(slide or {})))
    l = tree(shape('LAYOUT_GUIDE', **(layout or {})))
    props = dict(fill='accent1', off=(914400,457200), ext=(3657600,914400), rect=True)
    if master is not False:
        props.update(master or {})
    m = tree('' if master is False else shape('MASTER_GUIDE', **props))
    files = components(f'{profile}/p/lineage', [
        f'<p:sld {ns}>{s}{override(smap)}</p:sld>',
        f'<p:sldLayout {ns}>{l}{override(lmap)}</p:sldLayout>'])
    files[M] = (f'<p:sldMaster {ns}>{m}<p:clrMap {color_map(mmap or {})}/>'
                '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
                '</p:sldLayoutIdLst></p:sldMaster>')
    if theme:
        files[MR] = files[MR].replace('</Relationships>',
            f'<Relationship Id="rId2" Type="{r}/theme" Target="../theme/theme1.xml"/></Relationships>')
        files[CT] = files[CT].replace('</Types>',
            f'<Override PartName="/{T}" ContentType="{MIME}theme+xml"/></Types>')
        files[T] = scheme(a, {**PALETTE, **(palette or {})})
    return files
