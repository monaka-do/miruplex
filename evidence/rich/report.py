"""Offline reader for measured screenshots. No uploads or live document processing."""
import base64, json, os, shutil, sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED

E = Path(__file__).resolve().parent
ROOT = E.parents[1]
os.chdir(ROOT)
final = '--final' in sys.argv
src = E/'initial' if final else ROOT/'target/rich'
out = Path('/workspace/shared/downloads') if final else ROOT/'target/rich'
out.mkdir(exist_ok=True,parents=True)
def read(name):
    return json.loads(name.read_bytes())
def hash_file(name):
    return sha256(name.read_bytes()).hexdigest()
s = read(src/'screen.json')
n = read(src/'native.json')
assert s['total']['D']==439 and s['total']['N']==577 and s['comparison']['D']==138
assert n['truth']==s['truth']==hash_file(ROOT/'evidence/rc0/truth.json')
if final:
    check = read(E/'rebuild.json')
    record = read(E/'record.json')
    assert record['stage']=='done' and check['status']=='pass' and s['wasm']==check['wasm']
    assert check['rich']=={k:hash_file(src/(k+'.json')) for k in ('native','screen')}
labels = [
 ('Excel','quarter/sample.xlsx','店舗別の予算と実績','金額、割合、日付と保存済みの判定を表示。数式の再計算はしていません。'),
 ('Excel','quarter/variant.xlsx','予実管理・比較用','判定欄の「未達」は式の保存値。先の資料では共有文字列です。'),
 ('Excel','examples/tracker.xlsx','試行準備の進捗','空のセルにも塗りを保持。未保存の計算結果は空欄になります。'),
 ('PowerPoint','examples/meeting.pptx','中央店の受け取り改善','色面を含む12図形を確認。表題の左余白は指定の56pxに対し4pxで、枠の影も未反映です。'),
 ('PowerPoint','CT-176/title.pptx','月次報告','レイアウトから題名と副題の位置・大きさを継承。副題の書式選択には仮定が残ります。'),
 ('Word','examples/plan.docx','昼休みの試行計画','段落の改ページ前指定により、9段落と7段落に分かれます。'),
 ('Word','quarter/sample.docx','四半期の営業報告','元の2資料は重複した描画IDで停止しました。この対照は番号だけを振り直したものです。'),
 ('Word','quarter/variant.docx','営業報告・色指定の比較','見出しを文字スタイルの紺から直接指定の緑に変更。混在書式は先頭の書式で近似します。'),
]
cards = []
for kind,key,label,desc in labels:
    separate = key in s['distinct']
    doc = s['distinct' if separate else 'documents'][key]
    assert doc['load']=='strict'
    pages = []
    for j,p in enumerate(doc['pages']):
        f = src/'screen'/p['png']
        assert hash_file(f)==p['pngSha256']
        w,h = p['size']
        pages.append(dict(width=w,height=h,d=len(p['elements']),
                          png=base64.b64encode(f.read_bytes()).decode('ascii')))
        if key.startswith('examples/'):
            from struct import unpack
            ref = ROOT/'evidence/iso-refresh/examples'/(Path(key).stem+f'.pdf{j}.png')
            img = ref.read_bytes()
            rw,rh = unpack('>II',img[16:24])
            pages[-1]['ref']=dict(width=rw,height=rh,png=base64.b64encode(img).decode('ascii'))
    cards.append(dict(kind=kind,id=key,label=label,desc=desc,separate=separate,pages=pages))
