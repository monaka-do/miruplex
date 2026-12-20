"""Generate an additional natural-flow report. No hard page breaks."""
import sys,json,re,os,subprocess
from pathlib import Path
from zipfile import ZipFile
from xml.sax.saxutils import escape
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from base64 import b64encode
from playwright.sync_api import sync_playwright
E=Path(__file__).resolve().parent
root=E.parents[1]
sys.path.insert(0,str(root/'tests/rebuild'))
from paginate import READ, AUDIT, digest, browser_font, CandidateHandler, vertical, BIN, WASM, OBSERVE, SOURCE
D=E/'report'
D.mkdir(exist_ok=True)
old=E.parent/'wordflow/report/Miruplex-Wordflow.docx'
assert digest(old.read_bytes())==SOURCE
out=D/'Miruplex-Pagination-Report.docx'
lines=[
'01     /     Word の検証結果',
'用紙に収まらない本文を次のページへ',
'前回のレポートと7種類の変更版で、自動改ページを検証しました。',
'明示的な改ページがなくても、本文を読み進められるようになりました。文章が長くなると、文字幅と行の高さに合わせて次のページに続きを配置します。',
'元からある改ページは維持し、ヘッダーとフッターを各ページに表示します。',
'同じ8文書を修正前後で比較',
'試験の内訳','文書数','旧版で表示','新版で表示','新版の頁数',
'前回の原本','1','1','1','2',
'長い段落と表','6','0','6','19',
'多数の段落','1','0','1','3',
'合計','8','1','8','24',
'旧版は先頭ページの表示を確認。新版は各文書の最終ページまで検査しました。',
'1行だけが残るのを防ぐ',
'第4段落を37行に延ばした資料では、最初のページに36行分の空きがあります。',
'最後の1行だけを次ページに残さず、前の行も一緒に送ります。',
'既定の設定では35行＋2行　　解除すると36行＋1行',
'改ページ後も文章の順序を確認',
'24ページの本文と表を原文順に照合しました。文字の欠落や重複はありません。',
'元の2ページのレポートは、同じブラウザとフォントで修正前後の画像が一致しました。',
'この報告書は追加の検証用です。明示的な改ページを入れず、見出しと本文を連結しました。',
'02     /     設計と制約',
'何を一緒に次ページへ送るか',
'文章のまとまりと表の位置を、文書内の指定から判断します。',
'孤立行と見出しの扱い',
'段落の途中で用紙が変わるときは、前後に原則として2行以上を確保します。',
'段落を分けない指定や、次の段落と分けない指定も読み取ります。',
'見出しと本文が一緒に収まる場合は、ページの末尾に見出しだけを残しません。',
'最初の行に指定された字下げは、続きのページの先頭では繰り返しません。',
'表と画像の扱い',
'ページの下に表が入りきらないときは、表全体を次のページに移します。',
'本文中の画像は同じ段落の文字と一緒に移動します。欄外の画像は各ページで再掲します。',
'規格と測定環境',
'ISO/IEC 29500-1 の段落配置、改ページ、行送り、孤立行防止の規定を参照しました。',
'Chromium と Noto Sans CJK JP を使用しました。環境が変わると行数は変わり得ます。',
'検証範囲と今後の課題',
'単一節・横書き1段組の合成文書を用いました。Word 実機との一致は未確認です。',
'用紙より高い表の分割、複数セクション、空段落が連続する場合の配置には制限があります。',
'分割できない長い語やページ数の上限を超えた場合は、表示を停止します。',
'実資料12件の検証と一般公開の判断は引き続き保留です。']
assert len(lines)==59
header='MIRUPLEX     /     ENGINEERING REPORT                                    OOXML'
footer='新エンジン評価　　合成資料による検証　　／　　自動改ページ'
with ZipFile(old) as src,ZipFile(out,'w') as dest:
    for entry in src.infolist():
        data=src.read(entry.filename)
        if entry.filename=='word/document.xml':
            xml=data.decode()
            assert xml.count('<w:pageBreakBefore/>')==1
            xml=xml.replace('<w:pageBreakBefore/>','')
            stream=iter(enumerate(lines))
            def sub(m):
                i,text=next(stream)
                para=re.sub(r'(<w:t(?: [^>]*)?>)[^<]*</w:t>',lambda t:t[1]+escape(text)+'</w:t>',m.group())
                if i in (0,1,2,5,32,36,40,41,42,43,44,45,46,48,51,54):
                    para=para.replace('<w:pPr>','<w:pPr><w:keepNext/>')
                return para
            data=re.sub(r'<w:p>.*?</w:p>',sub,xml).encode()
            assert next(stream,None) is None
            assert b'pageBreakBefore' not in data and b'<w:br' not in data
        if entry.filename=='word/footer1.xml':
            data=re.sub(r'<w:t>.*?</w:t>','<w:t>'+footer+'</w:t>',data.decode()).encode()
        if entry.filename=='docProps/core.xml':
            data=data.replace(b'Miruplex Wordflow',b'Miruplex Word pagination')
        dest.writestr(entry,data)
