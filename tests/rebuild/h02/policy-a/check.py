from pathlib import Path
src=Path('verify.py').read_text().split('def case(')[0]
src=src.replace("if k=='broken':data=", """if k=='altered':
    enc='gzip'
    data=gzip.compress(raw[:-1]+bytes([raw[-1]^1]),mtime=0)
   if k=='broken':data=""").replace('time.sleep(.12)','time.sleep(.7)')
src=src.replace("if k=='alloc':",'''data+=b"""
const fetch0=fetch;
self.fetch=async(...args)=>{
 const r=await fetch0(...args);
 console.log('RESPONSE '+JSON.stringify([r.status,r.headers.get('Content-Encoding'),r.headers.get('Content-Length')]));
 return r;
};
const byob=ReadableStreamBYOBReader.prototype, read=byob.read;
let total=0;
byob.read=async function(...args){
 const x=await read.apply(this,args);
 if(total===2666941 && x.value?.byteLength) console.log('EXTRA');
 total+=x.value?.byteLength||0;
 if(x.done)console.log('EOF '+total);
 return x;
};
const dg=crypto.subtle.digest.bind(crypto.subtle);
crypto.subtle.digest=async(...args)=>{
 const pending=dg(...args);
 console.log('DISPATCH');
 const digest=await pending;
 console.log('SHA '+Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join(''));
 return digest;
};
"""
   if k=='late':data+=b"""const actual=crypto.subtle.digest;crypto.subtle.digest=async(...args)=>{const v=await actual(...args);await new Promise(r=>setTimeout(r,900));return v};"""
   if k=='alloc':''')
exec(src)
instrument=True
out=Path('policy-a')
assert gzip.decompress(gz)==raw
try:gzip.decompress(gz[:-8]+bytes(8))
except gzip.BadGzipFile:pass
else:raise AssertionError()
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-background-networking'])
 for k in ['plain','plain0','gzip','gzip0','broken','altered','cut','deflate','tail','late']:
  mode='plain'
  a=b.new_page(viewport={'width':390,'height':844})
  a.set_default_timeout(10000)
  logs=[]; errors=[]
  a.on('console',lambda msg: logs.append(msg.text))
  a.on('pageerror',lambda e:errors.append(str(e)))
  a.goto(url);a.wait_for_selector('#open:enabled')
  mode=k
  if k=='late':
   with a.expect_console_message(predicate=lambda x:x.text=='DISPATCH'):load(a,good)
   a.click('#close');a.wait_for_selector('#open:enabled')
  else:
   load(a,good);a.wait_for_selector('#go:enabled')
  svg=a.locator('#page>svg').count()
  why=a.inner_text('#why')
  if k!='late':a.click('#close')
  snap=a.evaluate('snap()')
  r=dict(case=k,version=b.version,logs=logs,errors=errors,svg=svg,why=why,closed=snap)
  (out/(k+'.json')).write_text(json.dumps(r,ensure_ascii=False))
  print(k,svg,why[-20:],logs[:1],snap['reserved'],flush=True)
  assert not errors and snap['reserved']==snap['live']==snap['queue']==0 and snap['executions']==snap['releases']==1
  http,enc,length=json.loads(next(s[9:] for s in logs if s.startswith('RESPONSE ')))
  assert http==200 and (length is None)==(k in ['gzip0','plain0','tail'])
  assert enc==('gzip' if k in ('gzip','gzip0','broken','altered','cut','deflate') else None)
  if k in ('plain','plain0','gzip','gzip0') or (k=='broken' and svg):
   assert svg==1 and logs.count('START')==1 and 'EOF 2666941' in logs and 'SHA '+hashlib.sha256(raw).hexdigest() in logs
  else:
   assert not svg and 'START' not in logs
   if k=='late':assert 'DISPATCH' in logs
   else:assert {'tail':'D49','altered':'D50'}.get(k,'D47') in why
   if k=='tail':assert 'EXTRA' in logs
  a.close()
 b.close()
