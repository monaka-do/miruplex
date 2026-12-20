from playwright.sync_api import sync_playwright
from pathlib import Path
import sys
file = Path(sys.argv[1] if len(sys.argv)>1 else '/workspace/shared/downloads/Miruplex-R0.html').resolve()
with sync_playwright() as p:
 with p.chromium.launch(args=['--no-sandbox'],executable_path='/usr/bin/chromium') as browser:
  for w,h in [(1280,910),(375,760)]:
   page = browser.new_page(viewport=dict(width=w,height=h))
   issues = []
   page.on('pageerror',lambda e:issues.append(str(e)))
   page.on('request',lambda r:issues.append(r.url[:90]) if not r.url.startswith(('file:', 'data:')) else None)
   page.set_content(file.read_text())
   count=0
   for tab,n in [('Excel',3),('PowerPoint',2),('Word',3)]:
    page.get_by_role('button',name=tab,exact=True).click(timeout=3000)
    assert page.locator('#choice option').count()==n
    for opt in page.locator('#choice option').all():
     page.select_option('#choice',opt.get_attribute('value'))
     while True:
      page.evaluate("async()=>{await document.querySelector('#shot').decode();await new Promise(requestAnimationFrame)}")
      assert page.locator('#shot').bounding_box()['height']>50
      assert page.evaluate("document.body.scrollWidth<=innerWidth")
      if tab=='PowerPoint' and count==5:
       page.screenshot(path=f'target/rich/proof-{w}.png')
      if page.locator('#compare').is_visible():
       page.locator('#reference').click()
       page.evaluate("document.querySelector('#shot').decode()")
       assert page.locator('#shot').evaluate('img=>img.naturalWidth')==1100
       page.locator('#engine').click()
      count+=1
      if page.locator('#next').is_disabled():break
      page.locator('#next').click()
   page.locator('#prev').click()
   page.locator('#zoom').click()
   assert page.locator('#zoom').get_attribute('aria-pressed')=='true'
   assert count==14 and not issues,(count,issues)
   print(w,h,count,'OK')
   page.close()
