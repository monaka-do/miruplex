"""Additional S1 trials. Run with SITE, PYTHONPATH as for s1_session.py.
Pass 'pin' to freeze inputs before running each named group in a fresh process.
Only the isolated JS responses for fault/ledger/edge cases are instrumented.
"""
import base64
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import sys
import zlib
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from PIL import Image
import a28_fg_browser as fg
from a28_stream import MEDIA, PIC, n, a28, large, q
import os
from s1_abi import inputs, CASES
from s1_session import main, case, finish, report, digest, assets, raw, font_cancel

docs, _ = inputs()
parts = fg.derivative()
buf = BytesIO()
with ZipFile(buf, 'w') as z:
    for k,v in parts.items():
        z.writestr(ZipInfo(k), v, ZIP_DEFLATED)
docs['front'] = buf.getvalue()
assert digest(docs['front']) == 'e7495590bb1d7cad52512599f0a213d295607f89a1ad8757a5bd093b1f10f976'
expected = Image.open(os.environ['EXPECTED']).convert('RGBA').tobytes()
assert digest(expected) == '88f7971361f87f66a720b303d9a04d723f6d76f36a097fc9d22e1f9caad053aa'
# Identical sizes, distinct colors. Use the same two-part mapping as a28_stream.
two = large()
second = MEDIA.replace('1-1', '2-1')
two[a28.SLIDE] = two[PIC]
two[n.rels(a28.SLIDE)] = two[n.rels(PIC)].replace(b'image-1-1', b'image-2-1')
colors = [(41,90,175), (190,32,67)]
for path,color in zip([second, MEDIA], colors):
    buf = BytesIO()
    Image.new('RGB',(1920,1080),color).save(buf,'PNG')
    # Preserve the compressed bytes, split into the two required IDATs.
    png = buf.getvalue()
    assert png[37:41]==b'IDAT' and int.from_bytes(png[33:37],'big')==len(png)-57
    stream = png[41:-16]
    def chunk(data):
        return len(data).to_bytes(4,'big') + b'IDAT'+data+zlib.crc32(b'IDAT'+data).to_bytes(4,'big')
    mid=len(stream)//2
    two[path] = png[:33]+chunk(stream[:mid])+chunk(stream[mid:])+png[-12:]
docs['two'] = q.package(two)
pins = {name:digest(data) for name,data in docs.items()}
pins['maxZeros'] = digest(bytes(16<<20))
pins['partIDs'] = [list(two).index(k)+1 for k in (second,MEDIA)]
open2 = "r.open(d,2,2,'compatible')"


def put(ev, name):
    ev("s=>{window.u=Uint8Array.from(atob(s),c=>c.charCodeAt(0))}",
       base64.b64encode(docs[name]).decode())


def op(ev, expression, want):
    status = ev(expression)
    s = ev('r.snapshot()')
    report(expression,[status,s])
    assert status == want and s['peak'] <= 256<<20
    return s


def pixels(page, data):
    svg = page.locator('#page > svg')
    assert svg.count()==1 and not svg.locator('image,foreignObject,script,a,[href]').count()
    img = Image.open(BytesIO(svg.screenshot())).convert('RGBA')
    report('pixels',[digest(img.tobytes()),digest(data)])
    assert img.size==(960,540) and img.tobytes()==data


def normal(browser,url):
    font_cancel(browser,url)
    with case(browser,url,'normal') as (page,ev):
        op(ev,"r.open(d,1,2,'display')",'structure:limit')
        for i,pos in enumerate((2,1,2),1):
            s = op(ev,open2 if i==1 else f'r.page({pos})','ok')
            assert s['position']==pos and s['documentId']==2 and s['history']==s['requests']==s['deliveries']==s['commits']==i
            assert s['reads']==2 and s['builds']==1 and s['load']=='compatible'
            assert s['compatibility']==dict(rules=['P-PNG-STREAM-01/1.0'],sourceSha256=digest(raw))
            assert page.locator('[data-pptx-compatibility]').is_visible()
            pixels(page, expected if pos==2 else bytes([255])*len(expected))
        finish(ev)


def foreground(browser,url):
    with case(browser,url,'foreground') as (page,ev):
        put(ev,'front')
        for i,pos in enumerate((1,2,3,4,1)):
            s=op(ev,"r.open(u,2,1,'compatible')" if not i else f'r.page({pos})','ok')
            assert s['compatibility']==dict(rules=fg.RULES,sourceSha256=pins['front'])
            notice=page.locator('[data-pptx-compatibility]')
            assert notice.is_visible() and all(x in notice.inner_text() for x in ('段落設定','箇条書き','折れ線','外部Webリンク'))
            svg=page.locator('#page > svg')
            report('xml-check',[pos,fg.check_slide(svg,parts,pos)])
            # These synthetic slides have an explicit solid 12141C base.
            # Top left interior is clear on slide 1 (no alpha interpolation).
            img=Image.open(BytesIO(svg.screenshot())).convert('RGBA')
            report('fg-shot',[pos,img.size,digest(img.tobytes())])
            assert img.size==(960,540)
            if pos==1:
                assert img.crop((1,1,5,5)).getcolors()==[(16,(18,20,28,255))]
        ev('''()=>{const s=getSelection();s.selectAllChildren(page.querySelector("svg text"));
                  if(s.isCollapsed)throw Error("selection")}''')
        finish(ev)
        assert ev('getSelection().isCollapsed && !page.childNodes.length')
        op(ev,open2,'ok')
        pixels(page,expected)
        finish(ev)


def refusal(browser,url):
    for name in CASES:
        if name!="overflow" and sys.argv[-1]=="overflow_only": continue
        with case(browser,url,name) as (page,ev):
            put(ev,name)
            for i,(pos,status,_) in enumerate(CASES[name]):
                s=op(ev,f"r.open(u,2,{pos},'compatible')" if not i else f'r.page({pos})',
                     'ok' if status=='pptx' else status)
                if status!='pptx':
                    assert not s['history'] and not ev('page.childNodes.length')
            finish(ev)


def images(browser,url):
    with case(browser,url,'exchange') as (page,ev):
        put(ev,'two')
        ev("""()=>{window.seen=[];const W=Worker;window.Worker=class extends W{
            constructor(...a){super(...a);this.addEventListener('message',({data:m})=>{
              if(m.op==='page'){const j=JSON.parse(m.source);
                seen.push([m.key.generation,m.key.id,j.position,j.items[0].rect,j.items[0].image.length])}
            })}}}""")
        for i,pos in enumerate((1,2,1),1):
            s=op(ev,"r.open(u,2,1,'compatible')" if i==1 else f'r.page({pos})','ok')
            assert s['compatibility']['sourceSha256']==pins['two']
            seen=ev('seen.at(-1)')
            report('placement',[pins['partIDs'][pos-1],seen])
            assert seen[:4]==[s['generation'],i,pos,[0,0,960,540]] and seen[4]>0
            pixels(page,bytes([*colors[pos-1],255])*(960*540))
        finish(ev)
        put(ev,'damaged')
        s=op(ev,"r.open(u,2,2,'compatible')",'structure:invalid')
        assert s['last']['generation']==2 and not s['history'] and not ev('page.childNodes.length')
        finish(ev)


overflow_only = refusal

def dispatch(browser,url):
    for group in sys.argv[2:]:
        report('start',group)
        globals()[group](browser,url)
        report('pass',group)


if __name__=='__main__':
    if sys.argv[1]=='pin':
        print(json.dumps(pins))
    else:
        assert pins==json.loads(Path(sys.argv[1]).read_text())
        main(dispatch)
