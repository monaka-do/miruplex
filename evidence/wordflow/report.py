"""Render an offline visual comparison directly from captured PNGs."""
from base64 import b64encode
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from hashlib import sha256
from shutil import copyfile
import sys,json,re

e=Path(__file__).resolve().parent
draft='--draft' in sys.argv
base=e.parents[1]/'target/wordflow/draft' if draft else e
out=base if draft else Path('/workspace/shared/downloads')
stem='Miruplex-Wordflow'
def read(p):return json.loads(p.read_bytes())
def digest(p):return sha256(p.read_bytes()).hexdigest()
def inline(p):return 'data:image/png;base64,'+b64encode(p.read_bytes()).decode()
new=read(e/'report/checked.json')
assert new['sha256']==digest(e/'report'/(stem+'.docx'))
if not draft:
    d=read(e/'result.json')
    assert new['wasm']==d['wasm'] and new['binary']==d['binary']
    assert all(digest(e/'report'/p['png'])==p['pngSha256'] for p in new['pages'])
    f=read(e/'controls/fidelity.json')
    assert f['comparable'] and f['beforeWordflow']['total']['Q']==19 and f['after']['total']['Q']==34
    assert f['beforeWordflow']['groups']['word']['Q']==1 and f['after']['groups']['word']['Q']==16
    assert f['after']['wasm']==d['wasm']
    assert read(e/'record.json')['stage']=='done'
    for group in ['documents','checks']:
        for doc in d[group].values():
            assert all(digest(e/'screen'/p['png'])==p['pngSha256'] for p in doc['pages'])
html="""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>Word の本文配置と折り返し｜Miruplex</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#122d45;font:16px/1.78 system-ui,'Noto Sans CJK JP',sans-serif}
main{max-width:1240px;margin:auto;padding:clamp(16px,4vw,48px)}header{border-top:5px solid #007c70;padding-top:18px}
small,b,.brand{color:#007166;font-weight:700}.brand{font:700 13px/2 system-ui;letter-spacing:.13em}h1{font-size:clamp(24px,4vw,40px);line-height:1.4;margin:12px 0}
h2{font-size:22px;margin:30px 0 6px}p{margin:6px 0 15px}section{margin:24px 0 32px}
.metrics,.pair{display:grid;grid-template-columns:repeat(3,1fr);gap:15px}.metrics div{background:white;border-radius:10px;padding:15px 20px;font-size:14px}
strong{display:block;font:700 30px/1.45 system-ui;color:#00675e;font-variant-numeric:tabular-nums}
figure{margin:0;background:white;border-radius:9px;overflow:hidden;border:1px solid #d2dfe6}
figcaption{padding:9px 16px;font-size:14px;font-weight:bold;background:#e1e9f0}.after figcaption{background:#d2f2ea;color:#005c52}
.pair{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:14px}
.crop{position:relative;overflow:hidden;aspect-ratio:640/460}.crop img{position:absolute;width:200%;left:-13.75%;top:-18%}
.report .crop{aspect-ratio:690/370}.report img{width:185.507%;left:-7.25%;top:-8%}
label{display:inline-block;cursor:pointer;padding:5px 14px;border:1px solid #b2c7d3;border-radius:20px;margin:3px 3px 3px 0;font-size:14px}
input{position:absolute;opacity:0}input:checked+label{background:#123950;color:white;border-color:#123950}input:focus-visible+label{outline:3px solid #cb781c}
.old:checked~.pair,.new:checked~.pair{max-width:820px;grid-template-columns:minmax(0,1fr)}
.old:checked~.pair .after,.new:checked~.pair .before{display:none}
table{border-collapse:collapse;width:100%;background:white;font-size:15px;line-height:1.65}th,td{padding:10px 14px;text-align:left;border-bottom:1px solid #dae5e8}thead{background:#123950;color:white}td:last-child{color:#00675e;font-weight:bold}
aside{padding:14px 20px;background:#e4edf4;border-left:4px solid #496682;margin-top:25px;font-size:14px}
footer{font-size:13px;margin-top:26px;color:#516679;overflow-wrap:anywhere}
@media(max-width:740px){.pair,.metrics{grid-template-columns:minmax(0,1fr)}.metrics div{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:10px 13px}strong{font-size:22px;white-space:nowrap}th,td{font-size:13px;padding:8px 6px}label{padding:4px 9px}}
@media print{label,input{display:none}.pair{grid-template-columns:repeat(2,minmax(0,1fr))!important}.pair figure{display:block!important}section,table{break-inside:avoid}body{background:#fff}main{padding:0}}
</style><main><header><div class="brand">MIRUPLEX　/　WORD　　READER</div>
<h1>文字幅を保って折り返し、本文の位置を修正</h1>
<p>左右の余白と行の分け方を修正しました。画像は同じファイルを同じブラウザで開いた画面です。片方だけ表示して切り替えると、文字の動きを比較できます。</p></header>
<div class="metrics"><div>計画書とレポートの位置ずれ<strong>49 → 0</strong></div><div>計画書と四半期資料の横圧縮<strong>11 → 0</strong></div><div>計画書の構造・外観の一致<strong>1 → 16 / 16</strong></div></div>"""
def pair(i,title,description,before,after,caption):
    controls=''.join(f'<input type="radio" name="view{i}" id="{k}{i}" class="{k}" {"checked" if k=="both" else ""}><label for="{k}{i}">{text}</label>' for k,text in [('both','並べて比較'),('old','修正前'),('new','修正後')])
    images=''
    for tag,lab,path,cap in [('before','修正前',before,caption[0]),('after','修正後',after,caption[1])]:
        images+=f'<figure class="{tag}"><figcaption>{lab}　{cap}</figcaption><div class="crop"><img src="{inline(path)}" alt="{title}　{lab}　{cap}"></div></figure>'
    return f'<section class="{"plan" if i==1 else "report"}"><h2>{title}</h2><p>{description}</p>{controls}<div class="pair">{images}</div></section>'
