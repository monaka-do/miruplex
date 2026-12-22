"""L5 独立審査。表示前の WASM 出力を照合する。プロジェクト直下から python3 -B で実行。"""
from base64 import b64encode
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from subprocess import run
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
from verify import fixtures, components, pack, unique, ensure

WASM = ROOT / 'target/rebuild-next/site/wasm.wasm'
NODE = r"""
const fs=require('node:fs'), assert=require('node:assert/strict');
const mod=new WebAssembly.Module(fs.readFileSync(process.argv[1]));
assert.deepEqual(WebAssembly.Module.imports(mod),[]);
const instance=()=>new WebAssembly.Instance(mod,{}).exports;
const {memory}=instance();
const pages=memory.buffer.byteLength/65536;
assert(pages>0 && pages<=1024);
assert.throws(()=>memory.grow(1025-pages), RangeError);
assert.equal(memory.grow(1024-pages),pages);
const limit=1<<20;
for (const n of [limit-1, limit]) {
    const e=instance();
    assert(e.mp_input(n)>0);
    assert.equal(e.mp_output(),0);
}
const results=JSON.parse(fs.readFileSync(0,'utf8')).map(s=>{
    const b=Buffer.from(s,'base64');
    const e=instance();
    assert.equal(e.mp_input(0),0);
    assert.equal(e.mp_input(limit+1),0);
    assert.equal(e.mp_render(),0);
    assert.equal(e.mp_output(),0);
    const p=e.mp_input(b.length);
    assert(p>0 && p+b.length<=e.memory.buffer.byteLength);
    new Uint8Array(e.memory.buffer,p,b.length).set(b);
    assert.equal(e.mp_input(1),0);
    assert.equal(e.mp_output(),0);
    const n=e.mp_render(), q=e.mp_output();
    assert(n>0 && n<=limit && q>0 && q+n<=e.memory.buffer.byteLength);
    const read=()=>new TextDecoder('utf-8',{fatal:true,ignoreBOM:true})
        .decode(new Uint8Array(e.memory.buffer,q,n));
    const result=read();
    assert.equal(e.mp_input(1),0);
    assert.equal(e.mp_render(),0);
    assert.equal(e.mp_output(),q);
    assert.equal(read(),result);
    return result;
});
process.stdout.write(JSON.stringify(results));
"""
NS = '{http://www.w3.org/2000/svg}'
XML = '{http://www.w3.org/XML/1998/namespace}'
CASES = fixtures()


def checks():
    for key, case in CASES.items():
        yield key, pack(components(key,case['parts'])), case['expected']
    for profile in ['Strict','Transitional']:
        base = profile+'/p/inherit'
        slide, layout = CASES[base]['parts']
        def zipped(s=slide, p=layout):
            return pack(components(base,[s,p]))
        yield profile+'/p/swap', zipped(layout,slide), {'xml':'ok','structure':'invalid'}
        yield profile+'/p/late-xml', zipped(slide.replace('idx="4"','idx="-1"'),layout+'<'), {'xml':'invalid','part':2}
        yield profile+'/p/late-structure', zipped(slide.replace('<p:sld ','<p:sld show="0" '),layout.replace('idx="4"','idx="-1"')), {'xml':'ok','structure':'invalid','part':2}
        yield profile+'/p/escaped', zipped(slide.replace('TITLE','&lt;&amp;&gt;🌿')), {'drawing':{'text':['<&>🌿'],'fill':'CC0000'}}
        ac = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:f="urn:future">'
              '<mc:Choice Requires="f"><a:r><a:t>IGNORED</a:t></a:r></mc:Choice>'
              '<mc:Fallback><a:r><a:t>USED</a:t></a:r></mc:Fallback></mc:AlternateContent>')
        yield profile+'/p/compatibility', zipped(slide.replace('<a:r><a:t>TITLE</a:t></a:r>',ac)), {'drawing':{'text':['USED'],'fill':'CC0000'}}
        yield profile+'/p/tab', zipped(slide.replace('TITLE','A&#9;B')), {'xml':'ok','structure':'ok','layout':'unsupported'}
        yield profile+'/p/large', zipped(slide.replace('TITLE','>'*262145)), {'package':'limit','part':0}
    yield 'bad-zip', b'not a zip', {'package':'invalid','part':0}


