"""Join the current rebuild's measured results. Passing the tests does not release A19."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from audit_stops import PINS, inputs, pinned
from diagnose import scan
from load_summary import ROOT, OFFICE, summarize

TARGET = ROOT/'target'
RESULT = TARGET/'a19'/'result.json'
# A21 approved original. A16 and a21.py check both rules and their warnings.
A21_DECK = '6cb576b86c98b94f9c57b25c3fd0ba929de45f55feef3dcddfb4d7c73d0dbc72'
A28_DECK = '6875b1047d670902470878404008fe2f22925376610e9ce358d34597a486b0d1'
A28_WARNINGS = ['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0', 'P-BAR-AXIS-01/1.0',
                'P-DUP-PPR-01/1.0', 'P-BULLET-SIZE-01/1.0', 'P-CHEVRON-INSET-01/1.0']
WORD = ('early/plan.docx', 'Strict/w/implicit', 'Transitional/w/implicit')
CHARTS = ('combo', 'doughnut', 'scatter', 'line')
ANGLES = ('None','0','5400000','-5400000','10800000','2700000')


def require(ok, message):
    if not ok:
        raise ValueError('A19: '+message)


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def loading(rows):
    modes = ('strict','compatible')
    expected = {(h,m) for h in PINS for m in modes}
    require(len(rows)==24 and {(r['sha256'],r['mode']) for r in rows}==expected, 'originals')
    hits = {m:set() for m in modes}
    stops = {}
    for r in rows:
        h, mode = r['sha256'], r['mode']
        if r['stage']=='Read':
            require(not h.startswith(('8042790f','af4dfc3a')), 'unreviewed media read')
            if h in (A21_DECK, A28_DECK):
                require(mode == 'compatible' and r['reason'] == 'compatible'
                        and r.get('rule') == 'P-MASTER-OVERRIDE-01/1.0'
                        and r.get('a0') is None, 'unreviewed deck recovery')
                if h == A28_DECK:
                    strict = next(x for x in rows if x['sha256']==h and x['mode']=='strict')
                    require((strict['stage'], strict['reason'], strict.get('a0'), strict.get('rule')) ==
                            ('Opc', 'Opc.invalid', 'U03', 'override-without-part'), 'A28 strict refusal')
                    # A13 records the primary rule only. Check the complete chain on
                    # the hash-pinned original. Read success does not imply placement.
                    audit = scan(pinned(inputs())[h], True)
                    require(audit['load']=='compatible' and audit['primary'] is None
                            and not audit['fatal'] and not audit['truncated']
                            and audit['warnings']==A28_WARNINGS, 'A28 recovery warnings')
            else:
                require(r['reason']=='strict', 'unreviewed recovery')
            hits[mode].add(h)
            continue
        code = r.get('a0') or ''
        category = ('invalid' if code=='U03' or code.startswith('K') else
                    'safety' if code.startswith('S') else 'unsupported' if code.startswith('U') else 'unknown')
        if h.startswith(('8042790f','af4dfc3a')) and r['reason'] == 'Structure.limit':
            category = 'safety'  # Direct limit, no inferred A0 ID.
        stops.setdefault(h,{})[mode] = dict(category=category,code=code,reason=r['reason'])
    prior = {h for h, (_, reason) in PINS.items() if reason == 'strict'}
    require(all(prior <= seen for seen in hits.values()), 'prior read regression')
    opened = set.union(*hits.values())
    extra = sorted(opened - prior)
    return dict(unique=len(opened), modes={k:sorted(v) for k,v in hits.items()}, stops=stops,
                new=extra, status='hold-new-screen' if extra else 'hold-review')


def reproduce():
    # Isolate the sheet extension using the smallest existing A17-2 line control.
    sys.path.insert(0, str(ROOT/'tests/rebuild'))
    try:
        from a17_2 import parts, zip_parts, invoke, SHEET
    finally:
        sys.path.pop(0)
    ext = ('<extLst><ext uri="{B025F937-C7B1-47D3-B67F-A62EFF666E3E}">'
           '<x14:id xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
           '{00000000-0000-0000-0000-000000000001}</x14:id></ext></extLst>')
    rule = ('<conditionalFormatting sqref="A1"><cfRule type="dataBar" priority="1">'
            '<dataBar><cfvo type="min"/><cfvo type="max"/><color rgb="FF112233"/></dataBar>'
            '{}</cfRule></conditionalFormatting>')
    rows = []
    for node, fragment in [('x14:id',rule.format(ext)), ('conditionalFormatting',rule.format('')), (None,'')]:
        package = parts('line')
        xml = package[SHEET].replace('<drawing',fragment+'<drawing')
        package[SHEET] = xml
        data = zip_parts(package)
        byte = xml.encode().index(('<'+node).encode()) if node else None
        for compatible in (False, True):
            summary, = summarize([data],compatible)['documents']
            actual = invoke(OFFICE,data,'--compatible' if compatible else None)
            if node == 'x14:id':
                # A20: an orphan extension ID is invalid; never discard it.
                require(summary['reason']=='Structure.invalid' and
                        actual==dict(status='invalid',stage='Structure',part=list(package).index(SHEET)+1,
                                     byte=byte) and summary.get('a0') is None, 'orphan extension')
            else:
                require(summary['reason']=='strict' and len(actual['pages'])==1, 'standard control')
                cell, chart = actual['pages'][0]['items']
                require(cell['text']=='7' and chart['chart'][0]=='line', 'cell and chart')
                expected = ['bar',0.9,'112233',True,False] if node else None
                require(cell.get('conditional')==expected, 'standard data bar')
        rows.append(dict(node=node,byte=byte,sha256=summary['sha256'],reason=summary['reason']))
    return rows


def metrics(count, elements):
    require(len(elements)==count and count>0, 'missing elements')
    for key in 'DSVQ':
        require(all(row[key] is True for row in elements), 'unverified '+key)
    return dict(N=count,D=count,S=count,V=count,Q=count,E=100,F=100)


def folders():
    return {k:set((TARGET/k).glob('screens-*')) for k in ('a17-2','a184','a23','a24')}


def pair(elements, ids):
    require([r.get('id') for r in elements]==ids, 'screen element identities')
    metrics(2,elements)
    return elements


def screens(before, build):
    current = folders()
    evidence = {}
    def fresh(name, keys):
        paths = current[name]-before[name]
        require(len(paths)==1, 'stale or ambiguous screens')
        folder, = paths
        report = read(folder/'report.json')
        require(report['wasm']==build and set(report['screens'])==keys, 'screen identity')
        evidence[name] = str(folder.relative_to(ROOT))
        return folder,report

    word = read(TARGET/'rc3/screen.json')
    require(word['wasm']==build, 'Word build')
    items = []
    for key in WORD:
        doc = word['documents'][key]
        require(len(doc['elements'])==2 and {r['id'] for r in doc['elements']}=={'row1/cell1','row1/cell2'}, 'Word cells')
        items.extend(doc['elements'])

    # The producers emit a report only after all structural and pixel assertions pass.
    x,excel = fresh('a17-2', {c+s for c in CHARTS for s in ('','-changed')})
    p,ppt = fresh('a184',set(ANGLES))
    def verify_image(path,digest):
        require(sha256(path.read_bytes()).hexdigest()==digest, 'image mismatch')
    cells, shapes = [], []
    for key,row in excel['screens'].items():
        verify_image(x/(key+'.png'),row['png'])
        verify_image(x/(key+'-reference.png'),row['reference'])
        require(len(row['dom'])==2 and row['dom'][0]['text']=='7' and row['dom'][1]['groups'],
                'empty chart or missing cell')
        cells.extend(pair(row['elements'],['A1','chart']))
    for key,row in ppt['screens'].items():
        for suffix in ('.png','-ref.png'):
            verify_image(p/(key+suffix),ppt['images'][key+suffix])
        require(0<=row['drift']<=1, 'mark drift')
        require(len(row['boxes'])==2 and row['boxes'][1]==[120,30,80,40], 'neighbour')
        shapes.extend(pair(row['elements'],['F','B']))
    book, workbook = fresh('a24', {'1','2'})
    require(workbook['input']=='31dd0f6cb4c952828d82b64c52dcadb0a9a111ab2a0b3fb9b37d0f6021b82fa0'
            and workbook['reference'] is None, 'workbook provenance')
    for n, counts in enumerate(([112,34,2,69], [4,1,0,0]),1):
        sheet=workbook['screens'][str(n)]
        require(sheet['counts']==counts, 'workbook elements')
        verify_image(book/f'sheet{n}.png',sheet['png'])
    # Additional A21 original. Synthetic visibility never substitutes for Office.
    deck, extra = fresh('a23',{f'{v}-{n}' for v in ('initial','repeat') for n in range(1,5)})
    require(extra['input']==A21_DECK and extra['strict']=='package:invalid'
            and extra['reference'] is None
            and extra['mobilePDF']=='c268c6d9e832894bedd750641d800a08f7a4bd78768d851e9bc6296105266b43',
            'original provenance')
    verify_image(deck/'notice.png',extra['notice'])
    for n,count in enumerate((5,17,17,25),1):
        initial = extra['screens'][f'initial-{n}']
        repeat = extra['screens'][f'repeat-{n}']
        require(initial['mobile']==repeat['mobile'] and
                [m['id'] for m in initial['mobile']]==list(range(2,count+2)) and
                all(('centerDrift' in m) != ('edgeDrift' in m) for m in initial['mobile']),
                'mobile export comparison')
        require(len(initial['items'])==count and len(initial['pixelCounts'])==count
                and min(initial['pixelCounts'])>0 and initial['items']==repeat['items']
                and initial['png']==repeat['png'], 'deck visibility')
        for v in ('initial','repeat'):
            verify_image(deck/f'{v}-{n}.png',initial['png'])
    return dict(word=metrics(6,items),excel=metrics(16,cells),pptx=metrics(12,shapes)),evidence


def media_safety(prefix, original, subsets):
    # A28-24/25. A16 checks every subset; removing all dangling declarations
    # must still expose the original strict OPC refusal before any media read.
    web = prefix == '8042790f'
    count, part = (8, 33) if web else (4, 29)
    require([r['mask'] for r in subsets] == list(range(count)), 'media subsets')
    for row in [original, *subsets]:
        require((row.get('compatible'), row.get('compatible_part')) ==
                ('Structure.limit', part), 'media budget')
    def strict(row):
        return tuple(row.get(k) for k in ('reason','part','a0','rule','relationship'))
    require(all(strict(r) == ('Opc.invalid', 1, 'U03', 'override-without-part', None)
                for r in [original, *subsets[:-1]]), 'strict master refusal')
    require(strict(subsets[-1]) == (('Opc.forbidden', 26, 'S04', 'external-target', 'hyperlink')
                                   if web else ('Opc.invalid', None, None, None, None)),
            'strict media refusal')


def safety(current):
    opc = current['opc']
    from measure_stops import MASTER_STOPS
    require(opc['master_rule'] == 'P-MASTER-OVERRIDE-01/1.0' and not opc['modes_equal'], 'OPC modes')
    require(set(opc['diagnostics']) == {h for h in PINS if PINS[h][0] == 'PPTX'}, 'PPTX identities')
    for digest, evidence in opc['diagnostics'].items():
        expected = MASTER_STOPS[digest[:8]][0]
        original = evidence['original']
        require(original['a0'] == 'U03' and original['compatible'] == expected, 'master declaration')
        subsets = evidence['subsets'] or []
        if digest.startswith(('8042790f','af4dfc3a')):
            media_safety(digest[:8], original, subsets)
            continue
        if digest == A21_DECK:
            require([r['mask'] for r in subsets] == list(range(8)), 'A21 subsets')
        for row in subsets:
            if digest == A21_DECK and row['mask'] == 7:
                # All three dangling declarations removed. Only list order is repaired.
                require(row['reason'] == 'Structure.unsupported' and row['part'] == 7
                        and row.get('a0') is None and row['compatible'] == 'compatible',
                        'A21 order only')
            elif row.get('a0') == 'U03':
                require(row['compatible'] == expected, 'master subset')
            else:
                require(row['reason'] == expected and 'compatible' not in row, 'unmodified modes')
    for fmt in ('xlsx','pptx'):
        for key in ('missing-target','duplicate','wrong-type'):
            require(opc[fmt][key]['reason']=='Opc.invalid', 'OPC refusal')
        require(opc[fmt]['external']['a0']=='S04', 'external')
    for h,code in [('28e617cd','S06'),('7cf89562','S04'),('82420251','S04')]:
        rows = [r for r in current['originals'] if r['sha256'].startswith(h)]
        require(len(rows)==2 and all(r['a0']==code for r in rows),code)
    native = read(TARGET/'rich/native.json')['documents']
    for name,h in [('sample','33455845'),('variant','fc790178')]:
        r = native['quarter/'+name+'.pptx']
        require(r['sha256'].startswith(h) and r['status']=='invalid'
                and r['part']=='ppt/charts/chart1.xml' and r['byte']==2140, 'RC0 axId')


def score(report):
    rows = report['observations']
    require(len(rows)==len({r['id'] for r in rows})==70,'observation set')
    return {path+'/'+axis:dict(Counter(r['result'] for r in rows if (r['path'],r['axis'])==(path,axis)))
            for path,axis in sorted({(r['path'],r['axis']) for r in rows})}


def compare_rules(reference,current):
    def passed(report):
        return {(r['path'],r['axis'],r['rule']) for r in report['observations'] if r['result']=='pass'}
    old, new = passed(reference), passed(current)
    require(old-new <= {('excel-book','office','sheet-name')}, 'lost agreement')
    for path in ('excel-simple','excel-book'):
        require(sum(k[:2]==(path,'iso') for k in new)==9,'Excel ISO')
        require({k[2] for k in new if k[:2]==(path,'office')} >=
                {'cell-address','column-width','cell-value'}, 'Office admission')
    require(sum(k[:2]==('excel-simple','office') for k in new-old)>=2,'Excel gains')
    require(sum(k[:2]==('pptx','iso') for k in new)==10, 'PowerPoint ISO')
    require(len({k[2] for k in new if k[:2]==('pptx','office')}-{'reservedIdx'})==9,
            'PowerPoint Office')
    return dict(gained=sorted(new-old),lost=sorted(old-new))


def product(rows, loading_status):
    """Prioritize measured gaps. This is neither a weighted score nor release approval."""
    from measure_office import bindings, key
    expected = set(bindings())
    axes = {}
    for r in rows:
        identity = '/'.join(key(r))
        require(identity in expected and r['id'] == identity and r['result'] in ('pass','gap'),
                'invalid product observation')
        expected.remove(identity)
    require(not expected, 'missing product observation')
    for axis in ('office', 'iso'):
        items = [r for r in rows if r['axis'] == axis]
        require(len(items) == 35, 'axis denominator')
        gaps = sorted(r['id'] for r in items if r['result'] == 'gap')
        axes[axis] = dict(passed=len(items)-len(gaps), total=len(items), gaps=gaps)
    return dict(priority='office' if axes['office']['gaps'] else loading_status,
                loading=loading_status, axes=axes)


def finish(before,build):
    from measure_office import validate
    current = read(TARGET/'measure-office/current.json')
    reference = read(TARGET/'measure-office/reference.json')
    safety(current)
    validate(reference)
    validate(current, current=True)
    load = loading(current['originals'])
    display,folders_used = screens(before,build)
    result = dict(status=load['status'], loading=load, reference=score(reference), current=score(current),
                  changes=compare_rules(reference,current),
                  diagnostics=dict(Counter(r['path'] for r in current['diagnostics'] if r['result']=='pass')),
                  display=display, wasm=build, screens=folders_used, reproduction=reproduce())
    require(result['diagnostics']=={'excel-book':9,'excel-simple':9},'Office diagnostics')
    result['product'] = product(current['observations'], load['status'])
    RESULT.parent.mkdir(exist_ok=True)
    RESULT.write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    policy = result['product']
    print('H18 priority', policy['priority'], *(f"{k} {v['passed']}/{v['total']}"
          for k,v in policy['axes'].items()))
    print('A19',result['status'],load['unique'],'/12',display)
