"""A8 static evidence for the host's digest-pinned Transitional corpus.

Never select a branch for display here. Findings concern raw XML and can be
masked by an earlier stop or by MCE. Only fixed labels leave this module.
An a0 of None marks an unverified observation excluded from A0 counts.
"""
from collections import Counter
from posixpath import dirname, join, normpath
import re
from xml.parsers import expat

BASE = 'http://schemas.openxmlformats.org/'
W = BASE + 'wordprocessingml/2006/main}'
X = BASE + 'spreadsheetml/2006/main}'
P = BASE + 'presentationml/2006/main}'
A = BASE + 'drawingml/2006/main}'
C = BASE + 'drawingml/2006/chart}'
XDR = BASE + 'drawingml/2006/spreadsheetDrawing}'
R = BASE + 'package/2006/relationships}'
CT = BASE + 'package/2006/content-types}'
LINK = BASE + 'officeDocument/2006/relationships/'
IGNORABLE = BASE + 'markup-compatibility/2006}Ignorable'
MANIFEST = '[Content_Types].xml'
KNOWN = re.compile(
    r'(?:word/(?:document|settings|fontTable|numbering|styles|header[0-9]+|footer[0-9]+|'
    r'footnotes|endnotes)|xl/(?:workbook|styles|worksheets/sheet[0-9]+|drawings/drawing[0-9]+)|'
    r'ppt/(?:presentation|slideMasters/slideMaster[0-9]+|slideLayouts/slideLayout[0-9]+|'
    r'slides/slide[0-9]+)|(?:word|xl|ppt)/(?:theme/theme|charts/chart)[0-9]+)\.xml')
RID = LINK[:-1] + '}id'
VML = 'urn:schemas-microsoft-com:vml}'
EXCEL = 'urn:schemas-microsoft-com:office:excel}'
UNSUPPORTED_EDGES = {'footnotes', 'endnotes', 'custom-properties', 'table'}
RELATIONS = UNSUPPORTED_EDGES | {'notesSlide', 'notesMaster', 'comments', 'drawing', 'image', 'chart', 'hyperlink',
                                'slideLayout', 'slideMaster', 'vmlDrawing'}


def label(path, ordinal):
    if path in {MANIFEST, '_rels/.rels'}:
        return path
    if path.endswith('.rels') and '/_rels/' in path:
        base, leaf = path.rsplit('/_rels/', 1)
        if '/' not in leaf and KNOWN.fullmatch(base + '/' + leaf[:-5]):
            return path
    if KNOWN.fullmatch(path) or re.fullmatch(r'xl/drawings/vmlDrawing[0-9]+\.vml', path):
        return path
    return ordinal


class Limit(Exception):
    pass


def parse(path, data, remaining):
    """Mirror package::metadata and document::parse_limited in bounded callbacks.
    Retain start events only. No tree, text values, external entities or XInclude.
    Discard the entire part on any parse error.
    """
    metadata = path == MANIFEST or path.endswith('.rels')
    style = path in ('word/styles.xml', 'word/stylesWithEffects.xml')
    if len(data) > (65536 if metadata else 2 << 20):
        raise Limit('xml-input')
    count = 128 if metadata else (12000 if style else 4096)
    depth, attributes, values = (12, 24, 65536) if metadata else (64, 64, 512 << 10)
    events, stack, declared, root_ns = [], [], {}, {}

    def consume(s):
        nonlocal values
        values -= len(s.encode())
        if values < 0:
            raise Limit('xml-values')

    def declare(prefix, uri):
        declared[prefix] = uri
        consume(uri or '')

    def start(tag, attrs):
        if len(stack) >= depth:
            raise Limit('xml-depth')
        if len(events) >= count:
            raise Limit('xml-elements')
        if not metadata and len(events) >= remaining:
            raise Limit('xml-document')
        if len(attrs) + len(declared) > attributes:
            raise Limit('xml-attributes')
        for value in attrs.values():
            consume(value)
        if not events:
            root_ns.update(declared)
        declared.clear()
        events.append((tag, attrs, stack[-1] if stack else None))
        stack.append(len(events) - 1)

    def forbid(*args):
        raise Limit('xml-dtd')

    parser = expat.ParserCreate(namespace_separator='}')
    parser.StartNamespaceDeclHandler = declare
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda _: stack.pop()
    parser.CharacterDataHandler = consume
    parser.StartDoctypeDeclHandler = forbid
    parser.ExternalEntityRefHandler = forbid
    parser.Parse(data, True)
    return events, root_ns


