# X1 独立審査　rebuild-pxd-one

**xreview 判定　統合検証へ進行可。** 担当は Excel の解析・可視性・座標。実装者は excelone。指摘1件を修正後に再試験した。統合ビルドの Worker・画面・再要求の合否は共通検証で確定する。公開と実資料は未審査。

- 審査版 `src/rebuild/src/package/office/sheets.rs` SHA-256 `4989774f7e5da2dbb04d08687d9b42be2d4ec976fd88f2f7a08461e7726cf2af`
- 審査用ホスト `office` SHA-256 `7aff687858c9d56f0c1dc79d671da4f00372ce00587cae17971b6b3da6801b61`
- 事前期待 `tests/fixtures/entry/x.json` SHA-256 `854cb80897c375248804ef7e3238a59d55b67b14c07826695986e2d86c7c6fc3`

## 規格と範囲

| 条件 | 審査結果 |
|---|---|
| X44・X38　ISO/IEC 29500-1:2026 §§12.3.24、18.2.19–20 | ブックを所有者とする worksheet 関係を各1度使用。名前・sheetId・関係の重複と未使用関係を検査。部品名・ZIP順・関係順・ID値に依存せず sheets 順に戻す。hidden、veryHidden も構造検査し、可視出力を空にする。 |
| X34・X35・CT-178　§§18.3.1.4、18.3.1.73、18.17.2.3.1、18.18.7 | 明示番地を優先し、省略時は直前の行または列から補完。空セルも数える。範囲・行一致・重複を非表示・画面外にも適用。A1、大文字小文字、絶対・混合参照の同一座標を照合。 |
| X17・X49　§§18.3.1.13、18.3.1.87、18.3.1.96 | 行列の hidden を先に解決。showZeros は数値ゼロの可視性にのみ作用。ビュー参照と v の最大1件を確認。補助XSDは ECMA-376 第5版の両語彙の sml.xsd を照合。 |
| 限定した製品判断 | 複数ビュー、同一ビュー再指定、式・文字列、単一画面を超える可視値は停止。重複ビューの最終指定採用、複数画面、表示書式、計算式や数値精度全般を確認済みとは扱わない。空の名前、大小文字の衝突、重なる列区間の拒否、0高の扱い、表示寸法・字体も試作条件。 |

## 指摘と再審

`x.package(profile)` の Other A1 の 731 を 1234567890 に変更する。旧審査ホスト `15af8eb022a34eba4bb1202e5187587e366422b4594a3f93f184bca58ea16d49` では両語彙で strict。80 px の枠に左余白4 px、固定 Liberation Sans 16 px の進み幅は Pillow 計測で89.0625 px。SVG の overflow=hidden で末尾を失う寸法だった。元画面の画素は未計測。変更後は表示可能な数値だけを対象に `fits_cell` が進み幅・基線・高さを検査。両語彙でこの入力の配置を unsupported とし、8桁と小数点を含む境界値を受理。非表示の長い値は出力せず次行を正しく配置した。別のフォントや寸法を採用する場合は再校正が必要。

## 出所と読込判定の再審

`Projection` への変更後に全群を再実施した。複数ビューの意味を特定できない入力は読み込みを拒否する。値の桁数・行高が X1 の固定寸法を超える場合は `load=strict` のまま `stage=Layout`、`status=unsupported`、`pages=[]` とし、原文とモデルを保持する。先頭シートに桁超過または重複ビューを置き、後続に A0 を加えた両語彙の計4件は、いずれも参照破損を先に検出して invalid で停止した。

両語彙の sparse、explicit-cell、explicit-row、explicit-zero、no-zero に日本語コメントと CRLF を挿入。UTF-8 原文のバイト列と別々に照合し、28可視セル×4種すべてで部品ID、先頭バイト、明示有無が一致した。row と cell は指定時に r 属性、未指定時にその要素の開始を指す。value は v 要素の開始、showZeros は明示属性または既定値を適用した sheetView の開始を指す。ビューもなければ worksheet の開始を指す。出所はホスト証跡に限られ、画面用の `Item::wire` には含まれない。非表示列や非表示行の位置計算まで全依存関係を追う証明は対象外。

