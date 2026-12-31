"""S1 lifecycle fault controls. Only change in-memory copies of the compiled test assets."""
import sys
from contextlib import contextmanager
from s1_session import assets, main, case, finish, report, digest

M = 1 << 20
MAX = 2**53 - 1
start = "r.open(d,2,1,'compatible')"
other = "new Cl(document.body.appendChild(document.createElement('div'))).open(d,3,1,'compatible')"


@contextmanager
def trial(browser,url,name,reader=(),worker=()):
    saved = assets.copy()
    try:
        for path,edits in [('/s1-reader.js',reader),('/s1-worker.js',worker)]:
            for old,new in edits:
                assert assets[path].count(old.encode())==1,old
                assets[path]=assets[path].replace(old.encode(),new.encode())
        report(name,[digest(assets[k]) for k in ('/s1-reader.js','/s1-worker.js')])
        with case(browser,url,name) as (_,ev):
            yield ev
    finally:
        assets.update(saved)


def snap(ev, name):
    s=ev('r.snapshot()')
    report(name,s)
    assert 0<=s['reserved']<=s['peak']<=256*M
    return s


def stale(browser,url):
    with trial(browser,url,'stale') as ev:
        ev("""()=>{window.replies=[];const W=Worker; window.Worker=class extends W{
          constructor(...args){super(...args);this.addEventListener('message',({data})=>{
            if(data.op==='page')replies.push(()=>this.onmessage({data}))
          })}
        }}""")
        assert ev(start)=='ok'
        assert ev('r.page(2)')=='ok'
        assert ev('r.page(1)')=='ok'
        before=snap(ev,'revisit')
        ev('()=>{replies[0]();replies[2]()}')
        assert before==snap(ev,'duplicate')
        ev('r.destroy()')
        ev('()=>{window.r=new Cl(page)}')
        assert ev(start)=='ok'
        after=snap(ev,'recreated')
        assert after['generation']==2 and after['request']==1
        ev('()=>{replies[0]();replies[3]()}')
        assert after==snap(ev,'old-generation')
        finish(ev)


def ledger(browser,url):
    edits=[('this.#held += bytes;', 'this.#held += bytes; window.flow.push([bytes,this.#held]);'),
           ('this.#held -= bytes;', 'this.#held -= bytes; window.flow.push([-bytes,this.#held]);'),
           ('fixed = new Uint8Array(input).buffer;', 'window.copied++;fixed = new Uint8Array(input).buffer;')]
    for large in (False,True):
        with trial(browser,url,'budget'+str(large),edits) as ev:
            ev("""()=>{window.flow=[];window.copied=0;window.gate=Promise.withResolvers();
              const digest=crypto.subtle.digest.bind(crypto.subtle);
              crypto.subtle.digest=async(...a)=>{const value=await digest(...a);await gate.promise;return value}
            }""")
            ev("big=>{window.req=r.open(big?new Uint8Array(16<<20):d,2,1,'compatible')}",large)
            held=snap(ev,'hash-wait')
            assert held['reserved']==(169 if large else 124)*M and held['phase']=='opening'
            assert ev(other)=='viewer:busy' and ev('copied')==1
            if large:
                ev('r.cancel()')
                assert snap(ev,'cancel-before-digest')['reserved']==169*M
            ev('gate.resolve()')
            assert ev('req')==('cancelled' if large else 'ok')
            if not large:
                assert ev('r.page(2)')=='ok'
                assert snap(ev,'redraw')['peak']==155*M
            finish(ev)
            flow=ev('flow')
            report('reservation-bytes',flow)
            assert [row[1] for row in flow]==[x*M for x in
                ([169,121,0] if large else [124,121,106,155,106,0])]

def shortfall(browser,url):
    # Simulate unavailable headroom by injecting an existing charge, not a new limit.
    with trial(browser,url,'shortfall',[
        ('let peak = 0;', 'let peak = 133 * mib;'),
        ('#held = 0;', '#held = 133 * mib;'),
        ('fixed = new Uint8Array(input).buffer;', 'throw Error("unexpected copy");')]) as ev:
        assert ev(start)=='viewer:busy'
        s=snap(ev,'busy')
        assert s['starts']==s['reserves']==0 and s['reserved']==133*M


