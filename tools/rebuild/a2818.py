"""A28-18: fixed A28-17 modules in an isolated Chromium document."""
import base64
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

import a2817


def main():
    script = Path(__file__).with_suffix('.js').read_text(encoding='utf-8')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME_BIN', '/usr/bin/chromium'))
        try:
            def probe(module, records):
                context = browser.new_context(offline=True, service_workers='block')
                try:
                    requests = []
                    origin = 'https://a2818.invalid/'

                    def intercept(route):
                        if route.request.url == origin and not requests:
                            requests.append(True)
                            route.fulfill(content_type='text/html', body='<!doctype html><body></body>')
                        else:
                            requests.append(False)
                            route.abort()

                    context.route('**/*', intercept)
                    page = context.new_page()
                    page.goto(origin)
                    data = base64.b64encode(module.read_bytes()).decode('ascii')
                    result = page.evaluate(script, [data, records])
                    a2817.host.check(requests == [True])
                    return dict(browser=browser.version, **result)
                finally:
                    context.close()

            a2817.trial(probe)
        finally:
            browser.close()


if __name__ == '__main__':
    main()
