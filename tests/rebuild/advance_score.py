"""Thirteen source-specific probes. No credit for the trial or for marker wording."""
from io import BytesIO
import json
import re

from PIL import Image

from rich import ROOT, controls, digest, distinct, pack, run, unpack
from rich_screen import DUPLICATES, ensure

E = ROOT/'tests/fixtures/advance'
T = ROOT/'target/advance'


def read(directory, name):
    return json.loads((directory/(name+'.json')).read_bytes())


def near(left, right, tolerance=1):
    return len(left)==len(right) and all(abs(a-b)<=tolerance for a,b in zip(left,right))


def probe(key, title, before, after, basis):
    ensure(type(before)==type(after)==bool,key)
    return dict(id=key,name=title,before=before,after=after,basis=basis)


def words(source, old, word):
    refs = {d['id']:d for d in read(E.parent/'rc0','truth')}
    screens = read(E.parent/'rich/initial','screen')['distinct']
    strict, owners = [], []
    for key in DUPLICATES:
        ref = refs[key]
        raw = source[key][0]
        control = distinct(raw)
        host = word['native'][key]
        prior = old['distinct/'+key]
        current = word['checks']['unchanged/distinct/'+key]
        ensure(old[key]['sha256']==host['sha256']==ref['sha256']==digest(raw) and
               prior['sha256']==screens[key]['sha256']==current['sha256']==digest(control),key)
        def rejects(d):
            return (d['status'],d.get('stage'),d.get('part'),d.get('byte'))==('invalid','Structure',15,1453)
        strict.append((rejects(old[key]),rejects(host['strict']) and all(
            word['samples'][when+'/'+key]['result']=='structure:invalid' for when in ('before','after'))))

        rels = ref['graph']['relationships']
        mapping = {'header':('word/header1.xml','rId1'),'footer':('word/footer1.xml','rId1'),
                   'body':('word/document.xml','rId11')}
        files = unpack(control)
        expected, pairs = [], []
        for uid,row in ref['visible'].items():
            if row['kind']!='image':
                continue
            owner,rid = mapping[uid.split('/')[1]]
            target = rels[owner][rid]['target']
            ensure(target==row['part'] and ('r:embed="'+rid+'"').encode() in files[owner],uid)
            pairs.append([owner,target])
            with Image.open(BytesIO(files[target])) as image:
                expected.append((uid,digest(image.convert('RGB').tobytes())))
        def images(pages):
            return [(r['id'],r['rgbSha256']) for p in pages for r in p['elements']
                    if r['kind']=='image' and r['D']]
        pages = [word['samples'][f'control/{key}/{n}'] for n in (1,2)]
        native = run(control)
        names = list(files)
        actual = [[names[i['sources'][0]-1],names[i['image']-1]]
                  for p in native['pages'] for i in p['items'] if i['image']]
        owners.append((prior['status']=='strict' and prior['images']==pairs and
                       images(screens[key]['pages'])==expected,
                       actual==pairs and current['status']=='strict' and images(pages)==expected))
        # Trial consistency is a separate gate, never an extra specification point.
        ensure(len(expected)==5 and host['retained'] and host['match'] and host['count']==4 and
               images(word['documents'][key]['pages'])==expected,(key,'trial vs distinct'))
    yield probe('W1','描画番号の重複拒否',*map(all,zip(*strict)),
                '原本2件の厳密解析で重複箇所を検査。試験互換での調整は加点外。')
    yield probe('W2','所有部品ごとの画像解決',*map(all,zip(*owners)),
                '別番号対照2件の画像10出現。ヘッダーとフッターの同名 rId1 を所有部品・参照先・RGBで照合。')


