"""Independent sensitivity analysis: count Excel lookups, no timings or production claims."""
import json
n=4096
positions=[(i*97+n-1)%n for i in range(48)]
rows=[]
for period in (1,17,64,256,4096):
    for explicit_first in (True,False):
        # Same first input as the registered experiment when period=17 and explicit_first.
        data=[i+i//period if i%period==0 and (i or explicit_first) else None for i in range(n)]
        def reverse(i):
            k=i
            while k>=0 and data[k] is None:
                k-=1
            return ((data[k]+i-k if k>=0 else i),1 if k==i else 2 if i==0 else 3),i-max(0,k)+1
        cursor=0
        for i,ref in enumerate(data):
            x=cursor if ref is None else ref
            assert reverse(i)[0]==(x,1 if ref is not None else 2 if cursor==0 else 3)
            cursor=x+1
        rows.append(dict(period=period,firstExplicit=explicit_first,steps=sum(reverse(i)[1] for i in positions)))
print(json.dumps(dict(positionsChecked=len(rows)*n,blocks=n+sum(i%64+1 for i in positions),rows=rows),indent=2))
