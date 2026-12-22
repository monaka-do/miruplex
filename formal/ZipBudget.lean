import Std

namespace ZipBudget

structure Ledger where
  cap : Nat
  used : Nat
  closed : Bool
  deriving DecidableEq

def valid (s : Ledger) : Prop := s.used ≤ s.cap ∧ s.cap < 2^64

def charge (s : Ledger) (base name rate size : Nat) : Bool × Ledger :=
  let n := s.used + (base + name * rate + size)
  if !s.closed && decide (n ≤ s.cap) then
    (true, {s with used := n})
  else (false, s)

def close (s : Ledger) : Bool × Ledger := (!s.closed, {s with closed := true})

variable (s : Ledger) (b n r z : Nat)

theorem preservation (h : valid s) : valid (charge s b n r z).2 ∧
    (charge s b n r z).2.cap = s.cap ∧
    (charge s b n r z).2.used + (s.cap - (charge s b n r z).2.used) = s.cap := by
  unfold valid at *
  simp [charge]
  split <;> simp_all <;> omega
#print axioms preservation

theorem exact_success (h : valid s) (ok : (charge s b n r z).1 = true) :
    s.closed = false ∧ (charge s b n r z).2.used = s.used + (b + n*r + z) ∧
    n*r < 2^64 ∧ b + n*r < 2^64 ∧ s.used + (b + n*r + z) < 2^64 := by
  simp [charge] at *
  split at ok <;> simp_all
  unfold valid at h
  omega
#print axioms exact_success

theorem atomic_reject (h : (charge s b n r z).1 = false) :
    (charge s b n r z).2 = s := by
  simp [charge] at *
  split <;> simp_all
#print axioms atomic_reject

theorem progress (pos : b > 0) (ok : (charge s b n r z).1 = true) :
    s.cap - (charge s b n r z).2.used < s.cap - s.used := by
  simp [charge] at *
  split at ok <;> simp_all
  omega
#print axioms progress

theorem terminal (h : valid s) : valid (close s).2 ∧
    close (close s).2 = (false, (close s).2) ∧
    charge (close s).2 b n r z = (false, (close s).2) := by
  simp [valid, close, charge] at *
  exact h
#print axioms terminal
end ZipBudget

-- Execute exactly the definitions audited above. No machine word arithmetic.
def main : IO Unit := do
  let input ← IO.getStdin
  let mut s : ZipBudget.Ledger := ⟨0, 0, true⟩
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let fields := line.trim.splitOn " "
    if let ["new", c] := fields then
      s := ⟨c.toNat!, 0, false⟩
      continue
    let (ok, next) ← match fields with
      | ["close"] => pure (ZipBudget.close s)
      | [b,n,r,z] => pure (ZipBudget.charge s b.toNat! n.toNat! r.toNat! z.toNat!)
      | _ => throw (IO.userError "invalid trace")
    s := next
    IO.println s!"Z {ok.toNat} {s.used} {s.closed.toNat}"
