"""H19. Per-input monotone success sets for reviewed strict first-screen observations."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

LEDGER = 'tests/rebuild/read_reviews.json'
RECEIPT = 'MIRUPLEX_A5_RECEIPT'
A24 = '31dd0f6cb4c952828d82b64c52dcadb0a9a111ab2a0b3fb9b37d0f6021b82fa0'


def require(ok, reason):
    if not ok:
        raise ValueError('read gate: '+reason)


@dataclass(frozen=True)
class Gate:
    inputs: set
    required: set
    protected: dict

    def __post_init__(self):
        require(self.required.isdisjoint(self.protected) and
                self.required | set(self.protected) <= self.inputs, 'invalid partition')

    @property
    def limit(self):
        return len(self.inputs)-len(self.required)

    def advance(self, additions):
        new = set(additions)
        require(new and len(new)==len(additions) and new <= self.inputs-self.required-self.protected.keys(),
                'not a new eligible input')
        return Gate(self.inputs, self.required | new, self.protected)

    def check(self, rows):
        seen, opened = set(), set()
        for r in rows:
            h = r['sha256']
            require(h in self.inputs and h not in seen, 'changed or duplicate input')
            seen.add(h)
            state = r['load'], r['display'], r['result']
            if state == ('strict','complete','ok'):
                require(h not in self.protected, 'protected read '+h)
                opened.add(h)
            else:
                require(state == ('rejected','unmeasured',self.protected.get(h,'structure:unsupported')),
                        'unexpected rejection or incomplete display '+h)
        require(seen==self.inputs, 'missing inputs')
        require(self.required <= opened, 'lost reads '+str(sorted(self.required-opened)))
        rejected = len(seen)-len(opened)
        require(rejected <= self.limit, 'rejection limit')
        return dict(opened=len(opened), rejected=rejected, limit=self.limit, new=sorted(opened-self.required))


def history(root):
    path = root/LEDGER
    require(not path.is_symlink(), 'redirected ledger')
    records = json.loads(path.read_bytes())
    require(isinstance(records,list) and records and records[0]['new']==[A24], 'missing A24 review')
    return records


def replay(gate, records):
    for r in records:
        require(all(isinstance(r.get(k),str) and r[k].strip() for k in
                    ('task','developer','reviewer','reason','evidence')) and
                r['developer'] != r['reviewer'] and r.get('safe') is True and
                r.get('decision')=='approved' and re.fullmatch('[a-f0-9]{64}',r['evidence']) and
                isinstance(r.get('new'),list), 'missing independent approval')
        gate = gate.advance(r['new'])
    return gate


def policy(root):
    raw = (root/'tests/fixtures/a1/summary.json').read_bytes()
    require(sha256(raw).hexdigest()=='c12a787416281d47d6421252f11c60df8eff8bbbd116d6af3f73dbd509766db1',
            'A1 summary changed')
    docs = json.loads(raw)['documents']
    ids = {d['sha256'][:8]:d['sha256'] for d in docs}
    require(len(ids)==len(docs)==32, 'ambiguous A1 identities')
    prior = {d['sha256'] for d in docs if d['reason']=='strict'} | {ids['a214c5e3'],ids['b0b9c633']}
    # Exact strict stops: S04, S06, S03 (including latent stops), A2, A21, RC0.
    protected = {ids[key]:reason for reason,keys in (
        ('package:forbidden', ('7cf89562','82420251')),
        ('xml:limit', ('28e617cd',)),
        ('package:invalid', ('8042790f','af4dfc3a','6875b104','6cb576b8')),
        ('structure:invalid', ('204e4d25','9d2afe60','33455845','fc790178'))
    ) for key in keys}
    require(len(prior)==16, 'A7/A10 success set')
    return replay(Gate(set(ids.values()),prior,protected),history(root))


def measure(root, rows):
    check_ledger(root)
    result = policy(root).check(rows)
    (root/'target/a5/read-gate.json').write_text(json.dumps(result,indent=2)+'\n')
    if RECEIPT in os.environ:
        # Only this invocation of submit/recheck owns the receipt.
        with Path(os.environ[RECEIPT]).open('x') as stream:
            json.dump(rows,stream)
    return result


def publish(root, row, actor, reason):
    """Called after core has checked reviewer identity and submission freshness."""
    records = history(root)
    record = dict(task=row['task']['id'],developer=row['dev'],reviewer=actor,reason=reason,
                  decision='approved',safe=True,evidence=row['inputs'],new=row['new_reads'])
    replay(policy(root), [record])
    with NamedTemporaryFile('w',dir=root/'target',delete=False) as tmp:
        json.dump(records+[record],tmp,ensure_ascii=False,indent=2)
        tmp.write('\n')
    Path(tmp.name).replace(root/LEDGER)


def check_ledger(root):
    """Only approval may change the ledger. Seal the bootstrap until its first commit."""
    import subprocess
    path = root/LEDGER
    if not (root/'.git').exists():
        return  # Isolated unit-test workspaces have no Git baseline.
    if not path.exists() and not (root/'tests/fixtures/a1/summary.json').exists():
        return
    tracked = subprocess.check_output(['git','ls-tree','HEAD','--',LEDGER],cwd=root)
    require(path.is_file() and not path.is_symlink(), 'missing ledger')
    if tracked:
        base = subprocess.check_output(['git','show','HEAD:'+LEDGER],cwd=root)
        require(path.read_bytes()==base, 'uncommitted ledger change; commit reviewed promotions first')
    else:
        require(sha256(path.read_bytes()).hexdigest() ==
                'a6ecfe1f6b02be6b7d54be02b3648a9e6e3a0db270df28b4c3af55a1bbafd15f',
                'unexpected initial ledger')