def slides(ref, before, after, variants, data):
    old = read(E,'slide-before')['documents']
    checks = data['checks']
    pages = {p['case']:p['shapes'] for p in data['pages']}
    ensure(before['sha256']==after['sha256']==ref['sha256']==old['meeting']['sha256'],'meeting')
    for k in ('meeting','defaults','zero','center','bottom','first','empty','horizontal','direct'):
        ensure(old[k]['sha256']==checks[k]['sha256'],k)
        if k+'.pptx-1' in variants:
            ensure(variants[k+'.pptx-1']['sha256']==old[k]['sha256'],k)
    def original(page):
        rows = page['elements']
        frames = all(near(rows[k]['box'],[v/9525 for v in r['emu']]) for k,r in ref['visible'].items())
        left = all(rows[k]['lines'] and all(line['anchor']=='start' and
                   abs(line['xy'][0]-r['rect'][0]-r['insets'][0])<=1 for line in rows[k]['lines'])
                   for k,r in ref['visible'].items() if r['text'] and r['explicitInsets'][0])
        return frames,left
    frames,left = zip(original(before),original(after))
    yield probe('P1','図形の矩形',*frames,'原本12図形の位置と寸法をEMUから換算し、各値1 px以内で照合。')
    yield probe('P2','明示した左内余白',*left,'文字のある原本10図形で左端から文字アンカーまでを照合。')
    base = ref['visible']['1/shape6']
    x,y,_,height = base['rect']
    line = base['px']*1.25
    def centers(k):
        row = variants[k+'.pptx-1']['elements']['1/shape6']['lines'][0]
        return [row['xy'][0],row['box'][1]+row['box'][3]/2],pages[k]['6']['centers'][0]
    def inset(i):
        for k,values in [('defaults',[9.6,4.8,9.6,4.8]),('zero',[0,0,0,0])]:
            item = checks[k]['items'][4] if i else old[k]['sample']
            if not near(centers(k)[i],[x+values[0],y+values[1]+line/2]) or not near(item.get('insets',[]),values,.01):
                return False
        return True
    yield probe('P3','余白の省略と明示ゼロ',inset(0),inset(1),
                '図形6の四辺の既定値と0を区別し、左上の文字位置を照合。')
    def vertical(i):
        return all(abs(centers(k)[i][1]-want)<=1 for k,want in
                   [('zero',y+line/2),('center',y+(height+10-20)/2),('bottom',y+height-20-line/2)])
    yield probe('P4','上・中央・下の配置',vertical(0),vertical(1),
                '図形6で明示したアンカーと上下余白から算出した行中心を照合。')
    def effect(k, wanted):
        css = pages[k]['6']['filter']
        wire = checks[k]['items'][4]['shadow']
        if wanted is None:
            return wire is None and css=='none'
        dx,dy,radius,color,alpha = wanted
        rgb = list(bytes.fromhex(color))
        return (wire is not None and wire[3]==color and near(wire[:3]+wire[4:],[dx,dy,radius,alpha],.01)
                and css.startswith('drop-shadow(') and
                near(list(map(float,re.findall(r'-?[0-9.]+',css))),rgb+[alpha,dx,dy,radius/2],.01))
    second = [base['shadow'][k] for k in ('dx','dy','blurRadius','color','opacity')]
    first = [0,20000/9525,40000/9525,'000000',.38]
    old_filter = before['elements']['1/shape6']['filter']
    first_filter = variants['first.pptx-1']['elements']['1/shape6']['filter']
    yield probe('P5','テーマ効果と上書き',
                old_filter!='none' and old_filter!=first_filter and old['empty']['status']=='strict',
                effect('meeting',second) and effect('first',first) and effect('empty',None),
                '第2・第1効果と直接指定の空 effectLst を比較。idx=0 の解釈は加点外。')
    pixels = data['pixels']
    yield probe('P6','外側の影の指定',
                old_filter!='none' and old['direct']['status']=='strict' and old['horizontal']['status']=='strict',
                effect('meeting',second) and effect('horizontal',[12,0]+second[2:]) and
                effect('direct',[12,0,2,'C02040',.6]) and
                pixels['direct']['right'][0]-pixels['direct']['right'][1]>65 and
                pixels['meeting']['below'][0]<pixels['meeting']['far'][0]-6,
                '色・不透明度・距離・方向・ぼかしの指定と可視部を照合。ぼかしの換算は試作条件。')


