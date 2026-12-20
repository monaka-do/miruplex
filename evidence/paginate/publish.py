"""Bundle local screenshots, synthetic DOCXs and review evidence after verification."""
from pathlib import Path
import sys,json,hashlib,base64,shutil,re
from zipfile import ZipFile,ZIP_DEFLATED
E=Path(__file__).resolve().parent
ROOT=E.parents[1]
T=ROOT/'target/paginate'
draft='--draft' in sys.argv
O=T if draft else Path('/workspace/shared/downloads')
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def image(p):return 'data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()
stem='Miruplex-Pagination'
result=read(T/'draft.json' if draft else E/'result.json')
old=read(E/'before.json')
report=read(E/'report/checked.json')
assert all(result[k]==old[k] for k in ('browser','font'))
assert all(result[k]==report[k] for k in ('browser','font','binary','wasm'))
assert report['sha256']==sha(E/'report'/(stem+'-Report.docx'))
assert not any(o['visible'] for k,o in old['checks'].items() if k!='original')
labels={
'widow':('孤立行を防ぐ','37行の段落を35行と2行に分けます。2ページ目は第36行から始まります。'),
'off':('孤立行を許す','同じ長さでも設定を解除すると36行と1行に分かれ、2ページ目は第37行から始まります。'),
'keepLines':('段落をまとめる','37行の段落が2ページ目から始まり、表全体が3ページ目に移動します。'),
'keepNext':('見出しと本文を連結','段落と、その直後の見出しを一緒に次のページへ送ります。'),
'loose':('連結を解除','直前の段落が最初のページに残ります。「見出しと本文を連結」と比べてください。'),
'table':('表の移動','1ページ目に入り切らない表を、25セルすべてまとめて次のページに配置します。'),
'many':('多数の段落','多数の短い段落を、順番と余白を保って次のページに送ります。'),
'original':('前回の原本','元の2ページは前回と同じ画像になりました。画像内の記述は修正前の報告内容です。')}
records={}
folder=T/'draft' if draft else E/'screen'
for k,(name,detail) in labels.items():
    row=result['checks'][k]
    assert row['sha256']==old['checks'][k]['sha256']
    pages=[]
    for pg in row['pages']:
        path=folder/pg['png']
        assert sha(path)==pg['pngSha256']
        pages.append(dict(src=image(path),origin='明示改ページ' if pg['position']==2 else
                          '自動改ページ' if pg['fragment']>1 else '先頭ページ'))
    records[k]=dict(name=name,detail=detail,pages=pages)
for pg in report['pages']:assert sha(E/'report'/pg['png'])==pg['pngSha256']
records['new']=dict(name='今回の結果報告書',detail='明示改ページを含まない文書です。見出しが後続の本文と一緒に2ページ目へ移動しました。',pages=[
    dict(src=image(E/'report'/p['png']),origin='先頭ページ' if i==0 else '自動改ページ') for i,p in enumerate(report['pages'])])
