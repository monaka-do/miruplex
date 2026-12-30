import {setup} from './panel-h02.js';
import {Reader,sectionInputLimit} from './view-h02.js';
const el=id=>document.getElementById(id);
const reader=new Reader(el('page')), num=el('num'), picker=el('file');
let file=null, serial=0, busy=false, pos=1;
const diagnosing=()=>el('delivery').dataset.state==='waiting';
const blocked=()=>busy || el('delivery').dataset.ready!=='yes';
function controls(){
  el('delivery').querySelector('button').disabled=busy||diagnosing();
  el('close').disabled=!file;
  el('prev').disabled=blocked()||!file||pos<=1;
  el('go').disabled=el('next').disabled=blocked()||!file;
  el('open').disabled=num.disabled=blocked();
}
function closeDoc(){
  resetReason(); serial++; file=null;
  el('actual').textContent='本文検査は未実施です。'; reader.clear(); picker.value='';
  el('state').textContent='文書を閉じました。'; controls();
}
async function show(n){
  if(!file||blocked())return;
  resetReason();
  if(!Number.isSafeInteger(n)||n<1||n>0xffffffff){
    el('state').textContent='1以上の有効なスライド番号を指定してください。';return;
  }
  resetReason(); reader.clear();
  const id=++serial;
  busy=true; pos=n; num.value=n; controls();
  el('state').textContent=n+'枚目を解析中…';
  try {
    el('actual').textContent='表示要求を処理中…';
    const data=new Uint8Array(await file.arrayBuffer());
    if(id!==serial)return;
    const status=await reader.openCompatible(data,id,n);
    if(id!==serial)return;
    el('actual').textContent=status==='ok'||/^(structure|xml|layout|opc):/.test(status)
      ? '本文の長さ・SHA-256 一致、WASM 起動済み。' : '処理停止。下の診断を確認してください。';
    if(status==='ok'){
      el('state').textContent=n+'枚目を表示中 · '+(reader.snapshot().load==='compatible'?'互換処理あり':'厳密読込');
    }else{
      const info=reader.reason;
      const detail=info?.generation===reader.snapshot().generation ? info.detail : undefined;
      reader.clear(); explain(status,detail,n);
    }
  }catch{
    if(id===serial){el('actual').textContent='確認できませんでした。';reader.clear();el('state').textContent='読み込みに失敗しました。ファイルを選び直してください。'}
  }finally{busy=false;controls()}
}
el('open').onclick=()=>picker.click();
picker.onchange=()=>{
  if(blocked())return;
  const f=picker.files[0]; if(!f)return;
  closeDoc();
  if(!/\.pptx$/i.test(f.name)||!f.size||f.size>sectionInputLimit){
    if(f.size>sectionInputLimit) explain('package:limit',[44,f.size,sectionInputLimit,0]);
    else el('state').textContent='空でないPPTXを選んでください。';
    return;
  }
  file=f; controls(); show(num.valueAsNumber);
};
el('prev').onclick=()=>show(pos-1);
el('next').onclick=()=>show(pos+1);
el('go').onclick=()=>show(num.valueAsNumber);
num.onkeydown=e=>{if(e.key==='Enter')show(num.valueAsNumber)};
el('close').onclick=closeDoc;
window.addEventListener('pagehide',closeDoc);