html+=pair(1,'01　計画書の長い段落','明示的な改行がない段落を1行に収める処理が、文字ごと横に縮めていました。修正後は初行だけを約21.33 px字下げし、続行は左端の120 pxに戻します。',
           e/'before/examples-plan.docx-1.png',base/'screen/plan-1.png',('長文3段落を横に圧縮','自然な字幅で各2行'))
html+=pair(2,'02　前回のレポートの左端','表セルの内側に設けた4 pxの余白が本文にも適用されていました。表の左枠と見出しの位置を比べてください。画像内の成績は検証に使った前回の原文です。',
           e/'before/docx-1.png',base/'screen/Miruplex-Advance.docx-1.png',('本文が約87.13 pxから開始','本文が約83.13 pxから開始'))
html+='''<h2>何を確認したか</h2>
<table><thead><tr><th>対象</th><th>評価した内容</th><th>修正前</th><th>修正後</th></tr></thead><tbody>
<tr><th>計画書</th><td>左右と中央の位置が正しい段落</td><td>1 / 16</td><td>16 / 16</td></tr>
<tr><th>Word レポート</th><td>左端が正しい本文段落</td><td>0 / 34</td><td>34 / 34</td></tr>
<tr><th>四半期資料 2件</th><td>描画IDを分けた対照での横圧縮</td><td>8段落</td><td>0段落</td></tr>
<tr><th>3形式の限定評価</th><td>構造と外観の両方が一致した要素</td><td>19 / 34</td><td>34 / 34</td></tr></tbody></table>
<p>計画書の3段落では位置ずれと横圧縮が重複します。限定評価は計画書16段落、Excel 6セル、PowerPoint 12図形を同じ条件で採点した結果です。Word レポートの34段落は別の検査です。</p>
<h2>レポートを使った回帰試験</h2>
<p>前回の3ファイルを厳密解析し、Word 63、Excel 490、PowerPoint 54の計607要素を表示しました。表25セルの位置は変わらず、Excel と PowerPoint は全7画面が修正前と一致しました。今回作成した Word 報告書も追加で2ページ・63要素を表示し、折り返しの後に表が続く配置を確認しました。</p>
<aside><b>判定範囲</b>　原本の指定を ISO/IEC 29500-1:2026 に照らし、ページ余白、初行の字下げ、左右と中央の配置、行送りを検査しました。自動改ページや全言語の禁則は未対応です。分割できない長語やページ下端超過は表示を中止します。実資料12件は保留中で、Office 実機との一致や規格全体への適合を示す結果ではありません。</aside>
<footer>Miruplex　/　rebuild-wordflow　·　Chromium 156.0.8078.79　·　96 CSS px/in　·　WASM a896090a9070 → 466d93b087e6<br>画像は Reader の原寸キャプチャの一部を表示。px 値は画面の拡大率に依存しない CSS 座標です。</footer></main></html>'''
(out/(stem+'.html')).write_text(html)
if not draft:
    copyfile(e/'report'/(stem+'.docx'),out/(stem+'.docx'))
    copyfile(e/'screen/plan-1.png',out/(stem+'.png'))
    paths=[*sorted((e.parent/'advance-office/files').glob('Miruplex-Advance.*')),e.parent/'iso-refresh/examples/plan.docx']
    paths.extend(e/p for p in ['result.json','controls/fidelity.json','displacement.json','review.md','cause.md','cause-review.md','implementation-review.md','screen-review.md'])
    for sub in ['report','screen','before']:
        paths.extend(p for p in sorted((e/sub).iterdir()) if p.is_file())
    with ZipFile(out/(stem+'.zip'),'w',ZIP_DEFLATED) as archive:
        hashes=[]
        def add(key,raw):
            hashes.append(sha256(raw).hexdigest()+'  '+key)
            archive.writestr(key,raw)
        add(stem+'.html',(out/(stem+'.html')).read_bytes())
        add('README.txt',('比較画面は Miruplex-Wordflow.html を開いてください。外部通信は不要です。\n'
           'wordflow/report　今回の報告書と表示画面\n'
           'advance-office/files　前回の報告書3形式の原本\n'
           'iso-refresh/examples　計画書の原本\n'
           'wordflow/before・screen　修正前と修正後の画面。screenには境界試験の停止画面も含みます。\n'
           'wordflow/*.txt　調査と独立審査の記録。コード、測定経路などの参照先は作業用リポジトリ内のパスです。\n'
           'SHA256SUMS.txt　各ファイルの検証用ハッシュ値\n').encode())
        for path in paths:
            key=path.relative_to(e.parent).as_posix()
            if path.suffix=='.md':
                add(key[:-3]+'.txt',re.sub(r'\[([^]]+)\]\(([^)]+)\)',r'\1（\2）',path.read_text()).encode())
            else:
                add(key,path.read_bytes())
        archive.writestr('SHA256SUMS.txt','\n'.join(hashes)+'\n')
    with ZipFile(out/(stem+'.zip')) as z:assert z.testzip() is None
print(out/(stem+'.html'))
