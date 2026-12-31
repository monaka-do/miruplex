"""Isolated S1 controls. SITE is a dedicated directory containing compiled assets only."""
import base64
import hashlib
import json
import os
import signal
import sys
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright
from a28_stream import large, q


def digest(data):
    return hashlib.sha256(data).hexdigest()


raw = q.package(large())
assert digest(raw) == 'd5f158f55c165405f350a69f18d879a679b99137622f341ba67a570e7fa7b118'
site = Path(os.environ['SITE'])
assets = {'/' + name: (site/name).read_bytes() for name in
          ('view.js', 'worker.js', 's1-reader.js', 's1-worker.js', 's1-protocol.js', 's1.wasm')}
assets['/'] = b"""<!doctype html><meta charset=utf-8><style>body{margin:0;background:white}
#page{width:960px;height:720px}</style><div id=page></div><script type=module>
import {S1Reader} from './s1-reader.js';
window.Cl=S1Reader;window.r=new Cl(document.querySelector('#page'))</script>"""


def report(name, value):
    print(json.dumps([name, value], ensure_ascii=False), flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path not in assets:
            return self.send_error(404)
        data = assets[self.path]
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Content-Type', 'application/wasm' if self.path.endswith('wasm')
                         else 'text/html' if self.path == '/' else 'text/javascript')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)


def timeout(*_):
    raise TimeoutError('supervisor')


@contextmanager
def case(browser, url, name):
    errors = []
    ctx = browser.new_context(viewport=dict(width=1440, height=900), device_scale_factor=1,
                              service_workers='block')

    def route(rt):
        if rt.request.url not in {url + path for path in assets} or rt.request.method != 'GET':
            errors.append('blocked')
            return rt.abort()
        rt.continue_()

    ctx.route('**/*', route)
    page = ctx.new_page()
    page.on('pageerror', lambda e: errors.append(e.name))

    def ev(script, arg=None):
        signal.alarm(35)
        try:
            return page.evaluate(script, arg)
        finally:
            signal.alarm(0)

    try:
        page.goto(url + '/')
        ev('s=>{window.d=Uint8Array.from(atob(s),c=>c.charCodeAt(0))}', base64.b64encode(raw).decode())
        yield page, ev
    finally:
        ctx.close()
        report(name + '-errors', errors)
        assert not errors


def finish(ev):
    ev('r.close()')
    s = ev('r.snapshot()')
    report('closed', s)
    assert s['phase'] == 'idle' and not any(s[k] for k in ('reserved','live','queue','history'))


def font_cancel(browser, url):
    with case(browser, url, 'font') as (_, ev):
        assert ev("r.open(d,2,2,'compatible')") == 'ok'
        result = ev("""async () => {
          const face = page.querySelector('svg'), notice = page.querySelector('[data-pptx-compatibility]');
          const before = r.snapshot(), gate = Promise.withResolvers(), reached = Promise.withResolvers();
          const load = document.fonts.load;
          document.fonts.load = function(...args) {
            reached.resolve();
            return gate.promise.then(()=>load.apply(this,args));
          };
          const next = r.page(1);
          await reached.promise;
          const waiting = r.snapshot();
          r.cancel();
          gate.resolve();
          const status = await next;
          document.fonts.load = load;
          return {before,waiting,status,after:r.snapshot(),same:!!face && !!notice &&
            face===page.querySelector('svg') && notice===page.querySelector('[data-pptx-compatibility]')};
        }""")
        report('font', result)
        finish(ev)
        assert result['same'] and result['status'] == 'cancelled'
        assert result['before']['load'] == 'compatible'
        for state in ('after', 'waiting'):
            for key in ('load','committed','history','position','compatibility','display'):
                assert result[state][key] == result['before'][key], (state, key)


def main(run):
    signal.signal(signal.SIGALRM, timeout)
    report('pins', {k: digest(v) for k,v in assets.items()} | {'input': digest(raw)})
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path='/usr/bin/chromium', headless=True,
                                         args=['--no-sandbox'])
            try:
                assert browser.version == '156.0.8078.79'
                run(browser, 'http://127.0.0.1:%d' % server.server_port)
            finally:
                browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main(font_cancel)
