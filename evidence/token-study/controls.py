"""Negative controls on copies. Fail back to original text on uncertain context."""
import copy,hashlib,json,subprocess,runpy
from pathlib import Path
out=Path('target/token-study')
p=runpy.run_path(str(out/'progress.py'))
d=p['data']
def selected(state):
    # The only validated preview is the saved, inactive snapshot.
    if (state['pending'] or any(state['scores_due'].values()) or
        any(t['stage'] not in ('done','cancelled') for t in state['active_and_done'].values()) or
        any(v['status']!='deferred' or not v.get('history') for v in state['proposals'])):
        return 'full'
    if state!=d:return 'full'
    return 'summary'
assert selected(d)=='summary'
cases={}
for k,fn in [
 ('pending',lambda x:x['pending'].append({'id':'pending-control'})),
 ('assignment',lambda x:x['active_and_done']['joint-trial'].update(stage='review')),
 ('expected',lambda x:x['scores_due']['expected'].append('expected-control')),
 ('actual',lambda x:x['scores_due']['actual'].append('actual-control')),
 ('new_idea',lambda x:x['proposals'][0].update(status='pending',history=[]))]:
    x=copy.deepcopy(d)
    fn(x)
    assert selected(x)=='full'
    cases[k]='full'
r=json.load(open(out/'reread.json'))
def reuse(row,owner,same_context,raw):
    return owner==row['dev'] and same_context and hashlib.sha256(raw).hexdigest()==r['files_sha256'][row['file']] and row['saving']>0
ok=[]
for row in r['rows']:
    raw=Path(row['file']).read_bytes()
    assert not reuse(row,'other',True,raw)
    assert not reuse(row,row['dev'],False,raw)
    assert not reuse(row,row['dev'],True,raw+b' ')
    if reuse(row,row['dev'],True,raw):ok.append(row)
assert len(ok)==13
m=json.load(open(out/'measure.json'))
for t,row in m['pairs'].items():
    for key,v in row.items():
        raw=Path(v['path']).read_text()
        assert hashlib.sha256(raw.encode()).hexdigest()==v['sha256']
        data=json.loads(raw)
        assert data['task']['id']==t and data['stage']==key
        assert json.dumps(json.loads(json.dumps(data,ensure_ascii=False,separators=(',',':'))),ensure_ascii=False,indent=2)+'\n'==raw
        broken=copy.deepcopy(data)
        del broken['task']['acceptance']
        assert json.dumps(broken,ensure_ascii=False,indent=2)+'\n'!=raw
# Public updates from the previous integration, with shorter variants for comparison.
messages=[
 ('3形式とも統合試験と既存の関連試験が通り、各担当とは別のレビュアーに確認を依頼しました。Wordではスタイル情報がないと非表示の判定を誤るおそれがあるため、今回の試作はその場合に読み込みを止める仕様です。','3形式で統合・既存試験に合格し、独立レビューを依頼しました。Word試作は非表示の誤判定を防ぐため、スタイル情報がない文書を拒否します。'),
 ('PPTXの独立レビューで、採用しなかった分岐の属性が原因で、正しい代替画像まで拒否する不具合が見つかりました。修正後、同じ属性を採用側と非採用側に置いた試験を追加し、再レビューも通りました。','PPTXの独立レビューで未選択の属性による代替画像の誤拒否を発見。修正後、採用・非採用の両側で試験を追加し、再承認されました。'),
 ('一時コピーでWordの本文量チェックを外したところ、新しい統合試験がそのまま通ってしまいました。段落と表の合計が1 MiBちょうどなら成功し、1バイト超えたら拒否する試験を追加して、検出できるか再確認します。','Wordのコピーで本文上限を外しても統合試験が通りました。段落と表の合計1 MiBで成功、1バイト超過で拒否する試験を追加し、再確認します。'),
 ('4件の独立レビューが完了しました。Wordの上限チェックと非表示判定、Excelの結合セル処理、PPTXの分岐選択をそれぞれ意図的に壊したところ、修正後の試験は4件とも検出しました。ここで対象を固定し、統合版の全検証を1回実行します。','独立レビュー4件が完了し、Wordの上限・非表示、Excel結合セル、PPTX分岐に入れた誤り4件も全て検出しました。版を固定し全検証を1回実行します。'),
 ('全検証は1回で合格し、所要時間は82.499秒でした。既存のOOXML試験40件と新規8件がすべて通り、既存の出力10点も前回と一致しました。これから独立レビュアーに、試験の抜けと効率評価の根拠を確認してもらいます。','全検証は1回82.499秒で合格。OOXML既存40件と新規8件が通り、旧出力10点も一致。試験の抜けと効率評価を独立審査に回します。'),
 ('最終承認まで完了し、対象ファイルと検証環境が途中で変わっていないことも確認しました。評価書には、過去の別版との時間比較と、今回の全検証で実測した時間を分けて記録しました。','最終承認済みです。対象と環境の不変を確認し、評価書では別版との時間比較と今回の実測を分けました。')]
counts=json.loads(subprocess.check_output(['node',out/'count.cjs'],input=json.dumps([s for pair in messages for s in pair]).encode()))
data=dict(restore=44,missing_acceptance_detected=44,status_fallback=cases,reread_guards_per_condition=len(r['rows']),short_excluded=len(r['rows'])-len(ok),messages=[dict(original=a,short=b,before=x,after=y) for (a,b),x,y in zip(messages,counts[::2],counts[1::2],strict=True)],reporting={'before':sum(counts[::2]),'after':sum(counts[1::2])})
print(data['reporting'])
(out/'controls.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
