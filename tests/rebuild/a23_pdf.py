"""A23 mobile export, separate from the unmeasured desktop screen."""
from hashlib import sha256
from pathlib import Path
import json

from PIL import Image, ImageChops, ImageFilter

PDF = 'c268c6d9e832894bedd750641d800a08f7a4bd78768d851e9bc6296105266b43'
REFERENCE = Path(__file__).with_name('a23_mobile.json')


def mask(image, rgb):
    delta = ImageChops.difference(image, Image.new('RGB', image.size, tuple(rgb)))
    r, g, b = delta.split()
    return ImageChops.lighter(ImageChops.lighter(r,g),b).point(lambda x: 255 if x<=10 else 0)


def shadow(image, x, y, dx, dy):
    samples = [image.getpixel((x+dx*i, y+dy*i)) for i in range(14)]
    assert all(max(p)-min(p)<=2 for p in samples)
    grey = [p[0] for p in samples]
    peak = grey.index(min(grey))
    fade = grey[peak:peak+6]
    assert len(fade)==6 and fade[-1]>fade[0] and fade==sorted(fade), grey
    return [peak, sum(fade)/6, fade[0]]


def line_hash(text):
    return sha256(text.encode()).hexdigest()


def arrow_direction(part):
    # Compare ink at both ends, independently of the SVG path inspection.
    body = part.crop(part.getbbox())
    horizontal = body.width > body.height
    if not horizontal:
        body = body.transpose(Image.Transpose.TRANSPOSE)
    start, end = [body.crop((x,0,x+16,body.height)).histogram()[255]
                  for x in (0, body.width-16)]
    assert start != end
    return ('right' if end>start else 'left') if horizontal else ('down' if end>start else 'up')


def check_shape(image, ref):
    largest = 0
    for region in ref['regions']:
        part = mask(image.crop(region['crop']),region['rgb'])
        box = part.getbbox()
        assert box, region['rgb']
        largest = max(largest, max(abs(x-y) for x,y in zip(box,region['box'],strict=True)))
        assert largest<=3, (box,region['box'])
        if 'direction' in ref:
            assert arrow_direction(part)==ref['direction']
        near = part.filter(ImageFilter.MaxFilter(7))
        for x,y in region['edge']:
            assert near.getpixel((x,y)), (region['rgb'],x,y)
        for x,y,inside in region['core']:
            assert bool(part.getpixel((x,y)))==inside, (region['rgb'],x,y,inside)
    peaks = []
    for ray, (position,mean,minimum) in ref.get('shadow',[]):
        actual,average,low = shadow(image,*ray)
        assert abs(actual-position)<=3 and abs(average-mean)<=10, (ray,actual,average,mean)
        peaks.append([actual-position,round(average-mean,2),low-minimum])
    return dict(edgeDrift=largest, shadow=peaks)


def check_text(item, lines, ref, subtitle=False):
    assert len(lines)==len(ref['lines'])==len(item['breaks'])
    shifts, widths = [], []
    for actual, expect, width in zip(lines,ref['lines'],item['widths'],strict=True):
        text = actual['text']
        if subtitle:
            # One PDF positioning gap. a23.compare checks the complete XML string.
            assert text.count(' ')==1 and text[4]==' '
            text=text[:4]+text[5:]
        assert line_hash(text)==expect['digest']
        assert actual['visible'] and actual['inside'] and actual['fill']==bytes(expect['rgb']).hex()
        x,y,r,b = expect['box']
        shift=max(abs(actual['cx']-(x+r)/2),abs(actual['cy']-(y+b)/2))
        assert shift<=expect['em']/2+2, (actual,expect)
        shifts.append(round(shift,3))
        widths.append(round(width-(r-x),3))
    return dict(centerDrift=max(shifts), widthDelta=widths)


def observe_text(svg):
    return svg.evaluate("""s=>{
        const root=s.getBoundingClientRect();
        return [...s.querySelectorAll('svg[data-order]')].map(n=>{
            const frame=n.getBoundingClientRect();
            return [...n.querySelectorAll('text')].map(t=>{
                const b=t.getBoundingClientRect(), style=getComputedStyle(t);
                const fill=style.fill.match(/\\d+/g).map(v=>(+v).toString(16).padStart(2,'0')).join('');
                return {text:t.textContent,fill,cx:(b.left+b.right)/2-root.left,cy:(b.top+b.bottom)/2-root.top,
                    visible:style.visibility==='visible' && +style.opacity>0 && b.width>0 && b.height>0,
                    inside:b.left>=frame.left-1 && b.right<=frame.right+1 &&
                       b.top>=frame.top-1 && b.bottom<=frame.bottom+1};
            });
        });
    }""")