## 独立実測

実装の期待生成関数を呼ばず、入力を Python 標準の ZIP_DEFLATED で逆順に再梱包。ホストの戻り値・部品ID・隠した内容・停止時の出力を検査した。失敗理由はホストの invalid と unsupported を照合し、XSD不適合と参照不整合の内訳は事前対照で区分した。診断自体がこの2種を区別するという主張はしない。

| 試験 | Strict | Transitional |
|---|---|---|
| 既定対照の逆順梱包 | 30/30。成功14、invalid 15、範囲外1。可視35セル | 同左 |
| 追加境界 | 29/29 | 29/29 |
| 出所照合 | 5/5。14可視セルの56出所 | 同左 |
| 複合エラーの優先順 | 2/2 | 2/2 |
| 7条件の直積 | 128/128。可視152セル | 同左 |

直積は Main の veryHidden 指定、シート順反転、7行と8行、A:B列とD列の各 hidden、ゼロ抑止の全組合せ。D7を指数表記の負のゼロに置換。順序・画面位置・行列・文字・非表示を独立計算し照合した。追加分は事前対照の表示率・忠実度に含めない。

<details>
<summary>独立試験の再現手順（リポジトリ直下）</summary>

```sh
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir /tmp/x1-review --example office
python3 -B - <<'PY'
import json,os,sys,io,subprocess,hashlib,zipfile
sys.path.insert(0,"evidence/entry")
import x
from pathlib import Path
exe=Path("/tmp/x1-review/debug/examples/office")
print("bin",hashlib.sha256(exe.read_bytes()).hexdigest(),"sheets",hashlib.sha256(Path("src/rebuild/src/package/office/sheets.rs").read_bytes()).hexdigest())
def call(files,layout=False,origins=False):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,entry in reversed(list(files.items())): z.writestr(name,entry)
    d=json.loads(subprocess.check_output([str(exe)],input=b.getvalue()))
    if layout:
        assert d['status']=='unsupported' and d['load']=='strict' and d['stage']=='Layout'
        assert d['pages']==[] and d['retained'] and len(d['model']['parts'])==3
        return d['status']
    if d['status']!='strict':
        assert not {'pages','kind','retained','model'}&set(d) and d.get('load')!='strict'
        return d['status']
    assert d['load']=='strict' and d['kind']=='excel' and d['retained'] and len(d['pages'])==2
    if origins:return d['pages']
    rows=[]
    for page,src in zip(d['pages'],[x.DATA,x.OTHER]):
        assert page['part']==list(reversed(files)).index(src)+1
        assert not page['hidden'] or not page['items']
        for i in page['items']:
            assert i['sources']==[page['part'],list(reversed(files)).index(x.BOOK)+1]
            rows.append((src,i['row'],i['col'],i['text'],i['rect']))
    return rows
def probe(profile):
    base=x.package(profile)
    def edit(name,old,new,path=x.OTHER,files=base):
        return call(x.edit(files,path,old,new),name in ('long-number','tiny-row','max-minus'))
    baseValues=call(base)
    assert len(baseValues)==3,baseValues
    count=0
    for name,old,new,path,expected in [
        ('long-number','731','1234567890',x.OTHER,'unsupported'),
        ('tiny-row','<row>','<row ht="10">',x.OTHER,'unsupported'),
        ('lower-case-dup','Other','main',x.BOOK,'invalid'),
        ('different-id-lexeme','sheetId="3"','sheetId="+009"',x.BOOK,'invalid'),
        ('escaping-name','Other','M_x0061_in',x.BOOK,'unsupported'),
        ('two-sheetviews','</sheetViews>','<sheetView workbookViewId="0" showZeros="0"/></sheetViews>',x.DATA,'unsupported'),
        ('mixed-address','<c>','<c r="$a$0001">',x.OTHER,baseValues),
        ('mixed-dup','<c>','<c r="A1"/><c r="$a$0001">',x.OTHER,'invalid'),
        ('empty-sheetviews','<sheetData>','<sheetViews/><sheetData>',x.OTHER,'invalid'),
        ('order','</worksheet>','<cols><col min="1" max="2"/></cols></worksheet>',x.OTHER,'invalid'),
        ('overlap','<sheetData>','<cols><col min="1" max="2" hidden="1"/></cols><cols><col min="2" max="3"/></cols><sheetData>',x.OTHER,'invalid'),
        ('last-column','<c>','<c r="XFD1"/><c>',x.OTHER,'invalid'),
        ('last-row','<row>','<row r="1048576"/><row>',x.OTHER,'invalid'),
        ('last-valid','<row><c>','<row r="1048576" hidden="1"><c r="XFD1048576">',x.OTHER,baseValues[:2]),
        ('last-hidden-oob','<row><c>','<row r="1048576" hidden="1"><c r="XFE1048576">',x.OTHER,'invalid'),
        ('hidden-large-value','<row>','<row hidden="1"><c><v>1234567890</v></c></row><row>',x.OTHER,baseValues[:2]+[(x.OTHER,2,1,'731',[0,0,80,24])]),
        ('empty-book-view','<workbookView/>','',x.BOOK,'invalid'),
        ('max-plus','731','12345678',x.OTHER,baseValues[:2]+[(x.OTHER,1,1,'12345678',[0,0,80,24])]),
        ('max-minus','731','-12345678',x.OTHER,'unsupported'),
        ('max-point','731','1234567.8',x.OTHER,baseValues[:2]+[(x.OTHER,1,1,'1234567.8',[0,0,80,24])]),
        ('negzero','731','-0E-9',x.OTHER,baseValues[:2]+[(x.OTHER,1,1,'0',[0,0,80,24])]),
        ('nonzero-underflow','731','1e-500',x.OTHER,'unsupported'),
        ('shared-string','<c>','<c t="s">',x.OTHER,'unsupported'),
        ('old-role','r:id="later"','r:id="shared"',x.BOOK,'invalid'),
        ('unused-rel','<sheet name="Other" sheetId="3" r:id="later"/>','',x.BOOK,'invalid'),
        ('rel-type','Id="later" Type="','Id="later" Type="wrong/',x.RELS,'invalid'),
        ('hidden-worksheet','sheetId="3"','sheetId="3" state="veryHidden"',x.BOOK,baseValues[:2]),
        ('formula','<v>731','<f>1+1</f><v>731',x.OTHER,'unsupported'),
        ('height-hidden','<row>','<row ht="0">',x.OTHER,baseValues[:2]),
    ]:
        got=edit(name,old,new,path)
        if got!=expected: print(profile,name,got,expected)
        else: count+=1
    assert count==29
    print(profile,count,"passed")
for p in x.NS:probe(p)
for profile in x.NS:
    vals=reject=unsupported=visible=0
    for name,f,expect in x.trials(profile):
        result=call(f)
        if expect=='unsupported':assert result=='unsupported';unsupported+=1
        elif isinstance(expect,str): assert result=='invalid'; reject+=1
        else:
            assert expect==[f"{'Main' if src==x.DATA else 'Other'}/{chr(c+64)}{r}={t}" for src,r,c,t,_ in result]
            vals+=1;visible+=len(result)
    print(profile,"controls-reversed",vals,reject,unsupported,visible)
# Use independent UTF-8 byte offsets, including CRLF and multibyte comments before values.
for profile in x.NS:
    n=0
    for name,files,_ in x.trials(profile):
        if name not in ('sparse','explicit-cell','explicit-row','explicit-zero','no-zero'):continue
        for src in (x.DATA,x.OTHER):
            files[src]='<!--先頭例-->\r\n'+files[src].replace('<sheetData>','<!--表-->\r\n<sheetData>')
        pages=call(files,origins=True)
        for page,src in zip(pages,(x.DATA,x.OTHER)):
            raw=files[src].encode()
            part=list(reversed(files)).index(src)+1
            at=lambda token,explicit:[part,raw.index(token),explicit]
            zero=at(b'showZeros=',True) if b'showZeros=' in raw else at(b'<sheetView ' if src==x.DATA else b'<worksheet ',False)
            for i in page['items']:
                token=b'<v>'+i['text'].encode()
                v=raw.index(token)
                r=raw.rindex(b'<row',0,v)
                c=raw.rindex(b'<c',0,v)
                def addr(start):
                    attr=raw.find(b'r=',start,raw.index(b'>',start))
                    return [part,attr if attr>=0 else start,attr>=0]
                assert i['origin']==dict(row=addr(r),cell=addr(c),showZeros=zero,value=at(token,True)),i
                n+=1
    assert n==14
    print(profile,"origins",n)
    malformed=x.edit(x.package(profile),x.OTHER,'<c>','<c r="A0">')
    # Later broken reference must prevent layout even if an earlier visible number overflows.
    assert call(x.edit(malformed,x.DATA,'<v>9','<v>1234567890'))=='invalid'
    assert call(x.edit(malformed,x.DATA,'</sheetViews>','<sheetView workbookViewId="0"/></sheetViews>'))=='invalid'
from itertools import product
for profile in x.NS:
    count=visible=0
    for main_hide,rev,hide7,hide8,hide_ab,hide_d,nozero in product((0,1),repeat=7):
        f=x.package(profile)
        if main_hide:f=x.edit(f,x.BOOK,'sheetId="9"','sheetId="9" state="veryHidden"')
        if rev:
            s=f[x.BOOK]
            a,b,c=s.index('<sheet '),s.rindex('<sheet '),s.index('</sheets>')
            f[x.BOOK]=s[:a]+s[b:c]+s[a:b]+s[c:]
        if hide7:f=x.edit(f,x.DATA,'<row r="7">','<row r="7" hidden="true">')
        if hide8:f=x.edit(f,x.DATA,'<row>','<row hidden="1">')
        if hide_ab:f=x.edit(f,x.DATA,'<sheetData>','<cols><col min="1" max="2" hidden="1"/></cols><sheetData>')
        if hide_d:f=x.edit(f,x.DATA,'<sheetData>','<cols><col min="4" max="4" hidden="true"/></cols><sheetData>')
        if nozero:f=x.edit(f,x.DATA,'workbookViewId="0"','workbookViewId="0" showZeros="0"')
        f=x.edit(f,x.DATA,'<v>0','<v>-0.0e+10')
        b=io.BytesIO()
        order=list(reversed(list(f)))
        with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for name in order: z.writestr(name,f[name])
        result=json.loads(subprocess.check_output([str(exe)],input=b.getvalue()))
        assert result['status']=='strict' and result['retained']
        desired_main=[]
        if not main_hide and not hide7 and not hide_d and not nozero:
            desired_main.append((7,4,'0',[80 if hide_ab else 240,144,80,24]))
        if not main_hide and not hide8 and not hide_ab: desired_main.append((8,1,'9',[0,144 if hide7 else 168,80,24]))
        expected=[[x.DATA,bool(main_hide),desired_main],[x.OTHER,False,[(1,1,'731',[0,0,80,24])]]]
        if rev:expected.reverse()
        got=[[order[p['part']-1],p['hidden'],[(item['row'],item['col'],item['text'],item['rect']) for item in p['items']]] for p in result['pages']]
        assert got==expected,(got,expected)
        count+=1
        visible+=len(desired_main)+1
    print(profile,count,visible)
PY
```

</details>
