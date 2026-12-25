"""A28-22: Linux offline resource and source-visibility controls; fixed inputs only."""
from base64 import b64encode
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright

import a28_raster_probe as host
from a28_raster_probe import check

sys.path.insert(0, str(host.ROOT/'tests/rebuild'))
import a6

TARGET = Path(os.environ.get('A2822_TARGET',host.TARGET)).resolve()
HERE = Path(__file__)


def boundaries():
    # Prebuilt test harness in the same Cargo target; no rebuild inside this probe.
    wanted = ('a28_tiles_do_not_reset_the_screen_budget',
              'screen_totals_count_every_placement_before_expansion')
    binary = Path(os.environ['A2822_TEST']).resolve()
    check(binary.parent == TARGET/'debug/deps' and binary.name.startswith('rebuild_xml-'))
    output = subprocess.check_output([binary,*wanted],timeout=15)
    check(b'2 passed; 0 failed' in output and all(name.encode() in output for name in wanted))
    cases = {}
    for fmt in ('PNG','JPEG'):
        for w,h,expected in [(1023,1025,'drawable'), (1024,1024,'drawable'),
                             (17,61681,'limit'), (1024,1025,'limit'), (4097,1,'limit')]:
            out = BytesIO()
            Image.new('RGB',(w,h),(147,135,195)).save(out,fmt)
            b = out.getvalue()
            probes = [(b,expected)]
            if w==1024 and h==1024:
                probes.extend([(b[:-10],'invalid'),(b+b'x','invalid')])
            for raw, goal in probes:
                doc = a6.package('pptx',fmt.lower(),raw)
                result = json.loads(subprocess.check_output(
                    [TARGET/'debug/examples/office','--images'],input=doc,timeout=15))
                if goal=='drawable':
                    check(result['decision']==goal and len(result['images'])==1)
                else:
                    check(result['decision']=='stop' and result['status']==goal and not result['images'])
                cases[f'{fmt}-{w}x{h}-{len(raw)}'] = goal
    return dict(screenTests=len(wanted),images=cases)


def compile_trial(folder, source, wasm):
    deps = TARGET/('wasm32-unknown-unknown/release/deps' if wasm else 'debug/deps')
    binary = folder/('trial.wasm' if wasm else 'control')
    cmd = ['rustc','--edition=2021','-O',source,'-L',f'dependency={deps}','-o',binary]
    if wasm:
        cmd.extend(['--target','wasm32-unknown-unknown','--crate-type=cdylib',
                    '-C','link-arg=--max-memory=67108864'])
    for name in (['jpeg_decoder','png'] if wasm else ['jpeg_decoder']):
        lib, = deps.glob('lib'+name+'-*.rlib')
        cmd.extend(['--extern',f'{name}={lib}'])
    subprocess.run(cmd,env=dict(os.environ,A28_PINNED_PART=str(folder/'part')), check=True)
    return binary


def leakage(folder):
    # Same jpeg-decoder as the product. Input consists of tiny fixed synthetic pairs.
    source = folder/'control.rs'
    source.write_text("""
fn main() {
    use std::io::Write;
    let bytes = std::fs::read("sample").unwrap();
    let mut decoder = jpeg_decoder::Decoder::new(&bytes[..]);
    decoder.set_max_decoding_buffer_size(32*16*3);
    let pixels = decoder.decode().unwrap();
    assert_eq!(decoder.info().unwrap().width,32);
    std::io::stdout().write_all(&pixels).unwrap();
}
""")
    binary = compile_trial(folder, source, False)
    results = {}
    for mode,subsampling,cut in [('L',0,11),('L',0,16),('RGB',0,16),('RGB',2,16)]:
        visible = []
        for changed in (False,True):
            im = Image.new(mode,(32,16),128 if mode=='L' else (128,128,128))
            if changed:
                im.paste(232 if mode=='L' else (255,88,0),(cut,0,32,16))
            im.save(folder/'sample',format='JPEG',quality=62,subsampling=subsampling)
            raw = subprocess.check_output([binary],cwd=folder,timeout=5)
            check(len(raw)==32*16*len(mode))
            visible.append(list(Image.frombytes(mode,(32,16),raw).crop((0,0,cut,16)).getdata()))
        diff = sum(a!=b for a,b in zip(*visible,strict=True))
        check((diff>0)==(cut==11 or subsampling==2))
        results[f'{mode}-sub{subsampling}-edge{cut}'] = diff
    return results


