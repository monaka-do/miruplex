"""A28-10. Reader/Worker and the actual painted baselines of a mixed paragraph."""
from io import BytesIO
import math
from PIL import Image
from a2810 import mixed, wrap
from a289 import duplicate, RULE, q
from a23 import digest


def check(page, svg, notice, load, out):
    raw = q.package(duplicate(mixed=True))
    assert load(raw,27) != 'ok' and not svg.count() and not notice.count()
    assert load(raw,28,True) == 'ok'
    assert notice.is_visible() and page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[RULE],sourceSha256=digest(raw))
    page.evaluate('document.fonts.ready')
    def spans():
        return svg.locator('tspan').evaluate_all("""nodes => nodes.map(n => {
            const style = getComputedStyle(n), p = n.getStartPositionOfChar(0);
            const start = new DOMPoint(p.x,p.y).matrixTransform(n.getScreenCTM());
            return [n.textContent,parseFloat(style.fontSize),style.fontWeight,style.fill,start.x,start.y];
        })""")
    a,b = spans()
    assert a[:4]==['A',96,'700','rgb(192, 80, 77)'] and b[0]=='B' and b[2:4]==['400','rgb(31, 73, 125)'],(a,b)
    assert math.isclose(b[1],2000/75,abs_tol=.001) and a[4]<b[4] and abs(a[5]-b[5])<.01
    assert not svg.locator('[textLength]').count()
    pixels = svg.screenshot()
    image = Image.open(BytesIO(pixels)).convert('RGB')
    assert image.size==(1280,720)
    colors = image.crop((76,201,432,355)).getcolors(1<<18)
    amounts = {rgb:count for count,rgb in colors}
    assert amounts.get((192,80,77),0)>200 and amounts.get((31,73,125),0)>20
    page.screenshot(path=out/'mixed-runs.png')
    assert load(q.package(mixed()),29)=='ok' and not notice.count()
    assert svg.screenshot()==pixels
    assert load(q.package(wrap()),30)=='ok'
    rows = spans()
    assert [r[0] for r in rows]==['日本語','漢字','文章'], rows
    assert abs(rows[0][5]-rows[1][5])<.01 and rows[2][5]>rows[1][5]
    assert load(q.package(mixed((b'>B<',b'>BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB<'))),31)!='ok'
    assert not svg.count() and not notice.count()
    page.evaluate("""async ()=>{
        const {validateSection}=await import('./view.js');
        const runs=[1,24,true,false,'C0504D','none',2,12,false,false,'1F497D','sng'];
        const base={text:'AB',rect:[10,10,120,30],px:24,bold:true,fill:null,ink:'C0504D',
            row:0,col:0,span:0,turn:0,align:1,italic:false,border:false,rowSpan:0,line:0,image:null,
            insets:[0,0,0,0],anchor:0,shadow:null,preset:['textBox',10,10,120,30,1,false,false],runs};
        const validate=patch=>validateSection(JSON.stringify({position:1,kind:'pptx',
            size:[240,120],items:[{...base,...patch}]}),1);
        validate({});
        for (const patch of [{runs:runs.slice(1)}, {runs:[]}, {underline:'sng'},
            {underlines:[1,'none',2,'sng']}, {preset:undefined}, {text:'A\\u0301'},
            {text:'A😀',runs:runs.map((x,i)=>i===6?3:x)}, {px:20},
            ...[[0,0],[6,1],[6,3],[7,513],[7,0],[8,1],[9,'false'],[10,'url(x)'],[11,'other']].map(
                ([k,v])=>({runs:runs.map((x,i)=>i===k?v:x)}))]) {
            try {validate(patch)} catch {continue}
            throw Error('malformed mixed run accepted '+JSON.stringify(patch))
        }
    }""")
