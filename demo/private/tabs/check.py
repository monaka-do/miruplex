"""Exercise real release Workers on synthetic documents. Default server is loopback only."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import sys
from threading import Thread
from playwright.sync_api import sync_playwright, expect

from build import OUT, ROOT
sys.path.insert(0,str(ROOT/'tests/ooxml'))
from fixtures import excel

CASES={'docx':'直営店の営業報告', 'xlsx':'店舗別予実管理', 'pptx':'売上は計画を120万円上回る'}
FILES={'docx':'営業報告書','xlsx':'店舗別予実管理','pptx':'経営会議資料'}


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass


def exercise(browser, url, width, output, **options):
    assets=json.loads((OUT.parents[1]/'assets.json').read_text())
    allowed={url+('' if name=='index.html' else name) for name in assets}
    ctx=browser.new_context(viewport={'width':width,'height':900},service_workers='block',**options)
    errors=[]
    def guard(route):
        if route.request.method=='GET' and route.request.url in allowed:
            return route.continue_()
        errors.append('network')
        route.abort()
    ctx.route('**/*',guard)
    page=ctx.new_page()
    page.on('pageerror', lambda _:errors.append('pageerror'))
    page.add_init_script("""window.jobs={start:0,stop:0,peak:0};
    window.Worker=class extends Worker{
      constructor(...args){super(...args);jobs.peak=Math.max(jobs.peak,++jobs.start-jobs.stop)}
      terminate(){jobs.stop++;super.terminate()}
    };""")
    page.set_default_timeout(20000)
    assert page.goto(url).status==200
    start=page.evaluate("performance.timeOrigin")
    result=page.locator('#preview')
    status=page.locator('#status')
    names=page.get_by_role('tab')
    expect(names).to_have_count(3)
    def tab(ext):
        return page.locator('#tab-'+ext)
    sequence=[]
    def ready(ext):
        expect(status).to_have_attribute('data-state','ready',timeout=15000)
        expect(result).to_contain_text(CASES[ext])
        assert page.url==url and page.evaluate('performance.timeOrigin')==start
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        expect(page.locator('[aria-selected=true]')).to_have_count(1)
        expect(tab(ext)).to_have_attribute('aria-selected','true')
        expect(page.locator('[role=tabpanel]')).to_have_attribute('aria-labelledby','tab-'+ext)
        expect(page.locator('#name')).to_have_text('港町ロースタリー_'+FILES[ext]+'.'+ext)
        if ext=='docx':
            expect(result.locator('.word-page')).to_have_count(2)
            expect(result.locator('[role=heading]')).to_have_count(6)
            expect(result.locator('.word-header canvas, .word-footer canvas')).to_have_count(4)
            expect(result.locator('table')).to_have_count(2)
            expect(result.locator('td[rowspan="2"]')).to_have_text('準備')
            expect(result.locator('td[colspan="3"]')).to_contain_text('平均6分以内')
            expect(result.locator('.image-omitted')).to_have_count(0)
            expect(result.locator('.word-body canvas')).to_have_count(1)
            expect(page.locator('#omissions')).to_contain_text('書式')
        if ext=='xlsx':
            expect(result.locator('.sheet')).to_be_visible()
            expect(result).to_contain_text('2026-07-07')
            expect(result).to_contain_text('09:30')
            cells=result.locator('.sheet tbody tr').nth(13).locator('td')
            expect(cells.nth(2)).to_have_text('4120')
            expect(cells.nth(4)).to_have_text('103.0%')
        if ext=='pptx':
            expect(result.locator('polygon')).to_have_count(23)
            expect(result).to_contain_text('1,790万円')
        sequence.append(ext)
    office=page.locator('#office-view')
    native=page.locator('#native-view')
    picker=page.locator('#sample-part')
    def compare(ext,n):
        office.click()
        expect(page.locator('#reference p')).to_contain_text('LibreOffice',timeout=20000)
        canvases=page.locator('#reference canvas')
        expect(canvases).to_have_count(2 if ext=='docx' else 1)
        assert canvases.evaluate_all('(nodes)=>nodes.every(c=>c.width>=1440 && c.height>=810)')
        expect(result).to_be_hidden()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=output/f'{ext}-{n}-ref-{width}.png',full_page=True)
        native.click()
        expect(result).to_be_visible()
        expect(canvases).to_have_count(0)
    digests=json.loads((OUT.parents[1]/'reference/sources.json').read_text())
    for ext in CASES:
        if ext!='docx':
            tab(ext).click()
        ready(ext)
        if ext=='docx':
            formats=page.locator('#formats')
            expect(formats).to_be_hidden()
            for phrase in ('自動改ページは再現しません','再計算しません','軸・単位・凡例'):
                expect(page.locator('#file')).to_have_accessible_description(re.compile(phrase))
            summary=page.locator('.guide summary')
            summary.click()
            expect(formats).to_be_visible()
            summary.click()
            expect(formats).to_be_hidden()
            expect(tab(ext)).to_have_attribute('aria-selected','true')
            expect(result).to_contain_text(CASES[ext])
        page.screenshot(path=output/f'{ext}-{width}.png',full_page=True)
        with page.expect_download() as pending:
            page.locator('#save-sample').click()
        download=pending.value
        assert download.suggested_filename.endswith('.'+ext)
        assert sha256(download.path().read_bytes()).hexdigest()==digests[ext]
        compare(ext,1)
        if ext=='xlsx':
            picker.select_option('2')
            expect(result).to_contain_text('月別集計と店舗別評価')
            expect(result.locator('[rowspan="3"]')).to_have_count(2)
            expect(result).to_contain_text('43.4%')
            page.screenshot(path=output/f'xlsx-2-{width}.png',full_page=True)
            compare(ext,2)
        if ext=='pptx':
            picker.select_option('2')
            expect(result.locator('.slide-chart text.value')).to_have_text(['1200','1320','1480','1160','1370','1590'])
            expect(result.locator('.slide-chart rect.slide-bar')).to_have_count(6)
            expect(result.locator('.slide-chart text.legend')).to_have_text(['予算','実績'])
            expect(result.locator('polygon')).to_have_count(11)
            page.screenshot(path=output/f'pptx-2-{width}.png',full_page=True)
            compare(ext,2)
            office.click()
            picker.select_option('3')
            expect(page.locator('#reference canvas')).to_have_attribute('aria-label','運用変更案')
            native.click()
            expect(result.locator('svg foreignObject canvas')).to_have_count(1)
            expect(result).to_contain_text('画像の代替枠 0 個')
            expect(result.locator('polygon')).to_have_count(19)
            page.screenshot(path=output/f'pptx-3-{width}.png',full_page=True)
            compare(ext,3)
            tab(ext).focus()
    for key,ext in [('ArrowRight','docx'),('End','pptx'),('ArrowLeft','xlsx'),('Home','docx')]:
        page.keyboard.press(key)
        ready(ext)
        expect(tab(ext)).to_be_focused()
    page.evaluate("""() => {for (const ext of ['xlsx','pptx','docx','pptx','xlsx'])
        document.getElementById('tab-'+ext).click()}""")
    ready('xlsx')
    office.click()
    page.locator('#file').set_input_files(dict(name='local.xlsx',mimeType='application/octet-stream',buffer=excel()))
    expect(status).to_have_attribute('data-state','ready',timeout=15000)
    expect(result).to_contain_text('図書室の利用状況')
    expect(page.locator('#options')).to_be_visible()
    expect(page.locator('#compare')).to_be_hidden()
    expect(page.locator('#reference')).to_be_hidden()
    expect(result).to_be_visible()
    expect(page.locator('[aria-selected=true]')).to_have_count(0)
    tab('pptx').click()
    ready('pptx')
    expect(result).not_to_contain_text('図書室の利用状況')
    page.locator('#clear').click()
    expect(result).to_be_empty()
    expect(status).to_have_attribute('data-state','idle')
    expect(page.locator('[aria-selected=true]')).to_have_count(0)
    # The private viewer must never retry on its own or retain a stale selection.
    help_button=page.locator('#open-pptx')
    def failed(name, data):
        page.locator('#file').set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=data))
        expect(status).to_have_attribute('data-state','error')
    for name,data in [('empty.pptx',b''),('bad.docx',b'bad'),('bad.xlsx',b'bad')]:
        failed(name,data)
        expect(help_button).to_be_hidden()
    failed('broken.PPTX',b'bad')
    expect(help_button).to_be_visible()
    assert len(ctx.pages)==1 and page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.evaluate('window.open=()=>null')
    help_button.click()
    expect(page.locator('#pptx-retry a')).to_have_attribute('href','/')
    expect(page.locator('#pptx-retry')).to_be_visible()
    page.locator('#clear').click()
    expect(help_button).to_be_hidden()
    failed('broken.pptx',b'bad')
    expect(help_button).to_be_visible()
    expect(page.locator('#pptx-retry')).to_be_hidden()
    tab('docx').click()
    ready('docx')
    expect(help_button).to_be_hidden()
    metrics=page.evaluate('jobs')
    assert metrics['start']==metrics['stop'] and metrics['peak']==1 and not errors,(metrics,errors)
    ctx.close()
    return dict(width=width,sequence=sequence,references=7,downloads=3,sheets=2,slides=3,description=True,guide=True,custom=True,clear=True,pptxHelp=True,worker=metrics,errors=errors)


def run(browser, url, output, **options):
    if not __debug__:
        raise RuntimeError('assertions required')
    output.mkdir(exist_ok=True,parents=True)
    runs=[exercise(browser,url,width,output,**options) for width in (390,1100)]
    assets={f.name:sha256(f.read_bytes()).hexdigest() for f in OUT.iterdir()}
    assert assets==json.loads((OUT.parents[1]/'assets.json').read_text())
    (output/'results.json').write_text(json.dumps(dict(browser=browser.version,assets=assets,runs=runs),indent=2)+'\n')
    print('PASS samples, keyboard, rapid switching, local input, clear and recovery',[(r['width'],r['worker']) for r in runs])


if __name__=='__main__':
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(OUT.parent))) as srv,sync_playwright() as pw:
        Thread(target=srv.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.environ['CHROME_BIN'])
        run(browser,f'http://127.0.0.1:{srv.server_port}/ooxml/',OUT.parents[1]/'local')
        browser.close()
