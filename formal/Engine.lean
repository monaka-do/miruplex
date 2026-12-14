import Resources
namespace Miruplex

inductive Priority where
  | display | parse | upgrade | near | far | inactive
  deriving BEq, DecidableEq, Repr

structure Demand where
  key : Key
  priority : Priority
  peak : Nat
  request : Nat := 0
  directionMatch : Bool := false
  deriving BEq, DecidableEq, Repr

structure Running where
  work : Demand
  worker : Nat
  ticket : Nat
  held : Nat
  cancelling : Bool := false
  deriving BEq, DecidableEq, Repr

structure Frame where
  work : Demand
  lease : Lease
  deriving BEq, DecidableEq, Repr

structure Engine where
  heap : Heap
  alive : Bool := true
  epoch : Nat := 0
  serial : Nat := 0
  queue : List Demand := []
  rr : List Nat := []
  running : Option Running := none
  requests : List Demand := []
  failed : List Key := []
  permanent : List Key := []
  pendingFrame : Option Frame := none
  shown : List Frame := []
  pool : Pool := {}
  history : List Key := []
  templates : List Key := []
  deriving BEq, Repr

def Engine.reserved (s : Engine) := (s.running.map (·.held)).getD 0

def Engine.total (s : Engine) :=
  s.heap.total + s.reserved + (s.pendingFrame.map (·.work.peak)).getD 0 +
    (s.shown.map (·.work.peak)).sum

def Engine.Safe (s : Engine) : Prop :=
  s.total ≤ s.heap.limit ∧ s.heap.used ≤ s.heap.capacity ∧
  s.heap.capacity ≤ s.heap.maxCapacity ∧
  (s.shown.map (·.work.key.doc)).Nodup ∧
  List.Perm ((s.shown ++ s.pendingFrame.toList).map Frame.lease) s.pool.refs ∧
  (s.alive = false → s.shown = [] ∧ s.pendingFrame = none ∧ s.requests = [])

def Engine.latest (s : Engine) (d : Demand) := s.requests.contains d

def Engine.lastUse (s : Engine) (doc slide : Nat) :=
  s.history.length - s.history.findIdx (fun k => k.doc == doc && k.slide == slide)

def tieRank (rr : List Nat) (a : Demand) : Nat :=
  match a.priority with
  | .display => rr.idxOf a.key.doc
  | .near | .far => if a.directionMatch then 0 else 1
  | _ => 0

def preferred (rr : List Nat) (a b : Demand) : Bool :=
  decide (a.priority.toCtorIdx < b.priority.toCtorIdx ∨
    (a.priority.toCtorIdx = b.priority.toCtorIdx ∧ tieRank rr a ≤ tieRank rr b))

def dropPending (s : Engine) :=
  match s.pendingFrame with
  | none => s
  | some f => {s with pendingFrame := none, pool := giveBack s.pool f.lease}

def waitFor (t : Engine) (d : Demand) :=
  if t.permanent.contains d.key then
    {t with requests := t.requests.erase d, failed := d.key :: t.failed}
  else if t.queue.any (fun x => x.key == d.key && x.priority.toCtorIdx ≤ d.priority.toCtorIdx) then t
  else {t with queue := t.queue.filter (·.key != d.key) ++ [d]}

def mergeDemand (t : Engine) (d : Demand) : Engine :=
  match t.running with
  | none => waitFor t d
  | some j =>
    if !j.cancelling && j.work.key == d.key && d.peak ≤ j.held then
      if d.priority.toCtorIdx ≤ j.work.priority.toCtorIdx then
        {t with running := some {j with work := d}}
      else t
    else if d.priority == .display &&
        ((j.work.priority == .display && j.work.key.doc == d.key.doc) || j.work.key == d.key) then
      waitFor {t with running := some {j with cancelling := true}} d
    else waitFor t d

def request (s : Engine) (input : Demand) : Engine :=
  if !s.alive || (s.permanent.contains input.key && input.priority != .display) then s
  else
    let doc := input.key.doc
    let explicit := input.priority == .display
    let d := {input with request := s.serial+1}
    let old := fun (x : Demand) => explicit && x.priority == .display && x.key.doc == doc
    let t := if s.pendingFrame.any (fun f => old f.work) then dropPending s else s
    mergeDemand {t with serial := d.request, queue := t.queue.filter (fun x => !old x),
                        requests := if explicit then d :: t.requests.filter (fun x => !old x) else t.requests,
                        rr := if explicit && !t.rr.contains doc then t.rr ++ [doc] else t.rr,
                        failed := if explicit then t.failed.filter (·.doc != doc) else t.failed} d

def runnable (s : Engine) (x : Demand) : Bool :=
  s.total + x.peak ≤ s.heap.limit && (x.priority != .display || s.pendingFrame.isNone)