def relationships(path, events, parts, links, add):
    """No external target is resolved. Internal lookup is only in the bounded part map."""
    if events[0][0] != R+'Relationships':
        return
    targets = set()
    links[path] = []
    if len(events) == 1:
        add('U03', 'empty-relationships')
    for tag, attrs, parent in events:
        if tag != R+'Relationship' or parent != 0:
            continue
        uri = attrs.get('Type', '')
        kind = uri.removeprefix(LINK) if uri.startswith(LINK) else None
        kind = kind if kind in RELATIONS else None
        raw = attrs.get('Target', '')
        if attrs.get('TargetMode') == 'External' or ':' in raw or raw.startswith('//') or '\\' in raw:
            add('S04', 'external-target', kind)
            continue
        target = normpath(join(dirname(dirname(path)), raw)).lstrip('/')
        if target in targets:
            add('U04', 'reused-target', kind)
        targets.add(target)
        links[path].append((kind, target, attrs.get('Id')))
        if target not in parts:
            add('S03', 'missing-target', kind)
        if kind in UNSUPPORTED_EDGES:
            add('U05', 'unsupported-edge', kind)
        elif kind == 'chart':
            if not path.startswith('xl/drawings/_rels/'):
                add('U22', 'chart-edge', kind)
        elif kind == 'vmlDrawing' and not path.startswith('xl/worksheets/_rels/'):
            add('U04', 'vml-edge', kind)
        elif kind == 'comments' and path.startswith('xl/') and not path.startswith('xl/worksheets/_rels/'):
            add('U05', 'unsupported-edge', kind)


def manifest(events, parts, add):
    names = {part.lower() for part in parts}
    for tag, attrs, parent in events:
        if parent != 0:
            continue
        if tag == CT+'Override' and attrs.get('PartName', '')[1:].lower() not in names:
            add('U03', 'override-without-part')
        if tag == CT+'Default' and attrs.get('Extension', '').lower() == 'jpg':
            if attrs.get('ContentType') != 'image/jpeg' and any(p.endswith('.jpg') for p in names):
                add('S03', 'jpeg-type')


def word(events, ns, add):
    root, attrs, _ = events[0]
    if root in {W+'fonts', W+'numbering', W+'styles', W+'webSettings'} and IGNORABLE in attrs:
        # mce::unused_ignorable only allows unused w14 / wp14 extensions.
        allowed = {'http://schemas.microsoft.com/office/word/2010/wordml',
                   'http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing'}
        prefixes = attrs[IGNORABLE].split()
        if not prefixes or any(ns.get(p) not in allowed for p in prefixes) or any(
                name.partition('}')[0] in allowed for tag, at, _ in events for name in (tag, *at)):
            add('U09', 'aux-ignorable')
    kinds, parents = {}, {}
    for i, (tag, attrs, parent) in enumerate(events):
        if tag == W+'style':
            kinds[attrs.get(W+'styleId')] = attrs.get(W+'type')
        elif tag == W+'basedOn' and parent is not None and events[parent][0] == W+'style':
            parents[events[parent][1].get(W+'styleId')] = attrs.get(W+'val')
        elif tag == W+'pPrDefault' and (i+1 == len(events) or events[i+1][2] != i):
            add('U15', 'empty-paragraph-default')
        elif root == W+'settings' and tag == W+'displayBackgroundShape':
            add('U10', 'display-background-shape')
        elif tag == W+'abstractNum' and any(not a.startswith(W) for a in attrs):
            add('U10', 'numbering-attributes')
        elif root in {W+'document', W+'hdr', W+'ftr'} and parent is not None:
            owner = events[parent][0]
            if owner == W+'p' and tag not in {W+'pPr', W+'r'}:
                add('U14', 'paragraph-wrapper')
            elif owner == W+'r' and tag in {W+'fldChar', W+'instrText'}:
                add('U14', 'field-code')
            elif owner == W+'body' and tag not in {W+'p', W+'tbl', W+'sectPr'}:
                add('U14', 'body-block')
            elif owner == W+'sectPr' and tag == W+'type':
                add('U14', 'section-type')
            elif tag == W+'cols' and set(attrs) - {W+'space'}:
                add('U14', 'column-attributes')
        if tag == W+'pgSz' and W+'orient' in attrs:
            add('U14', 'page-orientation')
        elif tag in {W+'pgNumType', W+'titlePg', W+'background'}:
            add('U14', {W+'pgNumType': 'page-number-type', W+'titlePg': 'title-page',
                        W+'background': 'document-background'}[tag])
    if root == W+'document' and sum(tag == W+'sectPr' for tag, _, _ in events) > 1:
        add('U14', 'multiple-sections')
    # Validate the same-kind basedOn chain, without projecting style or document text.
    for style in parents:
        key, seen = style, set()
        while key is not None:
            if key in seen:
                add('S08', 'based-on-cycle')
                break
            if len(seen) >= 24:
                add('S09', 'based-on-depth')
                break
            if key not in kinds or kinds[key] != kinds[style]:
                add('U15', 'based-on-source')
                break
            seen.add(key)
            key = parents.get(key)


