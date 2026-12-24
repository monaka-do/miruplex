"""Replay preserved compatible A29 logs. No authority to publish a decision."""
import json
from pathlib import Path
import sys
from .h21 import PIN, move, require, BEFORE, digest


def replay(target):
    def read(name):
        report = json.loads((target/('a28'+name)).read_bytes())
        require(report['mode']=='compatible', 'wrong route')
        return report['documents']
    prior = read('3/before')
    for name in ['4/after.json','5/after','6/current','7/current','8/current']:
        now = read(name)
        old, new = prior[PIN]['primary'], now[PIN]['primary']
        try:
            move(prior, now, new)
            result = 'eligible' if digest(prior)==BEFORE and new['part']==21 else 'unregistered'
        except ValueError:
            result = 'hold'
        print(name[0], (old['part'],old['byte']), (new['part'],new['byte']),result)
        prior = now


if __name__ == '__main__':
    replay(Path(sys.argv[1]))
