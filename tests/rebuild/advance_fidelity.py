"""Score only the 34 frozen occurrences. The independent reference never reads render output."""
import json
import os
from pathlib import Path
import re
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
E = ROOT/'tests/fixtures/advance'
T = ROOT/'target/advance'
KINDS = dict(paragraph='word', cell='excel', shape='pptx')


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(value, label):
    if not value:
        raise AssertionError(label)


def near(a,b,tolerance=1):
    return len(a)==len(b) and all(abs(x-y)<=tolerance for x,y in zip(a,b))


def rgb(color):
    return tuple(bytes.fromhex(color))


def shadow_ok(r, row):
    v = r['shadow']
    spec = [v['dx'],v['dy'],v['blurRadius']]
    wire = row['wire'].get('shadow')
    css = row['filter']
    numbers = [float(x) for x in re.findall(r'-?[0-9.]+',css)]
    return (wire is not None and near(wire[:3],spec,.01) and wire[3]==v['color']
            and abs(wire[4]-v['opacity'])<=.01 and css.startswith('drop-shadow(rgba(')
            and near(numbers,[*rgb(v['color']),v['opacity'],*spec[:2],spec[2]/2],.01))


def assess(uid, r, row, evidence, position, exposure):
    """D is checked against a second screen run, S and V against the source."""
    kind = KINDS[r['kind']]
    lines, box = row['lines'], row['box']
    text = [l['text'] for l in lines]
    match = (row['order']==position==evidence['order'] and evidence['id']==uid
             and evidence['kind']==r['kind'] and evidence['D'] is True
             and row['wire']['text']==r['text'] and ''.join(text)==r['text'].replace('\n','')
             and near(box,evidence['box'],.05))
    require(match,(uid,'missing display proof or order mismatch'))
    s,v = [],[]
    if row['fill']!=('rgb'+str(rgb(r['fill'])) if r['fill'] else 'none'):
        v.append('塗り')
    if kind=='word':
        x,y,w,h = r['content']
        x += r['firstLine']
        w -= r['firstLine']
        # One logical paragraph may contain soft lines. The first line alone
        # carries firstLine. Later lines use the complete content interval.
        interval = r['content'][::2] if len(lines)>1 else [x,w]
        if not near([box[0],box[2]],interval) or not (y-1<=box[1] and box[1]+box[3]<=y+h+1):
            s.append('本文領域・字下げ')
        left=right=0
    else:
        x,y,w,h = r['rect']
        if not near(box,r['rect']):
            s.append('矩形')
        if kind=='excel':
            left=right=4
            top=bottom=0
            if (row['row'],row['col'])!=(r['row'],r['col']):
                s.append('番地')
            if len(lines)!=(2 if r['wrap'] else 1):
                s.append('折り返し行数')
        else:
            left,top,right,bottom = r['insets']
            if r['text'] and (not near(row['wire'].get('insets',[]),r['insets'])
                    or row['wire'].get('anchor')!={'ctr':1,'t':0,'b':2}[r['anchor']]):
                v.append('内余白・垂直基準')
            if not shadow_ok(r,row):
                v.append('外影')
            elif exposure is None or (int(uid.split('shape')[1])>=4 and exposure<=0):
                v.append('影の画素差未確認')
    if kind=='word':
        # The reference has no explicit line breaks inside these 16 paragraphs.
        # Keep the old one-line records scoreable, but never count extra lines
        # as satisfying an authored break, or accept arbitrary fragmentation.
        expected = 2 if uid in ('1/body/p5','1/body/p7','1/body/p9') else 1
        if r['explicitLines']!=[''.join(text)] or not all(text):
            s.append('明示改行')
        if len(text)!=expected:
            s.append('折り返し行数')
    elif kind!='excel' and text!=r['explicitLines']:
        s.append('改行')
    if not r['text']:
        require(not lines and evidence.get('visiblePixels',0)>0,(uid,'unpainted shape'))
    else:
        require(bool(lines) and evidence['graphemes']>0 and evidence['minContrast']>0,uid)
        axis = {'left':('start',x+left),'center':('middle',x+(w+left-right)/2),
                'right':('end',x+w-right)}[r['align']]
        for i,l in enumerate(lines):
            if i and kind=='word':
                start,_,width,_ = r['content']
                axis = {'left':('start',start),'center':('middle',start+width/2),
                        'right':('end',start+width)}[r['align']]
            if l['anchor']!=axis[0] or abs(l['xy'][0]-axis[1])>1:
                v.append('横位置')
            if kind!='word':
                align = r['vertical'] if kind=='excel' else r['anchor']
                factor = {'ctr':.5,'center':.5,'t':0,'b':1}[align]
                height = r['px']*1.25
                center = y+top+(h-top-bottom-len(lines)*height)*factor+(i+.5)*height
                if abs(l['box'][1]+l['box'][3]/2-center)>1:
                    v.append('縦位置')
            if abs(l['px']-r['px'])>.01 or l['bold']!=r['bold'] or l['ink']!='rgb'+str(rgb(r['ink'])):
                v.append('書式')
            if l['compressed']:
                v.append('横圧縮')
    return dict(id=uid,kind=kind,position=position,page=r['page'],D=match,S=not s,V=not v,
                Q=not (s or v),structure=sorted(set(s)),visual=sorted(set(v)),lines=len(lines),
                yScale=[l['scale'][1] for l in lines],shadowPixels=exposure)


