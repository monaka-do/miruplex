import Std

namespace ImageBudget

structure Cost where
  sent : Nat
  live : Nat
  pixels : Nat
  deriving DecidableEq

structure State extends Cost where
  closed : Bool
  deriving DecidableEq

def within (c v : Cost) : Prop :=
  v.sent ≤ c.sent ∧ v.live ≤ c.live ∧ v.pixels ≤ c.pixels

instance (c v : Cost) : Decidable (within c v) := by
  unfold within
  infer_instance

def valid (c : Cost) (s : State) : Prop :=
  within c s.toCost ∧ (s.closed = true → s.sent = 0 ∧ s.live = 0)

def finish (s : State) : State := ⟨⟨0, 0, s.pixels⟩, true⟩
def total (s : State) (d : Cost) : Cost :=
  ⟨s.sent + d.sent, s.live + d.live, s.pixels + d.pixels⟩

-- op = 0 reserves, 1 ends one placement, 2 ends the screen, 3 terminates.
def step (c : Cost) (s : State) (op : Nat) (d : Cost) : State :=
  if s.closed then finish s
  else if op = 0 then
    if within c (total s d) then ⟨total s d, false⟩ else finish s
  else if op = 1 then ⟨⟨s.sent, 0, s.pixels⟩, false⟩
  else if op = 2 then ⟨⟨0, 0, s.pixels⟩, false⟩
  else finish s

variable (c : Cost) (s : State) (op : Nat) (d : Cost)

theorem initial : valid c ⟨⟨0, 0, 0⟩, false⟩ := by
  simp [valid, within]
#print axioms initial

theorem invariant (h : valid c s) : valid c (step c s op d) := by
  unfold step
  repeat' split
  all_goals simp_all [valid, within, finish]
#print axioms invariant

theorem reserved (h : s.closed = false) (b : within c (total s d)) :
    step c s 0 d = ⟨⟨s.sent + d.sent, s.live + d.live, s.pixels + d.pixels⟩, false⟩ := by
  simp [step, h, b]
  <;> rfl
#print axioms reserved

theorem overrun (h : ¬within c (total s d)) :
    step c s 0 d = ⟨⟨0, 0, s.pixels⟩, true⟩ := by
  simp [step, h, finish]
#print axioms overrun

theorem release (h : s.closed = false) :
    step c s 1 d = ⟨⟨s.sent, 0, s.pixels⟩, false⟩ ∧
    step c s 2 d = ⟨⟨0, 0, s.pixels⟩, false⟩ := by
  simp [step, h]
#print axioms release

theorem terminated :
    step c s 3 d = finish s ∧ step c (finish s) op d = finish s := by
  simp [step, finish]
#print axioms terminated

theorem cumulative : s.pixels ≤ (step c s op d).pixels := by
  unfold step
  repeat' split
  all_goals simp [finish, total]
#print axioms cumulative

-- A placement reserves the retained bytes plus its scratch. Once accepted
-- the synchronous retirement and re-reservation cannot exceed any cap.
theorem retained (t keep scratch pixels : Nat) (h : s.closed = false)
    (b : within c (total s ⟨t, keep + scratch, pixels⟩)) :
    let charged := step c s 0 ⟨t, keep + scratch, pixels⟩
    step c (step c charged 1 ⟨0,0,0⟩) 0 ⟨0,s.live + keep,0⟩ =
      ⟨⟨s.sent + t, s.live + keep, s.pixels + pixels⟩, false⟩ := by
  rw [reserved _ _ _ h b]
  simp [step, within, total] at *
  intro hbad
  rw [← Nat.add_assoc] at b
  have bound := Nat.le_trans (Nat.le_add_right _ scratch) b.2.1
  exact (Nat.not_lt.mpr b.2.2 (hbad b.1 bound)).elim
#print axioms retained

end ImageBudget

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let [ct,cl,cp,t,l,p,z,op,dt,dl,dp] := (line.trim.splitOn " ").map String.toNat!
      | throw (IO.userError "invalid trace")
    let s := ImageBudget.step ⟨ct,cl,cp⟩ ⟨⟨t,l,p⟩, z == 1⟩ op ⟨dt,dl,dp⟩
    IO.println s!"S {s.sent} {s.live} {s.pixels} {s.closed.toNat}"
