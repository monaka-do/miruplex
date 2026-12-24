"""A24. Read both sheets from the byte-pinned synthetic workbook."""
from a20_browser import (partial, ThreadingHTTPServer, json, os, subprocess, sys, mkdtemp, Thread,
    sync_playwright, CandidateHandler, ROOT, WASM, font_identity, vertical, digest)
from a22 import BOOK
from audit_stops import inputs,pinned

def inspect(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    folder = ROOT/'target/a24'
    folder.mkdir(parents=True, exist_ok=True)
    out = mkdtemp(prefix='screens-', dir=folder)
    out = ROOT/out
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), font=font_identity(),
                  viewport=[1200, 800], dpr=1, elements=[],
                  fonts=digest(b'\n'.join(sorted(subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines()))+b'\n'))
    page = browser.new_page(viewport={'width':1200, 'height':800}, device_scale_factor=1, service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda _:errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    raw=pinned(inputs())[BOOK]
    print(out.relative_to(ROOT),flush=True)
    from a17_2 import invoke
    from load_summary import OFFICE
    from PIL import Image
    doc=invoke(OFFICE,raw)
    assert doc==invoke(OFFICE,raw,'--compatible')
    assert doc['status']=='strict' and doc['retained'] and len(doc['pages'])==2
    report.update(screens={},reference=None)
    for i,section in enumerate(doc['pages'],1):
        status=page.evaluate('([d,i])=>reader.openSection(new Uint8Array(d),i,i)',[list(raw),i])
        assert status=='ok', status
        svg=page.locator('#page > svg')
        path=out/f'sheet{i}.png'
        png=svg.screenshot(path=path)
        image=Image.open(path).convert('RGB')
        nodes=svg.locator('svg[data-order]').evaluate_all("""nodes=>nodes.map(n=>{
            const r=n.getBoundingClientRect();
            const loc=n.ownerSVGElement.getBoundingClientRect();
            const glyphs=[...n.querySelectorAll('text')];
            return {row:+n.dataset.row,col:+n.dataset.column,
                rect:[r.x-loc.x,r.y-loc.y,r.width,r.height],
                text:glyphs.map(t=>t.textContent).join(''),
                fill:n.querySelector('rect').getAttribute('fill'),
                mark:n.querySelector('[data-conditional]')?.dataset.conditional,
                series:[...n.querySelectorAll('[data-chart]')].map(g=>g.dataset.chart)};
        })""")
        cells=charts=formulas=effects=0
        assert list(image.size)==section['size']
        for actual,model in zip(nodes,section['items'],strict=True):
            assert all(abs(x-y)<0.03 for x,y in zip(actual['rect'],model['rect'],strict=True))
            x,y,w,h=map(round,actual['rect'])
            if 'chart' in model:
                assert actual['series']==(['bar']*4+['line'] if charts==0 else ['doughnut'])
                assert len(image.crop((x+3,y+3,x+w-3,y+h-3)).getcolors(1<<20))>10
                charts+=1
                continue
            cells+=1
            formulas+=int('formula' in model['origin'])
            r,c=actual['row'],actual['col']
            assert (r,c)==(model['row'],model['col'])
            assert ''.join(actual['text'].split())==''.join(model['text'].split()),(i,r,c)
            assert len(image.crop((x+1,y+1,x+w-1,y+h-1)).getcolors(1<<20))>1,(i,r,c)
            if i==1 and 5<=r<=12:
                if c in range(2,8) or c==10:
                    assert actual.get('mark')==('light' if c==10 else 'bar')
                    effects+=1
                elif c in (8,11):
                    filled=c==8 or r in (6,8,9,10,11)
                    assert bool(model['fill'])==filled
                    assert actual['fill']==('#'+model['fill'] if filled else 'none')
                    effects+=int(filled)
        observed=[cells,formulas,charts,effects]
        if i==1:
            # TwoCell anchors overlap by 209 px. Test the actual paint order,
            # independently of the element count. No movement to expose data.
            assert svg.locator('[data-chart="bar"] rect').count()==28
            assert svg.locator('[data-chart="line"] circle').count()==6
            # A25. Excel 2019 PDF p.1, normalized against the plot grid (pt).
            # The last point is covered in paint but present in both vector paths.
            ys = svg.locator('[data-chart="line"] circle').evaluate_all(
                'nodes=>nodes.map(n=>n.cy.baseVal.value)')
            path_points = svg.locator('[data-chart="line"] path').evaluate(
                "p=>p.getAttribute('d').slice(1).split(' L').map(pair=>pair.split(',').map(Number))")
            assert all(abs(point[1]-y)<0.0001 for point,y in zip(path_points,ys,strict=True))
            grid = svg.locator('[data-chart="bar"] path').evaluate_all(
                'nodes=>nodes.map(n=>n.getBBox().y)')
            assert len(grid)==6 and max(grid)>min(grid)
            pdf = [350.44,401.40,386.28,419.51,406.20,400.20]
            projected = [340.62+(y-min(grid))*114.65/(max(grid)-min(grid)) for y in ys]
            error = max(abs(a-b) for a,b in zip(projected,pdf,strict=True))
            assert error <= 0.10, error
            ticks = svg.locator('[data-chart="bar"] text').all_text_contents()
            assert all(label in ticks for label in ('0','500','1,000','1,500','2,000','2,500'))
            report['axis_error_pt'] = error
            assert svg.locator('[data-chart="doughnut"] path').count()==8
            assert image.getpixel((530,400))==(255,255,255)
            assert image.getpixel((80,550))==(68,114,196)
            assert image.getpixel((730,400))==(68,114,196)
        report['screens'][str(i)]=dict(counts=observed,png=digest(png))
        print(i,observed)
    assert [v['counts'] for v in report['screens'].values()]==[[112,34,2,69],[4,1,0,0]]
    assert not errors and set(server.served)=={report['wasm']}
    report.update(input=digest(raw))
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__ == '__main__':
    if not __debug__:
        sys.exit('A24 requires assertions')
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            ci = os.environ.get('GITHUB_ACTIONS') == 'true'
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            inspect(browser,server)
            browser.close()
        finally:
            server.shutdown()
