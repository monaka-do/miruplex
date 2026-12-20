"""Small synthetic OPC packages. No input documents or external resources."""
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PREFIX = "application/vnd.openxmlformats-officedocument."
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/"


def links(*entries, namespace=REL):
    xml = f'<Relationships xmlns="{PACKAGE}relationships">'
    for key, kind, path in entries:
        mode = ' TargetMode="External"' if path.startswith("https:") else ''
        xml += f'<Relationship Id="{key}" Type="{namespace}/{kind}" Target="{path}"{mode}/>'
    return xml + "</Relationships>"


def package(main, parts, rels, namespace=REL):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        def put(name, content):
            z.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)

        types = (f'<Types xmlns="{PACKAGE}content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>')
        put("_rels/.rels", links(("root", "officeDocument", main), namespace=namespace))
        for name, (kind, xml) in parts.items():
            types += f'<Override PartName="/{name}" ContentType="{PREFIX}{kind}+xml"/>'
            put(name, xml)
        for owner, refs in rels.items():
            base, leaf = owner.rsplit("/", 1)
            put(f"{base}/_rels/{leaf}.rels", refs)
        put("[Content_Types].xml", types + "</Types>")
    return stream.getvalue()


def word(bad=False):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    title = """<p><r><rPr><rStyle w:val="Quiet"/></rPr><t>HIDDEN_SENTINEL</t></r>
    <r><t>海辺の図書室　</t><fldChar w:fldCharType="begin"/></r>
    <r><instrText>INSTR_SENTINEL</instrText></r>
    <r><fldChar w:fldCharType="separate"/><t>春の読書会</t><fldChar w:fldCharType="end"/></r></p>"""
    for _ in range(2):
        title = f"<sdt><sdtContent>{title}</sdtContent></sdt>"
    body = title + """<p><r><t>土曜日の午前中に、親子で絵本を楽しみます。</t></r></p>
    <tbl><tblGrid><gridCol/><gridCol/><gridCol/></tblGrid>
    <tr><tc><tcPr><gridSpan w:val="2"/><vMerge w:val="restart"/></tcPr>
    <p><r><t>今月のテーマ</t></r></p></tc><tc><p><r><t>海の生き物</t></r></p></tc></tr>
    <tr><tc><tcPr><gridSpan w:val="2"/><vMerge/></tcPr><p/></tc>
    <tc><p><r><t>小鳥のくらし</t></r></p></tc></tr></tbl>
    <p><r><t>お気に入りの一冊をお持ちください。</t></r></p>"""
    if bad:
        body += '<p><r><fldChar w:fldCharType="begin"/><instrText>INSTR_SENTINEL</instrText></r></p>'
    main = "word/document.xml"
    return package(main, {
        main: ("wordprocessingml.document.main",
               f'<document xmlns="{ns}" xmlns:w="{ns}"><body>{body}</body></document>'),
        "word/styles.xml": ("wordprocessingml.styles", f'<styles xmlns="{ns}" xmlns:w="{ns}">'
                            '<style w:type="character" w:styleId="Quiet"><rPr><vanish/></rPr></style></styles>')
    }, {main: links(("s", "styles", "styles.xml"))})


def excel(bad=False, *, strict=False, hidden=None):
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relationship = REL
    if strict:
        ns = "http://purl.oclc.org/ooxml/spreadsheetml/main"
        relationship = "http://purl.oclc.org/ooxml/officeDocument/relationships"
    assert hidden in (None, "hidden", "veryHidden", "row", "column")
    state = f' state="{hidden}"' if hidden in ("hidden", "veryHidden") else ""
    row = ' hidden="1"' if hidden == "row" else ""
    cols = '<cols><col min="1" max="1" hidden="1"/></cols>' if hidden == "column" else ""
    label = "PRIVATE_SENTINEL" if hidden else "図書室の利用状況"
    main = "xl/workbook.xml"
    sheet = f"""<worksheet xmlns="{ns}">{cols}<sheetData>
    <row r="1"{row}><c r="A1" t="s"><v>{99 if bad else 0}</v></c></row>
    <row r="3"><c r="A3" t="inlineStr"><is><t>来場者</t></is></c>
    <c r="B3"><v>24</v></c><c r="C3"><f>FORMULA_SENTINEL</f><v>48</v></c></row>
    <row r="4"><c r="A4" t="inlineStr"><is><t>増加率</t></is></c>
    <c r="B4" s="1"><v>0.125</v></c><c r="C4"><f>FORMULA_SENTINEL</f></c></row>
    <row r="1048576"><c r="XFD1048576" t="s"><v>1</v></c></row>
    </sheetData><mergeCells><mergeCell ref="A1:C2"/></mergeCells></worksheet>"""
    return package(main, {
        main: ("spreadsheetml.sheet.main",
               f'<workbook xmlns="{ns}" xmlns:r="{relationship}"><sheets><sheet name="年度" sheetId="7" r:id="k"{state}/></sheets></workbook>'),
        "xl/data.xml": ("spreadsheetml.worksheet", sheet),
        "xl/text.xml": ("spreadsheetml.sharedStrings",
                        f'<sst xmlns="{ns}"><si><t>{label}</t></si><si><t>REMOTE_SENTINEL</t></si></sst>'),
        "xl/styles.xml": ("spreadsheetml.styles", f'<styleSheet xmlns="{ns}">'
                          '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.0%"/></numFmts>'
                          '<cellXfs count="2"><xf/><xf numFmtId="164"/></cellXfs></styleSheet>')
    }, {main: links(("k", "worksheet", "data.xml"), ("q", "sharedStrings", "text.xml"), ("s", "styles", "styles.xml"), namespace=relationship)}, namespace=relationship)


