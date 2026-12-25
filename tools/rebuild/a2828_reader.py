"""A28-28 integration lab. Fixed offline site, no deployable input route."""
from base64 import b64encode
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

import a31
import a2823
from a28_raster_probe import check

ROOT = a2823.ROOT
SITE = ROOT/'target/rebuild-next/site'
HERE = Path(__file__).parent


def background():
    from a2828_png import decode_fixed
    # Independent reference: rasterize the fixed bar values in a 960x540
    # inspection window using integer local bounds, not a full slide oracle.
    plane = Image.frombytes('RGBA',(960,540),decode_fixed())
    visible = plane.copy()
    cover = ImageDraw.Draw(visible)
    bars = []
    for j,(color,values) in enumerate([('#81A4CD',[30,25,18,12]),('#1E2761',[26,2,6,11])]):
        for i,v in enumerate(values):
            width = 652.4/14
            h = 395.2*v/30
            x = round(48+163.1*(i+0.5)+(j-1)*width)
            y = round(443.2-h)
            bars.append(a31.rect(x,y,round(width),round(h),color))
            cover.rectangle((x,y,x+round(width)-1,y+round(h)-1),fill=(0,0,0,0))
    def mixed(image):
        return a31.scene(960,540,[a31.raster(a2823.plane(image)),*bars])
    expected = a31.reference(mixed(plane))
    masked = mixed(visible)
    check(a31.reference(masked)==expected)
    return dict(background=masked['layers'][0],bars=bars,expected=expected)


def control():
    sys.path.insert(0,str(ROOT/'tests/rebuild'))
    import a28
    files = a28.pictures()
    key = 'ppt/media/image-1-1.png'
    tile = Image.new('RGBA',(144,144),'#197855')
    ImageDraw.Draw(tile).rectangle((3,3,22,22),fill=(0,0,0,0))
    stream = BytesIO()
    tile.save(stream,'PNG')
    files[key] = stream.getvalue()
    def packed():
        return b64encode(a28.q.package(files)).decode()
    data = packed()
    files[key] = files[key][:-8]
    layers = [a31.rect(0,0,144,144,'#993333'),a31.raster(a2823.plane(tile)),
              a31.rect(64,8,10,100,'#f8e813')]
    scene = a31.scene(144,144,layers)
    expected = a31.reference(scene)
    del layers[1]['rgba']
    return dict(data=data,damaged=packed(),scene=scene,hash=expected,chart=background())


def main():
    assets = {
        '/':('text/html','<!doctype html><meta charset=utf-8><body>'),
        '/wasm.wasm':('application/wasm',(SITE/'wasm.wasm').read_bytes()),
        '/worker.js':('text/javascript',(SITE/'worker.js').read_text()),
        '/view.js':('text/javascript','\n'.join([(SITE/'view.js').read_text(),
            (HERE/'a31_pool.js').read_text(),'const trialDraw = '+(HERE/'a31_draw.js').read_text()+';',
            (HERE/'a2828_reader.js').read_text()]))}
    requests = []
    origin = 'https://a2828.invalid'
    def route(r):
        path = r.request.url.removeprefix(origin)
        requests.append(path)
        if path not in assets:
            return r.abort()
        mime,body = assets[path]
        r.fulfill(body=body,content_type=mime)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'))
        context = browser.new_context(offline=True,service_workers='block')
        context.route('**/*',route)
        page = context.new_page()
        page.goto(origin+'/')
        result = page.evaluate("async data=>(await import('/view.js')).exerciseReader(data)",control())
        check(set(requests)==set(assets))
        print(json.dumps(dict(browser=browser.version,result=result)))
        browser.close()


if __name__ == '__main__':
    main()
