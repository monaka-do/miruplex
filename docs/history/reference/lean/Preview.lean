import Std

namespace Preview

-- One engine slot. A key abstracts document instance, slide and rendering inputs.
-- One viewer. A ticket is unique across starts. stop is a terminal acknowledgement.
structure Job where
  key : Nat
  ticket : Nat
  cancelling : Bool
  deriving DecidableEq, Repr

structure State where
  dead : Bool := false
  wanted : Option Nat := none
  slot : Option Job := none
  serial : Nat := 0
  shown : Option Nat := none
  deriving Repr, DecidableEq

def cancelSlot (s : State) : State :=
  {s with slot := s.slot.map fun j => {j with cancelling := true}}

def request (s : State) (k : Nat) : State :=
  if s.dead then s else {s with wanted := some k}

def start (s : State) : State :=
  match s.dead, s.slot, s.wanted with
  | false, none, some k =>
    {s with serial := s.serial + 1, slot := some ⟨k, s.serial + 1, false⟩}
  | _, _, _ => s

def dispose (s : State) : State :=
  {cancelSlot s with dead := true, wanted := none, shown := none}

def stop (s : State) (t : Nat) : State :=
  if (s.slot.map Job.ticket) = some t then {s with slot := none} else s

-- Input is an already validated complete result. Success is also terminal.
def finish (s : State) (k t : Nat) : State :=
  if s.dead = false ∧ s.slot = some ⟨k,t,false⟩ ∧ s.wanted = some k then
    {s with shown := some k, wanted := none, slot := none}
  else stop s t

theorem stale (s : State) (k t : Nat)
    (h : s.slot.map Job.ticket ≠ some t) : finish s k t = s := by
  unfold finish
  split
  · next e => exact False.elim (h (by rw [e.2.1]; rfl))
  · simp [stop, h]

theorem cancelled (s : State) (k t : Nat) :
    (finish (cancelSlot s) k t).shown = s.shown := by
  cases h : s.slot <;> simp [finish, cancelSlot, h, stop] <;> split <;> rfl

theorem disposed (s : State) (k t : Nat) :
    (finish (dispose s) k t).shown = none ∧ start (dispose s) = dispose s := by
  simp [finish, dispose, start, stop]
  split <;> rfl

theorem pending (s : State) (k t : Nat) (h : s.dead = false) :
    (stop (request (cancelSlot s) k) t).wanted = some k := by
  simp [stop, request, cancelSlot, h]
  split <;> rfl

def aba := request (cancelSlot (request (start (request {} 1)) 2)) 1
example : (finish aba 1 1).shown = none := by decide
example : (start (finish aba 1 1)).slot = some ⟨1,2,false⟩ := by decide
example : (finish (start (finish aba 1 1)) 1 1).shown = none := by decide
example : (finish (start (finish aba 1 1)) 1 2).shown = some 1 := by decide

-- Aggregate logical bytes. Held includes displayed bytes. Cache is disjoint.
structure Ledger where
  held : Nat := 0
  cache : Nat := 0
  reserved : Nat := 0
  deriving Repr, DecidableEq

def total (s : Ledger) := s.held + s.cache + s.reserved
inductive Op where
  | reserve (n : Nat)
  | commit (toHeld toCache : Nat)
  | abort
  | evict (n : Nat)
  | detach (n : Nat)

def step (b : Nat) (s : Ledger) : Op → Ledger
  | .reserve n => if total s + n ≤ b then {s with reserved := s.reserved + n} else s
  | .commit x y => if x + y ≤ s.reserved then
      ⟨s.held + x, s.cache + y, 0⟩ else s
  | .abort => {s with reserved := 0}
  | .evict n => {s with cache := s.cache - n}
  | .detach n => {s with held := s.held - n}

theorem evict_keeps_held (b : Nat) (s : Ledger) (n : Nat) :
    (step b s (.evict n)).held = s.held := rfl

theorem preserves (b : Nat) (s : Ledger) (op : Op) (h : total s ≤ b) :
    total (step b s op) ≤ b := by
  cases op <;> simp only [step, total] at * <;> try split
  all_goals try dsimp only
  all_goals omega

theorem trace (b : Nat) (xs : List Op) (s : Ledger) (h : total s ≤ b) :
    total (xs.foldl (step b) s) ≤ b := by
  induction xs generalizing s with
  | nil => exact h
  | cons a xs ih => exact ih _ (preserves b s a h)

theorem from_empty (b : Nat) (xs : List Op) :
    total (xs.foldl (step b) {}) ≤ b := trace b xs {} (Nat.zero_le b)

#print axioms from_empty
#print axioms cancelled
#print axioms stale
#print axioms disposed
#print axioms pending
end Preview

namespace Preview

-- Experimental admission rule. Replacing speculative entries is allowed.
structure Pool where
  viewed : Nat
  speculative : Nat

def admit (cap : Nat) (p : Pool) (n : Nat) : Pool :=
  if p.viewed + p.speculative + n ≤ cap then ⟨p.viewed, p.speculative + n⟩
  else if p.viewed + n ≤ cap then ⟨p.viewed, n⟩ else p

theorem prefetch_safe (cap n : Nat) (p : Pool) (h : p.viewed + p.speculative ≤ cap) :
    (admit cap p n).viewed = p.viewed ∧
    (admit cap p n).viewed + (admit cap p n).speculative ≤ cap := by
  unfold admit
  split
  · exact ⟨rfl, by dsimp only; omega⟩
  · split
    · exact ⟨rfl, by dsimp only; omega⟩
    · exact ⟨rfl, h⟩

-- One URL incarnation. Unique lease tokens must be issued externally.
structure URL where
  leases : List Nat
  released : Bool

def dropLease (u : URL) (i : Nat) : URL :=
  let rest := u.leases.filter (· != i)
  ⟨rest, u.released || rest.isEmpty⟩

theorem shared (u : URL) (i j : Nat) (live : u.released = false)
    (held : j ∈ u.leases) (other : j ≠ i) :
    (dropLease u i).released = false := by
  have h : j ∈ (u.leases.filter (· != i)) := by simp [held, other]
  have hn : (u.leases.filter (· != i)) ≠ [] := by
    intro e
    rw [e] at h
    contradiction
  simp [dropLease, live, hn]

theorem busy (s : State) (j : Job) (h : s.slot = some j) :
    start s = s := by simp [start, h]

#print axioms shared
#print axioms prefetch_safe
#print axioms busy
#print axioms evict_keeps_held
end Preview
