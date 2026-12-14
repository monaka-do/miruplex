import Integrated
namespace Miruplex

structure Grant where
  worker : Nat
  memory : Nat
  serial : Nat
  deriving DecidableEq, Repr

structure Session where
  state : SystemState
  next : Nat := 0
  grant : Option Grant := none
  draining : Option Nat := none
  revisions : Nat → Nat := fun _ => 0
  freed : Bool := false

def Session.rev (s : Session) (doc : Nat) := s.revisions doc
def freshKey (s : Session) (k : Key) := k.rev == s.rev k.doc

-- Only this typed ingress is used for the new trace theorem. Action is internal.
inductive Input where
  | submit (d : Demand)
  | start | stop | close
  | loss (worker : Nat)
  | released (worker : Nat)
  | done (worker ticket : Nat) (ok permanent : Bool)
  | display (id : Nat) (complete : Bool)
  | hit (id : Nat)
  | unavailable (id : Nat)
  | insert (ctx : Context) (k : Key) (bytes : Nat)
  | evict (k : Key)
  | metric (m : Metric)
  | font (affected : List Nat)
  | reserve (worker delta : Nat)
  | finish (g : Grant) (ok : Bool)
  | allocate (worker n : Nat)
  | free (worker n : Nat)
  | copy (bytes : Nat)
  | alias (allocation : Nat)
  | release (allocation token : Nat)

def update (c : Config) (s : Session) (a : Action) :=
  {s with state := runOne c s.state a}

def activeWorker (s : Session) (w : Nat) :=
  s.state.engine.alive && s.draining.isNone && s.state.engine.epoch == w

def issue (c : Config) (s : Session) (w n : Nat) :=
  let t := update c s (.wasm (.reserve n))
  if activeWorker s w && s.grant.isNone && s.state.engine.heap.growth == 0 &&
      t.state.engine.heap.growth > 0 then
    {t with next := s.next+1, grant := some ⟨w,s.state.engine.heap.generation,s.next+1⟩}
  else s

def settle (c : Config) (s : Session) (g : Grant) (ok : Bool) :=
  if s.grant == some g && s.draining.isNone && s.state.engine.epoch == g.worker &&
      s.state.engine.heap.generation == g.memory then
    {update c s (.wasm (.finish ok)) with grant := none}
  else s

def refresh (c : Config) (s : Session) (d : Demand) :=
  if freshKey s d.key then s else
    update c s (.event (.submit {d with key := {d.key with rev := s.rev d.key.doc}}))

def changeFont (c : Config) (s : Session) (docs : List Nat) :=
  let t := {update c s .newFont with revisions := fun doc => if doc ∈ docs then s.rev doc + 1 else s.rev doc}
  s.state.engine.requests.foldl (refresh c) t

def completeJob (c : Config) (s : Session) (w t : Nat) (ok perm : Bool) :=
  let stale := s.state.engine.running.any fun j =>
    j.worker == w && j.ticket == t && !freshKey s j.work.key
  let u := if stale then update c s (.event .stop) else s
  update c u (.event (.done w t ok perm))

def acceptFrame (c : Config) (s : Session) (id : Nat) (ok : Bool) :=
  if s.state.engine.pendingFrame.any (fun f => freshKey s f.work.key) then
    update c s (.event (.display id ok))
  else s

def drain (s : Session) :=
  if s.draining.isSome && s.freed && s.state.engine.running.isNone then
    {s with state := resetMemory s.state, draining := none, freed := false}
  else s

def receive (c : Config) (s : Session) : Input → Session
  | .reserve w n => issue c s w n
  | .finish g ok => settle c s g ok
  | .allocate w n => if activeWorker s w then update c s (.wasm (.allocate n)) else s
  | .free w n => if activeWorker s w then update c s (.wasm (.free n)) else s
  | .loss w =>
    if activeWorker s w then
      {update c s (.event .lost) with draining := some w, grant := none}
    else s
  | .released w =>
    if s.draining == some w then drain {s with freed := true}
    else s
  | .submit d => if freshKey s d.key then update c s (.event (.submit d)) else s
  | .start => if s.draining.isNone then update c s (.event .start) else s
  | .stop => update c s (.event .stop)
  | .close => update c s (.event .close)
  | .done w t ok p => drain (completeJob c s w t ok p)
  | .display i ok => acceptFrame c s i ok
  | .hit i =>
    if s.state.engine.queue.any (fun d => d.request == i && freshKey s d.key) then
      update c s (.event (.hit i)) else s
  | .unavailable i => update c s (.event (.unavailable i))
  | .insert ctx k n => update c s (.insert ctx k n (freshKey s k))
  | .evict k => update c s (.reclaim k)
  | .metric m => update c s (.metric m)
  | .font docs => changeFont c s docs
  | .copy n =>
    if s.state.engine.alive then
      {s with state := resizeBodies c s.state (s.state.bodies ++ [{bytes := n}])}
    else s
  | .alias i =>
    if s.state.engine.alive then
      {s with state := resizeBodies c s.state (s.state.bodies.modify i share)}
    else s
  | .release i t =>
    {s with state := resizeBodies c s.state (s.state.bodies.modify i (release t))}

private theorem refreshSafe (c : Config) (ds : List Demand) (s : Session)
    (h : Sound c s.state) : Sound c (ds.foldl (refresh c) s).state := by
  induction ds generalizing s with
  | nil => exact h
  | cons d ds ih =>
    apply ih
    unfold refresh
    split
    · exact h
    · simp only [update]; apply preserve; exact h