def hidden_notes(events):
    # Part 4 §§19.5.2.12, 19.5.2.65. Check only the shape signature.
    # Text and cell coordinates are intentionally not retained by parse().
    if events[0] != ('xml', {}, None) or len(events) == 1 or (len(events)-1) % 4:
        return False
    for i in range(1, len(events), 4):
        shape, client, row, column = events[i:i+4]
        attrs = shape[1]
        if (shape[0] != VML+'shape' or shape[2] != 0 or set(attrs) != {'id', 'style'}
                or not attrs['id'].strip() or attrs['style'] not in {'visibility:hidden', 'visibility:hidden;'}
                or client != (EXCEL+'ClientData', {'ObjectType': 'Note'}, i)
                or row != (EXCEL+'Row', {}, i+1) or column != (EXCEL+'Column', {}, i+1)):
            return False
    return True


def sheet(events, add):
    for tag, attrs, parent in events:
        if tag == X+'definedName' and attrs.get('name') not in {'_xlnm.Print_Area', '_xlnm.Print_Titles'}:
            add('U16', 'defined-name')
        elif tag == X+'numFmt' and attrs.get('formatCode') not in {'yyyy-mm-dd', 'hh:mm', '0.0%', '0%', 'General'}:
            add('U18', 'number-format')
        elif tag == X+'xf' and re.fullmatch('[0-9]{1,3}', attrs.get('numFmtId', '')):
            if 1 <= int(attrs['numFmtId']) <= 163:
                add('U18', 'builtin-number-format')
        elif tag == X+'patternFill' and attrs.get('patternType', 'none') not in {'none', 'gray125', 'solid', 'darkVertical'}:
            add('U18', 'pattern-fill')
        elif tag == X+'alignment' and set(attrs) - {'horizontal', 'vertical', 'wrapText', 'textRotation'}:
            add('U18', 'alignment-attributes')
        elif tag == X+'f' and attrs:
            add('U19', 'formula-attributes')
        elif parent == 0 and tag in {X+'conditionalFormatting', X+'autoFilter', X+'tableParts',
                                     X+'headerFooter', X+'extLst'}:
            add('U10', 'worksheet-' + tag[len(X):])


def bullet_font(attrs):
    pitch = attrs.get('pitchFamily', '0')
    charset = attrs.get('charset', '0')
    return ('typeface' in attrs and set(attrs) <= {'typeface', 'pitchFamily', 'charset'}
            and re.fullmatch('[0-9]{1,2}', pitch) and int(pitch) <= 82 and int(pitch) % 16 <= 2
            and re.fullmatch('[+-]?[0-9]{1,3}', charset) and -128 <= int(charset) <= 127)


def theme_family(events):
    # Match only the terminal extension recognized by office::extended.
    if len(events) < 4:
        return False
    guid = r'\{[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}\}'
    family, attrs, parent = events[-1]
    return (events[-3] == (A+'extLst', {}, 0)
            and events[-2] == (A+'ext', {'uri': '{05A4C25C-085E-4340-85A3-A5531E510DB2}'}, len(events)-3)
            and family == 'http://schemas.microsoft.com/office/thememl/2012/main}themeFamily'
            and parent == len(events)-2 and set(attrs) == {'name', 'id', 'vid'}
            and all(re.fullmatch(guid, attrs[key]) for key in ('id', 'vid')))


