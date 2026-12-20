"""Distribute the exact tested bytes and a read-only comparison of the nine screens."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from base64 import b64encode
from hashlib import sha256
from xml.etree import ElementTree as ET
import fitz,json,shutil,re
D=Path(__file__).resolve().parent
root=D.parents[1]
out=Path('/workspace/shared/downloads')
out.mkdir(exist_ok=True,parents=True)
report=json.loads((D/'result.json').read_bytes())
src=json.loads((D/'source.json').read_bytes())
sha=lambda p:sha256(p.read_bytes()).hexdigest()
def embed(blob):
    return 'data:image/png;base64,'+b64encode(blob).decode('ascii')
norm=lambda s:re.sub(r'\s+','',s)
def label(ext,pos):
    return {'docx':['Word　比較表と結論','Word　形式別の検証'],
            'xlsx':['Excel　概要','Excel　仕様対照','Excel　要素明細'],
            'pptx':['PowerPoint　検証結果','PowerPoint　形式ごとの変化','PowerPoint　描画の一致率','PowerPoint　残る課題']}[ext][pos-1]
with ZipFile(D/'files'/src['docx']['file']) as archive:
    main=ET.fromstring(archive.read('word/document.xml'))
    paragraphs=main.findall('./{*}body/{*}p')
    assert len(paragraphs)==34
    styles=ET.fromstring(archive.read('word/styles.xml'))
    default=next(v for v in styles.findall('{*}style') if 'Normal' in v.attrib.values())
    assert '1' in default.attrib.values() and default.find('{*}basedOn') is None
    assert all(t.find('.//{*}ind') is None for t in (styles.find('{*}docDefaults'),default))
    assert all(list(p.find('{*}pPr/{*}jc').attrib.values())==['left'] and
               p.find('{*}pPr/{*}ind') is None and p.find('{*}pPr/{*}pStyle') is None for p in paragraphs)
    left=int(next(v for k,v in main.find('.//{*}pgMar').attrib.items() if k.endswith('}left')))/15
summary={}
html='''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>Miruplex ｜ レポートの表示検証</title><style>
*{box-sizing:border-box}body{background:#f2f7f7;color:#132e47;font:16px/1.7 system-ui,sans-serif;margin:0}header{background:#132e47;color:#fff;border-bottom:5px solid #16ac93;padding:34px 0}
header div,main{width:min(94%,1270px);margin:auto}h1{margin:6px 0;line-height:1.4;font-size:clamp(22px,3.5vw,34px)}b{color:#82decf;letter-spacing:.08em}
section{background:white;padding:18px;margin:20px 0;border-radius:12px}summary{font-weight:bold;cursor:pointer;padding:12px;display:list-item}summary span{color:#006a60;font-size:14px;font-weight:500;display:inline-block;margin-left:12px}summary:hover{background:#eaf4f2}
details{background:#fff;border:1px solid #c3d5dc;margin:10px 0;border-radius:8px}.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(425px,100%),1fr));gap:16px;padding:0 14px 16px}figure{margin:0;min-width:0}figcaption{font-size:14px;padding:5px;background:#eaf4f2;text-align:center;color:#006a60;font-weight:bold}img{display:block;width:100%;height:auto;border:1px solid #dde8e7}footer{margin:28px 0;font-size:14px;overflow-wrap:anywhere}p{margin:6px 0}strong{color:#a24022}
</style><header><div><b>MIRUPLEX　/　追加検証</b><h1>作成した報告書を新エンジンで開く</h1>3ファイルすべてが厳密解析に成功　｜　9画面で607要素の表示を確認</div></header>
<main><section><p><strong>Wordの位置ずれを再現。</strong> 本文34段落の文字起点が、原文の余白と字下げから求めた位置より4 px右にずれた。表の25セルとヘッダー・フッターはこの段落数に含めていない。</p>
<p>Excelでは18個のSUM式の保存値を独立に検算。「仕様対照」のF4とF12は2行に折り返した。PowerPointでは54図形の矩形を原文の座標と照合した。</p>
<p>左は新エンジンの実測画面、右はLibreOfficeで印刷用PDFに変換した参考表示。スマホでは上下に並ぶ。余白や印刷倍率は異なる。両者の画素一致やMicrosoft Officeでの再現性は判定していない。</p></section>'''
for ext,s in src.items():
    f=D/'files'/s['file']
    m=report['documents'][f.name]
    assert sha(f)==s['sha256']==m['sha256'] and m['load']=='strict'
    shutil.copyfile(f,out/f.name)
    assert sha(out/f.name)==s['sha256']
    ref=root/'target/advance-office/pdf'/(ext+'.pdf')
    pdf=fitz.open(ref)
    entries=[]
    for pos,(pg,raw,p) in enumerate(zip(pdf,s['pages'],m['pages'],strict=True),1):
        reference=norm(pg.get_text())
        assert all(norm(v['text']) in reference for _,v in raw)
        shot=D/'screen'/p['png']
        assert sha(shot)==p['pngSha256'] and p['selectionAndAX']
        assert len(p['elements'])==len(raw) and all(v['D'] for v in p['elements'])
        elements=p['elements']
        entries.append(dict(position=pos,displayed=len(elements),compressed=p['compressed'],wrapped=p['wrapped']))
        if ext=='docx':
            offsets=[v['lines'][0]['x']-left for v in elements if v['kind']=='paragraph' and v['id'].startswith('p')]
            assert all(abs(n-4)<.01 for n in offsets)
            entries[-1].update(bodyCount=len(offsets),leftPx=left,offsets=offsets)
        n=len(elements)
        a=embed(shot.read_bytes())
        b=embed(pg.get_pixmap(matrix=fitz.Matrix(1.6,1.6)).tobytes('png'))
        title=label(ext,pos)
        k=' open' if pos==1 else ''
        html+=f'<details{k}><summary>{title}<span>{n} / {n} 要素を表示</span></summary><div class="pair"><figure><figcaption>Miruplex　ブラウザ表示</figcaption><img src="{a}" alt="{title} 新エンジン"></figure><figure><figcaption>LibreOffice　印刷イメージ</figcaption><img src="{b}" alt="{title} 参考"></figure></div></details>'
    summary[ext]=dict(file=f.name,sha256=sha(f),reference=sha(ref),pages=entries)
html+=f'<footer>Chromium {report["browser"]}　1280 × 880 px　DPR 1<br>WASM SHA-256　{report["wasm"]}<br>この3件は既存の13対照・34要素の検証と別集計。実資料12件は保留。</footer></main></html>'
page=out/'Miruplex-Report-Check.html'
page.write_text(html)
(D/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
shutil.copyfile(D/'screen/Miruplex-Advance.pptx-3.png',out/'Miruplex-Report-Slide.png')
archive=out/'Miruplex-Office-Reports.zip'
with ZipFile(archive,'w',compression=ZIP_DEFLATED) as z:
    z.write(page,page.name)
    for ext,s in src.items():
        z.write(D/'files'/s['file'],s['file'])
        z.write(root/'target/advance-office/pdf'/(ext+'.pdf'),'reference/'+ext+'.pdf')
    for f in [*D.glob('*.json'),*D.glob('*.md'),*D.glob('screen/*.png')]:
        z.write(f,'verification/'+str(f.relative_to(D)))
with ZipFile(archive) as z:
    assert not z.testzip()
    for s in src.values():assert sha256(z.read(s['file'])).hexdigest()==s['sha256']
print('OK',page.stat().st_size,archive.stat().st_size)
