"""Build the private /ooxml/ demo over a verified release without changing its engine."""
from base64 import b64encode
from hashlib import sha256, sha384
import json
from pathlib import Path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / 'target/sample-tabs/site/ooxml'
FORMATS = [('docx','Word','W'), ('xlsx','Excel','X'), ('pptx','PowerPoint','P')]


def sri(data):
    return 'sha384-' + b64encode(sha384(data).digest()).decode()


def build():
    release = ROOT / 'target/ooxml-release'
    expected = json.loads((release / 'manifest.json').read_text())
    archive = release / 'preview.zip'
    if sha256(archive.read_bytes()).hexdigest() != expected.pop('preview.zip'):
        raise ValueError('release digest mismatch')
    with ZipFile(archive) as source:
        if sorted(source.namelist()) != sorted(expected):
            raise ValueError('invalid release layout')
        files = {name:source.read(name) for name in expected}
    if any(sha256(data).hexdigest()!=expected[name] for name,data in files.items()):
        raise ValueError('release assets mismatch')
    if set(files) != {'index.html','_headers','worker.js','app.js','view.css','engine.wasm'}:
        raise ValueError('unexpected release files')

    html = files.pop('index.html').decode()
    # Header policy is provided by the authenticated Worker at this route.
    files.pop('_headers')
    from samples import samples, NAMES
    data = samples()
    root=OUT.parents[1]/'reference'
    ref=(root/'reference.json').read_bytes()
    if json.loads((root/'sources.json').read_text()) != {
        k:sha256(v).hexdigest() for k,v in {**data,'reference':ref}.items()
    }:
        raise ValueError('stale comparison images, run reference.py')
    files['reference.json']=ref
    if set(data) != {ext for ext,_,_ in FORMATS}:
        raise ValueError('missing sample')
    encoded = {ext:b64encode(data[ext]).decode() for ext,_,_ in FORMATS}
    script = (HERE/'tabs.js').read_text()
    if script.count('__SAMPLES__') != 1:
        raise ValueError('invalid sample module')
    files['tabs.js'] = script.replace('__SAMPLES__', json.dumps({
        'data':encoded,'names':NAMES,'integrity':sri(ref)
    },ensure_ascii=False)).encode()
    files['tabs.css'] = (HERE/'tabs.css').read_bytes()

    def insert(needle, replacement):
        nonlocal html
        if html.count(needle)!=1:
            raise ValueError('unexpected preview markup at '+needle)
        html = html.replace(needle, replacement)

    insert('</head>', f"""  <link rel="stylesheet" integrity="{sri(files['tabs.css'])}" href="./tabs.css">
  <script type="module" integrity="{sri(files['tabs.js'])}" src="./tabs.js"></script>
</head>""")
    tabs = ''.join(f'<button type="button" role="tab" id="tab-{ext}" data-ext="{ext}" '
                   f'aria-selected="false" aria-controls="sample-panel" tabindex="-1">'
                   f'<span aria-hidden="true">{icon}</span>{name}</button>'
                   for ext,name,icon in FORMATS)
    insert('  <h1>文書プレビュー</h1>', '''  <div class="heading">
    <h1>文書プレビュー</h1>
    <details class="guide"><summary>形式ごとの対応範囲</summary>''')
    insert('  <section class="panel"', f'''    </details>
  </div>
  <div id="samples" hidden>
    <span id="sample-title">表示サンプル</span>
    <div role="tablist" aria-labelledby="sample-title">{tabs}</div>
  </div>
  <div id="sample-panel">
  <section class="panel"''')
    insert('  <p id="status"', """  <section id="compare" aria-label="サンプルの比較" hidden>
    <div class="switches">
      <div class="modes" role="group" aria-label="表示の切り替え">
        <button id="native-view" aria-pressed="true">エンジン表示</button>
        <button id="office-view" aria-pressed="false">参考表示</button>
      </div>
      <label id="part-label"><span></span><select id="sample-part"></select></label>
      <button id="save-sample">原本を保存</button>
    </div>
    <p id="compare-tip"></p>
  </section>
  <div id="engine-result">
  <section id="pptx-help" aria-label="PowerPoint 専用ビューア" hidden>
    <p>PowerPoint 専用ビューアで試す</p>
    <button type="button" id="open-pptx">専用ビューアで開く</button>
    <span>選択したファイルを新しいタブで開きます。ファイルは端末内で処理します。</span>
    <p id="pptx-retry" role="alert" hidden>ファイルを引き継げませんでした。<a href="/" target="_blank" rel="noopener noreferrer">専用ビューア</a>で同じファイルを選択してください。</p>
  </section>
  <p id="status" """.rstrip())
    insert('  <footer>', """  </div>
  <section id="reference" aria-label="LibreOffice の参考画像" hidden>
    <p role="status"></p><div></div>
  </section>
  </div>
  <footer>""")
    files['index.html'] = html.encode()
    OUT.mkdir(parents=True,exist_ok=True)
    if any(p.name not in files or p.is_symlink() for p in OUT.iterdir()):
        raise ValueError('unexpected file in output')
    for name, content in files.items():
        (OUT/name).write_bytes(content)
    (OUT.parents[1]/'assets.json').write_text(json.dumps(
        {k:sha256(v).hexdigest() for k,v in files.items()},indent=2)+'\n')
    print('Built private demo',len(files),'assets, sample bytes', {k:len(v) for k,v in data.items()})


if __name__=='__main__':
    build()
