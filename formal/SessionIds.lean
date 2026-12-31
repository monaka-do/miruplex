import Std
namespace SessionIds

-- Ghost history, newest first. (generation,0) denotes an open, never a page.
abbrev Key := Nat × Nat
def before (a b : Key) : Prop :=
  a.1 < b.1 ∨ (a.1 = b.1 ∧ a.2 < b.2)

def next (limit : Nat) (openDoc : Bool) (k : Key) : Option Key :=
  if openDoc then
    if k.1 < limit then some (k.1 + 1, 0) else none
  else if 0 < k.1 ∧ k.2 < limit then some (k.1, k.2 + 1) else none

theorem increasing {n o k j} (h : next n o k = some j) : before k j := by
  unfold next at h
  split at h <;> split at h <;> simp at h
  all_goals subst j; simp [before]

theorem exhausted (n : Nat) (k : Key) :
    (k.1 ≥ n → next n true k = none) ∧ (k.2 ≥ n → next n false k = none) := by
  simp [next]; omega

inductive Trace (n : Nat) : Key → List Key → Prop where
  | zero : Trace n (0,0) []
  | issue {k xs j o} : Trace n k xs → next n o k = some j → Trace n j (j :: xs)
  | keep {k xs} : Trace n k xs → Trace n k xs

theorem unique {n k xs} (h : Trace n k xs) :
    xs.Nodup ∧ k.1 ≤ n ∧ k.2 ≤ n ∧
    ∀ x ∈ xs, x = k ∨ before x k := by
  induction h with
  | zero => simp
  | keep _ ih => exact ih
  | @issue k xs j o _ step ih =>
    have lt := increasing step
    have prev : ∀ x ∈ xs, before x j := by
      intro x hx
      have a := ih.2.2.2 x hx
      rcases a with rfl | a
      · exact lt
      · unfold before at *; omega
    have fresh : j ∉ xs := by
      intro mem
      have e := prev j mem
      simp [before] at e
    have bounds : j.1 ≤ n ∧ j.2 ≤ n := by
      have g := ih.2.1
      unfold next at step
      split at step <;> split at step <;> simp at step
      all_goals subst j; simp; omega
    refine ⟨List.nodup_cons.mpr ⟨fresh, ih.1⟩, bounds.1, bounds.2, ?_⟩
    intro x hx
    rcases List.mem_cons.mp hx with eq | mem
    · exact Or.inl eq
    · exact Or.inr (prev x mem)

#print axioms increasing
#print axioms exhausted
#print axioms unique
end SessionIds
