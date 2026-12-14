import Engine
namespace Miruplex

structure Valid (s : Engine) : Prop where
  budget : s.total ≤ s.heap.limit
  used : s.heap.used ≤ s.heap.capacity
  capacity : s.heap.capacity ≤ s.heap.maxCapacity
  docs : (s.shown.map (·.work.key.doc)).Nodup
  refs : List.Perm ((s.shown ++ s.pendingFrame.toList).map Frame.lease) s.pool.refs
  dead : s.alive = false → s.shown = [] ∧ s.pendingFrame = none ∧ s.requests = []
  held : ∀ j, s.running = some j → j.work.peak ≤ j.held

variable {s : Engine}

theorem initial (limit : Nat) : Valid {heap := {limit := limit}} := by
  constructor <;> simp [Engine.total, Engine.reserved, Heap.total]

private theorem removeOne (p : Pool) (l : Lease) (rest : List Lease)
    (h : (l :: rest).Perm p.refs) : rest.Perm (giveBack p l).refs := by
  have mem := h.mem_iff.mp (List.mem_cons_self ..)
  have e := h.erase l
  rw [List.erase_cons_head] at e
  simpa [giveBack,mem] using e

private theorem removeMany (xs : List Frame) (p : Pool) (rest : List Lease)
    (h : (xs.map Frame.lease ++ rest).Perm p.refs) :
    rest.Perm (xs.foldl (fun q f => giveBack q f.lease) p).refs := by
  induction xs generalizing p with
  | nil => exact h
  | cons f xs ih => exact ih _ (removeOne p f.lease _ h)

private theorem headRef (v : Valid s) {f} (eq : s.pendingFrame = some f) :
    (f.lease :: s.shown.map Frame.lease).Perm s.pool.refs := by
  have h := v.refs
  rw [eq,List.map_append] at h
  exact (List.perm_append_comm (l₁ := [f.lease])).trans h

private theorem dropOK (v : Valid s) : Valid (dropPending s) := by
  unfold dropPending
  split
  · exact v
  next f eq =>
    refine ⟨?_,v.used,v.capacity,v.docs,?_,?_,v.held⟩
    · have h := v.budget
      simp [Engine.total,Engine.reserved,eq] at h ⊢
      omega
    · simpa using removeOne s.pool f.lease _ (headRef v eq)
    · intro h; exact ⟨(v.dead h).1,rfl,(v.dead h).2.2⟩

private theorem partition (p : Frame → Bool) (xs : List Frame) :
    (xs.filter p ++ xs.filter (fun x => !p x)).Perm xs := by
  induction xs with
  | nil => simp
  | cons a xs ih =>
    cases e : p a
    · simp only [List.filter_cons,e,Bool.not_false,if_true,Bool.false_eq_true,if_false]
      exact (List.perm_cons_append_cons a (List.Perm.refl _)).symm.trans (ih.cons a)
    · simpa [List.filter_cons,e] using ih.cons a

private theorem less (p : Frame → Bool) (xs : List Frame) :
    ((xs.filter p).map (·.work.peak)).sum ≤ (xs.map (·.work.peak)).sum := by
  induction xs with
  | nil => simp
  | cons a xs ih => cases e : p a <;> simp [e] <;> omega

private theorem swapOK (v : Valid s) {f} (eq : s.pendingFrame = some f)
    (alive : s.alive = true) : Valid (swapFrame s f) := by
  let old := fun (x : Frame) => x.work.key.doc == f.work.key.doc
  let keep := fun x => !old x
  refine ⟨?_,v.used,v.capacity,?_,?_,?_,v.held⟩
  · have h := v.budget
    have l := less keep s.shown
    change s.heap.total + s.reserved + 0 + ((f :: s.shown.filter keep).map (·.work.peak)).sum ≤ _
    simp [Engine.total,eq] at h ⊢
    change _ ≤ s.heap.limit
    omega
  · apply List.nodup_cons.mpr
    refine ⟨?_,(List.filter_sublist.map _).nodup v.docs⟩
    simp
  · have h := ((partition old s.shown).map Frame.lease).cons f.lease
    rw [List.map_append] at h
    have r := (List.perm_cons_append_cons f.lease (List.Perm.refl _)).symm.trans
      (h.trans (headRef v eq))
    simpa [swapFrame,old] using removeMany (s.shown.filter old) s.pool _ r
  · simp [swapFrame,alive]

