"""Finite counterexamples for the proposed state split. Not engine code."""
from dataclasses import dataclass, field
@dataclass
class Example:
    shown:int=5
    ticket:int=0
    demand:int=5
    phase:str="idle"
    history:list=field(default_factory=lambda:[5])
    leases:dict=field(default_factory=dict)
    def acquire(self,version):
        token=object()
        self.leases.setdefault(version,set()).add(token)
        return version,token
    def drop(self,key):
        version,token=key
        if token not in self.leases.get(version,set()): return False
        self.leases[version].remove(token)
        if self.leases[version]:return False
        del self.leases[version]
        return True
    def request(self,k):
        self.ticket+=1
        self.demand=k
        self.phase='preparing'
        return self.ticket
    def finish(self,t,required,prepared):
        if self.phase!='preparing' or t!=self.ticket:return
        if not required<=prepared:
            self.phase='failed'
            return
        self.shown=self.demand
        self.history.append(self.shown)
        self.phase='idle'
s=Example()
a,b=s.acquire(1),s.acquire(1)
assert not s.drop(a) and not s.drop(a) and s.drop(b)
c=s.acquire(2)
assert not s.drop(b) and s.drop(c)
t=s.request(6)
s.finish(t,{'chart','photo'},{'chart'})
assert (s.shown,s.phase,s.history)==(5,'failed',[5])
t2=s.request(7)
s.finish(t,{'chart','photo'},{'chart','photo'})
assert (s.shown,s.phase,s.history)==(5,'preparing',[5])
s.finish(t2,{'chart'},{'chart'})
s.finish(t2,set(),set())
assert (s.shown,s.history)==(7,[5,7])
assert 60+50>100 and 60+40<=100
print('OK: duplicate and stale release, missing content, stale and duplicate completion, coexistence arithmetic')
