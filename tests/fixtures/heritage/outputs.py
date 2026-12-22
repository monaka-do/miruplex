"""Check the same inputs at the schema and host layout boundaries before browser rendering."""
from collections import Counter
from pathlib import Path
import sys
from display import PROFILES, S,L,M,T, scenarios, pack, ensure
from verify import package_run, same


def check():
    stats=Counter()
    for profile in PROFILES:
        if len(sys.argv)>1:
            from lxml import etree as et
            root=Path(sys.argv[1])/('OfficeOpenXML-XMLSchema-'+profile)
            schema={k:et.XMLSchema(et.parse(str(root/(k+'.xsd')),et.XMLParser(no_network=True)))
                    for k in ['pml','dml-main']}
        for name,files,exp,box in scenarios(profile):
            if len(sys.argv)>1 and exp!='xml:invalid':
                failures=[]
                for part in (S,L,M,T):
                    if part not in files:
                        continue
                    stats['parts']+=1
                    xml=et.fromstring(files[part].encode(),et.XMLParser(no_network=True,resolve_entities=False))
                    if not schema['dml-main' if part==T else 'pml'].validate(xml):
                        failures.append(part)
                ensure(len(failures)==int(exp=='structure:invalid'),(profile,name,failures))
            obs=package_run(pack(files),'layout')
            if box:
                stats['layout']+=1
                rect=[float(v) for v in box]
                pos={'boxEmu':[v*9525 for v in box]}
                cmd=dict(origin=pos,order=0,bounds=rect,clip=rect,text='TITLE',fill=exp)
                expected=dict(xml='ok',structure='ok',layout=pos,observations=dict(commands=[cmd],resources=[]))
            else:
                stage,reason=exp.split(':')
                stats[stage+'/'+reason]+=1
                expected={stage:reason}
                if stage in ('structure','meaning'):
                    expected['xml']='ok'
                if stage=='meaning':
                    expected['structure']='ok'
                if reason!='suppressed':
                    diag=obs.pop('diagnostic')
                    ensure(set(diag)=={'part','byte','retryable'} and diag['retryable'] is False,name)
            ensure(same(obs,expected),(profile,name,obs))
    ensure(sum(n for k,n in stats.items() if '/' in k)==26 and stats['layout']==44,'missing controls')
    print('Host projections',dict(stats))


if __name__=='__main__':
    check()
