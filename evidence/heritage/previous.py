"""Rerun the historical 150 cases with a versioned stage expectation for schemeClr."""
from pathlib import Path
import sys
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'rebuild-next'))
import meaning_checks as old

counts = Counter()
shifted = []
for key, files, expected in old.cases():
    if key.endswith('/extra-theme-needed'):
        old.ensure(expected == old.UNSUPPORTED,key)
        expected = dict(xml='ok', structure='ok', meaning='unsupported')
        shifted.append(key)
    actual = old.package_run(old.pack(files))
    choices = expected if isinstance(expected,tuple) else (expected,)
    old.ensure(any(old.matches(actual, c, files) for c in choices), key)
    stop = next(s for s in old.STAGES if actual[s]!='ok')
    counts[stop] += 1
old.ensure(sorted(shifted)==[p+'/p/extra-theme-needed' for p in ['Strict','Transitional']],shifted)
old.ensure(sum(counts.values())==150,counts)
old.typed()
print('previous 150 and typed tests',dict(counts),'schemeClr reclassified at meaning',len(shifted))