private theorem prepareOK (v : Valid s) (d : Demand) (a : s.alive = true)
    (e : s.pendingFrame = none) (b : s.total + d.peak ≤ s.heap.limit) :
    Valid (prepare s d) := by
  refine ⟨?_,v.used,v.capacity,v.docs,?_,?_,v.held⟩
  · simp [prepare,Engine.total,Engine.reserved,e] at b ⊢; omega
  · have r := v.refs
    simp [e] at r
    simp only [prepare,acquire,List.map_append,Option.toList_some,List.map_cons,List.map_nil]
    exact List.perm_append_comm.trans (r.cons _)
  · simp [prepare,a]

private theorem cancelOK (v : Valid s) : Valid (cancel s) := by
  refine ⟨?_,v.used,v.capacity,v.docs,v.refs,v.dead,?_⟩
  · simpa only [Engine.total,cancelHolds] using v.budget
  · intro j eq
    cases hx : s.running with
    | none => simp [cancel,hx] at eq
    | some x => simp [cancel,hx] at eq; subst j; exact v.held x hx

private theorem disposeOK (v : Valid s) : Valid (dispose s) := by
  have t := dropOK (cancelOK v)
  let u := dropPending (cancel s)
  have eq : u.pendingFrame = none := by unfold u dropPending; split <;> simp_all
  have r := t.refs
  change ((u.shown ++ u.pendingFrame.toList).map Frame.lease).Perm u.pool.refs at r
  rw [eq] at r
  refine ⟨?_,t.used,t.capacity,by simp [dispose],?_,by simp [dispose],t.held⟩
  · have h := t.budget
    change u.heap.total + u.reserved + 0 + 0 ≤ u.heap.limit
    change u.total ≤ u.heap.limit at h
    unfold Engine.total at h; omega
  · exact removeMany u.shown u.pool [] (by simpa using r)

private theorem waitOK (v : Valid s) (d : Demand) (a : s.alive = true) :
    Valid (waitFor s d) := by
  unfold waitFor
  split
  · exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,by simp [a],v.held⟩
  split
  · exact v
  · exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,v.dead,v.held⟩

private theorem replaceOK (v : Valid s) {j : Running} (e : s.running = some j)
    (d : Demand) (c : Bool) (b : d.peak ≤ j.held) :
    Valid {s with running := some {j with work := d, cancelling := c}} := by
  refine ⟨?_,v.used,v.capacity,v.docs,v.refs,v.dead,?_⟩
  · simpa [Engine.total,Engine.reserved,e] using v.budget
  · simp [b]

private theorem mergeOK (v : Valid s) (d : Demand) (a : s.alive = true) :
    Valid (mergeDemand s d) := by
  unfold mergeDemand
  split
  · exact waitOK v d a
  next j eq =>
    split
    next h =>
      split
      · exact replaceOK v eq d j.cancelling (by simp at h; exact h.2)
      · exact v
    split
    · exact waitOK (replaceOK v eq j.work true (v.held j eq)) d a
    · exact waitOK v d a

private theorem requestOK (v : Valid s) (d : Demand) : Valid (request s d) := by
  unfold request
  split
  · exact v
  next h =>
    have a : s.alive = true := by simp at h; exact h.1
    dsimp only
    split
    · have w := dropOK v
      have b : (dropPending s).alive = true := by unfold dropPending; split <;> exact a
      refine mergeOK ?_ _ (by exact b)
      exact ⟨w.budget,w.used,w.capacity,w.docs,w.refs,by simp [b],w.held⟩
    · refine mergeOK ?_ _ (by exact a)
      exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,by simp [a],v.held⟩

private theorem dispatchOK (v : Valid s) : Valid (dispatch s) := by
  unfold dispatch
  split
  · exact v
  next h =>
    split
    · exact v
    next d eq =>
      have m := List.mem_mergeSort.mp (List.mem_of_mem_head? (Option.mem_def.mpr eq))
      have b := (List.mem_filter.mp m).2
      simp [runnable] at b
      have cost := b.1
      refine ⟨?_,v.used,v.capacity,v.docs,v.refs,v.dead,by simp⟩
      simp [Engine.total,Engine.reserved] at cost ⊢
      omega

