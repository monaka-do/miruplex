import Std

namespace ImagePool

structure Cap where
  total : Nat
  limit : Nat
  base : Nat

def safe (c : Cap) (u : Nat) : Prop := u ≤ c.limit ∧ c.base + u ≤ c.total

def acquire (c : Cap) (u n : Nat) : Nat × Bool :=
  if 0 < n ∧ u + n ≤ c.limit ∧ c.base + (u + n) ≤ c.total then
    (u + n, true)
  else (u, false)

-- n is the amount looked up for a live token, or zero for a stale token.
def release (u n : Nat) : Nat × Bool :=
  if 0 < n ∧ n ≤ u then (u - n, true) else (u, false)

variable (c : Cap) (u n : Nat)

theorem initial (h : c.base ≤ c.total) : safe c 0 := by
  simp [safe, h]
#print axioms initial

theorem bounded (h : safe c u) : safe c (acquire c u n).1 := by
  unfold acquire
  split <;> simp_all [safe]
#print axioms bounded

theorem exactCost (h : 0 < n) (b : safe c (u + n)) :
    acquire c u n = (u + n, true) := by
  exact if_pos ⟨h, b⟩
#print axioms exactCost

theorem refused (b : ¬safe c (u + n)) : acquire c u n = (u, false) := by
  exact if_neg (fun h => b h.2)
#print axioms refused

theorem released (h : safe c u) : safe c (release u n).1 := by
  unfold release
  split
  · exact ⟨Nat.le_trans (Nat.sub_le u n) h.1,
           Nat.le_trans (Nat.add_le_add_left (Nat.sub_le u n) c.base) h.2⟩
  · exact h
#print axioms released

theorem remaining (h : 0 < n) :
    release (u + n) n = (u, true) ∧ release u 0 = (u, false) := by
  simp [release, h, Nat.le_add_left]
#print axioms remaining

end ImagePool

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let [total,limit,base,u,op,n] := (line.trim.splitOn " ").map String.toNat!
      | throw (IO.userError "invalid trace")
    let result := if op == 0 then ImagePool.acquire ⟨total,limit,base⟩ u n
                  else ImagePool.release u n
    IO.println s!"S {result.1} {result.2.toNat}"
