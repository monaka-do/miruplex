import Protocol
import Traces
namespace Miruplex.Cases

def budget100 : Config := ⟨100,80,30,4,16,2⟩
def play (xs : List Input) := xs.foldl (receive budget100) (session budget100)
def send (s : Session) := receive budget100 s

def oldGrant : Grant := ⟨0,0,1⟩
def newGrant : Grant := ⟨1,1,2⟩
def ct33 : List Input := [.reserve 0 10,.finish oldGrant false,.loss 0,.released 0,
  .reserve 1 20,.finish oldGrant false,.finish newGrant false]
def late := play (ct33.take 6)
#guard late.grant == some newGrant && late.state.engine.heap.growth == 20
#guard (play ct33).state.engine.heap.growth == 0 && (play ct33).grant.isNone
#guard (send late (.finish ⟨1,1,1⟩ true)).state.engine.heap == late.state.engine.heap
#guard (send late (.finish ⟨1,0,2⟩ true)).state.engine.heap == late.state.engine.heap
def old64 := play [.reserve 0 64,.finish oldGrant true,.loss 0,.reserve 1 48]
#guard old64.state.engine.total == 64 && old64.grant.isNone
#guard (send (send old64 (.released 0)) (.reserve 1 48)).state.engine.total == 48

def prep : List Input := [.submit (demand 1 10),.start,.done 0 2 true false]
def ct34 := prep ++ [.font [0],.display 1 true,.start,.done 0 4 true false,.display 3 true]
def beforeRetry := play (ct34.take 5)
#guard beforeRetry.state.engine.history.isEmpty && beforeRetry.state.engine.pool.refs.isEmpty
#guard beforeRetry.state.engine.queue.map (·.key.rev) == [1]
#guard (play ct34).state.engine.history == [⟨0,1,1⟩]
#guard (play (prep ++ [.font [1],.display 1 true])).state.engine.history == [key 1]
#guard (play (prep ++ [.display 1 true,.font [0]])).state.engine.shown.length == 1
#guard (play [.submit (demand 1 10),.start,.font [0],.done 0 2 true false]).state.engine.templates.isEmpty
def oldCache := play (prep ++ [.insert (ctx 1) (key 1) 10,.font [0],.hit 3])
#guard oldCache.state.engine.pendingFrame.isNone && oldCache.state.index.length == 1

def lossBusy : List Input := [.submit (demand 1 10),.start,.loss 0]
def ct35 := lossBusy ++ [.released 0,.done 0 2 true false]
def reversed35 := lossBusy ++ [.done 0 2 true false,.released 0]
#guard (play (ct35.take 4)).state.engine.reserved == 10
#guard (play ct35).draining.isNone && (play reversed35).draining.isNone
#guard (play ct35).state.engine == (play reversed35).state.engine
#guard (play (ct35 ++ [.submit (demand 2 10 1),.start])).state.engine.running.any (·.worker == 1)
def shared := play [.copy 60,.alias 0,.copy 60,.release 0 1,.release 0 1]
#guard shared.state.engine.total == 60 && shared.state.bodies.length == 1
#guard (send shared (.release 0 2)).state.engine.total == 0
#guard (send shared (.copy 40)).state.engine.total == 100

-- Ordered observation after each accepted input, including ignored notifications.
def row (s : Session) : List Nat :=
  let e := s.state.engine
  [e.epoch,s.rev 0,(s.grant.map Grant.serial).getD 0,e.heap.growth,e.heap.capacity,
   e.total,e.reserved,(e.running.map Running.ticket).getD 0,e.queue.length,
   (e.pendingFrame.map (·.work.request)).getD 0,e.shown.length,e.history.length,
   e.pool.refs.length,(if s.draining.isSome then 1 else 0),
   (s.grant.map Grant.memory).getD 0,(e.requests.head?.map Demand.request).getD 0,
   (e.shown.head?.map (·.work.request)).getD 0,(e.history.head?.map Key.rev).getD 0,
   e.pool.next,(if s.freed then 1 else 0)]
def rows (s : Session) : List Input → List (List Nat)
  | [] => []
  | i :: xs => let t := send s i; row t :: rows t xs
#eval rows (session budget100) ct33
#eval rows (session budget100) ct34
#eval rows (session budget100) ct35
end Miruplex.Cases