def totals(rows):
    fields = {k:sum(row[k] for row in rows) for k in 'DSVQ'}
    return dict(N=len(rows),**fields,F=100*fields['Q']/fields['D'] if fields['D'] else None)


def measure(old, previous=False):
    # Retain the original pre-advance baseline and rescore the immediate
    # pre-wordflow build under the exact same line-count rule as today's.
    require(not (old and previous),'ambiguous baseline')
    artifacts = E/'controls' if previous else T
    source = E/'before' if old else artifacts/'current'
    o = read(source/'observations.json')
    rich = ROOT/'tests/fixtures/rich/initial' if old else (E/'initial' if previous else ROOT/'target/rich')
    ui = read(rich/'screen.json')
    require(ui['browser']==o['browser'] and ui['platformFont']==o['font'],'browser or font mismatch')
    require(ui['wasm']==o['assets']['wasm.wasm'],'two different builds')
    corpus = {d['id']:d for d in read(ROOT/'tests/fixtures/rc0/truth.json')}
    refs = read(E/'reference.json')['documents']
    rows = []
    shadows = None if old else read(artifacts/'slides.json')
    for key,doc in refs.items():
        record = ui['documents'][key]
        require(record['sha256']==doc['sha256']==corpus[key]['sha256'],key)
        for page,proof in enumerate(record['pages'],1):
            label = key.replace('/','-')+'-'+str(page)
            obs = o['pages'][label]
            require(obs['document']==key and obs['pos']==proof['position']==page and proof['selectionAndAX']
                    and obs['sha256']==doc['sha256'] and near(obs['size'],doc['size'])
                    and digest(source/(label+'.png'))==obs['screenshot']==proof['pngSha256']
                    ==digest(rich/'screen'/proof['png']),(key,page,'screens differ'))
            order = [e['id'] for e in proof['elements']]
            require(order==list(obs['elements']) and len(set(order))==len(order),label)
            if not old and key.endswith(('.pptx','.xlsx')):
                controls = shadows if key.endswith('.pptx') else read(artifacts/'excel.json')
                require(controls['wasm']==ui['wasm'] and controls['pages'][0]['pngSha256']==obs['screenshot'],key)
            for uid,r in doc['visible'].items():
                if r['page']!=page:
                    continue
                index = order.index(uid)
                count = shadows['shadowPixels'][uid.split('shape')[1]] if shadows and r['kind']=='shape' else None
                rows.append(assess(uid,r,obs['elements'][uid],proof['elements'][index],index,count))
    require(len(rows)==34,'reference count')
    groups = {k:totals([row for row in rows if row['kind']==k]) for k in KINDS.values()}
    return dict(wasm=ui['wasm'],browser=o['browser'],font=o['font'],rows=rows,groups=groups,
                total=totals(rows),screen=digest(rich/'screen.json'),rc0=ui['total'])


def comparable(before, after, ci):
    # A historical R0 capture can only measure a delta on the same platform.
    local, runner = '156.0.8078.79','138.0.7204.23'
    require(after['browser']==(runner if ci else local),'unexpected candidate Chromium')
    require(before['browser'] in (local,runner),'unexpected reference Chromium')
    if before['browser']!=after['browser']:
        require(ci and before['browser']==local,'unexpected environment transition')
        return False
    require(before['font']==after['font'],'font mismatch')
    return True


def main():
    from advance_score import score
    before,after = measure(True),measure(False)
    ci = os.environ.get('GITHUB_ACTIONS')=='true'
    compare = comparable(before,after,ci)
    previous = measure(False,previous=True)
    require(comparable(previous,after,ci)==compare,'wordflow platform mismatch')
    require(previous['wasm']==read(E/'controls/fidelity.json')['after']['wasm']
            and previous['groups']['word']['Q']==1 and previous['groups']['word']['S']==13
            and previous['total']['Q']==19,'pre-wordflow corpus drift')
    require([(r['kind'],r['id'],r['page'],r['position']) for r in before['rows']]==
            [(r['kind'],r['id'],r['page'],r['position']) for r in after['rows']],'sample order changed')
    checks = score()
    require(len(checks)==13 and {r['id'] for r in checks}==set('W1 W2 P1 P2 P3 P4 P5 P6 X1 X2 X3 X4 X5'.split())
            and all(type(r['before'])==bool and r['after'] is True for r in checks),'spec controls')
    require(after['total']['D']==34 and after['total']['S']==34 and
            all(after['groups'][kind]['Q']==after['groups'][kind]['N'] for kind in ('pptx','excel'))
            and after['groups']['word']['Q']==16,'candidate display regression')
    report = dict(comparable=compare,before=before if compare else None,after=after,
                  beforeWordflow=previous if compare else None,
                  checks=checks,reference=digest(E/'reference.json'))
    if not compare:
        for row in checks:
            row['before'] = None
    (T/'fidelity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    if compare:
        print('ISO examples',sum(r['before'] for r in checks),len(checks),'Q',before['total']['Q'],after['total']['Q'])
    else:
        print('Candidate only, distinct platforms. ISO examples',len(checks),'Q',after['total']['Q'])


if __name__=='__main__':
    main()
