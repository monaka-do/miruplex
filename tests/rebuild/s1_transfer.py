"""Owner-boundary observations for T06/T07. Only scalar sizes cross the test channel."""
from s1_lifecycle import trial, M, snap
from s1_session import main, report, raw, finish


def transfer(browser,url):
    reader=[
        ('fixed = new Uint8Array(input).buffer;', '''fixed = new Uint8Array(input).buffer;
        audit.push(["copy",fixed.byteLength,this.#held]);'''),
        ('const hash = sourceHash(input);','''audit.push(["mainHash",input.byteLength,this.#held]);
        const hash = sourceHash(input);'''),
        ('const [digest, r] = await Promise.all([hash, response]);','''
        audit.push(["transferred",input.byteLength,this.#held]);
        const [digest, r] = await Promise.all([hash, response]);
        audit.push(["bothDone",copies,this.#held]);''')]
    worker=[
        ('digest = await sourceHash(input);','''self.postMessage(["workerHash",input.byteLength]);
        digest = await sourceHash(input);'''),
        ('const length = w.s1_open','''self.postMessage(["wasmCopy",input.byteLength]);
        const length = w.s1_open'''),
        ('{ transfer: receipt.pixels?.map(p => p.buffer) });','''{ transfer: receipt.pixels?.map(p => p.buffer) });
        if(receipt.pixels?.length) self.postMessage(["pixelDetached",receipt.pixels[0].byteLength]);''')]
    with trial(browser,url,'transfer',reader,worker) as ev:
        ev("""()=>{window.audit=[];window.detached=Promise.withResolvers();
          const W=Worker;
          window.Worker=class extends W {
            constructor(...args){
              super(...args);
              this.addEventListener("message",e=>{
                const m=e.data;
                if(Array.isArray(m)){
                  e.stopImmediatePropagation();audit.push([...m,r.snapshot().reserved]);
                  if(m[0]==="pixelDetached")detached.resolve();
                }else if(m.op==="page" && m.key.id===1){
                  audit.push(["pixels",m.receipt.pixels[0].byteLength,r.snapshot().reserved])
                }else if(m.op==="page" && m.key.id===2){
                  window.replay=()=>this.onmessage({data:m});
                }
              })
            }
          }
        }""")
        assert ev("r.open(d,2,2,'compatible')")=='ok'
        ev('detached.promise')
        audit=ev('audit')
        report('owners',audit)
        size=len(raw)
        assert audit[:7]==[[name,v,mb*M] for name,v,mb in [
            ('copy',size,124),('mainHash',size,124),('transferred',0,124),
            ('workerHash',size,124),('wasmCopy',size,124),('bothDone',3*M,124),
            ('pixels',960*540*3,121)]]
        assert audit[7][:2]==['pixelDetached',0]
        assert ev('()=>{let b=r.page(1);r.cancel();return b}')=='cancelled'
        a=snap(ev,'cancel')
        assert a['load']=='compatible' and a['last']['load']=='none'
        ev('replay()')
        assert a==snap(ev,'duplicate-cancel')
        assert ev("r.page(3)")=='meaning:invalid-reference'
        s=snap(ev,'refusal with prior face')
        assert s['load']=='compatible' and s['last']['load']=='rejected' and s['history']==1
        assert ev('r.page(2)')=='ok'
        finish(ev)


if __name__=='__main__':
    main(transfer)
