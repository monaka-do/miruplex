"""One-time capture on the archived prototype. Never replace a baseline during a gate."""
from pathlib import Path
import sys
import json
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1]/'tests/rebuild'))
import advance_observe as obs
import advance_slides as slides
from formats import unpack,digest
from rich import pack

def variants():
    source,_ = obs.controls()
    docs,_ = slides.cases()
    for name in ('defaults','zero','center','bottom','first'):
        yield name+'.pptx',docs[name][0],source[obs.SLIDE][1]
    book,pages = source[obs.EXCEL]
    parts = unpack(book)
    key = 'xl/styles.xml'
    assert parts[key].count(b'wrapText="1"')==2
    parts[key] = parts[key].replace(b'wrapText="1"',b'wrapText="0"')
    yield 'nowrap.xlsx',pack(parts),pages

if __name__=='__main__':
    path = here/'before-controls'
    before = json.loads((here/'before/observations.json').read_bytes())
    assert all(digest((obs.OLD/f).read_bytes())==sha for f,sha in before['assets'].items())
    obs.cases = variants
    assert not path.exists()
    report = obs.collect(obs.OLD,path)
    assert before['browser']==report['browser'] and before['font']==report['font']