assert sum(len(c['pages']) for c in cards)==14
html = """<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">
<title>Miruplex | 新エンジンの表示検証</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#152d46;font:15px/1.7 system-ui,sans-serif}
main{max-width:1130px;margin:auto;padding:26px 24px 60px}header,.row,nav{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{border-bottom:1px solid #cad6dc;padding-bottom:16px}header b{font-size:20px;letter-spacing:.04em}header b i{font-style:normal;color:#04756c}
h1{font-size:clamp(26px,4vw,37px);letter-spacing:.015em;margin:28px 0 2px;line-height:1.45}h2{font-size:20px;margin:0}p{margin:6px 0;color:#445468}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:22px 0}.stats div,section{background:white;border:1px solid #dae1e7;border-radius:12px;padding:20px}
strong{display:block;font-size:32px;line-height:1.45;letter-spacing:-.025em;font-variant-numeric:tabular-nums}small,aside{color:#526576;font-size:13px}
nav{justify-content:flex-start;gap:6px}select,button{border:1px solid #c1cfd8;border-radius:7px;background:white;color:inherit;font:inherit;font-weight:600;padding:6px 12px;cursor:pointer;max-width:100%}
button[aria-pressed=true]{background:#17455c;border-color:#17455c;color:white}button:disabled{opacity:.35;cursor:auto}button:enabled:hover{border-color:#048476}button:focus-visible,select:focus-visible{outline:3px solid #16bea5}
#lead{margin:10px 0 14px}#mark,header span{background:#e1f4ee;color:#00594d;border-radius:6px;padding:4px 8px;font-size:13px;font-weight:650}
#mark.extra,header span{background:#fff2db;color:#8b4604}.row.gap{margin:12px 0}.desk{max-height:82vh;background:#e8edf0;border:1px solid #d4dfe3;overflow:auto;padding:12px;border-radius:8px}
#sheet{background:white;box-shadow:0 2px 7px #253b4b20;overflow:hidden;margin:auto;position:relative}img{display:block;position:absolute;top:0;left:0;max-width:none}
table{width:100%;border-collapse:collapse;font-size:14px;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
th,td{padding:10px;border-bottom:1px solid #e3e9ed}th:first-child,td:first-child{text-align:left}th{color:#435969}tfoot{font-weight:bold;background:#f0f7f6}
section{margin-top:18px}section p{font-size:14px}details{margin:13px 0 0;border-top:1px solid #dfe4e8;padding-top:12px}summary{cursor:pointer;font-weight:650}code{word-break:break-all;font-size:12px}aside{margin-top:18px}
@media(max-width:680px){main{padding:16px 10px}.stats{gap:5px}.stats div,section{padding:12px 8px}strong{font-size:22px}small,.stats div,button,select{font-size:12px}nav{gap:4px}button,select{padding:6px 8px}.desk{padding:4px}.row{gap:6px}#choice{width:100%}table{font-size:12px}th,td{padding:8px 5px}}
</style><main>
<header><b>Miru<i>plex</i>　<small>新エンジン / R0</small></b><span>公開条件は未達</span></header>
<h1>合成資料の表示検証</h1>
<p>固定した10件を再試験しました。読み込みを期待した8件と、拒否を期待した2件を分けて集計しています。</p>
<div class="stats"><div>読み込み成功<strong>6 / 8</strong><small>前回 0件</small></div><div>要素表示率<strong>76.08%</strong><small>439 / 577 要素</small></div><div>期待した拒否<strong>2 / 2</strong><small>負の軸ID</small></div></div>
<section><div class="row"><nav aria-label="形式"><button>Excel</button><button>PowerPoint</button><button>Word</button></nav>
<select id="choice" aria-label="資料"></select></div>
<p id="lead"></p><div class="row gap"><span id="mark"></span><nav aria-label="ページ"><button id="prev">前へ</button><span id="num" aria-live="polite"></span><button id="next">次へ</button><button id="zoom" aria-pressed="false">原寸</button></nav></div>
<div id="compare" hidden><div class="row gap"><nav aria-label="比較する画面"><button id="engine" aria-pressed="true">新エンジン</button><button id="reference" aria-pressed="false">参考PDF</button></nav><small>参考画像は LibreOfficeDev 26.8 の印刷出力です。</small></div></div>
<div class="desk" tabindex="0"><div id="sheet"><img id="shot" alt=""></div></div>
<div class="row gap"><code id="filename"></code><small>実測画面と参考画像は文書領域を表示</small></div></section>
<section><h2>原本の成績</h2><div style="overflow:auto"><table><thead><tr><th>形式</th><th>読込成功</th><th>表示要素</th><th>表示率</th><th>期待拒否</th></tr></thead>
<tbody><tr><td>Word</td><td>1 / 3</td><td>16 / 154</td><td>10.39%</td><td>対象なし</td></tr>
<tr><td>Excel</td><td>3 / 3</td><td>407 / 407</td><td>100%</td><td>対象なし</td></tr>
<tr><td>PowerPoint</td><td>2 / 2</td><td>16 / 16</td><td>100%</td><td>2 / 2</td></tr></tbody>
<tfoot><tr><td>全体</td><td>6 / 8</td><td>439 / 577</td><td>76.08%</td><td>2 / 2</td></tr></tfoot></table></div>
<details open><summary>Word の原本2件を止めた理由</summary>
<p>四半期報告の本文・ヘッダー・フッターで、描画枠に同じ番号1、画像に同じ番号0が繰り返し現れました。各種別で文書内の一意性を検査し、ヘッダーの重複で停止しました。番号の値そのものや、同じ画像を複数回使うことは許容しています。</p>
<p>番号を分けた別の合成資料では画像10点を含む138要素すべてを確認しました。上のWordタブで確認できます。原本の成績には含めていません。</p></details>
<details><summary>PowerPoint の2件と画像破損の対照</summary><p>2件とも2枚目のグラフに負の軸IDがあり、符号なし整数の要件を満たしません。先のスライドも表示せず停止しました。全軸を正の番号に置き換えた別対照ではグラフの未対応を検出しました。</p><p>別の試験でWordの最後の画像の行フィルタを破損させ、チェックサムを全て再計算しても読み込みを拒否しました。いずれの停止後も正常資料に切り替えられました。</p></details>
<details><summary>測定したものと未確認の範囲</summary><p>実際にブラウザで各資料を開き、出所と文書順、文字や色面、画像の画素、表示範囲、拒否後の復帰を検査しました。表示率の分母には読み込みが止まった2件の138要素も含みます。Officeの実機出力と比べた描画忠実度と、実資料12件は未評価です。</p>
<p>Wordの混在書式は先頭の書式で近似し、Excelでは計算式の保存値を使います。PowerPointの副題の書式選択は暫定です。</p>
<code>Chromium __BROWSER__<br>WASM SHA-256 __WASM__</code></details></section>
<aside>すべて合成資料です。画像はこのファイルに含まれ、外部通信はありません。</aside></main>
<script>
const docs=__DATA__, $=id=>document.getElementById(id), buttons=[...document.querySelectorAll('section:first-of-type nav:first-child button')].slice(0,3);
let page=0,doc,actual=false,reference=false;
function size(){
 const el=$('sheet'),frame=el.parentNode,shot=$('shot'),p=reference?doc.pages[page].ref:doc.pages[page];
 if(!shot.naturalWidth)return;
 const ratio=actual?1:Math.min(1,(frame.clientWidth-2*parseFloat(getComputedStyle(frame).paddingLeft))/p.width);
 el.style.width=(ratio*p.width)+'px';el.style.height=(ratio*p.height)+'px';shot.style.width=(ratio*shot.naturalWidth)+'px';
}
function display(){
 const p=doc.pages[page];$('compare').hidden=!p.ref;
 $('engine').setAttribute('aria-pressed',String(!reference));$('reference').setAttribute('aria-pressed',String(reference));
 $('lead').textContent=doc.desc;
 $('mark').className=doc.separate?'extra':'';
 $('mark').textContent=reference?'参考画像・採点外':(doc.separate?'別ID対照・集計外':'原本')+'　'+p.d+' 要素';
 $('filename').textContent=(doc.separate?'distinct/':'')+doc.id;
 $('prev').disabled=page===0;$('next').disabled=page===doc.pages.length-1;
 $('num').textContent=(page+1)+' / '+doc.pages.length;
 $('shot').alt=(reference?'参考画像 ':'新エンジン ')+doc.label+' '+(page+1)+'枚目';$('shot').onload=size;
 $('shot').src='data:image/png;base64,'+(reference?p.ref.png:p.png);
 $('sheet').parentNode.scrollTo(0,0);
}
$('engine').onclick=()=>{reference=false;display()};$('reference').onclick=()=>{reference=true;display()};
function change(){reference=false;doc=docs[Number($('choice').value)];page=0;display()}
function tabs(kind){
 buttons.forEach(b=>b.setAttribute('aria-pressed',String(b.textContent===kind)));
 $('choice').replaceChildren();
 docs.forEach((d,i)=>{if(d.kind===kind)$('choice').add(new Option(d.label+(d.separate?'（別ID）':''),i))});change()
}
buttons.forEach(b=>b.onclick=()=>tabs(b.textContent));$('choice').onchange=change;
$('prev').onclick=()=>{if(page>0){page--;display()}};
$('next').onclick=()=>{if(page+1<doc.pages.length){page++;display()}};
$('zoom').onclick=()=>{actual=!actual;$('zoom').setAttribute('aria-pressed',String(actual));size()};
window.addEventListener('resize',size);tabs('PowerPoint');
</script></html>"""
base = 'Miruplex-R0'
page = out/(base+'.html')
page.write_text(html.replace('__DATA__',json.dumps(cards,ensure_ascii=False)).replace('__BROWSER__',s['browser']).replace('__WASM__',s['wasm']))
if final:
    files = set(record['changed'])|set(record['task']['files'])
    for root in ['src/rebuild','web/rebuild','tests/rebuild','tools/rebuild','docs/rebuild/release',
                 'evidence/entry','evidence/rich']:
        files.update(str(f) for f in Path(root).rglob('*') if f.is_file() and not {'target','__pycache__'}.intersection(f.parts))
    files.update(['evidence/rc0/truth.'+ext for ext in ('py','json','md')])
    files.update(['evidence/pxd/initial.json','evidence/office-fix/fixtures.zip','evidence/ppt-compat/title.pptx',
                  'docs/rebuild/inheritance.md','docs/rebuild/layers.md','docs/rebuild/xsd-sha256.json'])
    files.update(str(f) for f in Path('evidence/iso-refresh/examples').glob('*.pdf*'))
    files.update('evidence/iso-refresh/examples/'+d for d in ('meeting.pptx','plan.docx','tracker.xlsx'))
    with ZipFile(out/(base+'.zip'),'w',compression=ZIP_DEFLATED) as z:
        z.write(page,page.name)
        for f in sorted(files):
            assert Path(f).is_file() and not Path(f).is_symlink() and '..' not in Path(f).parts and not Path(f).is_absolute()
            z.write(f)
    with ZipFile(out/(base+'.zip')) as z:
        assert z.testzip() is None
    shutil.copyfile(src/'screen/examples-meeting.pptx-1.png',out/(base+'.png'))
print(len(cards),page.stat().st_size)
