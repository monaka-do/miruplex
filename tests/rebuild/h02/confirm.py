exec(open('verify.py').read().split('with sync_playwright()')[0])
import struct,zlib
assert struct.unpack('<II',gz[-8:])==(zlib.crc32(raw),len(raw))
try:gzip.decompress(gz[:-8]+bytes(8))
except gzip.BadGzipFile:pass
else:raise AssertionError()
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-background-networking'])
 a=b.new_page(viewport={'width':390,'height':844})
 a.set_default_timeout(8000)
 seen=[]
 a.on('response',lambda r:seen.append([mode,r.status,r.headers.get('content-encoding'),r.headers.get('content-length')]) if 'mixzip.wasm' in r.url else None)
 mode='stall'
 a.goto(url)
 a.wait_for_selector("#delivery button:enabled")
 a.click("#delivery button")
 assert a.locator("#open").is_disabled()
 a.wait_for_selector('#open:enabled')
 load(a,good)
 a.wait_for_timeout(230)
 assert a.locator('#delivery button').is_disabled()
 a.click('#close')
 a.wait_for_selector('#open:enabled')
 mode='gzip0'
 load(a,good);a.wait_for_selector('#go:enabled')
 a.wait_for_timeout(1200)
 assert a.locator('#page>svg').count()==1
 a.click('#close')
 mode='broken'
 a.reload();a.wait_for_selector('#open:enabled')
 load(a,good);a.wait_for_selector('#go:enabled')
 a.screenshot(path='confirm.png',full_page=True)
 report=dict(requests=seen,expected='reject',state=a.inner_text('#state'),diagnostic=a.inner_text('#actual'),why=a.inner_text('#why'),svg=a.locator('#page>svg').count(),trailer=gz[-8:].hex(),sent='00'*8,version=b.version)
 print(report)
 Path('confirm.json').write_text(json.dumps(report,ensure_ascii=False))
 b.close()
 assert report['svg']==0,'damaged trailer accepted'