def drawing(key, obs, expected):
    # 実測の位置、文字、順序、個数、クリップ、塗りを独立に求めた表と照合する。
    ensure(obs.startswith('<svg ') and '<!' not in obs and '<?' not in obs, key)
    root = ElementTree.fromstring(obs)
    ensure(root.tag==NS+'svg' and root.attrib=={'width':'960.0000','height':'720.0000',
           'viewBox':'0.0000 0.0000 960.0000 720.0000'}, key)
    cols = ('x','y','width','height')
    def entry(kind, row, column, span, box, text, fill='none'):
        attrs = {'data-kind':kind}
        if row:
            attrs.update({'data-row':str(row),'data-column':str(column)})
        if span:
            attrs['data-span'] = str(span)
        return attrs, box, text, fill
    if '/w/' in key:
        span = expected['rightColumn'] - 1
        w = 1000/15
        items = [entry('word',1,1,span,(0,0,w*span,32),'L'),
                 entry('word',1,span+1,1,(w*span,0,w,32),'R')]
    elif '/s/' in key:
        items = [entry('excel',7,3,0,(160,144,80,24),''),
                 entry('excel',7,4,0,(240,144,80,24),'0'),
                 entry('excel',8,1,0,(0,168,80,24),'9')]
    else:
        items = [entry('pptx',0,0,0,(96,48,384,96),expected['text'][0],'#'+expected['fill'])]
    ensure(len(root)==len(items) and not root.text,key)
    for i,(item,(attrs,box,text,fill)) in enumerate(zip(root,items)):
        frame = dict(zip(cols,[f'{n:.4f}' for n in box]))
        attrs.update(frame, viewBox=' '.join(frame.values()),overflow='hidden')
        attrs['data-order'] = str(i)
        ensure(item.tag==NS+'svg' and item.attrib==attrs and not item.text and not item.tail,key)
        ensure(len(item)==1+bool(text), key)
        rect = item[0]
        ensure(rect.tag==NS+'rect' and rect.attrib==dict(frame,fill=fill) and len(rect)==0 and not rect.text and not rect.tail,key)
        if text:
            node = item[1]
            ensure(node.tag==NS+'text' and len(node)==0 and node.text==text and not node.tail,key)
            ensure(node.attrib=={'x':f'{box[0]+4:.4f}','y':f'{box[1]+box[3]/2+5:.4f}',
                   'font-size':'16.0000','font-family':'Liberation Sans',
                   'fill':'#000000' if fill=='none' else '#FFFFFF', XML+'space':'preserve'},key)


def run_review():
    inputs = list(checks())
    payload = json.dumps([b64encode(b).decode() for _,b,_ in inputs])
    raw = run(['node','-e',NODE,str(WASM)], input=payload, capture_output=True, timeout=30, text=True)
    ensure(raw.returncode==0,raw.stderr[:512])
    responses = json.loads(raw.stdout)
    ensure(len(responses)==len(inputs),'件数')
    fixed = Counter()
    for (key,_,expected), obs in zip(inputs,responses):
        if 'drawing' in expected:
            drawing(key,obs,expected['drawing'])
            stage = 'drawing'
        else:
            result = json.loads(obs, object_pairs_hook=unique)
            diag = result.pop('diagnostic',None)
            ensure(result=={k:v for k,v in expected.items() if k!='part'},key)
            stage = next(k for k,v in expected.items() if v!='ok')
            if expected.get('meaning')=='suppressed':
                ensure(diag is None, key)
            else:
                ensure(set(diag)=={'part','byte','retryable'} and diag['retryable'] is False and
                       type(diag['part']) is int and diag['part']==expected.get('part',1) and
                       type(diag['byte']) is int and 0<=diag['byte']<=262144,key)
        if key in CASES:
            fixed[stage] += 1
    ensure(fixed=={'drawing':18,'xml':6,'structure':6,'meaning':4},'固定組')
    print('WASM',sha256(WASM.read_bytes()).hexdigest(),dict(fixed),'extra',len(inputs)-len(CASES),'ABI OK')


if __name__=='__main__':
    run_review()
