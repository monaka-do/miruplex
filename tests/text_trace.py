"""Synthetic equal-weight traces, 32 slots. Miss counts, not elapsed time."""
from collections import OrderedDict
def run(trace, protect):
    cold,hot=OrderedDict(),OrderedDict()
    misses=0
    for k in trace:
        if k in hot: hot.move_to_end(k)
        elif k in cold:
            if protect:
                del cold[k]
                hot[k]=1
                if len(hot)>24:
                    old,_=hot.popitem(last=False)
                    cold[old]=1
            else: cold.move_to_end(k)
        else:
            misses+=1
            if len(cold)+len(hot)==32: cold.popitem(last=False)
            cold[k]=1
    return misses
for name,seq in {
    'repeat_after_scan':list(range(16))*2+list(range(16,112))+list(range(16)),
    'no_reuse': list(range(512)),
    'workload_shift':list(range(24))*2+list(range(24,48))*3,
}.items():
    print(name,len(seq),'LRU',run(seq,False),'SLRU',run(seq,True))
