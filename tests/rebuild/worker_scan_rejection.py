"""Additional rejection observations after the single scan review, using unchanged builds."""
from worker_image_scan import OUT, a5, b64encode, json, os, page_for, sample, site, sync_playwright


def observe(browser, name):
    results = []
    with site(name) as server:
        page = page_for(browser, server, name)
        for colors in (False, True):
            def show(over):
                return page.evaluate(a5.OPEN,[b64encode(sample(colors, over)).decode(),1,2])

            result, previous = show(False)
            assert result == 'ok'
            html = page.locator('#page').inner_html()
            assert html
            page.evaluate("""()=>{
                window.mutations=0;
                new MutationObserver(m=>window.mutations+=m.length).observe(
                    document.querySelector('#page'),{childList:true,subtree:true,attributes:true,characterData:true});
            }""")
            status, current = show(True)
            assert status == 'drawing:limit'
            assert page.evaluate('window.mutations') == 0
            assert html == page.locator('#page').inner_html()
            assert all(previous[k] == current[k] for k in ('display','history','committed','reserved'))
            assert not current['live'] and not current['queue']
            assert show(False)[0] == 'ok'
            results.append(['colors' if colors else 'runs',status,'preserved','recovered'])
        page.close()
    return results


with sync_playwright() as api, api.chromium.launch(executable_path=os.environ.get('CHROME_BIN')) as browser:
    data = {name: observe(browser,name) for name in ('old','new')}
    assert data['old'] == data['new']
    (OUT/'rejection.json').write_text(json.dumps(data))
    print(data)
