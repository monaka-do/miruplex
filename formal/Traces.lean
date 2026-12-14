import Engine
namespace Miruplex.Cases
def init : Engine := {heap := {limit := 100}}
def demand (i peak : Nat) (doc := 0) (p := Priority.display) : Demand :=
  {key := ⟨doc,i,0⟩,priority := p,peak}
def merged := trace init [.submit (demand 1 60 0 .near),.start,.submit (demand 1 40),.done 0 2 true false,.display 3 true]
-- CT-31: regression witness for the erroneous identity comparison.
def promoted := trace init [.submit (demand 1 60 0 .near),.start,.submit (demand 1 40)]
def oldMatch (s : Engine) := s.running.any fun j =>
  s.requests.contains {j.work with peak := j.held}
#guard !oldMatch promoted && promoted.reserved == 60
#guard merged.history == [key 1] && merged.requests.isEmpty && merged.total == 40
#eval (oldMatch promoted,promoted.reserved,merged.history.map Key.slide,merged.total)

-- CT-06: A -> B -> A. Cancelling work cannot be revived.
def aba := trace init [.submit (demand 1 40),.start,.submit (demand 2 20),.submit (demand 1 30),.start]
#guard aba.reserved == 40 && aba.running.any (·.cancelling) && aba.queue.length == 1
def nextA := trace aba [.done 0 2 true false,.start]
#guard nextA.templates.isEmpty && nextA.reserved == 30 && nextA.running.any (·.ticket == 5)
#guard terminal nextA 0 2 false true == nextA && terminal nextA 1 5 true false == nextA
def first := trace nextA [.done 0 5 true false,.display 4 true]
#guard first.history == [key 1] && first.total == 30 && first.pool.refs.length == 1
#guard terminal first 0 5 true false == first
def closed := trace aba [.close,.done 0 2 true false,.submit (demand 3 1),.start]
#guard !closed.alive && closed.total == 0 && closed.history.isEmpty && closed.queue.isEmpty
def lost := trace nextA [.lost,.done 0 5 true false]
#guard lost.templates.isEmpty && lost.history.isEmpty && lost.total == 0 && lost.epoch == 1
def bad := trace init [.submit (demand 1 20),.start,.done 0 2 false true,.submit (demand 1 20 0 .near),.start]
#guard bad.running.isNone && bad.failed == [key 1]

-- CT-25 and CT-30
def sixty := trace init [.submit (demand 1 60),.start,.done 0 2 true false,.display 1 true]
def blocked := trace sixty [.submit (demand 2 50),.start]
#guard blocked.total == 60 && blocked.running.isNone && blocked.shown == sixty.shown
def prepared := trace sixty [.submit (demand 2 40),.start,.done 0 4 true false]
#guard prepared.total == 100 && prepared.pool.refs.length == 2
#guard publish prepared 1 true == prepared
def missing := trace prepared [.display 3 false,.display 3 true]
#guard missing.shown == sixty.shown && missing.history == sixty.history && missing.total == 60
#guard missing.templates.contains (key 2) && missing.failed == [key 2] && missing.pool.refs == sixty.pool.refs
def swapped := publish prepared 3 true
#guard swapped.history == [key 2,key 1] && swapped.total == 40 && swapped.pool.refs.length == 1
#guard (dispose prepared).pool.revoked.length == 1 && (dispose prepared).total == 0
#guard (step sixty (.evict (key 1))).shown == sixty.shown

-- CT-26: 1-based UI sequence 1 -> 50 -> 100, plus prefetch of 1.
def hist := trace init [
  .submit (demand 0 5),.start,.done 0 2 true false,.display 1 true,
  .submit (demand 49 5),.start,.done 0 4 true false,.display 3 true,.evict (key 0),
  .submit (demand 99 5),.start,.done 0 6 true false,.display 5 true,
  .submit (demand 0 5 0 .near),.start,.done 0 8 true false]
#guard hist.lastUse 0 0 == 1 && hist.lastUse 0 99 == 3 && hist.templates.contains (key 0)

-- CT-01, CT-05, CT-08
def competition := trace init [.submit (demand 0 5 0 .near),.submit (demand 1 10 1),
  .submit (demand 1 10 2),.submit (demand 1 10 3),.start,.start]
