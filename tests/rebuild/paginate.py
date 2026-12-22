"""ISO 29500-1 §§17.3.1.14–15, .23, .44. Real Reader and Wordflow report."""
import argparse
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
import re
from threading import Thread
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

from platform_fonts import matches_fonts

from advance_fidelity import comparable
from candidate_browser import CandidateHandler, ROOT, WASM, browser_font, ensure, vertical
from format_screen import AUDIT, OPEN, fonts_for_lines
from formats import BIN, digest, run, unpack
from rich import W, pack
from rich_screen import OBSERVE, measured
from wordflow import close

REPORT = ROOT/'tests/fixtures/wordflow/report'
OUT = ROOT/'target/paginate'
FILE = 'Miruplex-Pagination.docx'
SOURCE = 'ef323b57c66a741fcbc89917c843be1f3561634e2f2d973e5c34e39164b78d22'
TOP, END, LEFT = 1474/15, 15364/15, 1247/15
READ = OPEN.replace('encoded,id,pos', 'encoded,id,pos,fragment').replace(
    'openSection(bytes,id,pos)', 'openSection(bytes,id,pos,fragment)')
# Per physical page in the FIRST explicit interval: inclusive body indices in the
# source item sequence, number of lines of p4 (0 when that paragraph is absent).
# The next explicit interval always contains 19 more body paragraphs.
EXPECTED = {
    'original': [(1,40,2)],
    'widow': [(1,4,35),(4,40,2)],
    'off': [(1,4,36),(4,40,1)],
    'keepLines': [(1,3,0),(4,6,37),(7,40,0)],
    'keepNext': [(1,4,34),(5,40,0)],
    'loose': [(1,5,34),(6,40,0)],
    'table': [(1,6,31),(7,40,0)],
    'many': [(1,32,0),(33,81,0)],
}