def sheets(source, ref, before, after, variants, old, data):
    checks = data['checks']
    prior = read(E,'excel-before')['checks']
    pages = {p['case']:p['cells'] for p in data['pages']}
    book = 'examples-tracker.xlsx-1'
    ensure(before[book]['sha256']==after[book]['sha256']==ref['sha256']==
           prior['tracker']['sha256']==checks['tracker']['sha256'],'tracker')
    ensure(prior['nowrap']['sha256']==checks['nowrap']['sha256']==variants['nowrap.xlsx-1']['sha256'],'nowrap')
    for k in ('narrow','missing'):
        label = k+'.xlsx-1'
        ensure(before[label]['sha256']==after[label]['sha256']==checks[k]['sha256'],k)
    rows = ref['visible']
    def cached(page):
        cell = page['elements']['準備状況/E8']
        return (cell['wire']['text']==rows['準備状況/E8']['cache']=='18' and
                [t['text'] for t in cell['lines']]==['18'] and near(cell['box'],rows['準備状況/E8']['rect']))
    yield probe('X1','保存結果の保持',cached(before[book]),cached(after[book]),'原本 E8 の保存値18とセル位置を照合。再計算は行わない。')

    # Replay exactly the H5 empty-string counterpart archived for the old CLI.
    files = unpack(source['quarter/variant.xlsx'][0])
    part = 'xl/worksheets/sheet1.xml'
    files[part] = files[part].replace('<v>未達</v>'.encode(),b'<v/>',1)
    empty = pack(files)
    ensure(digest(empty)==old['empty-string']['sha256'] and
           checks['missing']['sha256']==old['uncached']['sha256'],'X2 controls')
    def cell(items,row,col):
        value, = [i for i in items if (i['row'],i['col'])==(row,col)]
        return value
    h5 = cell(run(empty)['pages'][0]['items'],5,8)
    e8 = cell(checks['missing']['items'],8,5)
    def distinguish(missing,stored):
        orig,other = missing['origin'],stored['origin']
        return (missing['text']==stored['text']=='' and orig['formula'][2] and other['formula'][2]
                and 'missingCache' in orig and 'value' not in orig and 'missingCache' not in other
                and other['value'][2])
    yield probe('X2','欠落と空文字の識別',
                distinguish(old['uncached'],old['empty-string']),distinguish(e8,h5),
                'E8の未保存と別原本 H5 の保存済み空文字を同一変異で比較。出所の区別を採点し、注記は加点外。')

    def wraps(cells, counts, width, prefix='準備状況/'):
        for n,count in enumerate(counts,3):
            addr = 'B'+str(n)
            r = rows['準備状況/'+addr]
            c = cells.get(prefix+addr)
            if not c or (c['row'],c['col'])!=(n,2) or not near(c['box'],[*r['rect'][:2],width,r['rect'][3]]):
                return False
            lines = c['lines']
            if (len(lines)!=count or ''.join(t['text'] for t in lines)!=r['text'] or
                not all(t['text'] and (count==1 or not t['compressed']) for t in lines)):
                return False
        return True
    yield probe('X3','折り返しの適用',wraps(before[book]['elements'],[2]*5,173),
                wraps(after[book]['elements'],[2]*5,173),
                'B3〜B7 の番地・矩形・文字列を保ち、173 px幅で各2行。')
    yield probe('X4','列幅変更時の再分割',wraps(before['narrow.xlsx-1']['elements'],[3,3,2,3,3],103),
                wraps(after['narrow.xlsx-1']['elements'],[3,3,2,3,3],103),
                '同じ5セルを103 px幅で3・3・2・3・3行に再分割。旧版の表示停止も分母に含める。')
    yield probe('X5','折り返し無効',wraps(variants['nowrap.xlsx-1']['elements'],[1]*5,173),
                wraps(pages['nowrap'],[1]*5,173,''),
                'wrapText=0 で各1行。横圧縮の有無は忠実度側で評価。')


def score():
    source,truth = controls()
    old = read(E,'old-native')['docs']
    ref = read(E,'reference')['documents']
    before,variants,after = (read(root,key+'/observations') for root,key in
                             [(E,'before'),(E,'before-controls'),(T,'current')])
    ensure(before['assets']==variants['assets'] and
           before['browser']==variants['browser'] and
           before['font']==variants['font'],'historical controls environment')
    before,variants,after = (p['pages'] for p in (before,variants,after))
    word,slide,excel = (read(T,key) for key in ('word','slides','excel'))
    ensure(word['truth']==slide['truth']==excel['truth']==truth,'control sources')
    page = 'examples-meeting.pptx-1'
    return [*words(source,old,word),
            *slides(ref['examples/meeting.pptx'],before[page],after[page],variants,slide),
            *sheets(source,ref['examples/tracker.xlsx'],before,after,variants,old,excel)]
