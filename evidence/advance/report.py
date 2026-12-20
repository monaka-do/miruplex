"""Portable results and actual before/after PNGs. Uses only synthetic test inputs."""
from base64 import b64encode
from hashlib import sha256
from html import escape as esc
from pathlib import Path
import json
import os
import shutil
import sys
from zipfile import ZipFile,ZIP_DEFLATED

E=Path(__file__).resolve().parent
root=E.parents[1]
os.chdir(root)
final='--final' in sys.argv
out=Path('/workspace/shared/downloads') if final else root/'target/advance'
src=E/'controls' if final else out/'draftproof'
out.mkdir(exist_ok=True,parents=True)
name='Miruplex-Advance'
read=lambda path: json.loads(path.read_bytes())
data=read(src/'fidelity.json')
a,b=data['before'],data['after']
assert a['total']['Q']==2 and b['total']['Q']==19
summary=read(E/'semantics.json' if final else E.parent/'rich/semantics.json')['summary']['all']
base=read(E.parent/'rich/semantics.json')['summary']['all']
assert summary==base
if final:
    assert read(E/'record.json')['stage']=='done'
    assert b['wasm']==read(E/'rebuild.json')['wasm']
    status='統合試験と独立審査を通過'
else:
    status='統合試験中'
def ratio(row):
    return f"{row['Q']} / {row['D']}"
def check(b):
    return '<span class="ok">合格</span>' if b else '<span class="ng">未達</span>'
def shot(path):
    return 'data:image/png;base64,'+b64encode(path.read_bytes()).decode()
def wrap(h,t):
    return '<div class="table"><table><thead><tr>'+''.join(f'<th>{esc(v)}</th>' for v in h)+'</tr></thead><tbody>'+t+'</tbody></table></div>'
def tr(*vals):
    return '<tr>'+''.join('<td>'+str(v)+'</td>' for v in vals)+'</tr>'
cards=''
def pair(label,old,new,text):
    global cards
    i=cards.count('<article>')
    tag=f'panel{i}'
    cards+=f'<article><h3>{label}</h3><p>{text}</p><div class="switch">'
    for j,(path,n) in enumerate(((old,'変更前'),(new,'変更後'))):
        if not path:continue
        key=tag+str(j)
        cards+=f'<input type="radio" name="{tag}" id="{key}" '+('checked' if j else '')+f'><label for="{key}">{n}</label><figure><img loading="lazy" alt="{label} {n}" src="{shot(path)}"></figure>'
    cards+='</div></article>'
for key,h,t in [
    ('examples-meeting.pptx-1','PowerPoint　図形の内余白と影','タイトルの起点は左端から56px。外影を図形ごとに外すと10図形に画素差が出た。背景とタイトルの影は描画指示まで確認した。'),
    ('examples-tracker.xlsx-1','Excel　確認項目の折り返し','B3〜B7の5セルは横圧縮を解除して2行に。E8はファイルに保存された18を表示する。'),
    ('narrow.xlsx-1','Excel　B列の幅を縮小','変更前は表示を確定できなかったため、変更後の画面だけを掲載。B3〜B7は上から3・3・2・3・3行。'),
    ('missing.xlsx-1','Excel　計算結果の保存がない場合','E8の保存結果だけを除いた対照。下線付きの「未計算」はビューアの注記。読み上げでも保存済みの同名文字列と区別する。'),
    ('examples-plan.docx-1','Word　本文の残課題','先頭段落は期待120pxに対し124px。左揃え14段落、右揃え1段落に4pxの差が残った。1ページ目の長い3段落は横圧縮も残る。')]:
    pair(h,None if key.startswith('narrow') else E/'before'/(key+'.png'),src/'current'/(key+'.png'),t)
pair('Word　描画番号重複の試験表示',None,src/'word/quarter-sample.docx-1.png',
     '厳密解析は拒否を維持。明示した試験モードだけで内部番号を対応付け、通知と画像を表示する。原本は変えない。')
