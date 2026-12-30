from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from playwright.sync_api import sync_playwright
import time,threading,hashlib,psutil,gzip,json,sys
import a28_png_mixed as m,zip_u01 as z
base=Path('../preview-f060098/trial')
site=Path('site')
raw=(site/'mixzip.wasm').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='1aa6b107044f780b796ffcede5aa46f6497b9d14e6d12928f81e9af7bbc0af99'
gz=gzip.compress(raw,mtime=0)
import subprocess
br=subprocess.check_output(['node','-e',"process.stdout.write(require('zlib').brotliCompressSync(Buffer.from('test')))" ])
doc=z.parts(m.t.q.package(m.t.sample(m.layer()+m.BULLETS)))
good=z.archive(doc,6,z.hint())
bad=z.archive(doc,1,b'')
mode='plain'
root=site
instrument=False
class H(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  try:self.send()
  except (BrokenPipeError,ConnectionResetError):pass
 def send(self):
  k=mode
  name=self.path.split('?')[0].lstrip('/') or 'index.html'
  if name not in ['index.html','mixzip.wasm'] and name not in [p.name for p in root.glob('*-h0?.js')]:return self.send_error(404)
  data=(root/name).read_bytes()
  if name.endswith('wasm'):
   if k=='stall':time.sleep(.6)
   enc={'br':'br','chain':'gzip, gzip'}.get(k,'gzip' if k in ('gzip','gzip0','broken','cut','deflate') else '')
   if enc:data=gz
   if k=='br':data=br
   if k=='chain':data=gzip.compress(gz)
   if k=='broken':data=gz[:-8]+bytes(8)
   if k=='deflate':data=gz[:10]+b'\x07'+gz[11:]
   if k=='cut':data=gz[:5000]
   if k=='hash':data=b'X'+data[1:]
   if k=='short':data=data[:-1]
   if k in ('long','tail'):data+=b'X'
   self.send_response(206 if k=='partial' else 200)
   self.send_header('Content-Type','text/plain' if k=='mime' else 'application/wasm')
   if enc:self.send_header('Content-Encoding',enc)
   if k not in ('plain0','gzip0','short','long','tail'):
    self.send_header('Content-Length',str({'over':8388609,'zero':0,'cut':len(gz),'wrong':len(raw)-1}.get(k,len(data))))
   self.end_headers()
   if k in ('stall','timeout'):time.sleep(34 if k=='timeout' else 1)
   if k=='tail':
    self.wfile.write(raw);self.wfile.flush();time.sleep(.12);data=b'X'
   self.wfile.write(data)
   return
  if instrument and name=='worker-h02.js':
   data=b"""const orig=WebAssembly.instantiate;
WebAssembly.instantiate=(...args)=>{console.log('START');return orig(...args)};
"""+data
   if k=='alloc':data+=b"\nglobalThis.Uint8Array=new Proxy(Uint8Array,{construct(t,a){if(a[0]===2666941)throw RangeError();return Reflect.construct(t,a)}});"
   if k=='nodigest':data+=b"\ncrypto.subtle.digest=()=>Promise.reject(Error());"
   if k=='cancelhash':data+=b"\nconst d=crypto.subtle.digest.bind(crypto.subtle);crypto.subtle.digest=async(...a)=>{console.log('HASH');await new Promise(r=>setTimeout(r,650));return d(...a)};"
  if instrument and name=='app-h02.js':data+=b'\nwindow.snap=()=>reader.snapshot();'
  if instrument and name=='view-h02.js' and k=='busy':data=data.replace(b'const budget = 256 * mib;',b'const budget = 2 * mib;')
  self.send_response(200)
  self.send_header('Content-Type','application/javascript' if name.endswith('js') else 'text/html')
  self.send_header('Cache-Control','no-store')
  self.end_headers();self.wfile.write(data)
server=ThreadingHTTPServer(('127.0.0.1',0),H)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:%d/'%server.server_port
def sample():
 out={}
 for p in psutil.Process().children(recursive=True):
  try:
   if 'chromium' in p.name():
    t=p.cpu_times()
    out[p.pid]=[p.memory_info().rss,t.user+t.system]
  except psutil.Error:pass
 return out
def load(a,data):
 a.fill('#num','2')
 a.set_input_files('#file',dict(name='synthetic.pptx',mimeType='application/vnd.openxmlformats-officedocument.presentationml.presentation',buffer=data))
def case(b,k,expected='',old=False,inst=False):
 global mode,root,instrument
 mode=k;root=base if old else site;instrument=inst
 key=('H01-' if old else 'H02-')+k
 a=b.new_page(viewport={'width':390,'height':844})
 logs=[]; errors=[]
 a.on('console',lambda msg:logs.append(msg.text))
 a.on('pageerror',lambda e:errors.append(str(e)))
 a.set_default_timeout(37000 if k=='timeout' else 7000)
 if inst and k!='busy':mode='plain'
 a.goto(url);a.wait_for_selector('#delivery button:enabled')
 hdr=a.inner_text('#delivery')
 if not old:
  a.click('#delivery button')
  a.wait_for_selector('#delivery button:enabled')
  assert a.locator('#open').is_enabled()
 mode=k
 pre=sample();t=time.monotonic()
 samples=[];end=threading.Event()
 def watch():
  while not end.wait(.04):samples.append(sample())
 th=threading.Thread(target=watch,daemon=True);th.start()
 if k=='cancelhash':
  with a.expect_console_message(predicate=lambda msg:msg.text=='HASH'): load(a,good)
 else:load(a,bad if k=='zip' else good)
 if k in ('stall','cancelhash'):
  if k=='stall':a.wait_for_timeout(180)
  assert a.locator('#delivery button').is_disabled()
  a.click('#close')
  a.wait_for_selector('#open:enabled')
  a.wait_for_timeout(1050)
 else:a.wait_for_selector('#go:enabled')
 end.set();th.join()
 elapsed=round(time.monotonic()-t,3);post=sample()
 why=a.inner_text('#why'); state=a.inner_text('#state')
 svg=a.locator('#page>svg').count()
 print(key,elapsed,state,why[-45:],logs.count('START'),errors,flush=True)
 assert not errors
 if expected:
  if expected not in why+state or svg:
   a.screenshot(path=key+'-failed.png',full_page=True)
   Path(key+'-failure.json').write_text(json.dumps(dict(key=k,expected=expected,observed=why+state,starts=logs.count('START'),headers=hdr,svg=svg,snap=a.evaluate('window.snap?.()'),version=b.version),ensure_ascii=False))
  assert expected in why+state and not svg,(k,expected,why,state)
 else:
  assert svg==1 and 'Item' in a.inner_text('#page')
  assert ('gzip' in hdr)==k.startswith('gzip')
  assert ('Content-Length\n指定なし' in hdr)==k.endswith('0')
 if inst:assert logs.count('START')==int(k=='zip')
 if k in ('gzip0','plain','hash'):a.screenshot(path=key+'.png',full_page=True)
 a.click('#close') if a.locator('#close').is_enabled() else None
 a.wait_for_timeout(220)
 snap=a.evaluate('window.snap?.()')
 if inst:assert snap['reserved']==snap['live']==snap['queue']==0 and snap['executions']==snap['releases'],snap
 after=sample()
 record=dict(key=key,headers=hdr,status=state,reason=why,starts=logs.count('START') if inst else None,snapshot=snap,elapsed=elapsed,before=pre,during=samples,post=post,closed=after,version=b.version)
 Path(key+'.json').write_text(json.dumps(record,ensure_ascii=False))
 if k in ('stall','cancelhash','timeout'):
  mode='gzip0';load(a,good);a.wait_for_selector('#go:enabled')
  assert a.locator('#page>svg').count()==1
  a.click('#close');assert a.evaluate('snap().reserved')==0
 a.close()
failed=[]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-background-networking'])
 if 'normal' in sys.argv:
  case(b,'plain',old=True);case(b,'gzip0','D42',old=True);case(b,'zip','D1',old=True)
  for k in ['plain','plain0','gzip','gzip0']:case(b,k)
 if 'negative' in sys.argv:
  for k,v in dict(zip='D1',zero='D43',over='D43',wrong='D43',partial='D45',mime='D45',br='D42',chain='D42',broken='D47',deflate='D47',cut='D47',short='D49',long='D49',tail='D49',hash='D50',alloc='D48',nodigest='D46',busy='viewer:busy',stall='閉じました',cancelhash='閉じました',timeout='worker:timeout').items():
   if 'from' not in sys.argv or list(sys.argv).index('from')+1<len(sys.argv) and k==sys.argv[-1]:
    if 'from' in sys.argv:sys.argv.remove('from')
    try:case(b,k,v,inst=True)
    except Exception as e:
     failed.append(k)
     print('FAIL',k,str(e)[:230],flush=True)
     for c in b.contexts:c.close()
 b.close()

assert not failed,failed