data=out.read_bytes()
cli=json.loads(subprocess.check_output([BIN],input=data,timeout=30))
assert cli['status']==cli['load']=='strict' and len(cli['pages'])==1,cli.get('status')
items=cli['pages'][0]['items']
assert [item['text'] for item in items]==[header,*lines,footer]
print('CLI: 1 logical interval',len(items),'elements',flush=True)
if '--native' in sys.argv:sys.exit()
record=dict(binary=digest(BIN.read_bytes()),wasm=digest(WASM.read_bytes()),sha256=digest(data),pages=[])
with ThreadingHTTPServer(('127.0.0.1',0),partial(CandidateHandler,directory=str(vertical.SITE))) as server,sync_playwright() as pw:
    server.served=[]
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with pw.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'),args=['--no-sandbox']) as browser:
            page=browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,service_workers='block')
            host='http://127.0.0.1:'+str(server.server_port)
            allowed={host+s for s in ['/','/view.js','/worker.js','/wasm.wasm']}
            errors=[]
            def intercept(route):
                if route.request.url in allowed and route.request.method=='GET':
                    return route.continue_()
                errors.append('unexpected request')
                return route.abort()
            page.context.route('**/*',intercept)
            page.goto(host+'/#reader')
            page.wait_for_function("typeof reader?.openSection==='function'")
            page.evaluate(AUDIT)
            record.update(browser=browser.version,font=browser_font(page,page.context.new_cdp_session(page)))
            collected=['']*len(items)
            order=[]
            for frag in (1,2):
                r=page.evaluate(READ,[b64encode(data).decode(),1,1,frag])
                st=r['state']
                assert r['result']=='ok' and st['load']=='strict' and (st['fragment'],st['fragments'])==(frag,2),st
                obs=page.evaluate(OBSERVE)
                rows=obs['rows']
                assert obs['text']==obs['selection'].replace('\n','')
                for row in rows:
                    i=int(row['data']['order'])
                    text=''.join(l['text'] for l in row['lines'])
                    assert all(not l['squeezed'] for l in row['lines'])
                    if i in [0,len(items)-1]:
                        assert items[i]['text']==text
                    else:
                        collected[i]+=text
                        order.append(i)
                        assert row['box'][1]+row['box'][3]<=15364/15+.05
                assert [int(row['data']['order']) for row in [rows[0],rows[-1]]]==[0,len(items)-1]
                filename='report-'+str(frag)+'.png'
                shot=page.screenshot(full_page=True)
                (D/filename).write_bytes(shot)
                record['pages'].append(dict(fragment=frag,png=filename,pngSha256=digest(shot),
                           fromItem=int(rows[1]['data']['order']),toItem=int(rows[-2]['data']['order']),elements=len(rows)))
            assert collected[1:-1]==lines and order==sorted(order)
            assert not errors and server.served==[record['wasm']]*2
    finally:
        server.shutdown()
        thread.join()
(D/'checked.json').write_text(json.dumps(record,indent=2)+'\n')
print('Reader: 2 physical pages',[(p['fromItem'],p['toItem']) for p in record['pages']])