results=wrap(['対照','検査項目','前','後','根拠と対象範囲'],''.join(tr(r['id'],esc(r['name']),check(r['before']),check(r['after']),esc(r['basis'])) for r in data['checks']))
totals=''
for kind,title in [('word','Word'),('pptx','PowerPoint'),('excel','Excel')]:
    old,new=a['groups'][kind],b['groups'][kind]
    totals+=tr(title,new['D'],*(f'{old[k]} → {new[k]}' for k in 'SVQ'),f"{new['F']:.2f}%")
table=wrap(['形式','表示数','構造','外観','両方一致','変更後の一致率'],totals)
details=''
for old,new in zip(a['rows'],b['rows'],strict=True):
    details+=tr(new['kind'],esc(new['id']),check(old['Q']),check(new['Q']),
               '・'.join(old['structure']+old['visual']) or 'なし','・'.join(new['structure']+new['visual']) or 'なし',
               '、'.join(f'{v:.3f}' for v in new['yScale']) or '—')
details=wrap(['形式','出現ID','前','後','変更前の差','変更後の差','縦倍率'],details)
audit=wrap(['別監査の範囲','実装済み','検証済み'],''.join(tr(label,*(f"{summary[k][f]} / {summary[k]['total']}" for f in ['implemented','verified'])) for k,label in [('all','既存台帳の全項目'),('iso','ISOの根拠を持つ項目'),('meaning','意味規則')]))
page=out/(name+'.html')
page.write_text('''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>Miruplex ｜ OOXML重点検証</title><style>
*{box-sizing:border-box}body{margin:0;background:#f5f7f7;color:#193850;font:16px/1.75 system-ui,sans-serif}header{background:#12344a;color:#fff;padding:40px 0 32px;border-bottom:5px solid #29b69d}
main,header>div{width:min(1080px,92%);margin:auto}header b{color:#86e1cf;letter-spacing:.13em}h1{font-size:clamp(24px,4vw,42px);margin:12px 0;line-height:1.4}h2{margin:42px 0 10px}h3{margin:0}p{margin:10px 0}small{overflow-wrap:anywhere}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr));gap:14px;margin:24px 0}
.grid div,article,details{background:white;border:1px solid #d4dfdf;border-radius:12px;padding:20px;min-width:0}
strong{display:block;color:#006e63;font-size:clamp(23px,2.8vw,32px);line-height:1.45}nav{display:flex;gap:20px;flex-wrap:wrap;margin-top:22px}a{color:#97ecda}
.table{overflow:auto;margin:12px 0 18px}table{width:100%;border-collapse:collapse;background:white;font-size:14px}
td,th{border-bottom:1px solid #d4dfdf;padding:10px 14px;text-align:left;min-width:68px}th{white-space:nowrap;background:#e4eeed}td:nth-child(2){min-width:130px}td:last-child{min-width:140px}
.ok,.ng{font-weight:bold;white-space:nowrap}.ok{color:#006e63}.ng{color:#953914}
article,details{margin:16px 0}summary,label{cursor:pointer;font-weight:650}figure{margin:0;display:none;order:3;width:100%;max-height:75vh;overflow:auto;border:1px solid #d9e3e3}img{display:block;width:100%;height:auto}
.switch{display:flex;flex-wrap:wrap;gap:8px;position:relative}input{position:absolute;opacity:0}label{padding:5px 16px;background:#edf2f2;border-radius:6px}input:checked+label{color:#fff;background:#006e63}input:focus-visible+label{outline:3px solid orange}input:checked+label+figure{display:block}
footer{margin:36px 0;padding-top:18px;border-top:1px solid #c7d6d5;color:#476572}
</style><header><div><b>MIRUPLEX　/　OOXML</b><h1>図形の余白と影、セルの折り返しを改善</h1>''' + status + '''　｜　合成資料での限定試作
<nav><a href="#score">仕様対照</a><a href="#view">描画の一致</a><a href="#pictures">画面を比較</a><a href="#scope">全体の進捗</a></nav></div></header>
<main><div class="grid"><div>仕様に基づく限定対照<strong>6 → 13 / 13</strong>PowerPointで5件、Excelで2件改善</div>
<div>構造と外観の両方が一致<strong>2 → 19 / 34</strong>5.88% → 55.88%　＋50.00ポイント</div>
<div>初版10件の厳密表示<strong>439 / 577</strong>76.08%を維持。試験互換は別集計</div></div>
<h2 id="score">仕様に基づく13対照</h2><p>ISO/IEC 29500-1:2026 と原文から検査項目を先に決定。Wordの2件は前から合格している。独自の番号調整と未計算の表示文言は点数に含めない。</p>''' +results+'''
<h2 id="view">34要素の描画を比較</h2><p>合成資料3件の同じ34要素が両版で表示された。指定した構造は29件から34件、外観は2件から19件に改善。両方が一致した件数を表示数で割った。15件の未達はすべてWordの本文に残った。</p>'''+table+'''
<p>矩形と文字位置は1 CSS px、文字サイズと影の指定値は0.01以内。RGBは完全一致を求めた。横圧縮は外観の不一致。縦倍率は診断値で、実際の字形や実機との一致は保証しない。</p>
<details><summary>全34要素の判定と残った差を確認</summary>'''+details+'''</details>
<h2 id="pictures">同じ合成原本で画面を比較</h2><p>変更前と変更後を切り替えて確認できる。実際にブラウザで撮影した画面を収録した。</p>'''+cards+'''
<h2 id="scope">既存の規則監査との関係</h2><p>既存の183項目を対象にした監査の数値は据え置き。ISOの根拠を持つ項目と意味規則には重なりがある。新エンジンの13対照はこの台帳に加算していない。規格全体の準拠率は未算出。</p>'''+audit+'''
<p>初版10資料の厳密表示は6件。Wordの2件は描画番号重複、他の2件は未対応のグラフで停止。試験互換でのみWordの2件を表示し、138出現すべてと、そのうち画像10出現を確認した。実資料12件は引き続き保留。非公開デモと一般公開版は更新していない。</p>
<footer><small>Chromium '''+esc(b['browser'])+'''　1280 × 880　DPR 1　96 px/in<br>WASM SHA-256　'''+b['wasm']+'''</small></footer></main></html>''')
if final:
    shutil.copyfile(src/'current/examples-meeting.pptx-1.png',out/(name+'.png'))
    files=set()
    for f in E.rglob('*'):
        if f.is_file() and not f.is_symlink() and '__pycache__' not in f.parts and f.suffix in ('.png','.md','.py','.sha256','.json','.yaml','.log'):
            files.add(f.relative_to(root))
    for line in (E/'version.sha256').read_text().splitlines():
        _,file=line.split('  ',1)
        files.add(Path(file))
    for sub in ['evidence/rich/initial','evidence/rc0','src/rebuild','web/rebuild','tests/rebuild','tools/rebuild']:
        for f in Path(sub).rglob('*'):
            if f.is_file() and not f.is_symlink() and not {'target','__pycache__'}.intersection(f.parts):
                files.add(f)
    for entry in ['evidence/rich/semantics.json','evidence/office-fix/fixtures.zip',
                  'evidence/ppt-compat/title.pptx','evidence/pxd/initial.json','docs/rebuild/release/checks.md',
                  'docs/rebuild/release/rendering.md','docs/rebuild/release/rich.md',
                  'evidence/rich/word-id-policy.md','evidence/rich/policy-review.md']:
        files.add(Path(entry))
    for ext in ['meeting.pptx','plan.docx','tracker.xlsx']:
        files.add(Path('evidence/iso-refresh/examples')/ext)
    with ZipFile(out/(name+'.zip'),'w',compression=ZIP_DEFLATED) as z:
        z.write(page,page.name)
        for f in sorted(files):
            assert not f.is_absolute() and '..' not in f.parts and not f.is_symlink()
            z.write(f)
    with ZipFile(out/(name+'.zip')) as z:
        assert z.testzip() is None
print(page, page.stat().st_size)