def slides(bad=False, *, strict=False, hidden=False, caption=None):
    p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    c = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    relationship = REL
    if strict:
        relationship = "http://purl.oclc.org/ooxml/officeDocument/relationships"
        p = "http://purl.oclc.org/ooxml/presentationml/main"
        a = "http://purl.oclc.org/ooxml/drawingml/main"
        c = "http://purl.oclc.org/ooxml/drawingml/chart"
    show = ' show="0"' if hidden else ""
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    main = "ppt/presentation.xml"

    def refs(*items):
        return links(*items, namespace=relationship)

    def pos(x, y, w, h, prefix="a:"):
        return (f'<{prefix}xfrm><a:off x="{9525*x}" y="{9525*y}"/>'
                f'<a:ext cx="{9525*w}" cy="{9525*h}"/></{prefix}xfrm>')

    def box(t, color):
        return (f'<sp><nvSpPr><nvPr><ph idx="7"/></nvPr></nvSpPr><spPr>{t}'
                f'<a:prstGeom prst="rect"/><a:solidFill>{color}</a:solidFill></spPr></sp>')

    def series(value):
        return f'<ser><val><numLit><ptCount val="1"/><pt idx="0"><v>{value}</v></pt></numLit></val></ser>'

    frame = f"""<mc:AlternateContent><mc:Choice Requires="c"><graphicFrame>{pos(60, 40, 190, 100, '')}
        <a:graphic><a:graphicData uri="{c}"><c:chart r:id="graph"/></a:graphicData></a:graphic></graphicFrame>
        </mc:Choice><mc:Fallback><pic><blipFill><a:blip r:embed="UNSELECTED_SENTINEL"/></blipFill>
        </pic></mc:Fallback></mc:AlternateContent>"""
    background = box("", '<a:schemeClr val="accent1"/>')
    front = box(pos(230, 110, 76, 58), '<a:srgbClr val="22AA66"/>')
    if caption is not None:
        front = front.replace('<ph idx="7"/>', "").replace("</sp>", f'<txBody><a:bodyPr/><a:lstStyle/><a:p>{caption}</a:p></txBody></sp>')
    layout = box(pos(0, 0, 140, 90), '<a:srgbClr val="000000"/>')
    chart = "https://example.invalid/PRIVATE_SENTINEL" if bad else "chart.xml"
    return package(main, {
        main: ("presentationml.presentation.main", f'<presentation xmlns="{p}" xmlns:r="{relationship}">'
               '<sldIdLst><sldId id="256" r:id="k"/></sldIdLst><sldSz cx="3810000" cy="2857500"/>'
               '<notesSz cx="2857500" cy="3810000"/></presentation>'),
        "ppt/slide.xml": ("presentationml.slide", f'<sld{show} xmlns="{p}" xmlns:a="{a}" xmlns:c="{c}" xmlns:r="{relationship}" xmlns:mc="{mc}">'
                          f'<cSld><spTree>{background}{frame}{front}</spTree></cSld>'
                          '<clrMapOvr><a:overrideClrMapping accent1="accent2"/></clrMapOvr></sld>'),
        "ppt/layout.xml": ("presentationml.slideLayout", f'<sldLayout xmlns="{p}" xmlns:a="{a}"><cSld><spTree>{layout}</spTree></cSld></sldLayout>'),
        "ppt/master.xml": ("presentationml.slideMaster", f'<sldMaster xmlns="{p}"><clrMap accent1="accent1"/></sldMaster>'),
        "ppt/theme.xml": ("theme", f'<theme xmlns="{a}"><themeElements><clrScheme name="palette">'
                          '<accent2><srgbClr val="3366CC"/></accent2></clrScheme></themeElements></theme>'),
        "ppt/chart.xml": ("drawingml.chart", f'<chartSpace xmlns="{c}"><chart><plotArea><barChart>'
                          f'{series(987654321 if hidden else 12)}{series(-2.5)}</barChart></plotArea></chart></chartSpace>')
    }, {main: refs(("k", "slide", "slide.xml")),
        "ppt/slide.xml": refs(("l", "slideLayout", "layout.xml"), ("graph", "chart", chart)),
        "ppt/layout.xml": refs(("m", "slideMaster", "master.xml")),
        "ppt/master.xml": refs(("t", "theme", "theme.xml"))}, namespace=relationship)
