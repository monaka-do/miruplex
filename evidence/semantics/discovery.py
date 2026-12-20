"""Find candidate sections for a *future* audit, without serializing any PDF text."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent
index=json.loads((HERE.parents[1]/'docs/semantics/index.json').read_text())
pdf=Path(sys.argv[1])
if sha256(pdf.read_bytes()).hexdigest()!=index['pdf']:
    raise ValueError('edition mismatch')
lines=subprocess.check_output(['pdftotext','-layout',str(pdf),'-']).decode().splitlines()
starts={}
for n,line in enumerate(lines):
    match=re.match(r'^((?:[789]|1[0-9]|2[0-3])(?:\.\d+)+)\s+(?:[A-Za-z_"]|3D\b)',line)
    if (match and '....' not in line and len(starts)<len(index['sections'])
            and match[1]==index['sections'][len(starts)]):
        starts[match[1]]=n
if list(starts)!=index['sections']:
    raise ValueError('different index')
signals={
    'D':r'\b(defaults?|omitted|omission|not (?:present|specified|provided)|absent)\b',
    'I':r'\b(inherit\w*|precedence|overrid\w*|overridden|overrides|takes? priority|cascade\w*)\b',
    'R':r'\b(relationships?|referenced part|target part|part name)\b',
    'V':r'\b(render\w*|display\w*|positioned|layout|visible|hidden)\b',
}
end=next(n for n in range(starts['23.2.2'],len(lines)) if lines[n].strip()=='Annex A.')
bounds=[*starts.values(),end]
cue={}
for key,lo,hi in zip(starts,bounds,bounds[1:]):
    text=' '.join(' '.join(lines[lo:hi]).lower().split())
    cue[key]=[a for a,pattern in signals.items() if re.search(pattern,text)]
(HERE/'discovery.json').write_text(json.dumps(cue,indent=1)+'\n')
print(len(cue),Counter(s for group in cue.values() for s in group))
