from pathlib import Path
import sys, subprocess, json
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from functools import partial
from hashlib import sha256
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path.cwd()/'tools/rebuild'))
import measure_pptx as p


def digest(data):
    return sha256(data).hexdigest()


class Local(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def sample(task, reference):
    if task != '15':
        raise ValueError(task)

    b = p.base()[1]
    unit = p.edit(b, p.L, 'x="685800"', 'x="914400"')
    cases = {c.rule:c.parts for c in p.cases() if c.axis == 'office'}
    return {k:p.package((unit if k == 'unit' else b) if reference else cases[k])
            for k in ('unit', 'defaultSize', 'conformance', 'firstSlide')}


def run(task, reference=False):
    site = Path('target/rebuild-next/site')
    out = Path('target') / ('a'+task+'-screen')
    out.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Local, directory=str(site)))
    Thread(target=server.serve_forever, daemon=True).start()
    origin = 'http://127.0.0.1:'+str(server.server_port)
    report = dict(wasm=digest((site/'wasm.wasm').read_bytes()),
                  fonts=digest(subprocess.check_output(['fc-list'])))
    with sync_playwright() as api:
        browser=api.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        report['browser']=browser.version
        page=browser.new_page(viewport={'width':1200,'height':800},device_scale_factor=1)
        page.route('**/*', lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
        page.goto(origin+'/#reader')
        page.wait_for_function('!!window.reader')
        for i,(key,data) in enumerate(sample(task, reference).items(), 1):
            status=page.evaluate('async ([d,i])=>reader.openSection(new Uint8Array(d),i,1)', [list(data),i])
            rows=page.evaluate("""()=>Array.from(document.querySelectorAll('#page text'), t=>{
                const {x,y,width,height}=t.getBoundingClientRect();
                return [t.textContent,x,y,width,height]})""")
            print(task,key,status,str(rows)[:130])
            assert rows
            image=page.screenshot(path=out/(key+'.png'))
            report[key]=dict(input=digest(data),rows=rows,screen=digest(image))
        browser.close()
    server.shutdown()
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    run(sys.argv[1], '--reference' in sys.argv)