private theorem drainOK (c : Config) (s : Session) (h : Sound c s.state) :
    Sound c (drain s).state := by
  unfold drain
  split
  · exact resetOK h
  · exact h

theorem receiveSafe (c : Config) (s : Session) (h : Sound c s.state) (i : Input) :
    Sound c (receive c s i).state := by
  cases i <;> simp only [receive,issue,settle,completeJob,acceptFrame,changeFont,update]
  all_goals repeat' first
    | exact h
    | apply drainOK
    | dsimp only
    | exact resetOK h
    | apply resizeOK
    | exact preserve h _
    | apply refreshSafe
    | split
    | apply preserve

def session (c : Config) := Session.mk (boot c) 0 none none (fun _ => 0) false
theorem sessionTrace (c : Config) (xs : List Input) :
    Sound c (xs.foldl (receive c) (session c)).state := by
  suffices ∀ t : Session, Sound c t.state → Sound c (xs.foldl (receive c) t).state from
    this _ (bootOK c)
  induction xs with
  | nil => exact fun _ h => h
  | cons i xs ih => exact fun t h => ih _ (receiveSafe c t h i)

#print axioms receiveSafe
#print axioms sessionTrace
end Miruplex

namespace Miruplex
theorem wrongGrant (c : Config) (s : Session) (g : Grant) (ok : Bool)
    (bad : s.grant ≠ some g) : receive c s (.finish g ok) = s := by
  simp [receive,settle,bad]

theorem noReuse (c : Config) (s : Session) (g : Grant) (ok : Bool) :
    let t := settle c s g ok
    settle c t g ok = t := by
  dsimp only
  unfold settle
  split
  · simp
  next h => simp only [h,if_false]

theorem blockedWhileDraining (c : Config) (s : Session) (w : Nat)
    (h : s.draining = some w) (n : Nat) :
    receive c s .start = s ∧ receive c s (.reserve s.state.engine.epoch n) = s := by
  simp [receive,issue,activeWorker,h]

theorem drainReady (s : Session) (w : Nat) (h : s.draining = some w)
    (f : s.freed = true) (done : s.state.engine.running = none) :
    (drain s).draining = none ∧ (drain s).state.engine.heap.capacity = 0 ∧
    (drain s).state.engine.heap.growth = 0 := by
  simp [drain,h,f,done,resetMemory,billed]

theorem earlyRelease (c : Config) (s : Session) (w : Nat) (j : Running)
    (h : s.draining = some w) (busy : s.state.engine.running = some j) :
    receive c s (.released w) = {s with freed := true} := by
  simp [receive,h,drain,busy]

theorem oldFrameBlocked (c : Config) (s : Session) (f : Frame)
    (h : s.state.engine.pendingFrame = some f) (bad : f.work.key.rev ≠ s.rev f.work.key.doc)
    (i : Nat) (ok : Bool) : receive c s (.display i ok) = s := by
  simp [receive,acceptFrame,h,freshKey,bad]

private theorem refreshRev (c : Config) (ds : List Demand) (s : Session) :
    (ds.foldl (refresh c) s).revisions = s.revisions := by
  induction ds generalizing s with
  | nil => rfl
  | cons d ds ih =>
    rw [List.foldl_cons,ih]
    unfold refresh
    split <;> rfl

theorem bumped (c : Config) (s : Session) (docs : List Nat) (id : Nat) (m : id ∈ docs) :
    s.rev id < (receive c s (.font docs)).rev id := by
  simp [Session.rev,receive,changeFont,refreshRev,m]

#print axioms wrongGrant
#print axioms noReuse
#print axioms blockedWhileDraining
#print axioms drainReady
#print axioms earlyRelease
#print axioms oldFrameBlocked
#print axioms bumped
end Miruplex

namespace Miruplex
theorem staleRequest (c : Config) (s : Session) (d : Demand)
    (h : d.key.rev ≠ s.rev d.key.doc) : receive c s (.submit d) = s := by
  simp [receive,freshKey,h]

theorem oldIndex (c : Config) (s : Session) (k : Key) (ctx : Context) (n : Nat)
    (h : k.rev ≠ s.rev k.doc) :
    (receive c s (.insert ctx k n)).state.index = s.state.index := by
  simp [receive,update,runOne,insertCache,freshKey,h,plan,commit,replaceStore]
  split <;> rfl

theorem sameRevision (c : Config) (s : Session) (docs : List Nat) (id : Nat) (m : id ∉ docs) :
    (receive c s (.font docs)).rev id = s.rev id := by
  simp [Session.rev,receive,changeFont,refreshRev,m]

theorem grantSerial (c : Config) (s : Session) (w n : Nat)
    (ok : issue c s w n ≠ s) :
    (issue c s w n).grant = some ⟨w,s.state.engine.heap.generation,s.next+1⟩ ∧
    (issue c s w n).next = s.next + 1 := by
  unfold issue at *
  dsimp only at *
  split <;> simp_all

theorem lateRelease (c : Config) (s : Session) (w : Nat)
    (h : s.draining = some w) (idle : s.state.engine.running = none) :
    (receive c s (.released w)).draining = none ∧
    (receive c s (.released w)).state.engine.heap.capacity = 0 := by
  simp [receive,drain,h,idle,resetMemory,billed]

#print axioms staleRequest
#print axioms oldIndex
#print axioms sameRevision
#print axioms grantSerial
#print axioms lateRelease
end Miruplex