def processes(cdp):
    # Process-wide sample, not a peak or a count of private bytes.
    stats = cdp.send('SystemInfo.getProcessInfo')['processInfo']
    cpu, rss = {}, {}
    for row in stats:
        pid = row['id']
        try:
            status = Path(f'/proc/{pid}/status').read_text()
        except FileNotFoundError:
            continue
        cpu[pid] = row['cpuTime']
        rss[pid] = int(status.split('VmRSS:')[1].split()[0])
    check(cpu and sum(rss.values())>0)
    return cpu,sum(rss.values())


def worker_controls(browser, script):
    context = browser.new_context(offline=True,service_workers='block')
    try:
        page = context.new_page()
        # Send a one-byte invalid module, then simulate a worker that never responds.
        runner = """async silent => {
            window.stopped = false;
            try { await (""" + script + """)(["AA==",1,1,1,1,silent]); }
            catch (e) { return [e.message, window.stopped, !!window.held, document.body.childElementCount]; }
        }"""
        for silent, message in [(False,'worker failed'), (True,'worker timeout')]:
            check(page.evaluate(runner,silent)==[message, True, False, 0])
        return 2
    finally:
        context.close()


def exercise(browser, cdp, script, data, mode, width, height, copies):
    context = browser.new_context(offline=True,service_workers='block')
    try:
        page = context.new_page()
        page.set_content('<!doctype html><body></body>')
        cpu, baseline = processes(cdp)
        result = page.evaluate(script,[data,mode,width,height,copies])
        after, rss = processes(cdp)
        check(result['rgb']==width*height*copies*3 and result['canvas']==width*height*copies*4)
        result.update(beforeKiB=baseline,heldKiB=rss,
                      cpuMs=round(1000*sum(after[k]-cpu[k] for k in after.keys() & cpu.keys()),2))
        return result
    finally:
        context.close()


def profile(folder):
    script = HERE.with_suffix('.js').read_text()
    docs = host.pinned(host.inputs())
    results = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
        try:
            cdp = browser.new_browser_cdp_session()
            results['browser'] = browser.version
            results['workerControls'] = worker_controls(browser,script)
            for prefix,(index,length,pin) in host.PINS.items():
                raw, = [d for k,d in docs.items() if k.startswith(prefix)]
                png = index==33
                with ZipFile(BytesIO(raw)) as z:
                    host.placements(z,png)
                    a,b = z.infolist()[index-1:index+1]
                    check(a.file_size==b.file_size==length and z.read(a)==z.read(b))
                    part = z.read(a)
                host.admit(part,png,pin)
                (folder/'part').write_bytes(part)
                wasm = compile_trial(folder,HERE.with_name('a2817.rs'),True)
                data = b64encode(wasm.read_bytes()).decode('ascii')
                cases = [(1,960,540,1)] if png else [(2,794,596,1),(3,327,327,4)]
                raw_pixels = 1920*1080 if png else 1600*1200
                check(2*raw_pixels<=4*1048576<3*raw_pixels)
                for mode,w,h,n in cases:
                    charge = w*h*n + ({1:0,2:800*600,3:400*300}[mode])*n
                    check(charge<=1048576 and n*length<=524288)
                    runs = [exercise(browser,cdp,script,data,mode,w,h,n) for _ in range(3)]
                    results[mode] = dict(raw=raw_pixels,doc=2*raw_pixels,copies=n,
                                         sourceBytes=n*length,trialPixels=charge,runs=runs)
        finally:
            browser.close()
    return results


if __name__=='__main__':
    with TemporaryDirectory(dir=host.ROOT/'target') as temp:
        folder = Path(temp)
        print(json.dumps(dict(boundary=boundaries(),hidden=leakage(folder),
                              measures=profile(folder)),indent=2))