function resetReason(){
  reader.reason=null;
  el('why').replaceChildren();
  el('why').hidden=true;
}
function explain(status,detail=[],n){
  resetReason();
  const [stage,kind]=status.split(':');
  const [id,a,b,part]=detail;
  const stages={package:'PPTXパッケージ',xml:'XML解析',structure:'文書構造・部品の検査',meaning:'スライド選択',layout:'配置・可視性検査',drawing:'描画データ生成',worker:'解析エンジン',viewer:'ブラウザ表示'};
  const kinds={limit:'処理上限・特例条件により停止',unsupported:'未対応の構造または組み合わせ',forbidden:'許可されていない入力',invalid:'検査に不合格',suppressed:'非表示スライド','invalid-reference':'指定したスライドがありません',timeout:'処理時間を超過',failed:'処理に失敗',busy:'処理枠を確保できません',font:'フォントを確認できません','unsupported-png16':'16ビットPNGは未対応','unsupported-cmyk-jpeg':'CMYK JPEGは未対応'};
  const names={45:'WASMのHTTP応答・形式',46:'WASMの期待情報・照合機能',47:'WASMの受信・展開',48:'WASMの固定領域・BYOB読込',49:'WASMの展開後サイズ不一致',50:'WASMのSHA-256不一致',51:'WASMの初期化失敗',1:'ZIPの展開・検査',2:'部品と参照関係の検査',3:'XMLの解析',4:'文書構造の検査',5:'ZIP内の項目数',6:'ZIP内の項目名の長さ',7:'ZIP内の1項目の展開サイズ',8:'ZIP全体の処理予算',9:'ZIPの累計展開サイズ',10:'画像1点のファイル容量',11:'画像の寸法・画素数',12:'画像ヘッダー検査',13:'原寸背景の復号予約',14:'原寸背景と前景の共存条件',15:'原寸画像の配置',16:'背景を含むスライドのXML事前検査',17:'PNG背景の参照・所有者・ツリー検査',18:'縮小前の背景配置検査',19:'文書内の画像の合計画素数',20:'描画応答の容量',21:'画面内の画像数',22:'画面内の画像の合計容量',23:'画面内の合計画素数',24:'描画項目・ランの累計',25:'文字データの累計',26:'行数の累計',27:'影の描画予算',28:'前景の文字図形の条件',29:'文字図形の塗り・線・効果の構成',30:'原寸画像の参照元',31:'関係ファイルの累計容量',32:'XMLの入力サイズ',33:'XMLの入れ子の深さ',34:'XMLの要素数',35:'XMLの1要素の属性数',36:'XMLの値の容量',40:'画像の横方向の描画区間数',41:'画像の描画色数',42:'WASMの配信形式',43:'WASMの配信サイズ',44:'選択したPPTXのファイル容量'};
  const notes={
    8:'展開サイズに管理コストを加えた予算を超えました。',
    11:'通常枠（各辺4,096px以内、1,048,576画素以内）を超え、原寸PNG背景の特例も適用できません。',
    13:'原寸背景は最大2件で、重複した予約もできません。',
    14:'原寸背景のあるスライドで対象外の要素を検出しました。'+(['','挿入画像（p:pic）','グループ図形','表・グラフなどの枠','接続線','代替コンテンツ'][a]||''),
    15:'原寸画像を参照するスライドに背景指定（p:bg）がありません。挿入画像には背景の特例を適用できません。',
    16:'背景用の事前解析が失敗しました。容量超過とは限りません。',
    17:'スライド直下の背景参照と前景構造を確認できません。',
    18:'表示面、背景の全面配置、重複利用、非表示状態などの条件を満たしません。',
    27:'影の距離・ぼかし・個数・描画面積のいずれかが範囲外です。',
    28:'直接配置された表示対象の矩形テキストボックスに限定しています。',
    29:'この試験版では塗りなしの文字図形に限定しています。',
    30:'画像を所有する単一スライドを特定できないか、参照元が特例の条件外です。',
    31:'関係ファイルの累計予算（1,572,864 B）を超えました。',
    40:'同色が横に連続する部分を1区間として数えます。画面内の画像の累計です。',
    41:'画像ごとの色数を画面内で累計します。',
    42:'単一のgzip以外の圧縮指定です。PPTXの容量とは別です。',
    43:'配信サイズの指定が不正、上限超過、または期待長と不一致です。PPTXの容量とは別です。'
  };
  const fmt=x=>x.toLocaleString('ja-JP');
  const add=(tag,s)=>{const node=document.createElement(tag);node.textContent=s;el('why').append(node)};
  el('state').textContent=n?n+'枚目を表示できません。':'ファイルを開けません。';
  add('h2',names[id]||stages[stage]||'読み込み');
  add('p',kinds[kind]||'処理が停止しました。');
  if([5,6,7,9,10,19,20,21,22,23,24,25,26,40,41,44].includes(id)){
    const unit=([6,7,9,10,20,22,25,44].includes(id)?' B':[19,23].includes(id)?' 画素':id===41?' 色':id===40?' 区間':'');
    add('p',(id===9?'この項目の展開量 ':'検査時 ')+fmt(a)+unit+' ／ '+(id===9?'残り ':'上限 ')+fmt(b)+unit);
  }
  if(id>=32&&id<=36)add('p','上限 '+fmt(b)+([32,36].includes(id)?' B':'')+' ／ XML内のバイト位置 '+fmt(a));
  if(notes[id])add('p',notes[id]);
  if((!id||id<=4)&&!['invalid-reference','suppressed','timeout','busy','font'].includes(kind)){
    add('p',kind==='limit'?'この処理でどの上限に達したかは特定できません。':'これ以上の原因は特定できません。');
  }
  if(n && ['package','structure','xml','layout'].includes(stage)) add('p','文書全体の検査を含むため、指定したスライド以外が原因の場合もあります。');
  add('code',[status,id?'D'+id:null,part?'部品ID '+part:null,id<=4&&a?'バイト位置 '+a:null].filter(Boolean).join(' · '));
  el('why').hidden=false;
}

setup(controls,()=>busy);