def slides(events, add):
    root = events[0][0]
    indices = set()
    children = {}
    for tag, _, parent in events:
        children.setdefault(parent, []).append(tag)
    levels = [A+'defPPr'] + [A+f'lvl{i}pPr' for i in range(1, 10)]
    # A21. Local matches remain unverified: the host checks the full subtree.
    for i, (tag, attrs, parent) in enumerate(events):
        nested = children.get(i, [])
        owner = events[parent][0] if parent is not None else None
        if tag == P+'notesStyle' and root == P+'notesMaster':
            known = parent == 0 and not attrs and nested == [key for key in levels if key in nested]
            add(None if known else 'U21', 'notes-style')
        elif tag == P+'hf' and root == P+'sldMaster':
            known = (parent == 0 and not nested and set(attrs) == {'hdr', 'ftr', 'dt', 'sldNum'}
                     and set(attrs.values()) <= {'0', 'false'})
            add(None if known else 'U21', 'master-header-footer')
        elif tag == P+'bgPr':
            known = root == P+'sld' and owner == P+'bg' and not attrs and nested == [A+'solidFill']
            add(None if known else 'U21', 'slide-background')
        elif tag == A+'buFont' and set(attrs) - {'typeface'}:
            known = root == P+'sldMaster' and owner in levels and not nested and bullet_font(attrs)
            add(None if known else 'U21', 'bullet-font-attributes')
        elif tag == P+'cNvSpPr' and attrs:
            known = (root == P+'sld' and owner == P+'nvSpPr' and not nested
                     and set(attrs) == {'txBox'} and attrs['txBox'] in {'1', 'true'})
            add(None if known else 'U21', 'shape-properties')
        elif tag in {P+'grpSp', P+'graphicFrame', P+'cxnSp'} and parent is not None and events[parent][0] == P+'spTree':
            add('U21', 'shape-tree-child')
        elif tag == P+'ph':
            # deck::Sheet::parse / resolve, including the default index 0.
            if root == P+'sld' and attrs.get('type', 'obj') not in {'title', 'ctrTitle', 'subTitle'}:
                add('U21', 'placeholder-role')
            if attrs.get('orient') == 'vert':
                add('U21', 'vertical-placeholder')
            idx = attrs.get('idx', '0')
            if idx in indices:
                add('U21', 'placeholder-index')
            indices.add(idx)


