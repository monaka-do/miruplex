"""Exercise the private page with synthetic bytes only. Never log authentication."""
from pathlib import Path
from base64 import b64encode
import os,sys,json,threading,secrets
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from hashlib import sha256
from urllib.parse import urlparse

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'tests/rebuild'))
from formats import trials
inputs={k:d for k,d,_,_ in trials()}
live=sys.argv[1]=='live'
site=Path(sys.argv[2]).resolve()
candidate=sys.argv[1]=='candidate'
evidence=site.parent/'shots' if candidate else root/'target/evidence/file-limit'
evidence.mkdir(parents=True,exist_ok=True)
pagination=(root/'target/paginate' if candidate else root/'tests/fixtures/paginate')
continued=json.loads((pagination/'result.json').read_bytes())['checks']['widow']
wf=root/'tests/fixtures/wordflow'
report=json.loads((wf/'report/checked.json').read_bytes())
plan=json.loads((wf/'result.json').read_bytes())['checks']['plan']
secret=Path('/workspace/Miruplex-password.txt').read_text().strip() if live else secrets.token_urlsafe(32)
proof=json.loads((site.parent/'new.json').read_bytes())
headers=json.loads((site.parent/'headers.json').read_bytes())
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,**kw,directory=site)
    def log_message(self,*a):pass
    def do_GET(self):
        if self.headers.get('Authorization')!='Basic '+b64encode(('miruplex:'+secret).encode()).decode():
            self.send_response(401)
            self.send_header('WWW-Authenticate','Basic realm="Miruplex"')
            self.end_headers()
        else:super().do_GET()
    def end_headers(self):
        for k,v in headers.items():self.send_header(k,v)
        super().end_headers()
if live:
    host='https://miruplex-private.kikd.dev'