def shapes_only(svg):
    from io import BytesIO
    svg.evaluate("s=>s.querySelectorAll('text').forEach(t=>t.style.visibility='hidden')")
    try:
        return Image.open(BytesIO(svg.screenshot())).convert('RGB')
    finally:
        svg.evaluate("s=>s.querySelectorAll('text').forEach(t=>t.style.removeProperty('visibility'))")


def assess(number, rows, texts, image, page):
    assert mask(image.crop((0,0,5,5)),page['background']).histogram()[255]==25
    result = []
    for i,(row,lines,ref) in enumerate(zip(rows,texts,page['items'],strict=True)):
        try:
            if 'lines' in ref:
                assert row['kind']=='textBox'
                measurement=check_text(row, lines, ref, (number,i)==(1,4))
            else:
                assert not lines and row['kind']!='textBox'
                measurement=check_shape(image,ref)
            result.append(dict(id=i+2,**measurement))
        except AssertionError as exc:
            raise AssertionError((number,i+2,exc.args)) from exc
    return result


def must_fail(check, *args):
    try:
        check(*args)
    except AssertionError:
        return
    raise AssertionError('mobile reference failed to detect mutation')


def mobile(svg, number, rows):
    data = REFERENCE.read_bytes()
    assert sha256(data).hexdigest()=='382d5d2a889fd60036aa951c9ad848ec617b18f54cda25412c42239af4477d3b'
    reference = json.loads(data)
    assert reference['pdf']==PDF
    page = reference['pages'][number-1]
    lines = observe_text(svg)
    image = shapes_only(svg)
    items = assess(number,rows,lines,image,page)
    if number==2:
        ref = page['items'][1]
        for arrow in page['items'][9:13]:
            area=arrow['regions'][0]['crop']
            flip=Image.Transpose.FLIP_LEFT_RIGHT if arrow['direction'] in ('left','right') else Image.Transpose.FLIP_TOP_BOTTOM
            reversed_arrow=image.copy()
            reversed_arrow.paste(image.crop(area).transpose(flip),area)
            must_fail(check_shape,reversed_arrow,arrow)
        # Remove the shadow and translate the shape (two independent controls).
        without=image.copy()
        for (x,y,dx,dy),_ in ref['shadow']:
            for i in range(14):
                without.putpixel((x+dx*i,y+dy*i),(255,255,255))
        must_fail(check_shape,without,ref)
        must_fail(check_shape,ImageChops.offset(image,4,0),ref)
    if number==3:
        ref = page['items'][14]
        for patch in [dict(text=''),dict(inside=False),dict(cy=0)]:
            must_fail(check_text,rows[14],[{**lines[14][0],**patch},lines[14][1]],ref)
        must_fail(check_text,rows[14],lines[14][:1],ref)
    return items


def shadow_control(page):
    from a21 import deck_guard, q
    for i,(angle,distance,blur,expected) in enumerate([
        (0,14288,9525,'2px 0px'), (10800000,14288,9525,'-2px 0px'),
        (0,952,9525,'0px 0px'), (0,14288,0,None)
    ],150):
        doc = deck_guard('ellipse')
        effect = (f'<a:effectLst><a:outerShdw blurRad="{blur}" dist="{distance}" dir="{angle}" rotWithShape="0">'
                  '<a:srgbClr val="000000"/></a:outerShdw></a:effectLst>').encode()
        doc[q.S] = doc[q.S].replace(b'<a:ln/>',b'<a:ln/>'+effect,1)
        status=page.evaluate('([d,n])=>reader.openDisplay(new Uint8Array(d),n,1)',[list(q.package(doc)),i])
        assert status=='ok',status
        css=page.locator('[data-preset=ellipse]').get_attribute('filter')
        if expected:
            assert css.startswith('drop-shadow('+expected+' '),css
        else:
            assert abs(float(css.split('(')[1].split('px')[0])-distance/9525)<1e-6
