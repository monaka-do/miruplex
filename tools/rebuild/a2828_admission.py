"""A28-28 fixed diagnostic copies. Preserve all decisions and tag the rejecting branch."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image

from a28_raster_probe import ROOT, PINS, inputs, pinned, check
from diagnose import scan


def trace_build(folder):
    # Instrument only a disposable host build. The tags contain no input data.
    repo = folder/'trial'
    shutil.copytree(ROOT/'src/rebuild', repo)
    office = repo/'src/package/office.rs'
    deck = repo/'src/package/office/deck.rs'
    for path, anchor, tag in [
        (office, '!seen.contains(id) && links.iter().any(|(key, _)| *key == id)\n                    }) {',
         'unbound-context'),
        (deck, '.filter(|(_, p)| *p == path)\n                .count()\n                != 1\n        {',
         'picture-owner'),
    ]:
        text = path.read_text()
        check(text.count(anchor)==1)
        suffix = ' if images.len()>1 { eprintln!("multiple"); }' if path==deck else ''
        path.write_text(text.replace(anchor,anchor+' eprintln!("'+tag+'");'+suffix))
    subprocess.run(['cargo','build','--offline','--locked','--quiet','--manifest-path',
                    repo/'Cargo.toml','--target-dir',folder/'build','--example','office'],
                   timeout=180,check=True)
    return folder/'build/debug/examples/office'


def diagnostic(raw, ids, png):
    out = BytesIO()
    tile = BytesIO()
    Image.new('RGB',(16,9 if png else 12),'navy').save(tile,'PNG' if png else 'JPEG')
    with ZipFile(BytesIO(raw)) as z, ZipFile(out,'w') as target:
        for i,entry in enumerate(z.infolist(),1):
            target.writestr(entry.filename,tile.getvalue() if i in ids else z.read(entry))
    return out.getvalue()


def main():
    rows = []
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        binary = trace_build(Path(tmp))
        for key,raw in pinned(inputs()).items():
            if key[:8] not in PINS:
                continue
            n = PINS[key[:8]][0]
            png = n==33
            for ids in ([],[n],[n+1],[n,n+1]):
                data = diagnostic(raw,ids,png) if ids else raw
                unmodified = scan(data,True)
                p = subprocess.run([binary,'--diagnose-compatible'], input=data,
                                   capture_output=True,check=True,timeout=15)
                check(json.loads(p.stdout)==unmodified and unmodified['load']=='rejected')
                issue, = unmodified['issues']
                tags = p.stderr.decode().splitlines()
                if len(ids)<2:
                    expected = ('limit', n+1 if ids==[n] else n, 0, [])
                elif png:
                    expected = ('invalid',0,0,['unbound-context'])
                else:
                    expected = ('unsupported',17,57,['picture-owner','multiple'])
                check(issue['stage']=='Structure')
                check((issue['status'],issue['part'],issue['byte'],tags)==expected)
                rows.append([key[:8],ids,*expected])
    check(len(rows)==8)
    print(json.dumps(rows))


if __name__=='__main__':
    main()
