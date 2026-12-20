"""Independent synthetic interoperability samples. Run with PYTHONPATH=tests/ooxml.
Set OOXML_WRITER_PYTHON to a Python interpreter with the four writer packages.
"""
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect
from preview import Handler, SITE, COOKIE, ASSETS, OBSERVE

ROOT = Path(__file__).resolve().parents[2]
source = ROOT / 'evidence/release-next/interop.py'
WRITER = os.getenv('OOXML_WRITER_PYTHON', sys.executable)
NAMES = ['docx-paragraph.docx','docx-table.docx','openpyxl.xlsx','xlsxwriter.xlsx',
         'pptx-rect.pptx','pptx-text.pptx','three.pptx']


def check(page, name):
    preview = page.locator('#preview')
    expect(page.locator('#status')).to_have_attribute('data-state', 'ready', timeout=15000)
    text = preview.inner_text()
    if name.startswith('docx'):
        assert text.count('みなと') == 1
        cells = preview.locator('td').all_inner_texts()
        assert cells == (['', '72'] if 'table' in name else [])
        assert 'table' not in name or text.index('みなと') < text.index('72')
    if name.endswith('xlsx'):
        assert text.count('みなと') == 1
        rows = preview.locator('tr').evaluate_all('rows=>rows.map(r=>Array.from(r.cells,c=>c.innerText))')
        assert rows[1][1] == 'みなと' and rows[2][2] == '72'
    if name.endswith('pptx'):
        triple = name.startswith('three')
        count = 3 if triple else 1
        expect(preview.locator('svg polygon')).to_have_count(count)
        labels = [r for r in preview.locator('p').all_text_contents() if 'みなと' in r]
        assert labels == ([] if name.startswith('pptx-rect') else ['図形 '+('2' if triple else '1')+'　みなと'])
    assert page.evaluate('audit.leaks===0 && audit.violations===0 && audit.starts===audit.terminated')


def run():
    out = {'wasm':sha256((SITE/'engine.wasm').read_bytes()).hexdigest(), 'runs':[]}
    with TemporaryDirectory() as directory:
        cmd = '''
import sys
from pathlib import Path
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from pptx.dml.color import RGBColor
root=Path(sys.argv[1])
def capture(name, kind, buf, required):
    (root/(name+['','.docx','.xlsx','.pptx'][kind])).write_bytes(buf.getvalue())
# Reuse the exact synthesis of the independent ABI probe.
sys.path.insert(0, str(Path(sys.argv[2]).parent))
from interop import generate
generate(capture)
deck=Presentation()
page=deck.slides.add_slide(deck.slide_layouts[6])
for i in range(3):
    shape=page.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1+2*i), Inches(1), Inches(1), Inches(1))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string("335577")
    if i==1: shape.text="みなと"
deck.save(root/"three.pptx")
'''
        subprocess.run([WRITER,'-c',cmd,directory,str(source)],cwd=ROOT,stdout=subprocess.DEVNULL,check=True)
        assert sorted(f.name for f in Path(directory).iterdir())==sorted(NAMES)
        with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(SITE))) as server,sync_playwright() as pw:
            Thread(target=server.serve_forever,daemon=True).start()
            origin=f'http://127.0.0.1:{server.server_port}/'
            browser=pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
            try:
                out['chromium']=browser.version
                for width in (390,550,1100):
                    page=browser.new_page(viewport={'width':width,'height':840},service_workers='block')
                    page.context.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin,httpOnly=True)])
                    errors=[]
                    page.on("pageerror",lambda _:errors.append("pageerror"))
                    page.context.route("**/*",lambda route:route.continue_() if route.request.url in [origin+a for a in ASSETS] and route.request.method=='GET' else (errors.append("network"),route.abort()))
                    page.add_init_script(OBSERVE)
                    page.goto(origin)
                    page.on("filechooser", lambda _: None)
                    page.keyboard.press("Tab")
                    for name in NAMES:
                        expect(page.locator('#file')).to_be_focused()
                        with page.expect_file_chooser(timeout=5000) as chooser:
                            page.keyboard.press("Enter")
                        chooser.value.set_files(Path(directory)/name)
                        check(page,name)
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                        expect(page.get_by_role('status')).to_have_attribute('aria-atomic','true')
                        page.keyboard.press('Tab')
                        expect(page.locator('#clear')).to_be_focused()
                        page.keyboard.press('Enter')
                        expect(page.locator('#status')).to_have_attribute('data-state','idle')
                        assert not page.locator('#preview').text_content()
                        assert not errors
                        out['runs'].append(dict(width=width,name=name,passed=True))
                    page.close()
            finally:
                browser.close()
                server.shutdown()
    assert len(out["runs"])==21
    print(json.dumps(out,indent=2))


if __name__=='__main__':
    run()