#guard competition.running.any (·.work.key.doc == 1) && competition.reserved == 10
def two := trace competition [.done 0 5 true false,.display 2 true,.submit (demand 2 10 1),.start]
#guard two.running.any (·.work.key.doc == 2)
def three := trace two [.done 0 7 true false,.display 3 true,.submit (demand 2 10 2),.start]
#guard three.running.any (·.work.key.doc == 3)
def parse3 := trace init [.submit (demand 0 50 0 .parse),.submit (demand 0 50 1 .parse),
  .submit (demand 0 50 2 .parse),.start,.stop,.start]
#guard parse3.reserved == 50 && parse3.queue.length == 2 && parse3.running.any (·.cancelling)
#eval (aba.reserved,nextA.reserved,first.history.map Key.slide,closed.total)
#eval (blocked.total,prepared.total,missing.total,swapped.total)
end Miruplex.Cases

namespace Miruplex.Cases
def exhausted := step blocked (.unavailable 3)
#guard exhausted.failed == [key 2] && exhausted.shown == sixty.shown && exhausted.queue.isEmpty
def fromHit := trace missing [.submit (demand 2 40), .hit 5]
#guard fromHit.pendingFrame.isSome && fromHit.total == 100 && fromHit.history == sixty.history
def badHit := trace fromHit [.display 5 false,.display 5 true]
#guard badHit.failed == [key 2] && badHit.history == sixty.history && badHit.templates.contains (key 2)
#guard badHit.pool.refs == sixty.pool.refs
#guard [init,promoted,merged,aba,nextA,first,closed,lost,bad,sixty,blocked,prepared,missing,
        swapped,hist,competition,two,three,parse3,exhausted,fromHit,badHit].all (fun s => decide s.Safe)
end Miruplex.Cases

namespace Miruplex.Cases
def alphabet : List Event :=
  [.submit (demand 1 60 0 .near), .submit (demand 1 40), .submit (demand 2 50),
   .submit (demand 3 60 1), .start, .stop, .lost, .close,
   .done 0 2 true false, .done 0 2 false true, .display 1 true, .display 1 false]
def bounded (s : Engine) : Nat → Bool
  | 0 => decide s.Safe
  | n+1 => decide s.Safe && alphabet.all (fun e => bounded (step s e) n)
#guard bounded init 4
#eval (alphabet.length, bounded init 4)
end Miruplex.Cases

namespace Miruplex.Cases
-- CT-26: after prefetch the old display ordinal still wins over an unseen neighbour.
def now : Context := {ctx 99 with history := hist.lastUse}
#guard earlier now (ent 98 5 10) (ent 0 5 2)
-- CT-13: capacity one, equal-distance unseen neighbours.
def unvisited := {ctx 50 with history := fun _ _ => 0}
def oneSlot := {cap with slots := 1}
#guard plan unvisited oneSlot [ent 49 1 1] (key 51) 1 true == some [ent 51 1 2]
#guard !(enqueue tried (key 49) false).1
-- CT-14: explicit display can succeed despite cache rejection.
def oversized := trace init [.submit (demand 51 25),.start,.done 0 2 true false,
  .evict (key 51),.display 1 true]
#guard oversized.history == [key 51] && oversized.templates.isEmpty
-- CT-15: stale revision rejected via externally supplied validity.
#guard (plan (ctx 50) cap [] (key 51) 1 false).isNone
-- CT-27: actual release check can veto a logically feasible plan.
#guard (plan (ctx 50) {cap with fits := fun _ _ => false} five (key 51) 19 true).isNone
end Miruplex.Cases

namespace Miruplex.Cases
-- CT-02: old worker must not publish or settle the next reservation.
def oldWorker := trace init [.submit (demand 1 60 0 .near), .start, .lost,
  .submit (demand 2 80 1), .start]
#guard oldWorker.reserved == 60 && oldWorker.templates.isEmpty
def newWorker := trace oldWorker [.done 0 2 true false,.start]
#guard newWorker.reserved == 80 && newWorker.templates.isEmpty && decide newWorker.Safe
#guard terminal newWorker 0 2 true false == newWorker
-- CT-17/29: classification supplied externally. A required object needs a real image or chart.
inductive Content where
  | available | missing | placeholder
  deriving BEq
def complete (required : List Content) : Bool := required.all (· == .available)
#guard !(complete [.missing]) && !(complete [.placeholder])
#guard complete [.available,.available]
#guard publish prepared 3 (complete [.available,.missing]) == missing
end Miruplex.Cases
