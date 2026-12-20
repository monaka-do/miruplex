"""Display the four real, fixed-size viewer results side by side for review."""
from browser import Static, partial, SITE, SHOTS, Thread, ThreadingHTTPServer, sync_playwright
from browser import components, pack, fixtures, ensure, request
from PIL import Image
from io import BytesIO


def compare():
    handler=partial(Static,directory=str(SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        Thread(target=server.serve_forever,daemon=True).start()
        browser=api.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1280,'height':880},device_scale_factor=1)
        page.goto('http://127.0.0.1:'+str(server.server_port))
        page.wait_for_function('!!window.viewer')
        page.evaluate("""()=>{
          const panel=document.createElement('div');
          panel.id='comparison';
          panel.style='display:grid;grid-template-columns:136px 384px 384px;gap:16px;align-items:center;font:600 17px Liberation Sans;color:#23314b;padding:24px;width:max-content;background:#f2f5fa';
          document.body.prepend(panel);
          for(const name of ['PowerPoint','Parent fill · Red','Parent fill · Blue']){
            const label=document.createElement('div');label.textContent=name;panel.append(label);
          }
        }""")
        for i,suffix in enumerate(('inherit','changed-parent','explicit','overridden')):
            key='Strict/p/'+suffix
            ensure(request(page,pack(components(key,fixtures()[key]['parts'])))=='ok',key)
            page.evaluate("""i=>{
              const panel=document.querySelector('#comparison');
              if(i%2===0){
                const label=document.createElement('div');label.textContent=i===0?'Inherited':'Explicit red';
                panel.append(label);
              }
              const frame=document.createElement('div');
              frame.style='width:384px;height:96px;overflow:hidden';
              const svg=document.querySelector('#page>svg').cloneNode(true);
              svg.style='margin-left:-96px;margin-top:-48px';
              frame.append(svg);panel.append(frame);
            }""",i)
        png=page.locator('#comparison').screenshot()
        image=Image.open(BytesIO(png)).convert('RGB')
        for x,y,color in [(190,75,'red'),(600,75,'blue'),(190,200,'red'),(600,200,'red')]:
            ensure(image.getpixel((x,y))==((204,0,0) if color=='red' else (0,0,204)),(x,y))
        (SHOTS/'inheritance.png').write_bytes(png)
        browser.close()
        server.shutdown()
        print('PPTX: 4 live views, red/blue/red/red')


if __name__=='__main__':
    SHOTS.mkdir(parents=True,exist_ok=True)
    compare()
