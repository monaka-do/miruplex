import Integrated
namespace Miruplex

theorem staleTerminal (s : Engine) (j : Running) (eq : s.running = some j)
    (e t : Nat) (bad : j.worker ≠ e ∨ j.ticket ≠ t) (ok p : Bool) :
    terminal s e t ok p = s := by
  simp only [terminal,eq]
  rw [if_pos (by simpa using bad)]

theorem cancelledFinish (s : Engine) (j : Running) (eq : s.running = some j)
    (stop : j.cancelling = true ∨ s.alive = false ∨ s.epoch ≠ j.worker) (ok p : Bool) :
    terminal s j.worker j.ticket ok p = {s with running := none} := by
  simp [terminal,eq]
  rcases stop with h | h | h <;> simp [h]

theorem slotBusy (s : Engine) (j : Running) (eq : s.running = some j) :
    dispatch s = s ∧ (cancel s).running = some {j with cancelling := true} := by
  simp [dispatch,cancel,eq]

theorem superseded (s : Engine) (f : Frame) (e : s.pendingFrame = some f)
    (id : Nat) (old : f.work.request ≠ id) (ok : Bool) :
    publish s id ok = s := by simp [publish,e,old]

theorem failedDisplay (s : Engine) (id : Nat) :
    (publish s id false).shown = s.shown ∧ (publish s id false).history = s.history := by
  cases eq : s.pendingFrame <;> simp [publish,eq,dropPending]
  repeat' first | exact ⟨rfl,rfl⟩ | split | rfl

theorem confirmed (s : Engine) (f : Frame) (e : s.pendingFrame = some f)
    (a : s.alive = true) (latest : s.latest f.work = true) :
    (publish s f.work.request true).history = f.work.key :: s.history ∧
    (publish s f.work.request true).shown.head? = some f := by
  simp [publish,e,a,latest,swapFrame]

theorem historyOnly (s : Engine) (e : Event)
    (notDisplay : ∀ i, e ≠ .display i true) : (step s e).history = s.history := by
  have dp (t : Engine) : (dropPending t).history = t.history := by unfold dropPending; split <;> rfl
  have w (t : Engine) (d) : (waitFor t d).history = t.history := by unfold waitFor; split <;> first | rfl | (split <;> rfl)
  have m (t : Engine) (d) : (mergeDemand t d).history = t.history := by
    unfold mergeDemand
    repeat' first | rw [w] | rfl | split
  cases e <;> simp only [step,request,dispatch,terminal,dispose,m,dp]
  all_goals repeat' first | rfl | rw [dp] | rw [m] | split
  · exact dp s
  · rename_i i ok
    cases ok
    · exact (failedDisplay s i).2
    · exact False.elim (notDisplay i rfl)

theorem deferred (s : Engine) (j : Running) (f : Frame)
    (r : s.running = some j) (a : s.alive = true) (ok : j.cancelling = false)
    (e : s.epoch = j.worker) (p : j.work.priority = .display)
    (l : s.latest j.work = true) (b : s.pendingFrame = some f) :
    let t := terminal s j.worker j.ticket true false
    t.pendingFrame = some f ∧ t.pool = s.pool ∧ t.queue.head? = some j.work ∧
    t.requests = s.requests ∧ t.running = none := by
  simp [terminal,r,a,ok,e,p,Engine.latest,b] at l ⊢
  simp [l, show (Priority.display != Priority.display) = false by decide]

theorem noGrowth (h : Heap) (e : h.growth = 0) (ok : Bool) : grow h ok = h := by
  simp [grow,e]
  cases h; simp_all

theorem invalidate (h : Heap) (e : 0 < h.growth) :
    (grow h true).generation ≠ h.generation := by simp [grow,e]

theorem protectedLease (p : Pool) (a b : Lease) (ha : a ∈ p.refs) (hb : b ∈ p.refs)
    (ne : b ≠ a) (v : a.viewer = b.viewer) (g : a.generation = b.generation) :
    b ∈ (giveBack p a).refs ∧ (giveBack p a).revoked = p.revoked := by
  have m := (List.mem_erase_of_ne ne).mpr hb
  have keep : (p.refs.erase a).any (fun x => (x.viewer,x.generation) == (a.viewer,a.generation)) := by
    exact List.any_eq_true.mpr ⟨b,m,by simp [v,g]⟩
  simp only [giveBack,List.contains_iff_mem.mpr ha,if_true,keep]
  exact ⟨m,True.intro⟩

theorem rejectAtomic (cfg : Config) (x : SystemState) (ctx : Context) (k : Key) (n : Nat) (ok : Bool)
    (reject : plan (currentContext x ctx) (cacheLimits cfg) x.index k n
      (x.engine.alive && x.engine.templates.contains k && ok) = none) :
    (insertCache cfg x ctx k n ok).index = x.index := by
  simp only [insertCache,reject,commit,replaceStore]
  split <;> rfl

theorem noRollback (cfg : Config) (x : SystemState) (ctx : Context) (k y : Key) (n : Nat)
    (ok : Bool) (reject : plan (currentContext (reclaim cfg x k) ctx) (cacheLimits cfg)
      (reclaim cfg x k).index y n
      ((reclaim cfg x k).engine.alive && (reclaim cfg x k).engine.templates.contains y && ok) = none) :
    (insertCache cfg (reclaim cfg x k) ctx y n ok).index = (reclaim cfg x k).index :=
  rejectAtomic _ _ _ _ _ _ reject
#print axioms staleTerminal
#print axioms cancelledFinish
#print axioms slotBusy
#print axioms superseded
#print axioms failedDisplay
#print axioms confirmed
#print axioms historyOnly
#print axioms deferred
#print axioms noGrowth
#print axioms invalidate
#print axioms protectedLease
#print axioms rejectAtomic
#print axioms noRollback
end Miruplex

namespace Miruplex

theorem deadStep (s : Engine) (e : Event) (h : s.alive = false) :
    (step s e).alive = false ∧ (step s e).history = s.history := by
  cases e <;> simp only [step,request,dispatch,terminal,publish,dispose,h,Bool.not_false,
    Bool.true_or,Bool.false_and,Bool.false_eq_true,if_true,if_false]
  all_goals repeat' first | exact ⟨h,rfl⟩ | exact ⟨rfl,rfl⟩ | split
  all_goals simp [cancel,dropPending,h] <;> split <;> simp [h]

theorem closedTrace (s : Engine) (es : List Event) :
    (trace (dispose s) es).history = s.history := by
  have aux (t : Engine) (a : t.alive = false) : (trace t es).history = t.history := by
    induction es generalizing t with
    | nil => rfl
    | cons e es ih =>
      obtain ⟨d,r⟩ := deadStep t e a
      exact (ih (step t e) d).trans r
  rw [aux (dispose s) rfl]
  unfold dispose dropPending
  split <;> rfl

theorem secondDisplay (s : Engine) (f : Frame) (h : s.pendingFrame = some f)
    (a : s.alive = true) (l : s.latest f.work = true) (id : Nat) (ok : Bool) :
    let t := publish s f.work.request true
    publish t id ok = t := by
  have clear : (publish s f.work.request true).pendingFrame = none := by
    simp [publish,h,a,l,swapFrame]
  dsimp only
  have idle (t : Engine) (e : t.pendingFrame = none) : publish t id ok = t := by simp [publish,e]
  exact idle _ clear

#print axioms deadStep
#print axioms closedTrace
#print axioms secondDisplay
end Miruplex
