"""Generate synthetic part-level inputs and observable outcomes, independent of Miruplex."""
import argparse
import hashlib
from collections import Counter
from pathlib import Path
import json
from lxml import etree as ET

VOCAB = {
    'Strict': 'http://purl.oclc.org/ooxml/{}/main',
    'Transitional': 'http://schemas.openxmlformats.org/{}/2006/main',
}
NAMES = dict(w='wordprocessingml', s='spreadsheetml', p='presentationml', a='drawingml')
STAGES = ['xml', 'structure', 'meaning', 'layout', 'drawing']


def outcome(meaning, layout, drawing):
    return ['ok', 'ok', meaning, layout, drawing]


def cases(profile):
    ns = {k: VOCAB[profile].format(v) for k, v in NAMES.items()}
    # The layout assertions use logical grid positions, not a font-dependent pixel width.
    def table(span):
        grid = '<w:gridCol w:w="1000"/>' * 3
        return f'''<w:document xmlns:w="{ns['w']}"><w:body><w:tbl>
<w:tblPr/><w:tblGrid>{grid}</w:tblGrid><w:tr>
<w:tc><w:tcPr>{span}</w:tcPr><w:p><w:r><w:t>L</w:t></w:r></w:p></w:tc>
<w:tc><w:p><w:r><w:t>R</w:t></w:r></w:p></w:tc>
</w:tr></w:tbl></w:body></w:document>'''

    for label, attr, width, source in [
        ('implicit', '', 1, 'default'), ('explicit', '<w:gridSpan w:val="1"/>', 1, 'cell'),
        ('double', '<w:gridSpan w:val="2"/>', 2, 'cell'),
    ]:
        yield 'w', label, [table(attr)], outcome(
            dict(span=width, source=source), dict(leftWidth=width, rightColumn=width+1),
            dict(text=['L', 'R'], rightColumn=width+1))
    yield 'w', 'bad-child', [table('<w:p/>')], ['ok', 'invalid']
    yield 'w', 'truncated', [table('')[:-13]], ['invalid']

    def sheet(row):
        return f'<worksheet xmlns="{ns["s"]}"><sheetData>{row}</sheetData></worksheet>'

    for label, cells, sources in [
        ('implicit', '<row r="7"><c r="C7"/><c><v>0</v></c></row><row><c><v>9</v></c></row>',
         ['previous-column', 'previous-row', 'first-column']),
        ('explicit', '<row r="7"><c r="C7"/><c r="D7"><v>0</v></c></row><row r="8"><c r="A8"><v>9</v></c></row>',
         ['cell', 'row', 'cell']),
    ]:
        yield 's', label, [sheet(cells)], outcome(
            dict(addresses=['D7', 'A8'], sources=sources),
            dict(positions=[[4, 7], [1, 8]]), dict(textAt={'D7': '0', 'A8': '9'}))
    yield 's', 'bad-address', [sheet('<row r="1"><c r="A0"><v>5</v></c></row>')], [
        'ok', 'ok', 'invalid-reference']
    yield 's', 'bad-child', [sheet('<c/>')], ['ok', 'invalid']
    yield 's', 'unbound', [sheet('<z:row/>')], ['invalid']

    # Paired parts, slide first. The relationship is supplied by the fixture, not inferred from filenames.
    def part(tag, color, text, idx='4', show=''):
        fill = '' if color is None else f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        xfrm = ('<a:xfrm><a:off x="914400" y="457200"/><a:ext cx="3657600" cy="914400"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>') if tag == 'sldLayout' else ''
        return f'''<p:{tag} xmlns:p="{ns['p']}" xmlns:a="{ns['a']}"{show}><p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name="group"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
<p:sp><p:nvSpPr><p:cNvPr id="2" name="shape"/><p:cNvSpPr/><p:nvPr>
<p:ph type="ctrTitle" idx="{idx}"/></p:nvPr></p:nvSpPr>
<p:spPr>{xfrm}{fill}</p:spPr><p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody>
</p:sp></p:spTree></p:cSld></p:{tag}>'''

    red, blue = 'CC0000', '0000CC'
    for label, parent, direct, effective, source in [
        ('inherit', red, None, red, 'layout'),
        ('explicit', red, red, red, 'slide'),
        ('changed-parent', blue, None, blue, 'layout'),
        ('overridden', blue, red, red, 'slide'),
    ]:
        yield 'p', label, [part('sld', direct, 'TITLE'), part('sldLayout', parent, 'GUIDE')], outcome(
            dict(fill=effective, source=source, geometry='layout'),
            dict(boxEmu=[914400, 457200, 3657600, 914400]),
            dict(text=['TITLE'], fill=effective))
    parent = part('sldLayout', red, 'GUIDE')
    yield 'p', 'hidden', [part('sld', None, 'SECRET', show=' show="0"'), parent], [
        'ok', 'ok', 'suppressed']
    yield 'p', 'bad-index', [part('sld', None, 'TITLE', '-1'), parent], ['ok', 'invalid']
    yield 'p', 'truncated', [part('sld', None, 'TITLE')[:-8], parent], ['invalid']