html="""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Wordの自動改ページを確認｜Miruplex</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#132e47;background:#f1f5f8;font:16px/1.7 system-ui,sans-serif}
main{max-width:1190px;margin:auto;padding:clamp(14px,3vw,42px)}
header{border-top:5px solid #087268;padding-top:16px}h1{font-size:clamp(24px,3.2vw,38px);margin:7px 0;line-height:1.35}h2{font-size:21px;margin:18px 0 10px}p{margin:7px 0 14px}
small,.eyebrow{font-size:13px;font-weight:700;color:#08665e;letter-spacing:.08em}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:22px 0 0}
button,select{font:600 14px/1.6 system-ui,sans-serif;cursor:pointer;background:white;color:#183550;border:1px solid #b9cbd6;border-radius:7px;min-height:40px;padding:7px 14px}
button:disabled{opacity:.4;cursor:default}button:hover:enabled,select:hover{border-color:#08665e}
button[aria-pressed=true]{background:#07665e;color:white;border-color:#07665e}
#hint{min-height:27px;font-size:15px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.card{overflow:hidden;border:1px solid #ccdae4;border-radius:10px;background:white}
.bar{background:#e0eaf1;padding:10px 16px;display:flex;align-items:center;gap:10px;font-size:15px;font-weight:700}
.bar span{margin-left:auto;color:#07635b;font-size:14px}.crop{position:relative;overflow:hidden;aspect-ratio:704/326}
.crop img{position:absolute;width:181.82%;left:-6.4%;top:-234.8%}
.head img{top:-9%}.preview{width:100%;max-width:794px;margin:12px auto 24px;aspect-ratio:794/1127;overflow:hidden;box-shadow:0 3px 16px #19375119}.preview img{display:block;width:161.21%}
.controls{display:flex;align-items:center;gap:9px;flex-wrap:wrap;margin:10px 0}.controls select{margin-right:auto}#status{min-width:95px;text-align:center}
aside{border-left:4px solid #0a776b;background:#e1efee;padding:15px 20px;margin-top:16px}footer{padding-top:12px;color:#496277;font-size:13px}
@media(max-width:760px){.grid{grid-template-columns:1fr;gap:10px}.controls select{width:100%}.controls{justify-content:center}.bar{font-size:14px}button{padding:7px 10px}#hint{min-height:54px}}
</style>
<main><header><div class="eyebrow">MIRUPLEX　/　WORD　　自動改ページ</div>
<h1>次ページに1行だけが残るのを防ぐ</h1>
<p>前回の報告書を使った検証です。本文の同じ段落を37行に延ばし、孤立行を防ぐ設定を切り替えました。画像は実際の新エンジンの表示です。</p></header>
<section id="boundary"><nav><button id="on" aria-pressed="true">既定　35行 ＋ 2行</button><button id="off" aria-pressed="false">解除　36行 ＋ 1行</button></nav>
<p id="hint" aria-live="polite"></p>
<div class="grid"><div class="card"><div class="bar">1ページ目の末尾<span id="last"></span></div><div class="crop"><img id="tail" alt="改ページ直前の本文とフッター"></div></div>
<div class="card"><div class="bar">2ページ目の先頭<span id="first"></span></div><div class="crop head"><img id="top" alt="欄外と改ページ後の本文"></div></div></div></section>
<h2>文書ごとにページをめくる</h2>
<div class="controls"><select aria-label="検証する文書" id="choice"></select><button id="prev">前へ</button><b id="status" aria-live="polite"></b><button id="next">次へ</button></div>
<p id="description"></p>
<div class="preview"><img id="full" alt="選択したページの実測画面"></div>
<aside><b>試験の範囲</b>　前回の原本1件と変更版7件で全24ページを表示しました。今回の報告書2ページは別に検証しています。単一節・横書き1段組の合成文書が対象です。大きな表の内部での分割や空段落の扱いには制限があります。</aside>
<footer>ISO/IEC 29500-1:2026　§§17.3.1.14–15、.23、.33、.44　｜　Chromium 156　｜　Noto Sans CJK JP<br>図中の行数はこの環境での結果です。異なる書体や Microsoft Word 実機での同じ改ページ位置は保証していません。</footer>
</main>
<script>
const docs=RECORDS;
const get=k=>document.getElementById(k);
const sel=get('choice');
for(const [id,d] of Object.entries(docs))sel.add(new Option(d.name,id));
let cursor=0;
function show(i){
 const doc=docs[sel.value],page=doc.pages[i];if(!page)return;
 cursor=i;get('prev').disabled=!i;get('next').disabled=i==doc.pages.length-1;
 get('status').textContent=(i+1)+' / '+doc.pages.length;
 get('description').textContent=page.origin+'　｜　'+doc.detail;get('full').src=page.src;
}
function compare(active){
 const key=active?'widow':'off',d=docs[key];
 get('on').setAttribute('aria-pressed',String(active));get('off').setAttribute('aria-pressed',String(!active));
 get('hint').textContent=d.detail;get('last').textContent=active?'第35行まで':'第36行まで';get('first').textContent=active?'第36行から':'第37行から';
 get('tail').src=d.pages[0].src;get('top').src=d.pages[1].src;sel.value=key;show(0);
}
get('on').onclick=()=>compare(true);get('off').onclick=()=>compare(false);
sel.onchange=()=>show(0);get('prev').onclick=()=>show(cursor-1);get('next').onclick=()=>show(cursor+1);compare(true)
</script></html>""".replace('RECORDS',json.dumps(records,ensure_ascii=False))
(O/(stem+'.html')).write_text(html)
if draft:sys.exit()
assert read(E/'record.json')['stage']=='done'
assert read(E/'rebuild.json')['paginate']==sha(E/'result.json')
assert sha(E/(stem+'.docx'))==result['checks']['widow']['sha256']
for f in [E/(stem+'.docx'),E/'report'/(stem+'-Report.docx')]:shutil.copyfile(f,O/f.name)
shutil.copyfile(E/'ui/shots/candidate-1100-auto-2.png',O/(stem+'-UI.png'))
sys.path.insert(0,str(ROOT/'tests/rebuild'))
from paginate import make_inputs
with ZipFile(O/(stem+'.zip'),'w',ZIP_DEFLATED) as z:
    hashes=[]
    def add(key,raw):
        z.writestr(key,raw)
        hashes.append(hashlib.sha256(raw).hexdigest()+'  '+key)
    for k,raw,_ in make_inputs():
        assert hashlib.sha256(raw).hexdigest()==result['checks'][k]['sha256']
        add('fixtures/'+k+'.docx',raw)
    for sub in ['report','screen','ui/shots']:
        for path in sorted((E/sub).iterdir()):
            if path.is_file():add(path.relative_to(E).as_posix(),path.read_bytes())
    for file in ['before.json','result.json','positions.log','version.sha256']:
        add('checks/'+file,(E/file).read_bytes())
    for path in sorted(E.glob('*.md')):
        add('checks/'+path.stem+'.txt',re.sub(r'\[([^]]+)\]\(([^)]+)\)',r'\1（\2）',path.read_text()).encode())
    add(stem+'.html',html.encode())
    add('README.txt',('Miruplex-Pagination.html を開くと、実測画面をオフラインで比較できます。\n'
                       'report は今回の結果報告書と表示画面、fixtures は検証した8文書です。\n'
                       'original が前回の原本、widow は37行の段落、off はその孤立行防止を解除。\n'
                       'keepLines は段落一括、keepNext と loose は段落連結の有無、table は表の移動、many は多数の段落です。\n'
                       'screen は各ページ、ui/shots はPCとスマホ幅の操作時の画面、checks はレビューと測定値です。\n'
                       '審査記録内のパスは開発用リポジトリを基準としています。\n').encode())
    z.writestr('SHA256SUMS.txt','\n'.join(hashes)+'\n')
with ZipFile(O/(stem+'.zip')) as z:
    assert z.testzip() is None
    for line in z.read('SHA256SUMS.txt').decode().splitlines():
        digest,name=line.split('  ',1)
        assert hashlib.sha256(z.read(name)).hexdigest()==digest
print('ZIP verified',len(hashes),'members')
