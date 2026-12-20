"""Replay just the placement predicate on actual measured row bounds. No new rendering."""
from pathlib import Path
import json,sys
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'tests/rebuild'))
import rich_screen as rc

def load(path):
    return json.loads((ROOT/path).read_bytes())

class PassedPlacement(Exception):
    pass

def intercept(yes,why,ensure=rc.ensure):
    ensure(yes,why)
    if why[2]=='placement':
        # Do not try to reconstruct pixels or text runs from summary records.
        raise PassedPlacement

def probe(doc,item,old,ref,dy):
    idx,uid=item['order'],item['id']
    row,col,span,n=rc.address(uid,ref)
    data=dict(order=str(idx),kind='word',row=str(row),column=str(col),span=str(span),rowSpan=str(n))
    box=item['box'].copy()
    box[1]+=dy
    actual=dict(data=data,box=box,frame=box,lines=[],clusters=[],fill=old['fill'],stroke=old['stroke'])
    w=item['word']
    original=dict(flow=[w['role'],w['indent'],w['limit']],rect=w['sourceRect'],
                  row=row,col=col,span=span,rowSpan=n,fill=None,border=bool(row))
    if old['fill']!='none':
        original['fill']=''.join(f'{int(v):02X}' for v in old['fill'][4:-1].split(','))
    # Match the independently measured pre-change frame + measured line advance.
    before=old['rect']
    assert rc.near(original['rect'],before)
    top=doc['top']
    adjusted,_,_=rc.word_position(doc['key'],uid,original,actual,w['advance'],None,top)
    try:
        with patch.object(rc,'ensure',side_effect=intercept):
            rc.measured(doc['key'],'word',idx,(uid,ref),adjusted,actual,None,None)
    except PassedPlacement:
        return True
    except AssertionError as e:
        assert e.args[0][2]=='placement',e
        return False
    raise AssertionError('placement predicate not checked')

rich=load('target/rich/screen.json')
trial=load('target/advance/word.json')
assert trial['wasm']==rich['wasm']
before=load('evidence/wordflow/before/observations.json')['pages']
refs={r['id']:r['visible'] for r in load('evidence/rc0/truth.json')}
results=[]
for k in rc.DUPLICATES:
    for mode,d in [('distinct',rich['distinct']),('trial',trial['documents'])]:
        for page in d[k]['pages']:
            p=page['position']
            src=before[k.replace('/','-')+'-'+str(p)]['elements']
            first=page['elements'][0]
            # The trial banner is separately checked at capture time.
            top=round(first['box'][1]-first['word']['sourceRect'][1])
            assert (top>=24 if mode=='trial' else top==0)
            context=dict(key=k,top=top)
            for item in page['elements']:
                if item['kind'] not in ('cell','image'):continue
                uid=item['id']
                passed=[probe(context,item,src[uid],refs[k][uid],dy) for dy in (0,-1,1)]
                assert passed==[True,False,False],(k,mode,uid,passed)
                results.append(dict(mode=mode,doc=k,id=uid,advance=item['word']['advance'],passes=passed))
print('Placement probes',len(results),'valid,',2*len(results),'one-pixel offsets rejected')
Path(__file__).with_name('result.json').write_text(json.dumps(dict(wasm=rich['wasm'],probes=results),indent=2)+'\n')