def scan(parts):
    """Return bounded, deduplicated observations in package order, never XML values."""
    findings = Counter()
    links, labels, roots = {}, {}, {}
    master_lists, legacy = {}, {}
    remaining = 32768
    for ordinal, (path, raw) in enumerate(parts.items(), 1):
        part = labels[path] = label(path, ordinal)

        def add(a0, rule, relation=None):
            findings[a0, rule, part, relation] += 1

        if not path.endswith(('.xml', '.rels', '.vml')):
            continue
        try:
            events, ns = parse(path, raw, remaining)
        except Limit as exc:
            add('S06', str(exc))
            continue
        except expat.ExpatError:
            add('K03', 'xml-syntax')
            continue
        root = events[0][0]
        if path == MANIFEST:
            manifest(events, parts, add)
        elif path.endswith('.rels'):
            relationships(path, events, parts, links, add)
        else:
            remaining -= len(events)
            roots[path] = root
            if path.endswith('.vml'):
                if dirname(path) == 'xl/drawings' and hidden_notes(events):
                    add(None, 'hidden-note-unverified')
                else:
                    add('U02', 'vml-part')
            elif root.startswith(W):
                word(events, ns, add)
            elif root.startswith(X):
                sheet(events, add)
                if root == X+'worksheet':
                    legacy[path] = [attrs.get(RID) for tag, attrs, owner in events
                                    if tag == X+'legacyDrawing' and owner == 0]
            elif root in {P+'presentation', P+'sld', P+'sldMaster', P+'sldLayout', P+'notesMaster'}:
                slides(events, add)
                if root == P+'presentation':
                    lists = {i for i, (tag, _, owner) in enumerate(events)
                             if tag == P+'notesMasterIdLst' and owner == 0}
                    refs = [a.get(RID) if t == P+'notesMasterId' else None
                            for t, a, parent in events if parent in lists]
                    master_lists[path] = (len(lists), refs)
            elif root == XDR+'wsDr':
                for tag, _, parent in events:
                    if parent == 0 and tag in {XDR+'oneCellAnchor', XDR+'twoCellAnchor'}:
                        if tag == XDR+'oneCellAnchor':
                            add('U17', 'drawing-anchor')
                        else:
                            add(None, 'two-cell-anchor-unverified')
            elif root == C+'chartSpace':
                for tag, attrs, parent in events:
                    if (path.startswith('xl/') and parent is not None and events[parent][0] == C+'plotArea'
                            and tag.startswith(C) and tag.endswith('Chart')
                            and tag not in {C+'barChart', C+'lineChart', C+'doughnutChart', C+'scatterChart'}):
                        add('U22', 'chart-kind')
                    if tag in {C+'axId', C+'crossAx'} and 'val' in attrs:
                        raw = attrs['val'].strip()
                        if re.fullmatch('[+-]?[0-9]+', raw):
                            digits = raw.lstrip('+-').lstrip('0')
                            if (digits and raw.startswith('-')) or len(digits) > 10 or (
                                    len(digits) == 10 and digits > '4294967295'):
                                add('K09', 'axis-out-of-range')
            elif root == A+'theme':
                matrix = set()
                for index, (tag, attrs, parent) in enumerate(events):
                    if tag == A+'fmtScheme' or parent in matrix:
                        matrix.add(index)
                    if tag == A+'lumMod' and events[parent][0] == A+'schemeClr':
                        known = (path.startswith('ppt/theme/') and parent in matrix
                                 and set(attrs) == {'val'} and re.fullmatch('[0-9]{1,9}', attrs['val']))
                        add(None if known else 'U11', 'theme-luminance')
            if root in {X+'worksheet', A+'theme'}:
                extensions = [i for i, (tag, _, _) in enumerate(events)
                              if tag.startswith('http://schemas.microsoft.com/')]
                if extensions:
                    known = (root == A+'theme' and path.startswith('ppt/theme/')
                             and extensions == [len(events)-1] and theme_family(events))
                    add(None if known else 'U07', 'extension-namespace')

    def related(path):
        folder, _, name = path.rpartition('/')
        key = join(folder, '_rels', name + '.rels')
        # A discarded relationship part cannot establish the absence of a role.
        return links.get(key) if key in parts else []

    # A17-1, A18-1. Role pairing and explicit references are necessary,
    # not sufficient. Never infer a product result from a static match.
    for path, ids in legacy.items():
        edges = related(path)
        if edges is None:
            continue
        vml = [rid for kind, _, rid in edges if kind == 'vmlDrawing']
        comments = sum(kind == 'comments' for kind, _, _ in edges)
        if (ids or vml or comments) and not (comments == len(vml) == 1 and ids == vml and vml[0]):
            findings['U04', 'note-pair', labels[path], 'vmlDrawing'] += 1
    for path, (lists, ids) in master_lists.items():
        edges = related(path)
        if edges is None:
            continue
        masters = [rid for kind, _, rid in edges if kind == 'notesMaster']
        if lists or masters:
            if lists == len(masters) == 1 and ids == masters and masters[0]:
                findings[None, 'notes-master-unverified', labels[path], 'notesMaster'] += 1
            else:
                findings['U20', 'notes-master-list', labels[path], 'notesMaster'] += 1
    for owner, edges in links.items():
        folder, _, leaf = owner.rpartition('/')
        source = join(dirname(folder), leaf[:-5])
        for kind, dest, _ in edges:
            if kind in {'notesSlide', 'notesMaster'}:
                owners = {P+'sld'} if kind == 'notesSlide' else {P+'presentation', P+'notes'}
                if ((source in roots and roots[source] not in owners)
                        or (dest in roots and roots[dest] != P+('notes' if kind == 'notesSlide' else kind))):
                    findings['U05', 'unsupported-edge', labels[owner], kind] += 1
                else:
                    findings[None, 'notes-edge-unverified', labels[owner], kind] += 1
            elif kind == 'drawing' and dest in parts:
                children = related(dest)
                if children is None:
                    continue
                roles = {k for k, _, _ in children}
                if 'chart' in roles and owner.startswith('xl/worksheets/_rels/'):
                    findings[None, 'chart-unverified', labels[dest], 'chart'] += 1
                elif 'image' not in roles:
                    findings['U05', 'drawing-without-picture', labels[dest], 'drawing'] += 1
    return [dict(a0=a0, rule=rule, part=part, relationship=rel, count=n)
            for (a0, rule, part, rel), n in findings.items()]
