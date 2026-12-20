from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json,subprocess
base=Path('evidence/release-next')
read=lambda p:json.loads(p.read_text())
sha=lambda p:sha256(p.read_bytes()).hexdigest()
assets=read(base/'manifest.json')
site=Path('target/ooxml-release/site')
archive=site.parent/'preview.zip'
assert sha(archive)==assets['preview.zip']
with ZipFile(archive) as zip:
 assert len(zip.namelist())==6
 assert set(zip.namelist())=={p.name for p in site.iterdir()}==assets.keys()-{'preview.zip'}
 for k in zip.namelist():
  assert sha(site/k)==sha256(zip.read(k)).hexdigest()==assets[k]
wasm=assets['engine.wasm']
assert read(base/'word-gate.json')['build']=={k:v for k,v in assets.items() if k!='preview.zip'}
assert wasm==read(base/'preview.json')['wasm_sha256']==read(base/'hidden-after.json')['wasm']
assert wasm==read(Path('evidence/interop/browser.json'))['wasm']==read(Path('evidence/interop/interop.json'))['sha256']
assert set(read(Path('evidence/interop/interop.json'))['cases'].values())=={'ok'}
assert all(s['passed'] for s in read(Path('evidence/interop/browser.json'))['runs'])
before=read(base/'hidden-before.json')['observations']
after=read(base/'hidden-after.json')['observations']
assert len(before)==10 and before.keys()==after.keys()
assert set(before.values())=={'exposed'} and set(after.values())=={'unsupported'}
for r in read(base/'preview.json')['runs']:
 assert len(r['cases'])==37 and not r['unexpected']
 assert r['audit']['leaks']==r['audit']['violations']==0
 assert r['audit']['starts']==r['audit']['terminated']==35
 assert set(r['authenticated'].values())=={200}
assert set(read(base/'preview.json')['loopback_anonymous'].values())=={401}
for f in ('legacy-timing.json','word-gate.json'):
 s=read(base/f)
 assert len(s['groups'])==8 and all(len(records)==30 for records in s['groups'].values())
 for k,v in s['groups'].items():
  assert sorted(t['frame'] for t in v)[28]==s['summary'][k]['p95']
word=read(base/'word-gate.json')
assert word['passed'] and not word['formal_w5'] and not word['smoke'] and not word['errors']
assert len(word['cases'])==22 and all(c['passed'] and not c['leaks'] for c in word['cases'])
assert all(sha(Path(f))==h for f,h in read(base/'inputs.json').items())
print("OK 6 assets / 10 hidden cases / 74 browser / 22 Word / 480 measurements")
