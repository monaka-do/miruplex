"""Stage the reviewed Word layout engine inside an existing protected site copy."""
from pathlib import Path
from hashlib import sha256
from base64 import b64encode
import sys,json
here=Path(__file__).resolve().parent
root=here.parents[2]
sys.path.insert(0,str(root/'tests/rebuild'))
from formats import trials,display_mutations
def b64(data):
    return b64encode(data).decode('ascii')
def sri(data):
    return 'sha256-'+b64(sha256(data).digest())
def read(path):
    return json.loads(path.read_bytes())
def build(folder):
    site=root/'target/rebuild-next/site'
    proof=root/'tests/fixtures/file-limit'
    assert read(root/'tests/fixtures/paginate/record.json')['stage']=='done'
    pins=read(proof/'rebuild.json')
    assert pins['status']=='pass' and pins['wasm']==pins['assets']['wasm.wasm']
    assert sha256((proof/'candidate.json').read_bytes()).hexdigest()==pins['paginationUI']
    assert sha256((proof/'result.json').read_bytes()).hexdigest()==pins['paginate']
    assert sha256((proof/'wordflow.json').read_bytes()).hexdigest()==pins['wordflow']
    assemble(folder,site,pins,proof/'formats.json',proof/'wordflow.json',proof/'result.json')


def assemble(folder,site,pins,screen,wordflow,pagination):
    assert {p.name:sha256(p.read_bytes()).hexdigest() for p in site.iterdir()}==pins['assets']
    assert sha256(screen.read_bytes()).hexdigest()==pins['formats']['screen']
    refs=read(screen)['documents']
    menu={'P1':[
        ('base',1,'表題の継承','親のレイアウトから位置と色、マスターから文字サイズを引き継ぎます。次のスライドと比べてください。'),
        ('run-24',2,'文字サイズの上書き','2枚目の表題だけ、マスターの44 ptから24 ptの太字に変わります。'),
        ('direct-color',2,'塗りの上書き','2枚目の表題はレイアウトの赤よりも、スライド側の緑が優先されます。'),
        ('group-in',2,'グループの回転と移動','親を180度回転させて上に移動すると、右下に逆さの表題が現れます。')],
        'X1':[
        ('sparse',1,'番地の省略','1枚目は D7 に 0、A8 に 9 を表示します。2枚目の A1 は 731 です。罫線や見出しは描画対象外です。'),
        ('no-zero',1,'ゼロの非表示','D7 の 0 だけが消え、A8 の 9 は同じ位置に残ります。'),
        ('hidden',1,'シートの非表示','2枚目は非表示です。「次へ」を押しても内容は表示せず、1枚目を維持します。')],
        'D1':[
        ('revision',1,'変更履歴','削除済みの「昨日」を除き、挿入した「明日」を含む最終状態を表示します。'),
        ('space',1,'空白と改行','絵文字の前後の空白、段落内の改行、空の段落を保持します。'),
        ('field',1,'フィールドの保存結果','命令を実行せず、保存された結果のみを前後の文字と一緒に表示します。'),
        ('toggle-False',1,'表の非表示指定なし','段落と文字の非表示指定が打ち消し合い、「前検体」が表示されます。'),
        ('toggle-True',1,'表の非表示指定あり','表にも非表示を指定すると、直接表示を指定した「前」だけが残ります。')]}
    inputs={k:d for k,d,s,_ in [*trials(),*display_mutations()] if s=='strict'}
    samples={}
    for group,rows in menu.items():
        samples[group]=[]
        for case,position,title,note in rows:
            key=group+'/Strict/'+case
            data=inputs[key]
            assert sha256(data).hexdigest()==refs[key]['sha256'] and refs[key]['pages'][position-1]['result']=='ok'
            samples[group].append(dict(start=position,title=title,note=note,total=len(refs[key]['pages']),data=b64(data)))
    # Only the two synthetic Word fixtures verified against this exact WASM.
    result=read(wordflow)
    measured=read(pagination)
    report=measured['checks']['original']
    assert measured['wasm']==result['wasm']==pins['wasm']
    assert [p['position'] for p in report['pages']]==[1,2]
    assert all(p['fragments']==1 and p['selectionAndAX'] for p in report['pages'])
    fixtures=[
        (root/'tests/fixtures/iso-refresh/examples/plan.docx',result['checks']['plan'],
         '計画書の折り返し','本文の3段落が自然な字幅で2行に折り返され、2行目は見出しの左端に揃います。'),
        (root/'tests/fixtures/wordflow/report/Miruplex-Wordflow.docx',report,
         'Wordの検証レポート','長文の後に表が続きます。本文と表の左端を比べてください。2ページ目に修正の理由をまとめました。')]
    word=[]
    for path,record,title,note in fixtures:
        data=path.read_bytes()
        assert sha256(data).hexdigest()==record['sha256']
        assert len(record['pages'])==2
        if record is not report:
            assert all(p['result']=='ok' and not p['compressed'] for p in record['pages'])
        word.append(dict(start=1,title=title,note=note,total=2,data=b64(data)))
    samples['D1']=word+samples['D1']
    out=folder/'next'
    out.mkdir()
    wasm=(site/'wasm.wasm').read_bytes()
    # Basic auth is origin-scoped. Reject redirects, cross-origin requests and
    # any response whose decoded bytes differ from the reviewed WASM.
    worker=(site/'worker.js').read_text()
    start=worker.index('    const response = await fetch(')
    end=worker.index('    const { instance }',start)
    transport='''    const response = await fetch(new URL("./wasm.wasm",import.meta.url),{
        mode:"same-origin",credentials:"same-origin",redirect:"error",cache:"no-store"
    });
    if (!response.ok || !response.body ||
        response.headers.get("Content-Type")?.split(";")[0].trim()!=="application/wasm")
        return "worker:failed";
    const size=@size;
    if(size>moduleLimit) return "worker:limit";
    const bytes=new Uint8Array(size), stream=response.body.getReader();
    let offset=0;
    while(true){
        const {value,done}=await stream.read();
        if(done) break;
        if(offset+value.length>size){await stream.cancel();return "worker:limit";}
        bytes.set(value,offset);
        offset+=value.length;
    }
    if(offset!==size) return "worker:invalid";
    const actual=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),
        b=>b.toString(16).padStart(2,"0")).join("");
    if(actual!=="@pin") return "worker:invalid";
'''.replace('@pin',pins['wasm']).replace('@size',str(len(wasm)))
    (out/'worker.js').write_text(worker[:start]+transport+worker[end:])
    (out/'wasm.wasm').write_bytes(wasm)
    (out/'view.js').write_bytes((site/'view.js').read_bytes())
    (out/'ui.js').write_text((here/'ui.js').read_text().replace('@samples',json.dumps(samples,ensure_ascii=False)))
    (out/'ui.css').write_bytes((here/'ui.css').read_bytes())
    (out/'index.html').write_text((here/'index.html').read_text().replace('@ui',sri((out/'ui.js').read_bytes())).replace('@css',sri((out/'ui.css').read_bytes())))
    landing=folder/'index.html'
    link='<span class="edition">検証版</span>'
    linked='<a class="edition" href="/ooxml/next/">新エンジン →</a>'
    original=landing.read_text()
    assert original.count(link)+original.count(linked)==1
    if link in original:
        landing.write_text(original.replace(link,linked))
if __name__=='__main__':
    build(Path(sys.argv[1]).resolve())
