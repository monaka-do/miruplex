"""Structural cross-check of the synthetic WML parts. Does not validate rendering."""
import json
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from itertools import product
from hashlib import sha256
from lxml import etree as ET
from readiness import visibility, numbered, illustrated, NS, STRICT_NS

BASE=Path('/workspace/scratch/ecma/ECMA-376')


class Resolver(ET.Resolver):
    def resolve(self,url, pubid, context):
        # The distributed Strict XSD declares ST_OnOff as xs:boolean but
        # uses the Transitional spelling "off" in three unrelated defaults.
        # Normalize those defaults in memory only. Keep the XML unchanged.
        xsd=BASE/'OfficeOpenXML-XMLSchema-Strict'/'wml.xsd'
        if url==xsd.as_uri():
            original=xsd.read_bytes()
            if original.count(b'default="off"')!=3:
                raise ValueError("unexpected Strict schema")
            return self.resolve_string(original.replace(b'default="off"',b'default="false"'),context,base_url=url)
        if url=='urn:readiness:xml':
            return self.resolve_string('''<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
            targetNamespace="http://www.w3.org/XML/1998/namespace">
            <xs:attribute name="space"><xs:simpleType><xs:restriction base="xs:NCName">
            <xs:enumeration value="default"/><xs:enumeration value="preserve"/>
            </xs:restriction></xs:simpleType></xs:attribute></xs:schema>''',context)


def check(strict):
    variant,ns=('Strict',STRICT_NS) if strict else ('Transitional',NS)
    xsd=BASE/('OfficeOpenXML-XMLSchema-'+variant)/'wml.xsd'
    parser=ET.XMLParser(no_network=True)
    parser.resolvers.add(Resolver())
    root=ET.fromstring(f'''<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
      <xs:import namespace="http://www.w3.org/XML/1998/namespace" schemaLocation="urn:readiness:xml"/>
      <xs:import namespace="{ns}" schemaLocation="{xsd.as_uri()}"/>
      </xs:schema>'''.encode(),parser)
    schema=ET.XMLSchema(root)
    docs=[visibility(f,strict) for f in product((None,0,1),repeat=5)]
    docs.extend(numbered(strict,s) for s in [None,'space','tab','nothing'])
    if not strict:
        docs.append(illustrated())
    parts=0
    for b in docs:
        with ZipFile(BytesIO(b)) as z:
            for n in z.namelist():
                if n.startswith('word/') and n.endswith('.xml'):
                    schema.assertValid(ET.fromstring(z.read(n),parser))
                    parts+=1
    return dict(variant=variant,normalized_defaults=3 if strict else 0,documents=len(docs),validated_parts=parts,wml_sha256=sha256(xsd.read_bytes()).hexdigest())


if __name__=='__main__':
    print(json.dumps([check(s) for s in [False,True]],indent=2))
