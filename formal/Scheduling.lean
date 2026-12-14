import Engine
namespace Miruplex

private theorem selectFirst (rr : List Nat) (q : List Demand) (d w : Demand)
    (pick : (q.mergeSort (preferred rr)).head? = some d) (mem : w ∈ q) :
    preferred rr d w = true := by
  have tr : ∀ a b c, preferred rr a b → preferred rr b c → preferred rr a c := by
    simp only [preferred,decide_eq_true_eq]
    intros; omega
  have tot : ∀ a b, (preferred rr a b || preferred rr b a) = true := by
    simp only [preferred,Bool.or_eq_true,decide_eq_true_eq]
    intros; omega
  have sorted := List.sorted_mergeSort tr tot q
  obtain ⟨tail,e⟩ := List.head?_eq_some_iff.mp pick
  have h : w ∈ q.mergeSort (preferred rr) := List.mem_mergeSort.mpr mem
  rw [e] at sorted h
  rcases List.mem_cons.mp h with rfl | m
  · simp [preferred]
  · exact (List.pairwise_cons.mp sorted).1 w m

private theorem rotate (rr : List Nat) (x y : Nat) (mem : y ∈ rr) (ne : x ≠ y)
    (first : rr.idxOf x ≤ rr.idxOf y) :
    (rr.erase x ++ [x]).idxOf y < rr.idxOf y := by
  rw [List.idxOf_append,if_pos ((List.mem_erase_of_ne (Ne.symm ne)).mpr mem)]
  induction rr with
  | nil => contradiction
  | cons a rr ih =>
    by_cases ax : a = x
    · subst a; simp [List.idxOf_cons,beq_eq_false_iff_ne.mpr ne]
    by_cases ay : a = y
    · subst a; simp [List.idxOf_cons,beq_eq_false_iff_ne.mpr ax] at first
    simp [List.idxOf_cons,beq_eq_false_iff_ne.mpr ax,beq_eq_false_iff_ne.mpr ay] at first
    have t := ih (by simpa [Ne.symm ay] using mem) first
    simp [List.erase_cons,List.idxOf_cons,beq_eq_false_iff_ne.mpr ax,beq_eq_false_iff_ne.mpr ay,t]

-- The rank of a continuously runnable P0 strictly decreases at each
-- competing dispatch. New documents are appended behind existing ones.
theorem rrProgress (s : Engine) (d w : Demand)
    (pick : ((s.queue.filter (runnable s)).mergeSort (preferred s.rr)).head? = some d)
    (waiting : w ∈ s.queue) (ready : runnable s w)
    (prio : w.priority = .display) (member : w.key.doc ∈ s.rr) :
    d.priority = .display ∧ (d.key.doc = w.key.doc ∨
    (s.rr.erase d.key.doc ++ [d.key.doc]).idxOf w.key.doc < s.rr.idxOf w.key.doc) := by
  have h := selectFirst _ _ _ _ pick (List.mem_filter.mpr ⟨waiting,ready⟩)
  have p : d.priority = .display := by
    cases e : d.priority <;> simp [preferred,prio,e] at h ⊢
  refine ⟨p,?_⟩
  by_cases ne : d.key.doc = w.key.doc
  · exact Or.inl ne
  apply Or.inr; apply rotate _ _ _ member ne
  simpa [preferred,prio,p,tieRank] using h

theorem appendFair (rr extra : List Nat) (doc : Nat) (m : doc ∈ rr) :
    (rr ++ extra).idxOf doc = rr.idxOf doc := by simp [List.idxOf_append,m]

theorem priorityFirst (s : Engine) (d w : Demand)
    (pick : ((s.queue.filter (runnable s)).mergeSort (preferred s.rr)).head? = some d)
    (waiting : w ∈ s.queue) (ready : runnable s w) :
    d.priority.toCtorIdx ≤ w.priority.toCtorIdx := by
  have h := selectFirst _ _ _ _ pick (List.mem_filter.mpr ⟨waiting,ready⟩)
  simp only [preferred,decide_eq_true_eq] at h
  omega

#print axioms rrProgress
#print axioms appendFair
#print axioms priorityFirst
end Miruplex

namespace Miruplex
-- A normalized demand supplied to mergeDemand has its own request ID.
theorem requeueCancelled (s : Engine) (j : Running) (d : Demand)
    (run : s.running = some j) (stop : j.cancelling = true)
    (live : s.permanent.contains d.key = false)
    (waiting : s.queue.any (fun x => x.key == d.key && x.priority.toCtorIdx ≤ d.priority.toCtorIdx) = false) :
    (mergeDemand s d).queue = s.queue.filter (·.key != d.key) ++ [d] ∧
    (mergeDemand s d).running = some j := by
  simp only [mergeDemand,run,stop,Bool.not_true,Bool.false_and,Bool.false_eq_true,if_false]
  split <;> simp only [waitFor,live,waiting,Bool.false_eq_true,if_false]
  · cases j; simp_all
  · exact ⟨True.intro,run⟩

theorem permanentSuppressed (s : Engine) (d : Demand)
    (permanent : s.permanent.contains d.key = true) (auto : (d.priority != .display) = true) :
    request s d = s := by simp only [request,permanent,auto,Bool.and_self,Bool.or_true,if_true]

#print axioms requeueCancelled
#print axioms permanentSuppressed
end Miruplex
