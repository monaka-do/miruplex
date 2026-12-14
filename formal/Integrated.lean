import Allocations
import Admission
import Safety
namespace Miruplex
private theorem heapStep (s : Engine) (e : Event) : (step s e).heap = s.heap := by
  have dp (t : Engine) : (dropPending t).heap = t.heap := by unfold dropPending; split <;> rfl
  have w (t : Engine) (d) : (waitFor t d).heap = t.heap := by unfold waitFor; split <;> first | rfl | (split <;> rfl)
  have m (t : Engine) (d) : (mergeDemand t d).heap = t.heap := by
    unfold mergeDemand
    repeat' first | rw [w] | rfl | split
  cases e <;> simp only [step,request,dispatch,terminal,publish,dispose,m,dp]
  all_goals repeat' first | rfl | rw [dp] | rw [m] | split
  change (dropPending s).heap = s.heap
  exact dp s

structure Config where
  budget : Nat
  maximum : Nat
  bytes : Nat
  slots : Nat
  metricBytes : Nat
  metricSlots : Nat

structure SystemState where
  engine : Engine
  index : Index := []
  metrics : List Metric := []
  font : Nat := 0
  bodies : Bodies := []

-- base includes disjoint external cache and metric allocations. Shared live
-- bodies must be accounted separately by their surviving owner.
def charge (xs : Index) (ms : List Metric) :=
  (xs.map Entry.bytes).sum + (ms.map Metric.bytes).sum

def cacheLimits (cfg : Config) : Limits := ⟨cfg.bytes,cfg.slots,fun _ _ => true⟩

def metricsOK (c : Config) (ms : List Metric) (font : Nat) : Bool :=
  ms.length ≤ c.metricSlots && (ms.map Metric.bytes).sum ≤ c.metricBytes &&
    ms.all (·.font == font)

structure Sound (cfg : Config) (x : SystemState) : Prop where
  control : Valid x.engine
  limit : x.engine.heap.limit = cfg.budget
  ceiling : x.engine.heap.maxCapacity = cfg.maximum
  pending : x.engine.heap.capacity + x.engine.heap.growth ≤ cfg.maximum
  base : x.engine.heap.base = charge x.index x.metrics + external x.bodies
  cache : within (cacheLimits cfg) x.index
  unique : (x.index.map Entry.key).Nodup
  text : metricsOK cfg x.metrics x.font

def boot (cfg : Config) : SystemState :=
  {engine := {heap := {limit := cfg.budget, maxCapacity := cfg.maximum}}}

theorem bootOK (cfg : Config) : Sound cfg (boot cfg) := by
  constructor
  · constructor <;> simp [boot,Engine.total,Engine.reserved,Heap.total]
  all_goals simp [boot,charge,external,within,metricsOK,cacheLimits]

def billed (e : Engine) (h : Heap) := {e with heap := h}
def outside (e : Engine) :=
  e.reserved + (e.pendingFrame.map (·.work.peak)).getD 0 + (e.shown.map (·.work.peak)).sum

private theorem cost (e : Engine) (h : Heap) :
    (billed e h).total = h.total + outside e := by
  simp [billed,Engine.total,Engine.reserved,outside,Nat.add_assoc]

variable {cfg : Config} {x : SystemState}

private theorem rebase (v : Sound cfg x) (h : Heap)
    (b : h.total + outside x.engine ≤ h.limit)
    (u : h.used ≤ h.capacity) (c : h.capacity + h.growth ≤ h.maxCapacity) :
    Valid (billed x.engine h) :=
  ⟨by rw [cost]; exact b,u,by change h.capacity ≤ h.maxCapacity; omega,
   v.control.docs,v.control.refs,v.control.dead,v.control.held⟩

-- Admission and replacement are atomic after the charge check. The peak
-- of a physical copy must have a separate prior work reservation.
def replaceStore (cfg : Config) (x : SystemState) (xs : Index) (ms : List Metric) (font : Nat) :=
  let h := {x.engine.heap with base := charge xs ms + external x.bodies}
  if metricsOK cfg ms font && h.total + outside x.engine ≤ cfg.budget then
    SystemState.mk (billed x.engine h) xs ms font x.bodies
  else x

