"""Exercise the real isolated Viewer. All inputs generated offline; no external assets."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'evidence/rebuild-next'))
from browser import (request, snapshot, a11y, Static, partial, SITE, Thread, ThreadingHTTPServer,
                     sync_playwright, Image, ImageColor, ensure)
from inheritance import PROFILES, document, S, M, T, L, MR
from verify import pack

OUT=ROOT/'target/heritage'
SCREENS=OUT/'screens'
BOX=(96,48,384,96)
RED,BLUE,GREEN='B32435','1859AE','008060'
L_MAP={'accent1':'accent2','accent2':'accent3'}
S_MAP={'accent1':'accent3','accent3':'accent2'}


def scenarios(profile):
    build=lambda **kw: document(profile, **kw)
    rows=[(RED,RED,BLUE),(RED,RED,RED),(GREEN,GREEN,GREEN)]
    for si,s in enumerate([None,'master',S_MAP]):
        for li,l in enumerate([None,'master',L_MAP]):
            yield f'map-{si}-{li}',build(smap=s,lmap=l),rows[si][li],BOX
    for label,args,ink in [
        ('changed-theme',dict(palette={'accent1':'69419F'}),'69419F'),
        ('master-remap',dict(mmap=L_MAP),BLUE),
        ('explicit-master',dict(mmap=L_MAP,lmap=S_MAP,smap='master'),BLUE),
        ('layout-fill',dict(layout={'fill':'accent2'}),BLUE),
        ('explicit-slide',dict(slide={'fill':'#B32435'},smap=S_MAP),RED),
        ('no-theme-direct',dict(theme=False,layout={'fill':'#1859AE'}),BLUE),
        ('no-theme-clear',dict(theme=False,slide={'fill':'none'}),None),
        ('centered',dict(slide={'kind':'ctrTitle'},layout={'kind':'ctrTitle'}),RED),
        ('matching-index',dict(slide={'idx':5},layout={'idx':5},master={'idx':5}),RED),
        ('direct-slot',dict(master={'fill':'dk2'},smap=S_MAP),'223344'),
        ('text-slot',dict(master={'fill':'tx1'},mmap={'tx1':'accent3'}),GREEN),
    ]:
        yield label,build(**args),ink,BOX
    yield 'partial',build(slide={'off':(0,952500)},layout={'ext':(2857500,762000)}),RED,(0,100,300,80)
    yield 'master-move',build(master={'off':(1905000,1143000)}),RED,(200,120,384,96)
    for label, args, stop in [
        ('no-theme',dict(theme=False),'meaning:unsupported'),
        ('master-centered',dict(master={'kind':'ctrTitle'}),'meaning:invalid'),
        ('master-implicit-obj',dict(master={'kind':None}),'meaning:invalid'),
        ('master-obj',dict(master={'kind':'obj'}),'meaning:invalid'),
        ('master-mismatch',dict(master={'idx':2}),'meaning:unsupported'),
        ('style-color',dict(master={'fill':'phClr'}),'meaning:unsupported'),
    ]:
        yield label,build(**args),stop,None
    for label,part,a,b,stop in [
        ('hidden',S,'<p:sld ','<p:sld show="0" ','meaning:suppressed'),
        ('wrong-order',T,
         '<a:dk1><a:srgbClr val="111111"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>',
         '<a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk1><a:srgbClr val="111111"/></a:dk1>',
         'structure:invalid'),
        ('missing-map',M,' tx1="dk1"','','structure:invalid'),
        ('empty-choice',L,'</p:sldLayout>','<p:clrMapOvr/></p:sldLayout>','structure:invalid'),
        ('external',MR,'Target="../theme','TargetMode="External" Target="../theme','package:forbidden'),
        ('missing-target',MR,'theme1.xml','theme9.xml','package:invalid'),
        ('theme-truncated',T,'</a:theme>','','xml:invalid'),
    ]:
        d=build()
        ensure(a in d[part],label)
        d[part]=d[part].replace(a,b,1)
        yield label,d,stop,None


def before():
    # Prior reviewed prototype. Its output measures the change and never determines expected results.
    exe=OUT/'before/target/debug/examples/inspect'
    report={}
    for profile in PROFILES:
        for label,files,_,box in scenarios(profile):
            if not box:
                continue
            proc=subprocess.run([exe,'package'],input=pack(files),capture_output=True,check=True)
            obs=json.loads(proc.stdout)
            report[profile+'/'+label]=obs.get('package',obs.get('meaning'))
    (OUT/'before.json').write_text(json.dumps(report,indent=2)+'\n')
    print('prior build',len(report),'stages',sorted(set(report.values())))


def observe(page,cdp):
    result=snapshot(page)
    result['ax']=a11y(cdp)
    screen=page.screenshot()
    result['png']=sha256(screen).hexdigest()
    return result,screen


def verify(name,obs,screen,ink,box):
    ensure(obs['children']==1 and obs['selected']=='TITLE' and obs['text']=='TITLE'
           and obs['ax']==['TITLE'] and not obs['guide'] and len(obs['items'])==1,(name,obs))
    entry=obs['items'][0]
    ensure(entry['order']==0 and entry['text']=='TITLE' and
           entry['fill']==('none' if ink is None else '#'+ink),name)
    ensure(all(abs(a-b)<=0.5 for a,b in zip(entry['box'],box)),(name,entry))
    x,y,w,h=box
    left,top,width,height=entry['box']
    ensure(abs(left+width-x-w)<=0.5 and abs(top+height-y-h)<=0.5,name)
    tx,ty,tw,th=entry['glyph']
    ensure(x<=tx<tx+tw<=x+w and y<=ty<ty+th<=y+h,name)
    image=Image.open(BytesIO(screen)).convert('RGB')
    fill=ImageColor.getrgb('#'+(ink or 'FFFFFF'))
    for i in (x+2,x+w-3):
        for j in (y+2,y+h-3):
            ensure(image.getpixel((i,j))==fill,name)
    for pos in [(x,y-1),(x+w,y+2),(x,y+h)]:
        ensure(image.getpixel(pos)==(255,255,255),name)
    ensure(len(set(image.crop((x,y,x+w,y+h)).getdata()))>1,name)


def compare(page, originals):
    # Cropped views of verified live results. Only the surrounding captions are added.
    page.evaluate("""()=>{
      const panel=document.createElement('div');panel.id='grid';
      panel.style='display:grid;grid-template-columns:188px 384px 384px;gap:14px;align-items:center;padding:24px;width:max-content;background:#f2f5fa;color:#1c3551;font:600 17px Liberation Sans';
      document.body.prepend(panel);
      const label=s=>{const h=document.createElement('div');h.textContent=s;panel.append(h)};
      ['PowerPoint','Layout · default','Layout · override'].forEach(label);
      ['Slide · default','Slide · master','Slide · override'].forEach((s,i)=>{
        label(s);
        for(const j of [0,2]){
          const frame=document.createElement('div');
          frame.style='width:384px;height:96px;overflow:hidden;font-weight:400';
          const svg=window.saved['map-'+i+'-'+j];
          svg.style='margin-left:-96px;margin-top:-48px';
          frame.append(svg);panel.append(frame);
        }
      });
    }""")
    png=page.locator('#grid').screenshot()
    image=Image.open(BytesIO(png)).convert('RGB')
    for i,row in enumerate([(RED,BLUE),(RED,RED),(GREEN,GREEN)]):
        for j,ink in enumerate(row):
            ensure(image.getpixel((245+j*398,80+i*110))==ImageColor.getrgb('#'+ink),'grid')
            x,y=226+j*398,58+i*110
            original=originals[f'map-{i}-{2*j}']
            ensure(image.crop((x,y,x+384,y+96)).tobytes()==original.tobytes(),('grid pixels',i,j))
    (SCREENS/'mapping.png').write_bytes(png)


def run(page):
    page.evaluate('()=>{window.saved={}}')
    cdp=page.context.new_cdp_session(page)
    observations={}
    originals={}
    old=None
    count=0
    for profile in PROFILES:
        for key,d,expected,box in scenarios(profile):
            name=profile+'/'+key
            ensure(name not in observations,name)
            status=request(page,pack(d))
            obs,screen=observe(page,cdp)
            if box:
                count+=1
                ensure(status=='ok' and obs['history']==count,(name,status,obs['history']))
                verify(name,obs,screen,expected,box)
                page.evaluate("()=>{window.previous=document.querySelector('#page').firstChild}")
                if profile=='Strict':
                    if key.startswith('map-'):
                        originals[key]=Image.open(BytesIO(screen)).convert("RGB").crop((96,48,480,144))
                        page.evaluate("key=>{saved[key]=previous.cloneNode(true)}",key)
                    if key in ('map-0-0','map-0-2','map-2-2','partial','no-theme-clear'):
                        (SCREENS/(key+'.png')).write_bytes(screen)
                old=obs
            else:
                ensure(status==expected and old==obs,(name,status,expected))
                ensure(page.evaluate("()=>previous===document.querySelector('#page').firstChild"),name)
            observations[name]={'status':status,'display':obs}
    ensure(count==44 and len(observations)==70,'incomplete set')
    compare(page,originals)
    print("Comparison: all 6 title crops pixel-identical")
    (OUT/'display.json').write_text(json.dumps(observations,indent=2)+'\n')
    print('Chromium',len(observations),'displayed',count,'retained',len(observations)-count)


def main():
    SCREENS.mkdir(parents=True,exist_ok=True)
    font=Path(subprocess.check_output(['fc-match','-f','%{file}','Liberation Sans'],text=True))
    ensure(sha256(font.read_bytes()).hexdigest()=='bade59d822652f76e6941aa87b40a87c13d1cc70db98ededb5011127efafd1d3','font')
    handler=partial(Static,directory=str(SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        Thread(target=server.serve_forever,daemon=True).start()
        origin='http://127.0.0.1:'+str(server.server_port)
        browser=api.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
        ensure(browser.version=='156.0.8078.79',browser.version)
        page=browser.new_page(viewport={'width':1280,'height':880},device_scale_factor=1,service_workers='block')
        errors=[]
        def route(r):
            if r.request.url not in [origin+p for p in ['/', '/view.js','/worker.js','/wasm.wasm']]:
                errors.append('unexpected request')
                return r.abort()
            r.continue_()
        page.context.route('**/*',route)
        page.on('pageerror',lambda exc: errors.append(str(exc)[:100]))
        page.goto(origin)
        page.wait_for_function('!!window.viewer',timeout=5000)
        ensure(page.evaluate('()=>[devicePixelRatio,visualViewport.scale,scrollX,scrollY]')==[1,1,0,0],'zoom')
        run(page)
        ensure(not errors,errors)
        browser.close()
        server.shutdown()


if __name__=='__main__':
    if sys.argv[1:]==['--before']:
        before()
    else:
        main()