def make_inputs():
    raw = (REPORT/'Miruplex-Wordflow.docx').read_bytes()
    ensure(digest(raw)==SOURCE,'report changed')
    yield 'original',raw,[]
    files = unpack(raw)
    xml = files['word/document.xml'].decode()
    p4,p5 = re.findall('<w:p>.*?</w:p>',xml)[3:5]
    ensure(xml.count(p4)==xml.count(p5)==1,'report paragraphs')
    # 11 pt glyphs advance 220 twips; 9412 twips fit 42, the indented first
    # line fits 41. Unique line markers expose loss, repetition and reordering.
    digits = '〇一二三四五六七八九'
    def label(i):
        return '第'+digits[i//10]+digits[i%10]+'行　'
    first = '行の区切りと本文の順番を照合し、文字の重複や脱落がないことを確認します。'
    rest = '本文が次の紙面に移っても文字の順番と左右の余白が保たれることを確認します。'
    lines = [label(i)+(first if i==1 else rest) for i in range(1,38)]
    ensure(list(map(len,lines))==[41]+[42]*36,'fixed full-width sample')
    def paragraph(text):
        return re.sub('<w:t>.*?</w:t>','<w:t>'+text+'</w:t>',p4)
    for key in list(EXPECTED)[1:]:
        count = {'many':0,'loose':34,'keepNext':34,'table':31}.get(key,37)
        if key=='many':
            replacement = ''.join(paragraph(label(i)+first) for i in range(1,43))
        else:
            flags = {'off':'<w:widowControl w:val="0"/>','keepLines':'<w:keepLines/>'}.get(key,'')
            replacement = paragraph(''.join(lines[:count])).replace('<w:pPr>','<w:pPr>'+flags).replace(
                '<w:jc ', '<w:ind w:firstLine="220"/><w:jc ')
        changed = xml.replace(p4,replacement)
        if key=='keepNext':
            changed = changed.replace(p5,p5.replace('<w:pPr>','<w:pPr><w:keepNext/>'))
        data = pack({**files,'word/document.xml':changed.encode()})
        yield key,data,lines[:count]


def native(key,raw):
    actual = run(raw)
    ensure(actual['status']==actual['load']=='strict' and actual['kind']=='word'
           and len(actual['pages'])==2,(key,'strict explicit intervals'))
    files = unpack(raw)
    w = '{'+W+'}'
    def texts(name):
        return [e.text for e in ET.fromstring(files['word/'+name+'.xml']).iter(w+'t')]
    body = ET.fromstring(files['word/document.xml']).find(w+'body')
    parts = [[],[]]
    n = 0
    for block in body:
        if block.find(w+'pPr/'+w+'pageBreakBefore') is not None:
            n += 1
        parts[n].extend(e.text for e in block.iter(w+'t'))
    for pos,(pg,content) in enumerate(zip(actual['pages'],parts,strict=True),1):
        items = pg['items']
        ensure([r['text'] for r in items]==texts('header1')+content+texts('footer1')
               and close(pg['size'],[11906/15,16838/15]),(key,pos,'source order'))
        for i,r in enumerate(items):
            flags = 0 if i in (0,len(items)-1) or r['row'] else 1
            if pos==1 and i==4:
                flags = {'off':0,'keepLines':3}.get(key,1)
                ensure(close(r['rect'][1::2],[215.6,22]),(key,'p4 origin and pitch'))
            if pos==1 and i==5 and key=='keepNext':
                flags = 5
            ensure(r['paging'][4]==flags and close([r['paging'][0],r['flow'][2]],[TOP,END]),
                   (key,pos,i,'page rules'))
    if key=='many':
        ensure(actual['pages'][0]['items'][-2]['rect'][1]>16838/15,'virtual coordinate not exercised')
    return actual['pages']


def inspect_page(page,session,tag,key,pos,frag,pg,index_range,expected_lines,continued):
    obs = page.evaluate(OBSERVE)
    items = pg['items']
    indices = [0,*index_range,len(items)-1]
    rows = obs['rows']
    ensure([int(r['data']['order']) for r in rows]==indices,(tag,'item order'))
    lines = [l['text'] for r in rows for l in r['lines']]
    selected = obs['selection'].replace('\n','')
    ax = session.send('Accessibility.getFullAXTree')['nodes']
    ensure(obs['children']==1 and selected==obs['text']==''.join(lines)
           and [n['name']['value'] for n in ax if not n['ignored'] and n['role']['value']=='StaticText']==lines,
           (tag,'selection and accessible text'))
    fonts_for_lines(session,obs)
    faces = []
    for i, row in zip(indices, rows, strict=True):
        for line in row['lines']:
            fonts = line['fonts']
            ensure(matches_fonts(fonts, {'Noto Sans CJK JP': None}, bold=items[i]['bold']),
                   (tag, 'Japanese font substitution', fonts))
            faces.append(fonts)
    ensure(faces, (tag, 'no rendered text'))
    families = {font['familyName'] for line in faces for font in line}
    png = page.screenshot(full_page=True)
    (OUT/'screen'/(tag+'.png')).write_bytes(png)
    image = Image.open(BytesIO(png)).convert('RGB')
    blank = page.screenshot(full_page=True,style='#page text {visibility:hidden !important}')
    marks = ImageChops.difference(image,Image.open(BytesIO(blank)).convert('RGB'))
    # Rebase the original geometry only at a known page boundary. Preserve
    # paragraph intervals and cell coordinates, including the entire grid.
    shift = TOP-items[indices[1]]['rect'][1] if frag>1 else 0
    results = []
    for i,row in zip(indices,rows,strict=True):
        item = items[i]
        x,y,w,h = item['rect']
        text = item['text']
        role,indent,_ = item['flow']
        if role in (1,2):
            y += shift
        number = 1
        if pos==1 and i==4 and key!='many':
            number = len(expected_lines) if key!='original' else 2
            ensure(len(row['lines'])==number,(tag,'paragraph line count'))
            if expected_lines:
                ensure([l['text'] for l in row['lines']]==expected_lines,(tag,'lines'))
                text = ''.join(expected_lines)
            if number>1 or continued:
                x -= indent
                w += indent
            shift += h*(number-1)
            h *= number
        if role in (1,2):
            ensure(y>=TOP-1e-6 and y+h<=END+1e-6,(tag,i,'outside page'))
        ensure(close(row['box'],[x,y,w,h]),(tag,i,'box',row['box'],[x,y,w,h]))
        for j,l in enumerate(row['lines']):
            ensure(not l['squeezed'] and abs(l['linear'][0]-1)<.001,(tag,i,'horizontal compression'))
            if role==1:
                anchor = LEFT+(indent if j==0 and not continued else 0)
                ensure(close([l['x'],l['centerY']],[anchor,y+(j+.5)*h/number],.5),(tag,i,j,'line'))
        ident = str(i)
        ref = dict(kind='paragraph',text=text)
        if item['row']:
            r,c = divmod(i-(48 if key=='many' else 7),5)
            ident = f'r{r+1}c{c+1}'
            ref.update(kind='cell',columns=1,rows=1)
        proof = measured(tag,'word',i,(ident,ref),dict(item,text=text,rect=[x,y,w,h]),row,image,marks)
        proof.update(lines=[dict(text=l['text'],x=l['x'],centerY=l['centerY']) for l in row['lines']])
        results.append(proof)
    ensure(sum(1 for r in results if r['kind']=='cell') in (0,25),(tag,'split table'))
    return dict(png=tag+'.png',pngSha256=digest(png),elements=results,
                fonts=sorted(families),actualFonts=faces,selectionAndAX=True)


def compare_original(result,ci):
    prior = (REPORT/'checked.json').read_bytes()
    ensure(digest(prior)=='f3e4d71a1ee45ef003b7c779b76482f17553dd34db3771ba03f033607dc48c32',
           'historical report evidence drift')
    old = json.loads(prior)
    ensure(old['sha256']==SOURCE,'historical report input')
    if not comparable(old,result,ci):
        return False
    for before,after in zip(old['pages'],result['checks']['original']['pages'],strict=True):
        ensure(before['fonts']==after['actualFonts'],'report glyph face or glyph count changed')
        ensure(before['pngSha256']==after['pngSha256'],'original report rendering changed')
    return True


def check_chain_tail(page,raw,lines):
    """§§17.3.1.14–15, .44. A heading needs the first legal part of its successor."""
    files = unpack(raw)
    xml = files['word/document.xml'].decode()
    p4,p5 = re.findall('<w:p>.*?</w:p>',xml)[3:5]
    folder = OUT/'chain'
    folder.mkdir(exist_ok=True)
    # 36 pitches of 22 px remain from p4. Remove spacing between these three
    # paragraphs so the available whole lines follow directly from the count.
    heading = p5.replace('<w:pPr>','<w:pPr><w:keepNext/>')
    heading = re.sub('<w:t>.*?</w:t>','<w:t>次段落と同じページに置く見出し</w:t>',heading)
    for doc,(key,fill,length,flags,split) in enumerate([
        ('body',24,20,'',11),
        ('keepLines',24,20,'<w:keepLines/>',0),
        ('widow',34,20,'',0),
        ('off',34,20,'<w:widowControl w:val="0"/>',1),
        ('two',33,20,'',2),
        ('three',33,3,'',0),
    ],100):
        filler = p4.replace(''.join(lines),''.join(lines[:fill])).replace('w:after="80"','w:after="0"')
        tail = p4.replace(''.join(lines),''.join(lines[:length])).replace('<w:pPr>','<w:pPr>'+flags)
        chain = heading.replace('w:after="80"','w:after="0"')+tail
        changed = xml.replace(p4+p5,filler+chain.replace('w:before="60"','w:before="0"'))
        data = pack({**files,'word/document.xml':changed.encode()})
        (folder/(key+'.docx')).write_bytes(data)
        pages = []
        for frag in (1,2):
            reply = page.evaluate(READ,[b64encode(data).decode(),doc,1,frag])
            ensure(reply['result']=='ok' and reply['state']['load']=='strict',(key,frag,reply['result']))
            rows = page.evaluate(OBSERVE)['rows']
            pages.append({int(r['data']['order']):[l['text'] for l in r['lines']] for r in rows})
            if key=='body':
                page.screenshot(path=folder/f'{key}-{frag}.png',full_page=True)
        actual = [(len(p.get(4,[])),len(p.get(5,[])),len(p.get(6,[]))) for p in pages]
        ensure(actual==[(fill,int(split>0),split),(0,int(split==0),length-split)],
               (key,'filler, heading, body per page',actual))
        ensure(pages[0].get(6,[])+pages[1].get(6,[])==lines[:length],(key,'tail line sequence'))


def exercise(browser,server,docs,result):
    page = browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,
                            service_workers='block')
    base = f'http://127.0.0.1:{server.server_port}'
    allowed = {base+p for p in ['/','/worker.js','/view.js','/wasm.wasm']}
    errors = []
    def route(r):
        if r.request.url in allowed and r.request.method=='GET':
            return r.continue_()
        errors.append('external')
        return r.abort()
    page.context.route('**/*',route)
    for event in ('pageerror','console','websocket','popup'):
        page.on(event,lambda *_:errors.append('page error'))
    page.goto(base+'/#reader')
    page.wait_for_function("typeof reader?.openSection==='function'")
    session = page.context.new_cdp_session(page)
    result.update(browser=browser.version,font=browser_font(page,session),checks={})
    session.send('DOM.enable')
    session.send('CSS.enable')
    page.evaluate(AUDIT)
    for doc,(key,(raw,lines,host)) in enumerate(docs.items(),1):
        def show(pos,frag,bad=False):
            reply = page.evaluate(READ,[b64encode(raw).decode(),doc,pos,frag])
            old,state = reply['before'],reply['state']
            ensure(state['load']=='strict' and state['live']==state['queue']==0 and state['documentId']==doc
                   and state['generation']==old['generation']+1 and state['executions']==state['releases']==len(server.served)
                   and 0<state['reserved']<=state['peak']<=state['budget'] and 0<state['lastWasmBytes']<=64<<20,
                   (key,pos,frag,reply['result'],state))
            ensure(len(reply['receipts'])==1,(key,'worker count'))
            receipt = reply['receipts'][0]
            source = receipt.pop('source')
            pg = host[pos-1]
            items = [{k:v for k,v in r.items() if k not in ('sources','origin')} for r in pg['items']]
            ensure(receipt==dict(generation=state['generation'],capacity=state['lastWasmBytes'],load='strict')
                   and json.loads(source)==dict(kind='word',position=pos,size=pg['size'],items=items),
                   (key,pos,'worker / CLI'))
            if bad:
                ensure(reply['result']=='viewer:invalid' and reply['unchanged'] and
                       all(state[k]==old[k] for k in ('position','fragment','fragments','committed','history','reserved')),
                       (key,'incorrect commit after bad fragment'))
            else:
                total = len(EXPECTED[key]) if pos==1 else 1
                ensure(reply['result']=='ok' and not reply['unchanged'] and state['committed']==state['generation']
                       and (state['position'],state['fragment'],state['fragments'])==(pos,frag,total),
                       (key,pos,frag,reply['result'],state))
            return digest(source.encode())

        record = result['checks'][key] = dict(sha256=digest(raw),pages=[])
        consumed = 0
        for pos,groups in enumerate((EXPECTED[key],[(1,19,0)]),1):
            for frag,(start,end,n) in enumerate(groups,1):
                tag = f'{key}-{pos}-{frag}'
                wire = show(pos,frag)
                shot = inspect_page(page,session,tag,key,pos,frag,host[pos-1],range(start,end+1),
                                    lines[consumed:consumed+n],bool(consumed and start==4))
                shot.update(position=pos,fragment=frag,fragments=len(groups),workerSha256=wire)
                consumed += n
                record['pages'].append(shot)
        if key=='widow':
            # Return across the explicit break, reject a non-existent fragment, then recover.
            for frag,bad in [(2,False),(3,True),(1,False),(2,False)]:
                show(1,frag,bad)
                ensure(digest(page.screenshot(full_page=True))==record['pages'][1 if bad else frag-1]['pngSha256'],
                       ('reverse or recovery',frag))
            record['navigation'] = ['back','out-of-range rejected','first','next']
        ensure(record['pages'][-1]['pngSha256']==result['checks']['original']['pages'][-1]['pngSha256'],
               (key,'explicit page affected by pagination'))
    ensure(len(server.served)==28 and not errors and set(server.served)=={result['wasm']},errors)
    result['comparable'] = compare_original(result,os.environ.get('GITHUB_ACTIONS')=='true')
    result['network'] = dict(responses=len(server.served),blocked=0)
    # Keep the candidate manifest scoped to its original eight reports.
    check_chain_tail(page,*docs['widow'][:2])
    ensure(len(server.served)==40 and not errors and set(server.served)=={result['wasm']},errors)
    page.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--native',action='store_true')
    args = parser.parse_args()
    result = dict(source=SOURCE,binary=digest(BIN.read_bytes()))
    docs = {key:(raw,lines,native(key,raw)) for key,raw,lines in make_inputs()}
    ensure(set(docs)==set(EXPECTED),'cases')
    if args.native:
        print('Pagination native',len(docs))
        return
    result['wasm'] = digest(WASM.read_bytes())
    (OUT/'screen').mkdir(parents=True,exist_ok=True)
    (OUT/'result.json').unlink(missing_ok=True)
    (OUT/FILE).write_bytes(docs['widow'][0])
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as pw:
        server.served = []
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with pw.chromium.launch(args=['--no-sandbox'],executable_path=(
                    None if os.environ.get('GITHUB_ACTIONS')=='true' else os.environ.get('CHROME_BIN','/usr/bin/chromium'))) as browser:
                exercise(browser,server,docs,result)
        finally:
            server.shutdown()
            thread.join()
    ensure(result['binary']==digest(BIN.read_bytes()) and result['wasm']==digest(WASM.read_bytes()),'build drift')
    (OUT/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('Word pagination: 8 reports, 24 physical pages, 4 navigation checks + 6 keepNext cases (12 pages)')


if __name__=='__main__':
    main()
