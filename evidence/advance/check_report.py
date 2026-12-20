"""Verify a standalone report with no network access."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys

with sync_playwright() as api:
    with api.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']) as browser:
        for width in [1280,390]:
            page=browser.new_page(viewport=dict(width=width,height=840))
            network=[]
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/*',lambda r:(network.append(r.request.url),r.abort()))
            page.set_content(Path(sys.argv[1]).read_text())
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert page.locator('article').count()==6
            assert page.locator('tbody').nth(0).locator('tr').count()==13
            assert page.locator('details tr').count()==35
            page.locator('summary').click()
            assert page.locator('details table').is_visible()
            for card in page.locator('article').all():
                for button in card.locator('label').all():
                    button.click()
                    shown=card.locator('figure:visible img')
                    assert shown.count()==1
                    shown.evaluate('img=>img.decode()')
                    assert shown.evaluate('img=>img.naturalWidth')==1280
                    assert shown.get_attribute('alt').endswith(button.text_content())
            assert not errors and not network
            print(width, 'offline',page.locator('img').count(),'captures')
            page.close()
