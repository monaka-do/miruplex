import Cache
namespace Miruplex
local instance : Std.Irrefl (fun a b : Nat => a < b) := ⟨by intros; omega⟩
local instance : Std.Asymm (fun a b : Nat => a < b) := ⟨by intros; omega⟩
local instance : Std.Antisymm (fun a b : Nat => ¬a < b) := ⟨by intros; omega⟩
local instance : Std.Total (fun a b : Nat => ¬a < b) := ⟨by intros; omega⟩
local instance : Trans (fun a b : Nat => ¬a < b) (fun a b : Nat => ¬a < b) (fun a b : Nat => ¬a < b) := ⟨by intros; omega⟩

theorem evictionOrder (c : Context) (xs : Index) (a : Entry) :
    (victims c xs a).Pairwise (fun x y => orderKey c x ≤ orderKey c y) := by
  have tr : ∀ x y z, ordered c x y = true → ordered c y z = true → ordered c x z = true := by
    simp only [ordered,decide_eq_true_eq]
    exact fun _ _ _ => List.le_trans
  have tot : ∀ x y, (ordered c x y || ordered c y x) = true := by
    simp only [ordered,Bool.or_eq_true,decide_eq_true_eq]
    exact fun _ _ => List.le_total _ _
  simpa only [ordered,decide_eq_true_eq,victims] using
    List.sorted_mergeSort tr tot (xs.filter (fun e => earlier c e a))

private theorem shortest (p : Nat → Bool) (n m : Nat)
    (h : (List.range m).find? p = some n) :
    n < m ∧ p n = true ∧ ∀ i < n, p i = false := by
  have hn := List.mem_range.mp (List.mem_of_find?_eq_some h)
  obtain ⟨pn,l,r,eq,bad⟩ := List.find?_eq_some_iff_append.mp h
  refine ⟨hn,pn,?_⟩
  have len := congrArg List.length eq
  simp at len
  have ix : l.length < (List.range m).length := by simp; omega
  have he := List.getElem_range ix
  simp only [eq] at he
  rw [List.getElem_append_right (Nat.le_refl _)] at he
  simp at he
  have t := congrArg (List.take l.length) eq
  rw [List.take_range,List.take_left,Nat.min_eq_left (by omega)] at t
  intro i hi
  have hm : i ∈ l := by rw [← t]; simp; omega
  simpa using bad i hm

theorem admission (c b xs k bytes valid out)
    (u : (xs.map Entry.key).Nodup)
    (h : plan c b xs k bytes valid = some out) :
    let a := tentative xs k bytes
    let vs := victims c xs a
    valid = true ∧ within b out ∧ (out.map Entry.key).Nodup ∧
    ∃ n ≤ vs.length, out = a :: remaining xs vs n ∧ b.fits (vs.take n) a ∧
      (∀ i < n, within b (a :: remaining xs vs i) = false) ∧
      (∀ x ∈ xs, x ∉ out → earlier c x a = true) := by
  unfold plan at h
  split at h
  next good =>
    simp at good
    dsimp only at h
    split at h
    · contradiction
    next n eq =>
      split at h
      next fits =>
        injection h with ho
        subst out
        obtain ⟨bound,ok,small⟩ := shortest _ _ _ eq
        refine ⟨good.1.1.1,ok,List.nodup_cons.mpr ⟨?_,(List.filter_sublist.map _).nodup u⟩,
          n,by omega,rfl,fits,small,?_⟩
        · intro hx
          obtain ⟨x,mem,hx⟩ := List.mem_map.mp hx
          exact good.2 x (List.mem_filter.mp mem).1 hx
        · intro x hx gone
          have m : x ∈ (victims c xs (tentative xs k bytes)).take n := by
            apply Classical.byContradiction; intro absent
            apply gone
            exact List.mem_cons_of_mem _ (List.mem_filter.mpr ⟨hx,by simp [absent]⟩)
          exact (List.mem_filter.mp (List.mem_mergeSort.mp ((List.take_sublist n _).subset m))).2
      · contradiction
  · contradiction

theorem cacheSafe (c b xs k bytes valid)
    (u : (xs.map Entry.key).Nodup) (w : within b xs) :
    let out := commit xs (plan c b xs k bytes valid)
    within b out ∧ (out.map Entry.key).Nodup := by
  cases h : plan c b xs k bytes valid with
  | none => exact ⟨w,u⟩
  | some ys =>
    have a := admission _ _ _ _ _ _ _ u h
    exact ⟨a.2.1,a.2.2.1⟩

theorem noRetry (p : PlanState) (k : Key) :
    (enqueue (enqueue p k false).2 k false).1 = false ∧ (enqueue p k true).1 = true := by
  simp [enqueue]; split <;> simp_all

#print axioms evictionOrder
#print axioms admission
#print axioms cacheSafe
#print axioms noRetry
end Miruplex
