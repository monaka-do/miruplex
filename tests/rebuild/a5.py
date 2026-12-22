"""D6 synthetic display controls. A3/A6 continue testing strict rejection."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
import os
from threading import Thread

from playwright.sync_api import sync_playwright
from a6 import bases, package, rejections, unpack, pack, ROOT
from images import CandidateHandler, ensure, vertical

PNG16 = list(rejections())[1][2]
NORMAL = unpack(bases()['word'])['word/media/image1.png']
SHOTS = ROOT/'target/a5/shots'


def mixed(kind, index=1):
    if kind == 'word':
        files = unpack(bases()[kind])
        if index:
            files[f'word/media/image{index}.png'] = PNG16
        return pack(files)
    files = unpack(package(kind, 'png', PNG16 if index else NORMAL))
    slide = kind == 'pptx'
    path = 's1.xml' if slide else 'draw.xml'
    xml = files[path]
    if slide:
        xml = xml.replace(
            b'<p:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>',
            b'<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="304800"/></a:xfrm>'
            b'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    tag = b'p:pic' if slide else b'xdr:absoluteAnchor'
    part = xml[xml.index(b'<'+tag+b'>'):xml.index(b'</'+tag+b'>')+len(tag)+3]
    pair = part.replace(b' x="0"', b' x="952500"') + part.replace(
        b' x="0"', b' x="2095500"').replace(b'id="51"', b'id="52"').replace(b'"img"', b'"normal"')
    files[path] = xml.replace(part, pair.replace(b' y="0"', b' y="3810000"'))
    rel = '_rels/'+path+'.rels'
    xml = files[rel]
    link = xml[xml.index(b'<Relationship Id="img"'):].split(b'/>')[0]+b'/>'
    files[rel] = xml.replace(link, link+link.replace(b'"img"', b'"normal"').replace(b'tile.png', b'normal.png'))
    files['normal.png'] = NORMAL
    return pack(files)


OPEN = """async ([b,id,pos])=>{
 const data=Uint8Array.from(atob(b),c=>c.charCodeAt(0));
 const result=await reader.openDisplay(data,id,pos);
 return [result,reader.snapshot()];
}"""


def exercise(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    page = browser.new_page(viewport=dict(width=1100, height=1300), service_workers='block')
    errors = []
    fail_decode = False

    def route(req):
        path = req.request.url
        if path not in {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')} or req.request.method != 'GET':
            errors.append('unexpected request')
            return req.abort()
        if fail_decode and path.endswith('/worker.js'):
            return req.fulfill(content_type='application/javascript',
                               body='self.createImageBitmap=()=>Promise.reject(Error());\n'+
                               (vertical.SITE/'worker.js').read_text())
        req.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(origin+'/#reader')
    page.evaluate("""()=>{
        window.host=document.querySelector('#page');
        host.style.height='auto';
        window.events=[];
        new MutationObserver(changes=>events.push(...changes.map(c=>c.addedNodes.length)))
            .observe(host,{childList:true});
    }""")

    def show(data, pos=2, doc=1):
        return page.evaluate(OPEN, [b64encode(data).decode(), doc, pos])

    def contents():
        return page.evaluate("""()=>[...host.querySelectorAll('svg[data-order]')].map(n=>{
          const role=n.matches('[role=img]')?n:n.querySelector('[role=img]');
          return {order:+n.dataset.order,rect:['x','y','width','height'].map(a=>+n.getAttribute(a)),
            image:role?.getAttribute('aria-label'),text:role?'':n.textContent,paths:n.querySelectorAll('path').length}
        })""")

    cases = [('word',1,'header',1,[79.4,48,113.386,37.795]),
             ('word',3,'body',29,[79.4,509.933,540.472,94.583]),
             ('word',2,'footer',32,[79.4,1036.738,113.386,37.795]),
             ('excel',1,'sheet',1,[100,400,96,32]), ('pptx',1,'slide',2,[100,400,96,32])]
    for kind,index,label,order,rect in cases:
        result, control = show(mixed(kind,0))
        count = 3 if kind == 'word' else 2
        ensure(result == 'ok' and control['display'] == dict(status='complete', displayedImages=count,
               frames=[], faithfulImages=None) and not page.get_by_role('status').count(), label)
        before = contents()
        page.evaluate('events.length=0')
        result, state = show(mixed(kind,index))
        ensure(result == 'ok' and state['load']=='strict' and state['display']==dict(
            status='partial', displayedImages=count-1, faithfulImages=None,
            frames=[dict(order=order,reason='unsupported-png16')]), (label,result,state))
        ensure(state['history']==control['history']+1 and page.evaluate('events')==[2], label)
        after = contents()
        ensure(any(x['text'] for x in after) and [a for a in after if a['order']!=order]==
               [a for a in before if a['order']!=order], label)
        frame = next(x for x in after if x['order']==order)
        ensure(frame['rect']==next(x['rect'] for x in before if x['order']==order) and
               all(abs(a-b)<.001 for a,b in zip(frame['rect'],rect)), (label,frame))
        ensure(sum(x['paths']>0 for x in after)==count-1 and not frame['paths'], label)
        notice = page.get_by_role('status')
        ensure(notice.is_visible() and notice.get_attribute('aria-live')=='polite' and
               all(x in notice.inner_text() for x in ('部分表示',f'要素{order+1}','16ビットPNG')), label)
        image = page.get_by_role('img',name=f'未対応画像 {order+1}（16ビットPNG）')
        ensure(image.is_visible() and image.text_content()=='未対応画像',label)
        page.locator('#page').screenshot(path=SHOTS/(label+'.png'))
    # Selected foreground only. The unselected branch must supply neither
    # text nor another image, placement, warning or history entry.
    files = unpack(mixed('pptx'))
    xml = files['s1.xml']
    first = xml[xml.index(b'<p:pic>'):xml.index(b'</p:pic>')+8]
    files['s1.xml'] = xml.replace(first, (
        b'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        b'<mc:Choice Requires="p">'+first+b'</mc:Choice><mc:Fallback>'
        b'<p:sp><p:txBody><a:p><a:r><a:t>SECRET</a:t></a:r></a:p></p:txBody></p:sp>'
        +first+b'</mc:Fallback></mc:AlternateContent>'))
    result, selected = show(pack(files))
    ensure(result=='ok' and selected['display']==state['display'] and contents()==after
           and 'SECRET' not in page.content(), 'MCE')
    result, state = show(package('word','jpg',list(rejections())[0][2]))
    ensure(result=='ok' and state['display']['frames']==[dict(order=1,reason='unsupported-cmyk-jpeg')],
           'CMYK JPEG')
    old = page.locator('#page').inner_html()
    page.evaluate('events.length=0')

    def preserved(reason):
        now = page.evaluate('reader.snapshot()')
        ensure(old==page.locator('#page').inner_html() and page.evaluate('events')==[] and
               all(state[k]==now[k] for k in ('history','committed','display','reserved')) and
               not now['live'] and not now['queue'] and 'SECRET' not in old, reason)

    for reason,data in stops():
        result, _ = show(data)
        ensure(result!='ok' and not result.startswith('worker:'), (reason,result))
        preserved(reason)
    fail_decode = True
    result, _ = show(mixed('excel'))
    ensure(result=='drawing:invalid',result)
    preserved('decode')
    fail_decode = False
    encoded = b64encode(mixed('pptx')).decode()
    ensure(page.evaluate("""async b=>{
        const t=reader.openDisplay(Uint8Array.from(atob(b),c=>c.charCodeAt(0)),1,2);
        reader.cancel();return await t;
    }""",encoded)=='cancelled','cancel')
    preserved('cancel')
    result, newer = show(mixed('excel'))
    ensure(result=='ok' and newer['history']==state['history']+1,'retry')
    ensure(page.evaluate("""async ([b,c])=>{
        const bytes=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
        const first=reader.openDisplay(bytes(b),1,2);
        const last=reader.openDisplay(bytes(c),1,2);
        return await Promise.all([first,last]);
    }""",[encoded,b64encode(mixed('word',0)).decode()])==['cancelled','ok'],'latest')
    ensure(page.evaluate('reader.historyLength')==newer['history']+1 and
           not page.get_by_role('status').count(), 'stale notice')
    result, switched = show(mixed('excel'),doc=2)
    ensure(result=='ok' and switched['history']==1 and 'SECRET' not in page.content(), 'switch')
    result, switched = show(next(iter(stops()))[1],doc=3)
    ensure(result!='ok' and not switched['history'] and not switched['reserved'] and
           not page.locator('#page').inner_html(), 'cross-document leak')
    measure(show)
    ensure(not errors,errors)
    print('A5 Chromium',browser.version,'5 mixed + 5 complete, CMYK,',len(list(stops())),
          'stops, runtime decode, cancellation/retry/latest/switch, no external requests')


def stops():
    changes = [
        ('corrupt','normal.png',NORMAL,NORMAL[:-5]),
        ('missing reference','s1.xml',b'r:embed="normal"',b'r:embed="missing"'),
        ('external','_rels/s1.xml.rels',b'Target="/normal.png"',b'TargetMode="External" Target="https://example.invalid/SECRET"'),
        ('script','s1.xml',b'</p:pic>',b'<p:script>SECRET</p:script></p:pic>'),
        ('hidden','s1.xml',b'name="tile"',b'hidden="1" name="SECRET"'),
        ('placement','s1.xml',b'<a:off x="952500" y="3810000"/>',b''),
        ('oversized','s1.xml',b'cx="914400"',b'cx="91440000"'),
        ('overlap','s1.xml',b'x="2095500"',b'x="952500"'),
        ('sheet overlap','draw.xml',b'x="2095500"',b'x="952500"'),
    ]
    for label,path,old,new in changes:
        files=unpack(mixed('excel' if path=='draw.xml' else 'pptx'))
        ensure(old in files[path],label)
        files[path]=files[path].replace(old,new)
        yield label,pack(files)
    files=unpack(mixed('pptx'))
    del files['l1.xml']
    yield 'required part',pack(files)
    files=unpack(mixed('excel'))
    xml=files['draw.xml']
    tag=xml[xml.index(b'<xdr:absoluteAnchor>'):xml.index(b'</xdr:absoluteAnchor>')+len(b'</xdr:absoluteAnchor>')]
    files['draw.xml']=xml.replace(tag,b''.join(tag.replace(b'id="51"',f'id="{100+i}"'.encode()) for i in range(33)))
    yield 'placement count',pack(files)


def measure(show):
    from collections import Counter
    from hashlib import sha256
    import json
    import load_summary as ls
    inputs=[*ls.directory_inputs(ROOT/'tests/fixtures/office-testset'),*ls.baseline()]
    expected=json.loads((ROOT/'tests/fixtures/a1/summary.json').read_text())
    ensure(sorted(sha256(d).hexdigest() for d in inputs)==sorted(d['sha256'] for d in expected['documents']), 'A1 inputs')
    rows=[]
    for i,data in enumerate(inputs):
        result,state=show(data,pos=1,doc=i+10)
        load=state['load']
        ensure(load in ('strict','rejected') and not result.startswith('worker:'), result)
        display=state['display']['status'] if result=='ok' else ('failed' if load=='strict' else 'unmeasured')
        rows.append(dict(sha256=sha256(data).hexdigest(),load=load,display=display,result=result))
    (SHOTS.parent/'baseline.json').write_text(json.dumps(rows,indent=2))
    counts=Counter((r['load'],r['display']) for r in rows)
    # A7, CT-285..290. ISO/IEC 29500-1 §§18.2.5, 18.17.2.3.1, 18.8.30,
    # 18.8.32, 18.8.4, 18.8.1, 18.3.1.63. A7 added this workbook.
    workbook = 'a214c5e35e1ab9f9518924e6daa04431065276c23b822bac120d468e5b84dc1a'
    # A10, CT-297..300. ISO/IEC 29500-1 §§17.3.1.12, 17.4.65, 17.4.66,
    # 17.4.84. Require complete display of the exact Word input tested in a10.py.
    word = 'b0b9c633ebbc077a81969257270a51d52ac9cfd26e5971854f4ee1388078bf79'
    added = {workbook, word}
    original = {r['sha256'] for r in expected['documents'] if r['reason'] == 'strict'}
    ensure(len(original) == 14 and len(added) == 2 and added.isdisjoint(original), 'A1 success set')
    for row in rows:
        wanted = ('strict', 'complete') if row['sha256'] in (original | added) else ('rejected', 'unmeasured')
        ensure((row['load'], row['display']) == wanted, row['sha256'])
    ensure(counts=={('strict','complete'):16,('rejected','unmeasured'):16},counts)
    print('A1 first position',counts)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with api.chromium.launch(executable_path=os.environ.get('CHROME_BIN')) as browser:
                exercise(browser, server)
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
