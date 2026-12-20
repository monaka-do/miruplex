from probe import *
import re
def change(file,original,new,ntimes=1):
    def replace(key,data):
        if key!=f'word/{file}.xml':return data
        assert original in data
        return data.replace(original,new,ntimes)
    return replace
report=dict(compiler=hashlib.sha256(cli.read_bytes()).hexdigest(),docx=hashlib.sha256(raw).hexdigest(),checks={})
def test(label,data,verify=None):
    x=run(data)
    if verify:
        assert x['status']==x['load']=='strict', (label,x.get('status'))
        pages=[p['items'] for p in x['pages']]
        assert verify(pages),label
    else:assert not x.get('pages'), (label,x['status'])
    report['checks'][label]=x['status']
p1=lambda pages:pages[0][1]['paging']
def eq(x,y):return abs(x-y)<1e-6
def basic(pages):
    assert list(map(len,pages))==[42,21]
    for p in pages:
        assert p[0]['flow'][0]==0 and p[-1]['flow'][0]==3
        assert p[0]['paging']==p[-1]['paging']==[1474/15,0,0.,0.,0,0.]
        assert p[1]['paging'][1]==1 and eq(p[1]['paging'][2],1474/15)
        for it in p:
            assert eq(it['flow'][2],15364/15)
        assert all(it['paging'][4]==1 for it in p if it['flow'][0]==1)
        assert all(it['paging'][4]==0 for it in p if it['flow'][0]==2)
    assert eq(pages[0][4]['paging'][2],215.6) and eq(pages[0][4]['paging'][3],22.)
    grid=pages[0][7:32]
    assert len(set(tuple(it['paging']) for it in grid))==1 and grid[0]['paging'][1]==7
    return True
test('original',raw,basic)
for bits in range(8):
    direct=''.join(f'<w:{name} w:val="{(bits>>shift)&1}"/>' for name,shift in [('keepNext',2),('keepLines',1),('widowControl',0)])
    test('flags'+str(bits),enc(direct),lambda ps:p1(ps)[4]==bits and ps[0][2]['paging'][4]==1)
test('inherit',enc('','<w:keepLines/>','<w:widowControl w:val="false"/>'),lambda ps:p1(ps)[4]==2 and ps[1][1]['paging'][4]==2)
test('override',enc('<w:keepNext w:val="0"/><w:widowControl/>','<w:keepNext/>','<w:widowControl w:val="false"/>'),lambda ps:p1(ps)[4]==1 and ps[0][2]['paging'][4]==4)
child=b'<w:style w:type="paragraph" w:styleId="Child"><w:basedOn w:val="Normal"/><w:pPr><w:keepLines w:val="off"/></w:pPr></w:style>'
test('child overrides parent',enc('<w:pStyle w:val="Child"/>','<w:keepNext/><w:keepLines/>','<w:widowControl w:val="off"/>',change('styles',b'</w:styles>',child+b'</w:styles>')),lambda ps:p1(ps)[4]==4 and ps[0][2]['paging'][4]==6)
for name in ('widowControl','keepLines','keepNext'):
    test('bad-'+name,enc(f'<w:{name} w:val="yes"/>'))
    test('duplicate-'+name,enc(f'<w:{name}/><w:{name}/>'))
test('reversed',enc('<w:widowControl/><w:pageBreakBefore/>'))
test('header overflow',enc(mut=change('document',b'w:header="680"',b'w:header="1474"')))
test('footer overflow',enc(mut=change('document',b'w:footer="680"',b'w:footer="1474"')))
test('implicit even header',enc(mut=change('settings',b'</w:settings>',b'<w:evenAndOddHeaders/></w:settings>')))
test('first page header',enc(mut=change('document',b'</w:sectPr>',b'<w:titlePg/></w:sectPr>')))
test('wrong header type',enc(mut=change('document',b'w:type="default"',b'w:type="first"')))
test('paragraph taller than empty sheet',enc(mut=change('document',b'w:line="288"',b'w:line="15000"')))
test('table taller than empty sheet',enc(mut=change('document',b'w:bottom="1474"',b'w:bottom="13300"')))
test('large aggregated flow',enc(mut=change('document',b'w:bottom="1474"',b'w:bottom="10000"')),lambda ps:ps[0][-2]['rect'][1]>ps[0][-2]['flow'][2])
test('excessive virtual position',enc(mut=change('document',b'w:before="0"',b'w:before="2000000"')))
test('16 explicit',enc(mut=change('document',b'<w:body>',b'<w:body>'+b'<w:p><w:r><w:br w:type="page"/></w:r></w:p>'*14)),lambda ps:len(ps)==16)
test('17 explicit',enc(mut=change('document',b'<w:body>',b'<w:body>'+b'<w:p><w:r><w:br w:type="page"/></w:r></w:p>'*15)))
assert report['compiler']==hashlib.sha256(cli.read_bytes()).hexdigest()
Path(__file__).with_name('result.json').write_text(json.dumps(report,indent=2))
print('OK',len(report['checks']))