private theorem storeOK (v : Sound cfg x) (xs ms f)
    (w : within (cacheLimits cfg) xs) (u : (xs.map Entry.key).Nodup) :
    Sound cfg (replaceStore cfg x xs ms f) := by
  unfold replaceStore
  dsimp only
  split
  next good =>
    obtain ⟨t,b⟩ := Bool.and_eq_true_iff.mp good
    refine ⟨rebase v _ ?_ v.control.used ?_,v.limit,v.ceiling,v.pending,rfl,w,u,t⟩
    · simpa [v.limit] using b
    · simpa [v.ceiling] using v.pending
  · exact v

def resizeBodies (cfg : Config) (x : SystemState) (bs : Bodies) :=
  let h := {x.engine.heap with base := charge x.index x.metrics + external bs}
  if h.total + outside x.engine ≤ cfg.budget then
    {x with engine := billed x.engine h, bodies := bs}
  else x

theorem resizeOK (v : Sound cfg x) (bs : Bodies) : Sound cfg (resizeBodies cfg x bs) := by
  unfold resizeBodies
  dsimp only
  split
  next b =>
    refine ⟨rebase v _ ?_ v.control.used ?_,v.limit,v.ceiling,v.pending,rfl,v.cache,v.unique,v.text⟩
    · simpa [v.limit] using b
    · simpa [v.ceiling] using v.pending
  · exact v

-- Trusted notification of actual memory release, not Worker loss.
def resetMemory (x : SystemState) :=
  let h := {x.engine.heap with capacity := 0, used := 0, growth := 0,
                               generation := x.engine.heap.generation + 1}
  {x with engine := billed x.engine h}

theorem resetOK (v : Sound cfg x) : Sound cfg (resetMemory x) := by
  refine ⟨rebase v _ ?_ (by exact Nat.le_refl 0) (by exact Nat.zero_le _),
    v.limit,v.ceiling,Nat.zero_le _,v.base,v.cache,v.unique,v.text⟩
  have b := v.control.budget
  simp [Engine.total,Heap.total,outside] at b ⊢
  omega

#print axioms resizeOK
#print axioms resetOK

inductive MemoryOp where
  | reserve (delta : Nat)
  | finish (ok : Bool)
  | free (bytes : Nat)
  | allocate (bytes : Nat)

def edit (h : Heap) (other : Nat) : MemoryOp → Heap
  | .reserve n => reserveGrowth h n other
  | .finish ok => grow h ok
  | .free n => releaseInternal h n
  | .allocate n => if h.used + n ≤ h.capacity then {h with used := h.used+n} else h

private theorem editOK (h : Heap) (other : Nat) (op : MemoryOp)
    (u : h.used ≤ h.capacity) (p : h.capacity + h.growth ≤ h.maxCapacity)
    (b : h.total + other ≤ h.limit) :
    let z := edit h other op
    z.used ≤ z.capacity ∧ z.capacity + z.growth ≤ z.maxCapacity ∧
    z.total + other ≤ z.limit ∧ z.limit = h.limit ∧ z.maxCapacity = h.maxCapacity ∧
    z.base = h.base := by
  unfold Heap.total at b
  cases op <;> simp only [edit,reserveGrowth,grow,releaseInternal,Heap.total]
  all_goals try split
  all_goals simp_all <;> omega

def memory (x : SystemState) (op : MemoryOp) :=
  {x with engine := billed x.engine (edit x.engine.heap (outside x.engine) op)}

private theorem memoryOK (v : Sound cfg x) (op : MemoryOp) : Sound cfg (memory x op) := by
  have p := v.pending
  rw [← v.ceiling] at p
  have b := v.control.budget
  have total : x.engine.heap.total + outside x.engine ≤ x.engine.heap.limit := by
    rw [← cost]; exact b
  obtain ⟨u,m,t,l,c,r⟩ := editOK _ _ op v.control.used p total
  exact ⟨rebase v _ t u m,l.trans v.limit,c.trans v.ceiling,
    Nat.le_trans m (Nat.le_of_eq (c.trans v.ceiling)),r.trans v.base,v.cache,v.unique,v.text⟩

def drive (x : SystemState) (e : Event) : SystemState :=
  {x with engine := step x.engine e}

private theorem driveOK (v : Sound cfg x) (e : Event) : Sound cfg (drive x e) := by
  refine ⟨stepValid v.control e,?_,?_,?_,?_,v.cache,v.unique,v.text⟩
  all_goals simp only [drive,heapStep,v.limit,v.ceiling,v.base,v.pending]

