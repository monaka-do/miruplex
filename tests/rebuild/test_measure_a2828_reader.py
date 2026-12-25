"""Differential test for A31 image reservations against a changing Reader load."""
import json
from pathlib import Path
import random
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
M = 1048576


class Dynamic(unittest.TestCase):
    def test_dynamic(self):
        rng = random.Random(2828)
        base = used = 0
        held = {}
        events = []
        for i in range(8192):
            key = rng.randrange(6)
            op = rng.choice(['release','image','image','reader'])
            n = rng.choice([1, M, 32*M, 32*M-used, 256*M-base-used,
                            256*M-base-used+1, rng.randrange(1,8*M)])
            if op=='reader':
                n = rng.choice([0,34*M,122*M,137*M,251*M,256*M-used,256*M-used+1])
                ok = n+used <= 256*M
                if ok:
                    base = n
            elif op=='release' or key in held:
                op = 'release'
                ok = key in held
                used -= held.pop(key,0)
            else:
                ok = 0 < n <= min(32*M-used,256*M-base-used)
                if ok:
                    held[key] = n
                    used += n
            events.append((op,key,n,ok,used,base+used))
        code = """
import {readFileSync} from 'node:fs';
const mib=1048576,budget=256*mib;
let managed=0;
function adjust(n){ managed+=n; }
""" + ''.join((ROOT/'tools/rebuild'/f).read_text()+'\n' for f in
              ('a31_pool.js','a2828_reader.js')) + """
const tokens=[],p=imageAccount;
for(const [op,i,n,ok,expected,total] of JSON.parse(readFileSync(0,'utf8'))) {
    let got;
    if(op==='reader') {
        got=n+p.used<=budget;
        if(got) managed=n+p.used;
    } else if(op==='release') {
        got=p.release(tokens[i]); // keep stale token for the next attempt
    } else {
        const token=p.acquire(n);
        got=token!==null;
        if(got) tokens[i]=token;
    }
    if(got!==ok || managed!==total || p.used!==expected) throw Error('ledger mismatch');
}
"""
        subprocess.run(['node','--input-type=module','-e',code],input=json.dumps(events),
                       text=True,check=True,timeout=15)


if __name__ == '__main__':
    unittest.main()
