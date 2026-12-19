"""Package only built demo assets into a standalone local preview."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import re

root = Path(__file__).resolve().parents[1]
public = root / 'target/pages'
private = root / 'demo/private'
word = root / 'target/word/site'


def header(current):
    links = ''.join(f'<a href="{path}"' + (' aria-current="page"' if current == name else '')
                    + f'>{name}</a>' for name, path in [('PowerPoint', '/'), ('Word', '/word/')])
    return f'''<header><div class="wrap privatebar">
<img src="/miruplex-full.png" width="153" height="51" alt="Miruplex">
<span class="tag">非公開</span>
<div class="formats" role="navigation" aria-label="形式">{links}</div>
</div></header>'''


files = {}
for name in """alps.pptx budget.js demo.css demo.js engine.js images.js linebreak.js main.js
measurement.js miruplex-full.png miruplex.wasm noto-emoji-LICENSE.txt noto-emoji.woff2
presentation.js presets-LICENSE.txt probe.worker.js stix-two-math-LICENSE.txt
stix-two-math.woff2 typography.js view.js viewport.js""".split():
    files[name] = public / name
for name in ('word.js', 'worker.js', 'word.wasm'):
    files['word/' + name] = word / name
files.update({'__main__.py': private/'serve.py', 'private.css': private/'private.css',
              'word/sample.js': private/'sample.js', 'word/sample.docx': root/'target/word/sample.docx',
              '_headers': public/'_headers'})
pptx, count = re.subn('<header>.*?</header>', header('PowerPoint'),
                     (public/'index.html').read_text(), flags=re.S)
if count != 1:
    raise ValueError('Missing demo header')
pptx = pptx.replace('</head>', '<link rel="stylesheet" href="/private.css"></head>')
docx = (private/'word.html').read_text().replace('<!-- header -->', header('Word'))
out = root/'target/private-demo.pyz'
with ZipFile(out.with_suffix('.new'), 'w', compression=ZIP_DEFLATED) as bundle:
    for name, path in files.items():
        if path.is_symlink() or not path.is_file():
            raise ValueError(name)
        bundle.write(path, name)
    bundle.writestr('index.html', pptx)
    bundle.writestr('word/index.html', docx)
out.with_suffix('.new').replace(out)
