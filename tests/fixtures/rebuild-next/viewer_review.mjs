// 独立対照。実際のコンパイル済み Viewer に最小限の DOM と遅延 Worker を与える。
// 描画結果と実ブラウザの判定は browser.py で別に行う。
import assert from 'node:assert/strict';
import {Viewer,parseSvg} from '../../target/rebuild-next/site/view.js';
const source='<svg xmlns="http://www.w3.org/2000/svg" width="960.0000" height="720.0000" viewBox="0.0000 0.0000 960.0000 720.0000">'+
    '<svg x="0.0000" y="0.0000" width="100.0000" height="32.0000" viewBox="0.0000 0.0000 100.0000 32.0000" overflow="hidden" data-order="0" data-kind="word" data-row="1" data-column="1" data-span="1">'+
    '<rect x="0.0000" y="0.0000" width="100.0000" height="32.0000" fill="none"/>'+
    '<text x="4.0000" y="21.0000" font-size="16.0000" font-family="Liberation Sans" fill="#000000" xml:space="preserve">A</text></svg></svg>';

const tasks=[],timers=new Set();
class TestNode {
    children=[];
    setAttribute(){}
    setAttributeNS(){}
    append(n){this.children.push(n)}
    remove(){this.removed=true}
}
globalThis.document={
    createElementNS(){return new TestNode()},
    fonts:{load(){}, check(){return true}}
};
globalThis.window={
    setTimeout(fn){timers.add(fn);return fn},
    clearTimeout(fn){timers.delete(fn)}
};
globalThis.Worker=class {
    closed=false;
    postMessage(){tasks.push(this)}
    terminate(){assert(!this.closed); this.closed=true}
    answer(data=source){this.onmessage({data})}
};
const stamp=(t)=>source.replace('>A<','>'+t+'<');
const text=(s)=>s.children[0].children[1].textContent;
assert.equal(text(parseSvg(stamp('&amp;lt;🐾&#13;'))),'&lt;🐾\r');
const bad=[
    source.replace('x="4.0000"', 'x="101.0000"'),
    source.replace('y="21.0000"','y="-1.0000"'),
    source.replace('column="1"','column="4294967295"').replace('span="1"','span="2"'),
    source.replace('data-row="1"','data-row="1" data-row="1"'),
    source.replace('fill="none"','fill="url(#missing)"'),
    source.replace('fill="none"','fill="none" style="color:red"'),
    source.replace('overflow="hidden"','overflow="visible"'),
    source.replace('order="0"','order="4294967296"'),
    source.replace('order="0"','order="01"'),
    source.replace('</svg></svg>','</svg>'+source.slice(source.indexOf('<svg ',1))),
    source+'\n', stamp('&lt'), stamp('&amp;<![CDATA[x]]>'), stamp('\udc00'), stamp('🐾'.repeat(65537))
];
for(const s of bad){assert.notEqual(s,source);assert.throws(()=>parseSvg(s))}

const host=()=>({isConnected:true,ownerDocument:document,replaceChildren(n){this.slot=n}});
const slot=host(), viewer=new Viewer(slot);
const bytes=Uint8Array.of(1);
function open(v=viewer){
    const count=tasks.length;
    const promise=v.open(bytes);
    assert.equal(tasks.length,count+1);
    return [promise,tasks.at(-1)];
}
const [first,a]=open();
a.answer();
assert.equal(await first,'ok');
const old=slot.slot;
const retained=()=>{assert.equal(viewer.historyLength,1);assert.equal(slot.slot,old)};
const [stale,b]=open(), [latest,c]=open();
assert.equal(await stale,'cancelled');
b.answer(stamp('late'));
b.onerror();
c.answer('meaning:suppressed');
assert.equal(await latest,'meaning:suppressed');
retained();
const [timeout,d]=open();
assert.equal(timers.size,1);
[...timers][0]();
d.answer();
assert.equal(await timeout,'worker:timeout');
retained();

const font=Promise.withResolvers();
document.fonts.load=()=>font.promise;
const [pending,e]=open();
e.answer(stamp('uncommitted'));
viewer.cancel();
font.resolve();
assert.equal(await pending,'cancelled');
await Promise.resolve();
retained();

document.fonts.load=()=>Promise.reject(new Error('font'));
const [missing,f]=open();
f.answer(stamp('missing'));
assert.equal(await missing,'viewer:font');
retained();

document.fonts.load=()=>Promise.resolve();
const [detached,g]=open();
g.answer();
slot.isConnected=false;
assert.equal(await detached,'cancelled');
slot.isConnected=true;
retained();
const [invalid,h]=open();
h.answer(bad[0]);
assert.equal(await invalid,'viewer:invalid');
retained();

const [retry,i]=open();
i.answer(stamp('new'));
i.answer(stamp('duplicate'));
assert.equal(await retry,'ok');
assert.equal(text(slot.slot),'new');
assert.equal(viewer.historyLength,2);
const [destroyed,j]=open();
j.answer(stamp('discard'));
viewer.destroy();
viewer.destroy();
assert.equal(await destroyed,'cancelled');
assert.equal(await viewer.open(bytes),'cancelled');
assert(slot.slot.removed);
assert.equal(viewer.historyLength,2);
for(let n=0;n<5;n++){
    const l=new Viewer(host()), r=new Viewer(host()), extra=new Viewer(host());
    const [lp]=open(l),[rp]=open(r);
    assert.equal(await extra.open(bytes),'viewer:busy');
    l.destroy();
    const [ep]=open(extra);
    r.destroy();extra.destroy();
    assert.deepEqual(await Promise.all([lp,rp,ep]),['cancelled','cancelled','cancelled']);
}
assert.equal(timers.size,0);
assert(tasks.every(t=>t.closed));
console.log('Viewer mock: rejected',bad.length,'delayed/failed/cancelled/recovery requests',tasks.length,'active timers/workers 0');
