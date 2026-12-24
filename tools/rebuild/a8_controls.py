"""Host-only counterfactuals for the byte-pinned A7 corpus, never document repair.

Literal XML edits below rely on the fixed serializer of these exact packages.
Never write modified packages, resolve external targets, or retain document text.
"""
import posixpath
import re

CT = '[Content_Types].xml'
DOC = 'word/document.xml'
BOOK = 'xl/workbook.xml'
SHEET = 'xl/worksheets/sheet1.xml'
THEME = 'ppt/theme/theme1.xml'


def trim(parts):
    for path in list(parts):
        if path.endswith('.rels') and b'<Relationship ' not in parts[path]:
            del parts[path]

    def present(m):
        return m[0] if m[1].decode() in parts else b''
    parts[CT] = re.sub(rb'<Override [^>]*PartName="/([^"]+)"[^>]*/>', present, parts[CT])


def drop(parts, *roles):
    # Operate on prevalidated, fixed internal edges only. No recursion into embeds.
    remove = set()
    for name in parts:
        if not name.endswith('.rels'):
            continue
        base = posixpath.dirname(posixpath.dirname(name))

        def edge(m):
            kind = re.search(rb' Type="([^"]+)"', m[0])[1].rsplit(b'/', 1)[-1].decode()
            if kind not in roles:
                return m[0]
            target = re.search(rb' Target="([^"]+)"', m[0])[1].decode()
            if b'TargetMode=' in m[0] or ':' in target or target.startswith('//'):
                raise ValueError
            remove.add(posixpath.normpath(posixpath.join(base, target)).lstrip('/'))
            return b''

        parts[name] = re.sub(rb'<Relationship [^>]+/>', edge, parts[name])
    for name in remove:
        parts.pop(name, None)
        folder, leaf = posixpath.split(name)
        parts.pop(posixpath.join(folder, '_rels', leaf + '.rels'), None)
    trim(parts)


