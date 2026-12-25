"""CT-371. Offline diagnostic only. Compare the same-grid composite to both prior references."""
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import mkdtemp, TemporaryDirectory
from threading import Thread

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

import a28_compare as bench
from a28_compare_mask import _bits, _rows
import a28_fixed as fixed
from a28_compare import check, fg, trial, ROOT


def capture(page, parts, raw, pos, scale):
    check(page.evaluate('([d,n])=>reader.openCompatible(new Uint8Array(d),2,n)',[list(raw),pos])=='ok')
    page.evaluate('document.fonts.ready')
    fg.check_slide(page.locator('#page > svg'),parts,pos)
    svg = page.locator('#page > svg')
    svg.evaluate("""e=>{for(let el=e;el;el=el.parentElement)
        el.style.setProperty('background','transparent','important')}""")
    with Image.open(BytesIO(svg.screenshot(omit_background=True))) as im:
        check(im.size == (960*scale, 540*scale))
        return np.array(im.convert('RGBA'))


def mix(front, back):
    # Two rows. Straight alpha over opaque RGB8, single half-up rounding.
    a = front[..., 3:].astype(np.uint32)
    s = front[..., :3]*a + back*(255-a)
    return ((s.reshape(2,960,2,3).sum(axis=(0,2))+510)//1020).astype(np.uint8)


def compose(front, hidden):
    rows = _rows(trial.probe.fixed())
    rgb = np.empty((540,960,3), np.uint8)
    partial = hidden_changes = screen_changes = 0
    for y in range(540):
        back = np.stack([next(rows),next(rows)]).reshape(2,1920,3)
        f = front[2*y:2*y+2]
        a = f[...,3]
        rgb[y] = mix(f,back)
        changed = back.copy()
        changed[a == 255] ^= 255
        hidden_changes += int((a == 255).sum())
        check(np.array_equal(rgb[y],mix(f,changed)))
        translucent = (a > 0) & (a < 255)
        black, white = back.copy(), back.copy()
        black[translucent] = 0
        white[translucent] = 255
        partial += int(np.any(mix(f,black) != mix(f,white),axis=1).sum())
        # Old screen mask is an independent constraint. Do not publish a
        # candidate that discloses any of those samples under that contract.
        low = np.broadcast_to(hidden[y].repeat(2),a.shape)
        black, white = back.copy(), back.copy()
        black[low] = 0
        white[low] = 255
        screen_changes += int(np.any(mix(f,black) != mix(f,white),axis=1).sum())
    check(next(rows,None) is None and hidden_changes and partial)
    return rgb, dict(hiddenMutations=hidden_changes, nativeDiff=0,
                     translucentControl=partial, screenControl=screen_changes)


def inspect(browser, server, out):
    parts, raw = fixed.inputs()
    errors = []
    origin = f'http://127.0.0.1:{server.server_port}'
    one,two = [trial.reader(browser,origin,d,errors) for d in (1,2)]

    masks,hidden = {},{}
    def verify(native, screen):
        fixed.masks(native,screen)
        masks.update(native)
        hidden.update(screen)
    with TemporaryDirectory(dir=out) as tmp:
        base, masked, privacy = bench.surfaces(one,two,trial.build(Path(tmp)),foreground=raw,verify_masks=verify)
    one.evaluate(bench.SETUP)
    result = dict(browser=browser.version, font=fg.font_identity()['sha256'],
                  wasm=fg.digest(fg.WASM.read_bytes()), privacy=privacy, slides={})
    for pos in (1,4):
        one.evaluate("()=>host.style.display='none'")
        lo = capture(one,parts,raw,pos,1)
        hi = capture(two,parts,raw,pos,2)
        check(np.array_equal(lo[...,3]==255,hidden[pos]))
        check(np.array_equal(_bits(hi[...,3]!=255),masks[pos]))
        bench.layer(one,pos,raw,parts)
        one.evaluate("()=>host.style.display='block'")
        prior = bench.reference(one,pos,base)
        safe = bench.reference(one,pos,masked[pos])
        delta = np.any(prior!=safe,axis=2)
        hole = (masks[pos]==0) & ~hidden[pos]
        mixed = (masks[pos]!=0) & (masks[pos]!=15) & ~hidden[pos]
        candidate, counts = compose(hi,hidden[pos])
        rgba = np.dstack([candidate,np.full((540,960),255,np.uint8)])
        buf = BytesIO()
        Image.fromarray(candidate).save(buf,'PNG')
        result['slides'][pos] = dict(**counts, uncovered=int(hole.sum()),
            lost=int((hole & delta).sum()), mixed=int((mixed & delta).sum()),
            other=int((delta & ~(hole|mixed)).sum()), priorDiff=bench.diff(prior,safe),
            sameGridDiff=bench.diff(prior,candidate), pngBytes=buf.tell(),
            paths=trial.cost(one,rgba))
        rec = result['slides'][pos]
        check(rec['lost']>0 and rec['screenControl']>0)
        check(rec['lost']+rec['mixed']+rec['other']==rec['priorDiff'][0])
    check(not errors)
    return result


def main():
    out = Path(mkdtemp(prefix='a28-coverage-',dir=ROOT/'target'))
    print(out,flush=True)
    handler = partial(fg.CandidateHandler,directory=str(fg.vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser = api.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'),
                args=['--no-sandbox','--disable-background-networking'])
            report = inspect(browser,server,out)
            browser.close()
        finally:
            server.shutdown()
    (out/'report.json').write_text(json.dumps(report,indent=2))
    print(report['slides'])


if __name__=='__main__':
    main()