private theorem releaseOK (v : Valid s) : Valid {s with running := none} := by
  refine ⟨?_,v.used,v.capacity,v.docs,v.refs,v.dead,by simp⟩
  have h := v.budget
  simp [Engine.total,Engine.reserved] at h ⊢; omega

private theorem terminalOK (v : Valid s) (e t : Nat) (ok perm : Bool) :
    Valid (terminal s e t ok perm) := by
  unfold terminal
  split
  · exact v
  next j eq =>
    split
    · exact v
    dsimp only
    have w := releaseOK v
    split
    · exact w
    next h =>
      have a : s.alive = true := by simp at h; exact h.1.1
      split
      · exact ⟨w.budget,v.used,v.capacity,v.docs,v.refs,by simp [a],w.held⟩
      split
      · exact ⟨w.budget,v.used,v.capacity,v.docs,v.refs,v.dead,w.held⟩
      split
      · exact ⟨w.budget,v.used,v.capacity,v.docs,v.refs,v.dead,w.held⟩
      next free =>
        apply prepareOK
        · exact ⟨w.budget,v.used,v.capacity,v.docs,v.refs,v.dead,w.held⟩
        · exact a
        · simpa using free
        · have b := v.budget
          have bound := v.held j eq
          simp [Engine.total,Engine.reserved,eq] at b ⊢; omega

private theorem publishOK (v : Valid s) (id : Nat) (ok : Bool) :
    Valid (publish s id ok) := by
  unfold publish
  split
  · exact v
  next f eq =>
    dsimp only
    split
    · exact v
    split
    · exact dropOK v
    next h =>
      have a : s.alive = true := by simp at h; exact h.1
      split
      · apply dropOK
        exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,by simp [a],v.held⟩
      · apply swapOK
        · exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,by simp [a],v.held⟩
        · exact eq
        · exact a

theorem stepValid (v : Valid s) (event : Event) : Valid (step s event) := by
  cases event with
  | submit d => exact requestOK v d
  | start => exact dispatchOK v
  | done e t ok p => exact terminalOK v e t ok p
  | display i ok => exact publishOK v i ok
  | close => exact disposeOK v
  | evict k => exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,v.dead,v.held⟩
  | stop =>
    simp only [step]
    split
    · exact v
    have w := cancelOK v
    refine ⟨w.budget,w.used,w.capacity,w.docs,w.refs,?_,w.held⟩
    intro a
    obtain ⟨h,i,j⟩ := v.dead a
    exact ⟨h,i,by simp [j]⟩
  | lost =>
    have w := cancelOK (dropOK v)
    refine ⟨w.budget,w.used,w.capacity,w.docs,w.refs,?_,w.held⟩
    intro a
    exact ⟨(w.dead a).1,(w.dead a).2.1,rfl⟩
  | unavailable id =>
    simp only [step]
    split
    · exact v
    refine ⟨v.budget,v.used,v.capacity,v.docs,v.refs,?_,v.held⟩
    intro a
    obtain ⟨h,i,j⟩ := v.dead a
    exact ⟨h,i,by simp [j]⟩
  | hit id =>
    simp only [step]
    split
    · exact v
    split
    next h =>
      simp at h
      apply prepareOK
      · exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,v.dead,v.held⟩
      · exact h.1.1.1
      · exact h.1.2
      · exact h.2
    · exact v

theorem traceValid (v : Valid s) (events : List Event) : Valid (trace s events) := by
  induction events generalizing s with
  | nil => exact v
  | cons e es ih => exact ih (stepValid v e)

theorem traceSafe (limit : Nat) (events : List Event) :
    (trace {heap := {limit := limit}} events).Safe := by
  have v := traceValid (initial limit) events
  exact ⟨v.budget,v.used,v.capacity,v.docs,v.refs,v.dead⟩

#print axioms initial
#print axioms stepValid
#print axioms traceValid
#print axioms traceSafe
end Miruplex
