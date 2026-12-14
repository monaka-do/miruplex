import Std
namespace Miruplex

-- Append-only ghost table. AllocationId = index. A returned token is
-- never reissued, even if the same viewer acquires the same body again.
structure Body where
  bytes : Nat
  serial : Nat := 1
  owners : List Nat := [1]
  deriving DecidableEq
abbrev Bodies := List Body

def Body.cost (b : Body) := if b.owners.isEmpty then 0 else b.bytes
def external (bs : Bodies) := (bs.map Body.cost).sum

def share (b : Body) :=
  if b.owners.isEmpty then b
  else {b with serial := b.serial+1, owners := (b.serial+1) :: b.owners}
def release (t : Nat) (b : Body) := {b with owners := b.owners.erase t}

theorem sharedOnce (b : Body) : (share b).cost = b.cost := by
  unfold share
  split
  · rfl
  next h => simp [Body.cost,h]

theorem stillOwned (b : Body) (t u : Nat) (h : u ∈ b.owners) (ne : u ≠ t) :
    (release t b).cost = b.bytes := by
  have m := (List.mem_erase_of_ne ne).mpr h
  simp [release,Body.cost,List.ne_nil_of_mem m]

theorem copied (bs : Bodies) (n : Nat) :
    external (bs ++ [{bytes := n}]) = external bs + n := by
  induction bs with
  | nil => simp [external,Body.cost]
  | cons b bs ih => simp [external] at ih ⊢; omega

theorem aliasCharge (bs : Bodies) (i : Nat) :
    external (bs.modify i share) = external bs := by
  induction bs generalizing i with
  | nil => simp
  | cons x xs ih =>
    cases i <;> simp [List.modify,external,sharedOnce] at ih ⊢
    all_goals simp [ih]

#print axioms sharedOnce
#print axioms stillOwned
#print axioms copied
#print axioms aliasCharge
end Miruplex