def dispatch (s : Engine) : Engine :=
  if !s.alive || s.running.isSome then s else
  match ((s.queue.filter (runnable s)).mergeSort (preferred s.rr)).head? with
  | none => s
  | some d =>
    let rr := if d.priority == .display then s.rr.erase d.key.doc ++ [d.key.doc] else s.rr
    {s with rr, serial := s.serial+1, queue := s.queue.erase d,
            running := some ⟨d,s.epoch,s.serial+1,d.peak,false⟩}

def cancel (s : Engine) : Engine :=
  {s with running := s.running.map fun j => {j with cancelling := true}}

theorem cancelHolds (s : Engine) : (cancel s).reserved = s.reserved := by
  simp [Engine.reserved,cancel,Option.map_map,Function.comp_def]

def prepare (s : Engine) (d : Demand) :=
  let (l,p) := acquire s.pool d.key.doc
  {s with pendingFrame := some ⟨d,l⟩, pool := p}

-- Terminal includes confirmed stop AND cleanup. A busy preparation slot belongs
-- to another request. Keep its resources and requeue the completed demand.
def terminal (s : Engine) (epoch ticket : Nat) (ok permanent : Bool) : Engine :=
  match s.running with
  | none => s
  | some j =>
    if j.worker != epoch || j.ticket != ticket then s else
    let t := {s with running := none}
    if !s.alive || j.cancelling || s.epoch != epoch then t else
    let d := j.work
    let k := d.key
    if !ok then
      {t with permanent := if permanent then k :: t.permanent else t.permanent,
              requests := t.requests.erase d, failed := if t.latest d then k :: t.failed else t.failed}
    else
      let u := {t with templates := k :: t.templates.erase k}
      if d.priority != .display || !u.latest d then u
      else if s.pendingFrame.isSome then {u with queue := d :: u.queue.filter (·.key != k)}
      else prepare u d

def swapFrame (s : Engine) (f : Frame) :=
  let old := fun (x : Frame) => x.work.key.doc == f.work.key.doc
  let p := (s.shown.filter old).foldl (fun pool x => giveBack pool x.lease) s.pool
  {s with pendingFrame := none, pool := p, shown := f :: s.shown.filter (fun x => !old x),
          history := f.work.key :: s.history}

def publish (s : Engine) (requestId : Nat) (complete : Bool) : Engine :=
  match s.pendingFrame with
  | none => s
  | some f =>
    let d := f.work
    if d.request != requestId then s
    else if !s.alive || !s.latest d then dropPending s
    else
      let t := {s with requests := s.requests.erase d}
      if !complete then dropPending {t with failed := d.key :: t.failed}
      else swapFrame t f

def dispose (s : Engine) :=
  let t := dropPending (cancel s)
  {t with alive := false, pendingFrame := none, shown := [], requests := [], queue := [], templates := [],
          pool := t.shown.foldl (fun p (f : Frame) => giveBack p f.lease) t.pool}

inductive Event where
  | submit (d : Demand)
  | unavailable (id : Nat) -- all admissible recovery paths exhausted
  | hit (id : Nat) -- validated SVG, still requires viewer preparation
  | start | stop | lost | close
  | done (epoch ticket : Nat) (ok permanent : Bool)
  | display (id : Nat) (complete : Bool)
  | evict (k : Key)

def step (s : Engine) : Event → Engine
  | .submit d => request s d
  | .unavailable id =>
    match s.queue.find? (fun d => d.request == id && s.latest d) with
    | none => s
    | some d => {s with queue := s.queue.erase d, requests := s.requests.erase d,
                        failed := d.key :: s.failed}
  | .hit id =>
    match s.queue.find? (fun d => d.request == id && s.latest d) with
    | none => s
    | some d =>
      if s.alive && s.templates.contains d.key && s.pendingFrame.isNone && s.total + d.peak ≤ s.heap.limit then
        prepare {s with queue := s.queue.erase d} d

      else s
  | .start => dispatch s
  | .stop =>
    match s.running with
    | none => s
    | some j => {cancel s with requests := s.requests.erase j.work}
  | .lost =>
    let t := dropPending s
    {cancel t with epoch := s.epoch+1, queue := [], requests := [], templates := [],
                   failed := t.requests.map Demand.key ++ t.failed}
  | .close => dispose s
  | .done e t ok perm => terminal s e t ok perm
  | .display i ok => publish s i ok
  | .evict k => {s with templates := s.templates.erase k}

def trace (s : Engine) (events : List Event) := events.foldl step s
#print axioms cancelHolds
end Miruplex
instance (s : Miruplex.Engine) : Decidable s.Safe := by unfold Miruplex.Engine.Safe; infer_instance