def replay(kind, source, observe, theme):
    parts = source.copy()
    runs = []

    def step(change, path=None, code=None):
        if runs and runs[-1]['reason'].endswith(('.limit', '.forbidden')):
            raise ValueError
        row = observe(parts)
        ordinal = row['part']
        if (ordinal and path and list(parts)[ordinal - 1] == path and not row['a0']
                and (row['reason'] == 'Xml.limit' if code == 'S06' else
                     row['reason'] in {'Mce.unsupported', 'Structure.unsupported', 'Xsd.unsupported'})):
            row.update(part_name=path, a0=code)
        runs.append(dict(change=change, **row))
        return runs[-1]

    if kind == 'DOCX':
        trim(parts)
        step('empty-rels')
        drop(parts, 'custom-properties')
        step('custom-properties')
        drop(parts, 'footnotes')
        step('footnotes')
        drop(parts, 'endnotes')
        step('endnotes', 'word/fontTable.xml', 'U09')
        for path in parts:
            if path.startswith('word/') and path.endswith('.xml'):
                parts[path] = re.sub(rb' mc:Ignorable="[^"]*"', b'', parts[path])
        step('ignorable-declarations', 'word/numbering.xml', 'U10')
        drop(parts, 'numbering')
        step('numbering', 'word/settings.xml', 'U10')
        path = 'word/settings.xml'
        parts[path] = re.sub(rb'(<w:settings [^>]+>).*', rb'\1</w:settings>', parts[path], flags=re.S)
        step('settings-children', 'word/theme/theme1.xml', 'U11')
        parts['word/theme/theme1.xml'] = theme
        step('known-theme', DOC, 'U14')
        for change, pattern in [
            ('page-flags', rb'<w:(?:background|type|pgNumType|titlePg)(?: [^>]*)?/>'),
            ('page-orientation', rb' w:orient="[^"]+"'),
            ('column-settings', rb'<w:cols(?: [^>]*)?/>'),
        ]:
            parts[DOC], count = re.subn(pattern, b'', parts[DOC])
            if count:
                step(change, DOC, 'U14')
        path = 'word/styles.xml'
        if b'<w:pPrDefault/>' in parts[path]:
            parts[path] = parts[path].replace(b'<w:pPrDefault/>', b'<w:pPrDefault><w:pPr/></w:pPrDefault>')
            step('explicit-paragraph-default', path, 'U15')
            # These three changes isolate separate conditions. Never project the
            # rewritten styles or use these documents to measure acceptance.
            parts[path], changed = re.subn(
                rb' (w:theme(?:Color|Fill))="(?!accent[1-6]"|background1"|text[12]")[^"]*"',
                rb' \1="accent1"', parts[path])
            if changed != 1:
                raise ValueError
            step('theme-vocabulary', path, 'U15')
            parts[path], removed = re.subn(rb'<w:vertAlign [^>]*/>', b'', parts[path])
            if removed != 2:
                raise ValueError
            step('vertical-alignment')
            # §17.7.4.3: only missing parents, never valid or cyclic references.
            keys = set(re.findall(rb' w:styleId="([^"]+)"', parts[path]))
            missing = 0

            def omit_missing(m):
                nonlocal missing
                if m[1] in keys:
                    return m[0]
                missing += 1
                return b''

            parts[path] = re.sub(rb'<w:basedOn w:val="([^"]+)"/>', omit_missing, parts[path])
            row = step('unresolved-parents')
            row['removed'] = missing
            if row['part'] and list(parts)[row['part'] - 1] == DOC:
                row['part_name'] = DOC
    elif kind == 'PPTX':
        trim(parts)
        # A21. Keep the same replay chain when the trimmed deck reaches list order.
        master_notes = 'ppt/notesMasters/notesMaster1.xml'
        row = step('unused-overrides', master_notes, 'U21')
        if row['reason'] == 'Structure.unsupported' and (
                row['part_name'] == master_notes or
                (row['part_name'] == 'ppt/presentation.xml' and row.get('element') == 'p:notesMasterIdLst')):
            drop(parts, 'notesMaster', 'notesSlide')
            step('notes', THEME, 'U07')
            parts[THEME] = re.sub(rb'<a:extLst>.*?</a:extLst>', b'', parts[THEME], flags=re.S)
            step('theme-extensions', THEME, 'U11')
            parts[THEME] = theme
            key = 'ppt/presentation.xml'
            step('known-theme', key, 'U20')
            parts[key] = re.sub(rb'<p:notesMasterIdLst>.*?</p:notesMasterIdLst>', b'', parts[key], flags=re.S)
            master = 'ppt/slideMasters/slideMaster1.xml'
            step('notes-master-reference', master, 'U21')
            parts[master] = re.sub(rb'<p:hf[^>]*/>', b'', parts[master])
            step('header-footer', master, 'U21')
            parts[master] = re.sub(rb'<a:buFont [^>]*/>', b'', parts[master])
            slide = 'ppt/slides/slide1.xml'
            step('bullet-font', slide, 'U21')
            parts[slide] = re.sub(rb'<p:bg>.*?</p:bg>', b'', parts[slide], flags=re.S)
            step('slide-background', slide, 'U21')
    elif kind == 'XLSX':
        if any(path.endswith('.vml') for path in parts):
            drop(parts, 'vmlDrawing')
            row = step('vml')
            # A17-2. Removing only VML leaves the comments edge unpaired.
            if row['reason'] != 'Opc.invalid':
                return runs
        drop(parts, 'drawing', 'chart')
        if step('chart-drawing', SHEET, 'U07')['reason'] == 'Opc.invalid':
            drop(parts, 'comments')
            step('comments', SHEET, 'U07')
        parts[SHEET] = re.sub(rb'<(?:drawing|legacyDrawing) [^>]+/>', b'', parts[SHEET])
        parts[SHEET] = re.sub(rb'<extLst>.*?</extLst>', b'', parts[SHEET], flags=re.S)
        row = step('sheet-extensions', 'xl/worksheets/sheet2.xml', 'S06')
        # A17-3 §18.2.5. Keep the independent removal after names become readable.
        if (row['rule'] in ('defined-name', 'number-format') or row['reason']=='strict') and b'<definedNames>' in parts[BOOK]:
            original_book = parts[BOOK]
            parts[BOOK] = re.sub(rb'<definedNames>.*?</definedNames>', b'', parts[BOOK], flags=re.S)
            row = step('defined-names')
            if row['rule'] == 'number-format' or runs[-2]['reason']=='strict':
                # A24: restore names so their absence cannot mask the format test.
                if runs[-2]['reason']=='strict':
                    parts[BOOK] = original_book
                styles = 'xl/styles.xml'
                parts[styles] = re.sub(rb' formatCode="[^"]+"', b' formatCode="General"', parts[styles])
                step('number-formats', styles, 'U18')
    return runs
