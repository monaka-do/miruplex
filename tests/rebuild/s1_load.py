"""Compare command terminal load with single-use S0 independently of the retained face."""
from s1_controls import CASES, pins, put, json, Path
from s1_session import sys, main, case, assets, report, finish
from os import environ


def compare(browser,url):
    single=sys.argv[1]=='s0'
    if single:
        for name in ('view.js','worker.js','wasm.wasm'):
            assets['/'+name]=(Path(environ['S0_SITE'])/name).read_bytes()
        assets['/']=assets['/'].replace(b'S1Reader',b'Reader').replace(b's1-reader.js',b'view.js')
    for name in ['overflow','hidden','range','damaged']:
        with case(browser,url,name) as (_,ev):
            put(ev,name)
            for i,(pos,status,loaded) in enumerate(CASES[name]):
                result=ev(f'r.openCompatible(u,2,{pos})' if single else
                          f'r.page({pos})' if i else f"r.open(u,2,{pos},'compatible')")
                s=ev('r.snapshot()')
                count=ev('page.querySelectorAll(":scope > svg").length')
                report(name,[result,s,count])
                assert result==('ok' if status=='pptx' else status) and count==int(status=='pptx')
                expected={0:'rejected',1:'strict',3:'compatible'}[loaded]
                assert (s['load'] if single else s['last']['load'])==expected
                if not single and s['phase']!='idle':
                    assert s['load']==expected
            if single:
                ev('r.destroy()')
            else:
                finish(ev)


if __name__=='__main__':
    assert pins==json.loads(Path(sys.argv[2]).read_text())
    main(compare)