inductive Action where
  | event (e : Event)
  | insert (ctx : Context) (k : Key) (bytes : Nat) (current : Bool)
  | reclaim (k : Key)
  | metric (m : Metric)
  | newFont
  | wasm (op : MemoryOp)

def currentContext (x : SystemState) (ctx : Context) : Context :=
  {ctx with history := x.engine.lastUse, position := fun doc =>
    ((x.engine.shown.find? (·.work.key.doc == doc)).map (·.work.key.slide)).getD (ctx.position doc)}

def insertCache (c : Config) (x : SystemState) (ctx : Context) (k : Key) (n : Nat) (ok : Bool) :=
  let p := plan (currentContext x ctx) (cacheLimits c) x.index k n
    (x.engine.alive && x.engine.templates.contains k && ok)
  replaceStore c x (commit x.index p) x.metrics x.font

def reclaim (c : Config) (x : SystemState) (k : Key) :=
  replaceStore c (drive x (.evict k)) (x.index.filter (·.key != k)) x.metrics x.font

private theorem smaller (xs : Index) (p : Entry → Bool) :
    ((xs.filter p).map Entry.bytes).sum ≤ (xs.map Entry.bytes).sum := by
  induction xs with
  | nil => simp
  | cons e xs ih => cases h : p e <;> simp [h] <;> omega

private theorem reclaimOK (v : Sound cfg x) (k) : Sound cfg (reclaim cfg x k) := by
  apply storeOK (driveOK v (.evict k))
  · have w := v.cache
    simp [within] at w ⊢
    exact ⟨Nat.le_trans List.filter_sublist.length_le w.1,Nat.le_trans (smaller _ _) w.2⟩
  · exact (List.filter_sublist.map _).nodup v.unique

def route (cfg : Config) (x : SystemState) : Event → SystemState
  | .hit i =>
    if x.engine.queue.any (fun d => d.request == i && x.index.any (·.key == d.key))
    then drive x (.hit i) else x
  | .evict k => reclaim cfg x k
  | .close => replaceStore cfg (drive x .close) [] [] x.font
  | .lost => replaceStore cfg (drive x .lost) [] [] x.font
  | e => drive x e

private theorem routeOK (v : Sound cfg x) (e) : Sound cfg (route cfg x e) := by
  cases e <;> simp only [route]
  all_goals first
    | exact driveOK v _
    | exact reclaimOK v _
    | apply storeOK (driveOK v _) <;> simp [within]
    | split <;> first | exact driveOK v _ | exact v

def runOne (c : Config) (x : SystemState) : Action → SystemState
  | .event e => route c x e
  | .insert ctx k n ok => insertCache c x ctx k n ok
  | .reclaim k => reclaim c x k
  | .metric m =>
    let available := c.budget - (x.engine.total - (x.metrics.map Metric.bytes).sum)
    if x.engine.alive then
      replaceStore c x x.index (measure x.metrics m x.font c.metricSlots c.metricBytes available) x.font
    else x
  | .newFont => replaceStore c x x.index [] (x.font+1)
  | .wasm op => memory x op

theorem preserve (v : Sound cfg x) (a : Action) : Sound cfg (runOne cfg x a) := by
  cases a with
  | event e => exact routeOK v e
  | insert ctx k n ok =>
    unfold runOne insertCache
    apply storeOK v
    · exact (cacheSafe _ _ _ _ _ _ v.unique v.cache).1
    · exact (cacheSafe _ _ _ _ _ _ v.unique v.cache).2
  | reclaim k => exact reclaimOK v k
  | metric m =>
    simp only [runOne]
    split
    · exact storeOK v _ _ _ v.cache v.unique
    · exact v
  | newFont => exact storeOK v _ _ _ v.cache v.unique
  | wasm op => exact memoryOK v op

theorem integratedTrace (cfg : Config) (actions : List Action) :
    Sound cfg (actions.foldl (runOne cfg) (boot cfg)) := by
  suffices ∀ y, Sound cfg y → Sound cfg (actions.foldl (runOne cfg) y) from this _ (bootOK cfg)
  induction actions with
  | nil => exact fun _ v => v
  | cons a rest ih => exact fun _ v => ih _ (preserve v a)

#print axioms bootOK
#print axioms preserve
#print axioms integratedTrace
end Miruplex