else:
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    host='http://127.0.0.1:'+str(server.server_address[1])
def test(browser,width):
    context=browser.new_context(viewport=dict(width=width,height=910),service_workers='block',
                                http_credentials=dict(username='miruplex',password=secret,origin=host))
    errors=[]
    loaded=set()
    def intercept(r):
        url=r.request.url
        if url.startswith(host+'/') and r.request.method=='GET' and not urlparse(url).query:
            r.continue_()
        else:
            errors.append('network')
            r.abort()
    context.route('**/*',intercept)
    page=context.new_page()
    page.on('pageerror',lambda e:errors.append(type(e).__name__))
    blocked=[]
    def console(event):
        if 'Content Security Policy' not in event.text: return
        # The edge can inject its analytics tag. External fetches remain forbidden.
        if live and event.text.startswith("Loading the script 'https://static.cloudflareinsights.com/beacon.min.js/") and 'violates' in event.text:
            blocked.append('blocked edge analytics')
        else: errors.append('unexpected CSP violation')
    page.on('console',console)
    analytics=[]
    def request(req):
        if req.url.startswith(host+'/'): return
        if live and req.url.startswith('https://static.cloudflareinsights.com/beacon.min.js/'):
            analytics.append(req)
        else: errors.append(('external attempt',urlparse(req.url).hostname))
    page.on('request',request)
    page.on('response',lambda r:errors.append('external response') if not r.url.startswith(host+'/') else None)
    def response(r):
        path=urlparse(r.url).path
        if r.status==200 and path.startswith('/ooxml/next/'): loaded.add(path)
        if r.status>=400 and r.status!=401 and path!='/favicon.ico':errors.append((path,r.status))
    page.on('response',response)
    page.set_default_timeout(38000)
    assert page.goto(host+'/ooxml/').status==200
    link=page.locator('a[href="/ooxml/next/"]')
    link.wait_for()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.locator('#file:enabled').wait_for()
    link.click()
    page.wait_for_url(host+'/ooxml/next/')
    shots={}
    def check(text,key=None,result='ready'):
        page.wait_for_selector('#status[data-state="'+result+'"]')
        assert page.locator('#page').text_content()==text,(key,result,'text')
        assert not errors,errors
        assert all(r.failure and 'CSP' in r.failure.upper() for r in analytics), [r.failure for r in analytics]
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        if key:
            fn=f'{sys.argv[1]}-{width}-{key}.png'
            page.evaluate('window.scrollTo(0,0); document.activeElement?.blur()')
            page.mouse.move(0,0)
            shots[key]=sha256(page.screenshot(path=evidence/fn)).hexdigest()
    check('HEAD2SUB2','pptx')
    # A23. Opt in only after the selected PPTX has failed strict parsing.
    deck, = (root/'tests/fixtures/office-testset').glob('pptx-02*.pptx')
    assert sha256(deck.read_bytes()).hexdigest()=='6cb576b86c98b94f9c57b25c3fd0ba929de45f55feef3dcddfb4d7c73d0dbc72'
    button=page.locator('#compatible')
    page.locator('#file').set_input_files(str(deck))
    check('',result='error')
    assert button.is_visible()
    button.click()
    for step,n in enumerate((1,2,3,4,3)):
        page.wait_for_selector('#status[data-state="ready"]')
        assert page.locator('#position').inner_text()==f'スライド {n}'
        assert page.locator('[data-pptx-compatibility]').is_visible()
        assert page.locator('#page svg[data-order]').count()==[5,17,17,25][n-1]
        assert not button.is_visible() and not errors
        if n==3:
            text=page.locator('#page [data-order="14"] text')
            assert list(map(len,text.all_text_contents()))==[10,4]
            assert not page.locator('#page [textLength]').count()
            # The pagination manifest covers its original 11 captures.
            if not candidate:
                shots['a23']=sha256(page.locator('#page').screenshot(path=evidence/f'{sys.argv[1]}-{width}-a23.png')).hexdigest()
        if step==4:
            break
        back=n==4
        if back:
            page.click('#next')
            page.wait_for_selector('#status[data-state="error"]')
            assert page.locator('#next').is_disabled(),page.locator('#status').inner_text()
            assert page.locator('#position').inner_text()=='スライド 4'
            assert page.locator('#page svg[data-order]').count()==25
            assert page.locator('[data-pptx-compatibility]').is_visible()
        page.click('#prev' if back else '#next')
    page.locator('#file').set_input_files(str(deck))
    check('',result='error')
    assert button.is_visible() and not page.locator('[data-pptx-compatibility]').count()
    page.click('#clear')
    check('',result='idle')
    assert not button.is_visible()
    page.click('[data-kind="P1"]')
    check('HEAD2SUB2')
    page.click('#next')
    check('HEAD1SUB1')
    page.select_option('#sample','1')
    check('HEAD1SUB1')
    assert page.locator('#page text').first.get_attribute('font-weight')=='700'
    page.select_option('#sample','3')
    check('HEAD1SUB1','rotation')
    assert 'rotate(180' in page.locator('#page svg[data-kind]').first.get_attribute('transform')
    page.click('[data-kind="X1"]')
    check('09','excel')
    page.select_option('#sample','1')
    check('9')
    page.click('#next')
    check('731')
    page.select_option('#sample','2')
    check('09')
    page.click('#next')
    check('09',result='error')
    assert '非表示' in page.locator('#status').inner_text()
    page.click('[data-kind="D1"]')
    def word(fixture,pos,key=None,result='ready'):
        rows=fixture['pages'][pos-1]['elements']
        lines=[line for item in rows for line in item['lines']]
        check(''.join(l['text'] for l in lines),key,result)
        shown=page.evaluate("""()=>{
            const root=document.querySelector('#page>svg'), inverse=root.getScreenCTM().inverse();
            return [...root.querySelectorAll('text')].map(t=>{
                const m=inverse.multiply(t.getScreenCTM());
                return [t.textContent,m.a*t.x.baseVal.getItem(0).value+m.e,m.a,t.hasAttribute('textLength')];
            });
        }""")
        assert len(shown)==len(lines)
        for (text,x,scale,forced),line in zip(shown,lines,strict=True):
            assert text==line['text'] and abs(x-line['x'])<.05 and abs(scale-1)<.001 and not forced,(pos,key,x,line['x'])
        assert page.locator('#position').text_content().startswith('ページ '+str(pos))
    word(plan,1,'plan')
    page.click('#next')
    word(plan,2,'plan-2')
    page.click('#prev')
    word(plan,1)
    page.select_option('#sample','1')
    word(report,1,'report')
    page.click('#next')
    word(report,2,'report-2')
    page.select_option('#sample','2')
    check('期限明日','word')
    page.select_option('#sample','5')
    check('前検体')
    page.select_option('#sample','6')
    check('前')
    page.click('#zoom')
    assert page.locator('#page>svg').bounding_box()['width']==960
    page.click('#zoom')
    for k,ext,want in [('P1/Strict/base','pptx','HEAD2SUB2'),('D1/Transitional/field','docx','前保存後'),('X1/Strict/sparse','xlsx','09')]:
        page.locator('#file').set_input_files(dict(name='example.'+ext,mimeType='application/octet-stream',buffer=inputs[k]))
        check(want)
    page.locator('#file').set_input_files(dict(name='test.docx',mimeType='application/octet-stream',buffer=b'not a document'))
    check('',result='error')
    page.click('[data-kind="P1"]')
    page.click('[data-kind="D1"]')
    word(plan,1)
    page.locator('#file').set_input_files(str(wf/'report/Miruplex-Wordflow.docx'))
    word(report,1)
    page.click('#next')
    word(report,2)
    page.click('#prev')
    word(report,1)
    flowfile = pagination/'Miruplex-Pagination.docx'
    assert sha256(flowfile.read_bytes()).hexdigest()==continued['sha256']
    page.locator('#file').set_input_files(str(flowfile))
    for i,direction in enumerate([None,'next','next','prev','prev','next']):
        if direction:
            page.click('#'+direction)
        pos=[1,2,3,2,1,2][i]
        word(continued,pos,'auto-'+str(pos) if i<3 else None)
        assert page.locator('#prev').is_disabled()==(pos==1)
        if i==2:
            page.click('#next')
            word(continued,3,result='error')
            assert page.locator('#next').is_disabled()
        if i>=2:
            assert page.locator('#position').text_content()==f'ページ {pos} / 3'
    if width==1100:
        from section_limits import exercise
        def capture(key):
            if not candidate:
                page.evaluate('window.scrollTo(0,0); document.activeElement?.blur()')
                page.mouse.move(0,0)
                page.screenshot(path=evidence/f'{sys.argv[1]}-{key}.png',full_page=True)
        exercise(page,inputs,check,capture)
    page.click('#clear')
    check('',result='idle')
    page.goto(host+'/ooxml/next/#word')
    page.reload()
    word(plan,1)
    page.goto(host+'/ooxml/next/#report')
    page.wait_for_function("document.getElementById('title').textContent==='Wordの検証レポート'")
    word(report,1)
    assert loaded=={'/ooxml/next/'+n for n in ('','ui.css','ui.js','view.js','worker.js','wasm.wasm')},loaded
    context.close()
    print('OK',width,len(shots),'screens','blocked analytics notices',len(blocked),flush=True)
    return shots
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=None if os.environ.get('GITHUB_ACTIONS')=='true' else os.getenv('CHROME_BIN','/usr/bin/chromium'),args=['--no-sandbox'],
        proxy={'server':os.environ['HTTPS_PROXY']} if live and os.getenv('HTTPS_PROXY') else None)
    data={'browser':browser.version,'screens':{str(w):test(browser,w) for w in [390,1100]}}
    browser.close()
if not live:server.shutdown()
(evidence/(sys.argv[1]+'.json')).write_text(json.dumps(data,indent=2))
if live:
    assert data==json.loads((evidence/'local.json').read_text()),'screen mismatch'
    print('All local and remote screenshots match')