def schemas(root):
    # ECMA provides no schemaLocation for the XML namespace. Bind only xml:space
    # in memory, without changing the original local files.
    xml_ns = 'http://www.w3.org/XML/1998/namespace'
    space = f'''<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="{xml_ns}">
<xs:attribute name="space"><xs:simpleType><xs:restriction base="xs:NCName">
<xs:enumeration value="default"/><xs:enumeration value="preserve"/>
</xs:restriction></xs:simpleType></xs:attribute></xs:schema>'''

    class SchemaResolver(ET.Resolver):
        def resolve(self, url, public_id, context):
            if url == 'urn:local:xml-space':
                return self.resolve_string(space, context)
            path = Path(url).resolve()
            if path.parent != root or path.suffix != '.xsd':
                raise ValueError('Unexpected import ' + url)
            data = path.read_bytes()
            if path.name in ('wml.xsd', 'shared-math.xsd'):
                tree = ET.fromstring(data, ET.XMLParser(no_network=True, resolve_entities=False))
                for imp in tree.findall('{http://www.w3.org/2001/XMLSchema}import'):
                    if imp.get('namespace') == xml_ns and imp.get('schemaLocation') is None:
                        imp.set('schemaLocation', 'urn:local:xml-space')
                if path.name == 'wml.xsd' and root.name.endswith('-Strict'):
                    # These three type-incompatible defaults block schema compilation.
                    fields = {a.get('name'): a for a in tree.iter('{http://www.w3.org/2001/XMLSchema}attribute')
                              if a.get('type') == 's:ST_OnOff' and a.get('default') == 'off'}
                    if set(fields) != {'beforeAutospacing', 'afterAutospacing', 'nlCheck'}:
                        raise ValueError('Review Strict defaults for this XSD release')
                    for a in fields.values():
                        a.set('default', 'false')
                data = ET.tostring(tree)
            return self.resolve_string(data, context, base_url=str(path))

    parser = ET.XMLParser(no_network=True, resolve_entities=False)
    parser.resolvers.add(SchemaResolver())
    return {k: ET.XMLSchema(ET.parse(str(root / (k+'ml.xsd')), parser)) for k in 'wsp'}


def inspect(parts, schema):
    # Only the synthetic fixtures above enter this offline inspection.
    try:
        trees = [ET.fromstring(p.encode(), ET.XMLParser(no_network=True, resolve_entities=False))
                 for p in parts]
    except ET.XMLSyntaxError:
        return ['invalid']
    return ['ok', 'ok' if all(schema.validate(t) for t in trees) else 'invalid']


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('xsd_root', type=Path)
    cli.add_argument('--export', type=Path)
    args = cli.parse_args()
    hashes = json.loads(Path(__file__).with_name('xsd-sha256.json').read_text(encoding='utf-8'))
    files = sorted(args.xsd_root.glob('*/*.xsd'))
    if hashes != {str(f.relative_to(args.xsd_root)): hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in files}:
        raise ValueError('Review schema edition and local overrides before regenerating cases')
    records = {}
    for profile in VOCAB:
        compiled = schemas((args.xsd_root / ('OfficeOpenXML-XMLSchema-'+profile)).resolve())
        for kind, name, parts, expected in cases(profile):
            key = f'{profile}/{kind}/{name}'
            observed = inspect(parts, compiled[kind])
            if observed != expected[:2] or key in records:
                raise ValueError((key, observed, expected))
            records[key] = dict(parts=parts, observed=observed, expected=dict(zip(STAGES, expected)))
    if args.export:
        args.export.write_text(json.dumps(records, indent=2) + '\n', encoding='utf-8')
    print(len(records), dict(Counter('/'.join(v['observed']) for v in records.values())))


if __name__ == '__main__':
    main()
