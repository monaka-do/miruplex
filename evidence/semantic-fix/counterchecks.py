"""Perturb accepted evidence in memory. Never change the original or count controls as implementation tests."""
from copy import deepcopy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'tools'))
from harness import semantics as audit


def run():
    rows,proof = audit.evidence(HERE/'semantics.json')
    results={}
    def expect_rejection(key,fn):
        try:
            fn()
        except ValueError as exc:
            results[key]=str(exc)[:160]
        else:
            raise RuntimeError(key+' falsely accepted')
    for name,path,bad in [
            ('blank',('CT-176','items'),[]),
            ('missing_subtitle',('CT-176','items'),proof['controls']['CT-176']['items'][:1]),
            ('reversed',('CT-176','items'),proof['controls']['CT-176']['items'][::-1]),
            ('wrong_title_x',('CT-176','items',0,'points',0,0),0),
            ('wrong_subtitle_size',('CT-176','items',1,'ink','size'),4400),
            ('opaque_title',('CT-176','items',0,'color'),'FFFFFF'),
            ('grid_too_narrow',('strict-grid1','blocks',0,'rows',0,0,'colspan'),1),
            ('grid_duplicate',('trans-grid1','blocks',0,'rows',0),[{'text':'AB'}]*2),
            ('wrong_column',('strict-omitted','cells',1,'rect'),[2,0,3,1]),
            ('wrong_number',('trans-omitted','cells',1,'text'),'1')]:
        result=deepcopy(proof['controls'])
        obj=result
        for k in path[:-1]:
            obj=obj[k]
        obj[path[-1]]=bad
        expect_rejection(name,lambda:audit.validate_probes(result,rows))
    for name in ['stale_assets','one_width','missing_control','same_wrong_value','unblocked','lost_input']:
        matrix=deepcopy(proof['matrix'])
        if name=='stale_assets':matrix['assets']['app.js']='not-current'
        if name=='one_width':matrix['runs'].pop('390')
        for view in matrix['runs'].values():
            if name=='missing_control':view.pop('pptx-strict-wrong-theme')
            if name=='same_wrong_value':view['xlsx-trans-omitted']['observed'][0][-1]='4'
            if name=='unblocked':view['pptx-trans-invisible']['ok']=True
            if name=='lost_input':view['docx-strict-expand']['source']='other'
        expect_rejection(name,lambda:audit.validate_matrix(matrix))
    reached=set(proof['reached'])
    for key in ['P39','W42','X34','X35']:
        anchor=next(s for s in rows[key]['test'].split(',') if s.startswith('tests/'))
        expect_rejection('unexecuted_'+key,lambda:audit.measure(rows,reached-{anchor}))
    for key in ['W44','X53','P60','P05','P10','P41','C02']:
        expect_rejection('unproved_'+key,lambda:audit.claim(rows,proof['verified'],[key]))
    audit.claim(rows,proof['verified'],'P35 P36 P37 P38 P39 P47 P48 P49 P50 W20 W40 W42 X34 X35'.split())
    print('Rejected',len(results),'mutations / invalid claims')
    audit.dump(HERE/'counterchecks.json',results)


if __name__=='__main__':
    run()
