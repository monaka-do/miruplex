import Std
namespace SessionBudget
def m : Nat := 1048576
def first (n : Nat) := 121*m + 3 * max m n
def fits (held ask : Nat) := held + ask ≤ 256*m
def reserve (held ask : Nat) := if held + ask ≤ 256*m then held + ask else held

theorem envelope (n : Nat) (lo : 0 < n) (hi : n ≤ 16*m) :
    124*m ≤ first n ∧ first n ≤ 169*m ∧
    first n - 3 * max m n - 15*m = 106*m ∧
    first n - 3 * max m n - 15*m + 49*m = 155*m := by
  unfold first m
  unfold m at hi
  omega

theorem cap (held ask : Nat) (h : held ≤ 256*m) :
    reserve held ask ≤ 256*m ∧
    (fits held ask → reserve held ask - held = ask) ∧
    (¬ fits held ask → reserve held ask = held) := by
  unfold reserve fits
  split <;> omega

theorem boundary : fits (106*m) (49*m) ∧ ¬ fits (2*106*m) (49*m) ∧
    fits 0 (first (16*m)) ∧ ¬ fits (106*m) (first (16*m)) := by unfold fits; decide

-- A surface is retained only after commit. A rejected request keeps its prior one.
theorem finish (base old : Nat) (h : old = 0 ∨ old = 34*m) :
    base + old + 49*m - (15*m + old) = base + 34*m ∧
    base + old + 49*m - 49*m = base + old ∧
    15*m + old ≤ 49*m := by
  unfold m at *
  omega

#print axioms envelope
#print axioms cap
#print axioms boundary
#print axioms finish
end SessionBudget

namespace SessionBudget
-- A proposed logical ticket, not an exported pointer. One live slot per worker.
abbrev Ticket := Nat × Nat
def release (slot : Option Ticket) (caller : Ticket) : Option Ticket :=
  if slot = some caller then none else slot

theorem releaseOnce (a : Ticket) :
    release (some a) a = none ∧ release (release (some a) a) a = none := by
  simp [release]

theorem stalePreserves (old current : Ticket) (different : old ≠ current) :
    release (some current) old = some current := by
  simp [release, Ne.symm different]

theorem collision (a : Ticket) : release (some a) a ≠ some a := by
  simp [release]

#print axioms releaseOnce
#print axioms stalePreserves
#print axioms collision
end SessionBudget
