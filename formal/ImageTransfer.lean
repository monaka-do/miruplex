import Std

namespace ImageTransfer

structure Budget where
  held : Nat
  closed : Bool
  deriving DecidableEq

def finish : Budget := ⟨0, true⟩

-- One screen transaction. Zero denotes close. Overrun aborts the entire transfer.
def step (cap : Nat) (s : Budget) (amount : Nat) : Budget :=
  if s.closed || amount == 0 || decide (cap < s.held + amount) then finish
  else ⟨s.held + amount, false⟩

variable (cap n : Nat) (s : Budget)

theorem bounded : (step cap s n).held ≤ cap := by
  unfold step
  split <;> simp_all [finish] <;> omega
#print axioms bounded

theorem accepted (h : (step cap s n).closed = false) :
    s.closed = false ∧ 0 < n ∧ (step cap s n).held = s.held + n ∧ s.held + n ≤ cap := by
  unfold step at *
  split <;> simp_all [finish] <;> omega
#print axioms accepted

theorem overrun (h : cap < s.held + n) : step cap s n = finish := by
  simp [step, h]
#print axioms overrun

theorem released : step cap s 0 = finish ∧ step cap finish n = finish := by
  simp [step, finish]
#print axioms released

end ImageTransfer

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let [c,h,z,n] := line.trim.splitOn " " | throw (IO.userError "invalid trace")
    let s := ImageTransfer.step c.toNat! ⟨h.toNat!,z == "1"⟩ n.toNat!
    IO.println s!"S {s.held} {s.closed.toNat}"
