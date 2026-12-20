"""Component check only. Supply the ECMA-376 Transitional schema directory."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryDirectory
from lxml import etree as et
import json
import sys

here=Path(__file__).resolve().parent
schema=Path(sys.argv[1]).resolve()
out=here.parents[1]/'target/office-fix'
out.mkdir(exist_ok=True,parents=True)
# wml.xsd has a namespace-only import for the built-in xml:space attribute.
# Provide exactly XML 1.0 §2.10 values, without modifying the source XSD.
xml_space=b'''<xs:schema targetNamespace="http://www.w3.org/XML/1998/namespace"
 xmlns:xs="http://www.w3.org/2001/XMLSchema">
 <xs:attribute name="space"><xs:simpleType><xs:restriction base="xs:NCName">
 <xs:enumeration value="default"/><xs:enumeration value="preserve"/>
 </xs:restriction></xs:simpleType></xs:attribute></xs:schema>'''
parts=[('docx','word/document.xml','wml'),('xlsx','xl/worksheets/sheet1.xml','sml'),
       ('pptx','ppt/slides/slide1.xml','pml'),('pptx','ppt/charts/chart1.xml','dml-chart')]
results=[]
with TemporaryDirectory(dir=out) as tmp, ZipFile(here/'fixtures.zip') as store:
    helper=Path(tmp)/'space.xsd'
    helper.write_bytes(xml_space)
    for ext,path,name in parts:
        src=schema/(name+'.xsd')
        tree=et.parse(str(src))
        if name=='wml':
            imp=tree.find('{http://www.w3.org/2001/XMLSchema}import[@namespace="http://www.w3.org/XML/1998/namespace"]')
            imp.set('schemaLocation',helper.as_uri())
        check=et.XMLSchema(tree)
        for kind in ('sample','variant'):
            with ZipFile(BytesIO(store.read(kind+'.'+ext))) as z:
                data=z.read(path)
                element=et.fromstring(data)
                def test(node,label):
                    valid=check.validate(node)
                    results.append(dict(file=kind+'.'+ext,label=label,part=path,valid=valid,
                        xsd=src.name,xsd_sha256=sha256(src.read_bytes()).hexdigest(),
                        diagnostics=[e.message for e in check.error_log]))
                    print(label,path,valid,len(check.error_log))
                test(element,'original')
                if name=='wml':
                    # The root mc:Ignorable list is a compatibility directive, not a Word attribute.
                    ignored=element.attrib.pop('{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable',None)
                    if ignored:
                        test(element,'without-root-mc-directive')
                if name=='dml-chart':
                    ids={}
                    for attr in element.iter():
                        if et.QName(attr).localname in ('axId','crossAx'):
                            old=attr.get('val')
                            assert int(old)<0
                            ids[old]=str(int(old)+2**32)
                    assert len(ids)==2
                    for old,new in ids.items():
                        data=data.replace(old.encode(),new.encode())
                    test(et.fromstring(data),'unsigned-control')
                    if kind=='sample':
                        with ZipFile(out/'unsigned.pptx','w',ZIP_DEFLATED) as control:
                            for file in z.namelist():
                                control.writestr(file, data if file==path else z.read(file))
(here/'schema.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
