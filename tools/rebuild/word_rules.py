"""Check A10 reviewed rules. Source text is local and never serialized."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
BOOK = ROOT / 'docs/rebuild/word-rules.json'
STORY = ROOT / 'src/rebuild/src/package/office/story'
WML = 'OfficeOpenXML-XMLSchema-Transitional/wml.xsd'
XSD = 'http://www.w3.org/2001/XMLSchema'
# Pin the reviewed interpretation, references and test polarity. The digest is
# independent of indentation and key order. Review source and tests before edits.
REVIEWED = '8bfb871860c9fa6532b840629b00eab8e25d9dd1e9dd8a6eec04ec33465f778f'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load():
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), 'duplicate rule key')
        return obj
    return json.loads(BOOK.read_text(encoding='utf-8'), object_pairs_hook=unique)


def fingerprint(book):
    return sha256(json.dumps(book, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def schema(root, owner, element):
    """Resolve the local particle, not an unrelated element with the same name."""
    def one(path):
        found = root.findall(path, {'x': XSD})
        require(len(found) == 1, 'missing or ambiguous XSD declaration: ' + element)
        return found[0]

    def declaration(name):
        return f"./x:complexType[@name='{name}']"

    container = f"./x:group[@name='{owner}']" if owner.startswith('EG_') else declaration(owner)
    link = one(container + f"//x:element[@name='{element}']")
    target = one(declaration(link.attrib['type']))
    attr = {a.attrib['name']: [a.attrib['type'], a.get('use', 'optional')]
            for a in target.findall(f'{{{XSD}}}attribute')}
    children = []
    for particle in target.findall(f'{{{XSD}}}sequence/*'):
        if 'ref' in particle.attrib:
            children.append(['group', particle.attrib['ref'], particle.get('minOccurs', '1'),
                             particle.get('maxOccurs', '1')])
        else:
            children.append([particle.attrib['name'], particle.attrib['type'],
                             particle.get('minOccurs', '1'), particle.get('maxOccurs', '1')])
    require(attr or children, 'empty XSD projection: ' + element)
    if element == 'tc':
        # CT_Tc contains a repeated model group rather than a local w:p.
        # A choice may include other blocks; it does not require a paragraph.
        path = ['EG_BlockLevelElts', 'EG_BlockLevelChunkElts', 'EG_ContentBlockContent']
        require(any(c[:2] == ['group', path[0]] for c in children), 'missing block group')
        for a, b in zip(path, path[1:]):
            one(f"./x:group[@name='{a}']/x:choice/x:group[@ref='{b}']")
        paragraph = one(f"./x:group[@name='{path[-1]}']/x:choice/x:element[@name='p']")
        children.append(['choice-path', *path, 'p', paragraph.attrib['type']])
    return dict(type=target.attrib['name'], occurs=[link.get('minOccurs', '1'), link.get('maxOccurs', '1')],
                attributes=attr, sequence=children)


def section(text, start, end):
    # The last heading skips the TOC. The complete document and a section
    # excerpt use the same boundaries. Ignore PDF line wrapping and page stamps.
    matches = list(re.finditer(start, text, re.M))
    require(matches, 'source heading missing: ' + start)
    body = text[matches[-1].end():]
    stop = re.search(end, body, re.M)
    body = body[:stop.start()] if stop else body
    body = re.sub(r'(?m)^[ \f\t]*(?:Licensed to |ISO Store Order: |Single user licence |'
                  r'ISO/IEC 29500-1:2026\(en\)|© ISO/IEC 2026|\d+[ \t]*$).*$', '', body)
    body = re.sub(r'\d{2} / 936\n\[MS-OI29500\] - v20260818\n'
                  r'Office Implementation Information [^\n]*\nCopyright [^\n]*\nRelease: [^\n]*', '', body)
    normalized = ' '.join(body.split())
    require(bool(normalized), 'empty source section')
    return sha256(normalized.encode()).hexdigest()


def iso_section(text, clause, name):
    start = rf'^{re.escape(clause)}[ \t]+{re.escape(name)} \([^\n]+\)[ \t]*$'
    return section(text, start, r'^17\.\d+\.\d+(?:\.\d+)?[ \t]+\w+ \(')


def office_section(text, note, clause, name):
    start = rf'^{re.escape(note)} Part 1 Section {re.escape(clause)}, {re.escape(name)} \('
    return section(text, start, r'^2\.1\.\d+ Part \d+ Section ')


def extract(book, xsd, iso, office):
    pins = json.loads((ROOT / 'docs/rebuild/xsd-sha256.json').read_text())
    require(sha256(xsd).hexdigest() == pins[WML], 'unreviewed Transitional wml.xsd')
    root = ET.fromstring(xsd)
    if iso is not None:
        require(book['iso'] in iso and book['office'] in office, 'source edition mismatch')
    sources = {}
    for name, spec in book['sources'].items():
        owner, clause, note = spec['owner'], spec['iso'], spec['office']
        record = dict(owner=owner, iso=clause, office=note, xsd=schema(root, owner, name))
        if iso is not None:
            record.update(iso_sha256=iso_section(iso, clause, name),
                          office_sha256=office_section(office, note, clause, name))
        sources[name] = record
    return sources


def function(text, name):
    # Require an actual, non-empty definition, not a call or a commented line.
    pattern = rf'^( *)(?:pub(?:\([^)]*\))? +)?fn +{re.escape(name)}\b[^{{]*\{{(.*?)^\1\}}'
    body = re.findall(pattern, re.sub(r'/\*.*?\*/', '', text, flags=re.S), re.M | re.S)
    require(len(body) == 1, 'missing or ambiguous implementation: ' + name)
    clean = re.sub(r'//[^\n]*|/\*.*?\*/', '', body[0][1], flags=re.S).strip()
    require(clean and not re.search(r'\b(?:todo|unimplemented)!', clean), 'stub: ' + name)


def contract(book):
    ids = [rule['id'] for rule in book['rules']]
    require(ids and len(set(ids)) == len(ids), 'empty or duplicate rule id')
    names = []
    used = set()
    for rule in book['rules']:
        require(all(rule.get(k) for k in ('id', 'standard', 'word', 'scope', 'sources',
                                          'file', 'fn', 'positive', 'negative')), 'incomplete rule')
        for ref in rule['sources']:
            source = book['sources'].get(ref, {})
            require(all(source.get(k) for k in ('iso', 'office', 'xsd', 'iso_sha256', 'office_sha256')),
                    'incomplete source: ' + ref)
            used.add(ref)
        names.extend([rule['positive'], rule['negative']])
    require(used == set(book['sources']) and len(names) == len(set(names)), 'orphan or reused test')
    require(fingerprint(book) == REVIEWED, 'rule contract drift; review sources, scope and test polarity')
    return names


def outcomes(names, lines):
    passed = Counter(lines)
    for name in names:
        require(passed[f'test {name} ... ok'] == 1, 'no unique pass: ' + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xsd', type=Path)
    parser.add_argument('--iso', type=Path)
    parser.add_argument('--office', type=Path)
    parser.add_argument('--extract', action='store_true', help='print source facts only, without approval')
    args = parser.parse_args()
    if (args.extract or args.iso or args.office) and not (args.xsd and args.iso and args.office):
        parser.error('supply --xsd --iso --office together to extract all three sources')
    book = load()
    if args.xsd:
        sources = extract(book, args.xsd.read_bytes(),
                          args.iso.read_text(encoding='utf-8') if args.iso else None,
                          args.office.read_text(encoding='utf-8') if args.office else None)
        if args.extract:
            print(json.dumps(sources, indent=2))
            return
        for name, record in sources.items():
            require(all(book['sources'][name].get(k) == v for k, v in record.items()),
                    'source drift: ' + name)
    names = contract(book)
    for rule in book['rules']:
        function((STORY / rule['file']).read_text(encoding='utf-8'), rule['fn'])
    result = subprocess.run(['cargo', 'test', '--locked', '--offline', '--manifest-path',
                             'src/rebuild/Cargo.toml', '--target-dir', 'target/rebuild-vertical',
                             '--lib', '--', 'a10_', '--format', 'pretty'], cwd=ROOT, check=True,
                            text=True, stdout=subprocess.PIPE)
    outcomes(names, result.stdout.splitlines())
    count = len(book['rules'])
    source = 'XSD + ISO + MS' if args.iso else 'XSD' if args.xsd else 'snapshot'
    print(f'Word rules: {count} rules, {count} positive + {count} negative passed; {source}')


if __name__ == '__main__':
    main()