def ids(browser,url):
    with trial(browser,url,'generation',[('let generation = 0;', 'let generation = maxId - 2;')]) as ev:
        for gen in [MAX-1,MAX]:
            assert ev(start)=='ok'
            assert snap(ev,'generation')['generation']==gen
            finish(ev)
        assert ev(start)=='viewer:busy'
        s=snap(ev,'refusal')
        assert s['starts']==2 and not s['reserved']
    with trial(browser,url,'request',[
        ('this.#issue(job);','this.#key.id=Number.MAX_SAFE_INTEGER-2;this.#issue(job);')
        ],[('const w = engine;', 'if(current.id===0)current.id=Number.MAX_SAFE_INTEGER-2;const w = engine;')]) as ev:
        assert ev(start)=='ok'
        assert snap(ev,'penultimate')['request']==MAX-1
        assert ev('r.page(2)')=='ok'
        before=snap(ev,'max')
        assert before['request']==MAX
        assert ev('r.page(1)')=='viewer:busy'
        assert snap(ev,'refusal')==before
        finish(ev)


def decode(browser,url):
    # Pause at createImageBitmap. Consume control messages before Reader & Worker handlers.
    with trial(browser,url,'bitmap',worker=[('let busy = false;', '''let busy=false;
        const create=self.createImageBitmap.bind(self), gate=Promise.withResolvers();
        self.addEventListener("message",e=>{if(e.data==="resume"){e.stopImmediatePropagation();gate.resolve()}});
        self.createImageBitmap=(...args)=>{const promise=create(...args);self.postMessage("bitmap");
          return Promise.all([promise,gate.promise]).then(([bitmap])=>bitmap)};''')]) as ev:
        ev("""()=>{const W=Worker;window.ready=Promise.withResolvers();window.Worker=class extends W{
           constructor(...args){super(...args);window.w=this;this.addEventListener('message',e=>{
             if(e.data==='bitmap'){e.stopImmediatePropagation();ready.resolve()}
           })}
        }}""")
        assert ev(start)=='ok'
        ev('async()=>{window.next=r.page(2);await ready.promise;r.cancel();window.waiter=r.page(1)}')
        s=snap(ev,'bitmap cancel')
        assert s['history']==s['queue']==1 and s['reserved']==155*M
        assert ev("()=>{w.postMessage('resume');return Promise.all([next,waiter])}")==['cancelled','ok']
        s=snap(ev,'latest')
        assert s['history']==2 and s['committed']==3 and s['position']==1
        finish(ev)


def faults(browser,url):
    # Separate generations. A real WebAssembly unreachable trap in a tiny control
    # module is injected into the Worker command handler, not into the engine.
    trap="""if(key.id===2){
      const m=new WebAssembly.Module(new Uint8Array([0,97,115,109,1,0,0,0,1,4,1,96,0,0,
        3,2,1,0,7,5,1,1,102,0,0,10,5,1,3,0,0,11]));
      try{new WebAssembly.Instance(m).exports.f()}catch(e){
        if(e instanceof WebAssembly.RuntimeError)self.postMessage('trap');
        throw e}
    }"""
    for name,fault in [('healthy',''),('trap',trap),
                       ('invalid','if(key.id===2){self.postMessage({op:"page",key});return;}'),
                       ('timeout','if(key.id===2){self.postMessage("timeout");return;}')]:
        with trial(browser,url,name,worker=[('const w = engine;',fault+'const w = engine;')]) as ev:
            ev("""()=>{window.observed=[];const W=Worker;window.Worker=class extends W{
              constructor(...args){super(...args);this.addEventListener('message',e=>{
                if(typeof e.data==='string'){observed.push(e.data);e.stopImmediatePropagation()}
                else if(e.data.op==='page'&&e.data.key.id===2)observed.push(Object.keys(e.data).length)
              })}
            }}""")
            assert ev(start)=='ok'
            ev('()=>{window.b=r.page(2);r.cancel();window.c=r.page(1)}')
            pair=ev('Promise.all([b,c])')
            observed=ev('observed')
            report(name+'-terminal',[pair,observed])
            s=snap(ev,name)
            if name=='healthy':
                assert pair==['cancelled','ok'] and s['commits']==2 and s['builds']==1
                finish(ev)
            else:
                reason={'trap':'worker:failed','invalid':'worker:invalid','timeout':'worker:timeout'}[name]
                assert observed==[2 if name=='invalid' else name] and pair==[reason,'cancelled']
                assert s['phase']=='quarantined' and s['reserved']==155*M
                assert s['queue']==s['live']==s['history']==0 and s['requests']==2
                assert not ev('page.childNodes.length') and ev(other)=='viewer:busy'
                assert ev(start)=='viewer:busy' and s==snap(ev,'isolated')


def missing_ack(browser,url):
    with trial(browser,url,'close-ack',worker=[
        ('self.postMessage({ op: "closed", key });','/* deliberately withhold acknowledgement */')]) as ev:
        assert ev(start)=='ok'
        ev('r.close()')
        s=snap(ev,'missing ack')
        assert s['phase']=='quarantined' and s['reserved']==106*M
        assert not ev('page.childNodes.length') and ev(other)=='viewer:busy'


if __name__=='__main__':
    main(globals()[sys.argv[1]])
