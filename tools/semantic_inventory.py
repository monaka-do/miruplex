"""Rebuild the audit denominator index from a local Part 1 PDF and both XSD directories.
Only section numbers, schema statistics and fingerprints are retained.
"""
from collections import Counter
from hashlib import sha256
import argparse
import json
from pathlib import Path
import re
import subprocess

from lxml import etree
from ooxml import coverage


def inventory(pdf, folder):
    raw = subprocess.check_output(['pdftotext','-layout',str(pdf),'-']).decode()
    # Ignore the dotted TOC and repeated references. This is a discovery
    # index, not a count of normative statements.
    sections = set()
    for line in raw.splitlines():
        m = re.match(r'^((?:[789]|1[0-9]|2[0-3])(?:\.\d+)+)\s+(?:[A-Za-z_"]|3D\b)',line)
        if m and '....' not in line:
            sections.add(m[1])
    refs = sorted(sections,key=lambda s:list(map(int,s.split('.'))))
    result = dict(pdf=sha256(pdf.read_bytes()).hexdigest(),sections=refs,xsd={})
    original = coverage.MODULES.copy()
    for edition in ('Strict','Transitional'):
        src = folder/('OfficeOpenXML-XMLSchema-'+edition)
        extra = {p.stem:p.stem for p in src.glob('*.xsd') if p.stem not in original.values()}
        try:
            coverage.MODULES = dict(original,**extra)
            paths, _, hashes = coverage.extract(src)
        finally:
            coverage.MODULES = original
        counts = {name:Counter() for name in [*original,*extra]}
        for item in sorted(paths):
            counts[item[1].split(':')[0]][item[0]] += 1
        # Count declarations, not effective values or input observations.
        for filename, key in {v:k for k,v in {**original,**extra}.items()}.items():
            root = etree.parse(str(src/(filename+'.xsd')), etree.XMLParser(no_network=True,resolve_entities=False))
            attrs = list(root.iter('{'+coverage.XSD+'}attribute'))
            counts[key]['declared_defaults'] = sum('default' in a.attrib for a in attrs)
        result['xsd'][edition]=dict(files=hashes,counts=counts)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf',type=Path)
    parser.add_argument('schemas',type=Path)
    parser.add_argument('out',type=Path)
    options = parser.parse_args()
    info = inventory(options.pdf,options.schemas)
    options.out.write_text(json.dumps(info,sort_keys=True,indent=1)+'\n')
    print(len(info['sections']), 'section candidates',*[len(e['files']) for e in info['xsd'].values()])
