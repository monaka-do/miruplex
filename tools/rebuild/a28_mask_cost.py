"""Offline A28 cost probe. Pinned fixture, foreground derivative, aggregate output only."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import zlib

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

import a2828_png as probe
from a28_raster_probe import ROOT, check

sys.path.insert(0, str(ROOT/'tests/rebuild'))
import a28_fg_browser as fg


# Compile the actual row reducer in isolation. Only the status plumbing is local.
# No change to Reader, worker or the admission policy.
WRAPPER = """
mod package {
    pub mod office {
        mod media {
            type Checked<T> = Result<T,u8>;
            const INVALID:u8=1;
            const LIMIT:u8=2;
            const UNSUPPORTED:u8=3;
            const BYTES:usize=512<<10;
            fn require(b:bool)->Checked<()> { if b { Ok(()) } else { Err(INVALID) } }
            fn consume<'a>(b:&mut &'a[u8],n:usize)->Checked<&'a[u8]> {
                require(b.len()>=n)?;
                let (a,t)=b.split_at(n);
                *b=t;
                Ok(a)
            }
            /* header */
            #[path="stream_bg.rs"] pub mod stream_bg;
        }
        pub fn run() {
            use std::io::{Read,Write};
            let mut mask=vec![0;960*540];
            std::io::stdin().read_exact(&mut mask).unwrap();
            let data=include_bytes!("source.png");
            let plane=media::stream_bg::decode(data,&mask,|_,_,_| Ok(())).unwrap();
            std::io::stdout().write_all(&plane).unwrap();
        }
    }
}
fn main() { package::office::run() }
"""


def build(folder, data=None):
    media = ROOT/'src/rebuild/src/package/office/media.rs'
    text = media.read_text()
    header = text[text.index('const SIGNATURE:'):text.index('pub(super) fn rgb_stream')]
    (folder/'source.png').write_bytes(probe.fixed() if data is None else data)
    (folder/'package/office/media').mkdir(parents=True)
    (folder/'package/office/media/stream_bg.rs').write_bytes((media.parent/'media/stream_bg.rs').read_bytes())
    (folder/'mask.rs').write_text(WRAPPER.replace('/* header */', header))
    deps = Path(os.environ.get('A2822_TARGET', probe.host.TARGET)).resolve()/'debug/deps'
    cmd = ['rustc','--edition=2021','-O','-Adead_code','-L',f'dependency={deps}',
           folder/'mask.rs','-o',folder/'mask']
    for name, version in [('flate2','1.1.11'), ('crc32fast','1.5.6')]:
        lib = next(p for p in sorted(deps.glob(f'lib{name}-*.rlib'))
                   if f'/{name}-{version}/src/' in (deps/(p.stem[3:]+'.d')).read_text())
        cmd.extend(['--extern',f'{name}={lib}'])
    subprocess.run(cmd,check=True,timeout=60)
    return folder/'mask'


def reduce(binary, mask):
    check(mask.shape == (540,960) and mask.dtype == np.uint8)
    p = subprocess.run(['prlimit','--as=67108864','--cpu=10','--core=0','--',binary],
                       input=mask.tobytes(),capture_output=True,timeout=15)
    check(p.returncode == 0 and not p.stderr and len(p.stdout) == 960*540*4)
    return np.frombuffer(p.stdout,np.uint8).reshape(540,960,4)


def cost(page, pixels):
    check(pixels.shape == (540,960,4) and pixels.dtype == np.uint8)
    rgba = pixels.view('<u4').reshape(540,960)
    check(not np.any((pixels[:,:,3] == 0) & (rgba != 0)))
    runs = 540 + int(np.count_nonzero(rgba[:,1:] != rgba[:,:-1]))
    colors = len(np.unique(rgba))
    # Compressed loopback test argument, not a proposed product transport.
    encoded = b64encode(zlib.compress(pixels.tobytes())).decode('ascii')
    passed = page.evaluate("""async encoded=>{
        const {imagePaths}=await import('/view.js');
        const input=Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
        const body=new Blob([input]).stream().pipeThrough(new DecompressionStream('deflate'));
        const bytes=new Uint8Array(await new Response(body).arrayBuffer());
        try {
            imagePaths([{width:960,height:540,alpha:true}],[bytes]);
            return true;
        } catch(error) {
            if(error instanceof RangeError && error.message==='image limit') return false;
            throw error;
        }
    }""",encoded)
    check(passed == (runs <= 32768 and colors <= 4096))
    return dict(runs=runs,colors=colors,transparent=int(np.count_nonzero(rgba == 0)),accepted=passed)


def reader(browser, origin, scale, errors):
    page = browser.new_page(viewport={'width':1440,'height':900},
                            device_scale_factor=scale,service_workers='block')
    allowed = {origin+p for p in ('/', '/worker.js','/view.js','/wasm.wasm')}

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('request')
            return r.abort()
        r.continue_()

    page.context.route('**/*',route)
    page.on('pageerror',lambda _:errors.append('page'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    return page


def capture(page, parts, raw, pos, scale):
    state = page.evaluate('([d,n])=>reader.openCompatible(new Uint8Array(d),2,n)',[list(raw),pos])
    check(state == 'ok')
    page.evaluate('document.fonts.ready')
    svg = page.locator('#page > svg')
    fg.check_slide(svg,parts,pos)
    svg.evaluate("""e=>{for(let el=e;el;el=el.parentElement)
        el.style.setProperty('background','transparent','important')}""")
    frames = {}
    for mode in ('all','withoutText','withoutTextOrStroke'):
        if mode == 'withoutText':
            svg.locator('[data-preset="textBox"]').evaluate_all('a=>a.forEach(n=>n.remove())')
        elif mode == 'withoutTextOrStroke':
            svg.locator('[stroke]').evaluate_all("a=>a.forEach(n=>n.setAttribute('stroke','none'))")
        with Image.open(BytesIO(svg.screenshot(omit_background=True))) as im:
            check(im.size == (960*scale,540*scale))
            frames[mode] = np.array(im.convert('RGBA'))[:,:,3].copy()
    check(frames['all'].max() == 255 and frames['withoutTextOrStroke'].max() < 255)
    return frames


def measure(page,binary,base,lo,hi):
    # DPR2 is a diagnostic hypothesis, not a visibility proof for DPR1.
    visible = hi != 255
    mask = sum((1<<n)*visible[n//2::2,n%2::2].astype(np.uint8) for n in range(4))
    full = mask == 0
    mixed = (mask != 0) & (mask != 15)
    hidden = lo == 255
    source = reduce(binary,mask)
    check(np.array_equal(np.all(source == 0,axis=2),full))
    both = source.copy()
    both[hidden] = 0
    screen = base.copy()
    screen[hidden] = 0
    conservative = base.copy()
    conservative[full | hidden | mixed] = 0
    return dict(opaqueSource=int(np.count_nonzero(~visible)), partial=int(mixed.sum()),
                sourceOnlyHidden=int(np.count_nonzero(full & ~hidden)),
                screenOnlyHidden=int(np.count_nonzero(hidden & ~full)),
                source=cost(page,source),sourceAndScreen=cost(page,both),
                screenOnly=cost(page,screen),zeroAny=cost(page,conservative))


def inspect(browser,server,binary):
    parts = fg.derivative()
    raw = fg.fg.pack(parts)
    base = np.frombuffer(probe.decode_fixed(),np.uint8).reshape(540,960,4)
    check(np.array_equal(base,reduce(binary,np.full((540,960),15,dtype=np.uint8))))
    errors = []
    origin = f'http://127.0.0.1:{server.server_port}'
    one,two = [reader(browser,origin,d,errors) for d in (1,2)]
    report = dict(browser=browser.version, wasm=fg.digest(fg.WASM.read_bytes()),
                  font=fg.font_identity()['sha256'],base=cost(one,base),slides={})
    check(report['base'] == dict(runs=32344,colors=288,transparent=0,accepted=True))
    # Independent negative controls: many fragments with two colors, then
    # too many colors in a small number of runs.
    noisy = np.zeros_like(base)
    noisy[:,:,3] = 255
    noisy[:,::2,0] = 255
    check(not cost(one,noisy)['accepted'])
    noisy[:,:,0] = 0
    palette = noisy.view('<u4').reshape(-1)
    palette[:4097] = np.arange(4097,dtype=np.uint32) + 0xff000000
    check(not cost(one,noisy)['accepted'])
    for pos in (1,4):
        lo = capture(one,parts,raw,pos,1)
        hi = capture(two,parts,raw,pos,2)
        result = {key:measure(one,binary,base,lo[key],hi[key]) for key in lo}
        check(result['withoutTextOrStroke']['sourceAndScreen'] == report['base'])
        report['slides'][pos] = result
    check(not errors and set(server.served) == {report['wasm']})
    return report


def main():
    site = fg.vertical.SITE
    with TemporaryDirectory(prefix='mask-',dir=ROOT/'target') as folder:
        binary = build(Path(folder))
        handler = partial(fg.CandidateHandler,directory=str(site))
        with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
            server.served = []
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                ci = os.environ.get('GITHUB_ACTIONS') == 'true'
                browser = api.chromium.launch(args=['--no-sandbox'],executable_path=(
                    None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
                report = inspect(browser,server,binary)
                browser.close()
            finally:
                server.shutdown()
    print(json.dumps(report,sort_keys=True))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    main()
