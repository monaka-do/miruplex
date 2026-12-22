"""Exercise the real preview controls in an isolated loopback site. No deployment."""
from pathlib import Path
import json,runpy,subprocess,sys
from hashlib import sha256

root=Path(__file__).resolve().parents[2]
demo=root/'demo/private/next'
out=root/'target/paginate/ui'
folder=out/'static/ooxml'
folder.mkdir(parents=True)
(folder/'index.html').write_text('<!doctype html><meta charset="utf-8"><input type="file" id="file"><span class="edition">検証版</span>')
site=root/'target/rebuild-next/site'
def pin(path):
    return sha256(path.read_bytes()).hexdigest()
files={p.name:pin(p) for p in site.iterdir()}
screen=root/'target/pxd/screen.json'
pins=dict(assets=files,wasm=files['wasm.wasm'],formats=dict(screen=pin(screen)))
runpy.run_path(str(demo/'build.py'))['assemble'](folder,site,pins,screen,
        root/'target/wordflow/result.json',out.parent/'result.json')
auth=root/'tests/fixtures/wordflow-private/headers.json'
(out/'headers.json').write_bytes(auth.read_bytes())
(out/'new.json').write_text(json.dumps({p.name:pin(p) for p in (folder/'next').iterdir()}))
subprocess.run([sys.executable,'-B',demo/'check.py','candidate',out/'static'],check=True)
