import Std
namespace Miruplex

-- The caller chooses the candidate domain and its geometry.
def nearbyBy {α : Type} [DecidableEq α] (candidates : List α)
    (cost : α → α → Nat) (origin : α) (radius : Nat) : List α :=
  candidates.filter fun j => decide (j ≠ origin ∧ cost origin j ≤ radius)

theorem nearbyByMembership {α : Type} [DecidableEq α] (xs : List α)
    (cost : α → α → Nat) (i j : α) (r : Nat) :
    j ∈ nearbyBy xs cost i r ↔ j ∈ xs ∧ j ≠ i ∧ cost i j ≤ r := by
  simp [nearbyBy]

theorem nearbyByUnique {α : Type} [DecidableEq α] (xs : List α)
    (cost : α → α → Nat) (i : α) (r : Nat) (h : xs.Nodup) :
    (nearbyBy xs cost i r).Nodup := h.filter _

#print axioms nearbyByMembership
#print axioms nearbyByUnique
#guard nearbyBy (List.range 4) (fun i j => (i-j)+(j-i)) 0 1 == [1]
#guard nearbyBy [(0,0),(0,1),(1,0),(1,1)] (fun (x,y) (a,b) =>
  (x-a)+(a-x)+(y-b)+(b-y)) (0,0) 1 == [(0,1),(1,0)]

-- PPTX uses a dense, cyclic range of slide numbers.
def forward (n i : Nat) : Option Nat :=
  if i < n then some (if i+1 = n then 0 else i+1) else none

def back (n i : Nat) : Option Nat :=
  if i < n then some (if i = 0 then n-1 else i-1) else none

def distance (n i j : Nat) :=
  let d := (i-j)+(j-i)
  min d (n-d)

def nearby (n i radius : Nat) : List Nat :=
  if i < n then nearbyBy (List.range n) (distance n) i radius else []

theorem inverse (n i : Nat) (h : i < n) :
    (forward n i).bind (back n) = some i ∧
    (back n i).bind (forward n) = some i := by
  constructor
  · by_cases e : i+1 = n
    · simp [forward, back, h, e, show 0 < n by omega]; omega
    · simp [forward, back, h, e, show i+1 < n by omega]
  · by_cases e : i = 0
    · subst i; simp [forward, back, h, show n-1 < n by omega, show n-1+1 = n by omega]
    · simp [forward, back, h, e, show i-1 < n by omega, show i-1+1 = i by omega, show i ≠ n by omega]

theorem empty (i r : Nat) :
    forward 0 i = none ∧ back 0 i = none ∧ nearby 0 i r = [] := by
  simp [forward, back, nearby]

theorem symmetric (n i j : Nat) : distance n i j = distance n j i := by
  simp [distance, Nat.add_comm]

theorem membership (n i j r : Nat) :
    j ∈ nearby n i r ↔ i < n ∧ j < n ∧ j ≠ i ∧ distance n i j ≤ r := by
  unfold nearby
  split <;> simp_all [nearbyByMembership, and_assoc] <;> omega

theorem unique (n i r : Nat) : (nearby n i r).Nodup := by
  unfold nearby
  split
  · exact nearbyByUnique _ _ _ _ List.nodup_range
  · simp

#guard nearby 4 0 1 == [1,3]
#guard nearby 1 0 2 == []
#guard nearby 2 0 2 == [1]
#guard nearby 4 0 2 == [1,2,3]
#guard nearby 4 3 20 == [0,1,2]
#guard nearby 10 9 2 == [0,1,7,8]
#print axioms inverse
#print axioms empty
#print axioms symmetric
#print axioms membership
#print axioms unique
end Miruplex

namespace Miruplex
private theorem bound (xs ys : List Nat) (u : xs.Nodup) (s : xs ⊆ ys) :
    xs.length ≤ ys.length := by
  induction xs generalizing ys with
  | nil => simp
  | cons x xs ih =>
    obtain ⟨hx,hu⟩ := List.nodup_cons.mp u
    have h := s (List.mem_cons_self ..)
    have sub : xs ⊆ ys.erase x := by
      intro j hj
      have ne : j ≠ x := by intro e; subst j; contradiction
      exact (List.mem_erase_of_ne ne).mpr (s (List.mem_cons_of_mem _ hj))
    have t := ih _ hu sub
    rw [List.length_erase_of_mem h] at t
    have : ys.length > 0 := List.length_pos_of_mem h
    simp; omega

theorem count (n i r : Nat) (hi : i < n) :
    (nearby n i r).length ≤ min (2*r) (n-1) := by
  let cw := fun k => if i+k+1 < n then i+k+1 else i+k+1-n
  let cc := fun k => if k < i then i-(k+1) else n+i-(k+1)
  have s : nearby n i r ⊆ (List.range r).map cw ++ (List.range r).map cc := by
    intro j hj
    obtain ⟨_,hj,ne,d⟩ := (membership ..).mp hj
    simp only [distance] at d
    simp only [List.mem_append, List.mem_map, List.mem_range]
    by_cases lt : i < j
    · by_cases small : j-i ≤ r
      · left; exact ⟨j-i-1, by omega, by unfold cw; split <;> omega⟩
      · right; exact ⟨n+i-j-1, by omega, by unfold cc; split <;> omega⟩
    · by_cases small : i-j ≤ r
      · right; exact ⟨i-j-1, by omega, by unfold cc; split <;> omega⟩
      · left; exact ⟨n+j-i-1, by omega, by unfold cw; split <;> omega⟩
  have t : nearby n i r ⊆ (List.range n).erase i := by
    intro j hj
    obtain ⟨_,h,ne,_⟩ := (membership ..).mp hj
    exact (List.mem_erase_of_ne ne).mpr (List.mem_range.mpr h)
  have a := bound _ _ (unique ..) s
  have b := bound _ _ (unique ..) t
  rw [List.length_erase_of_mem (List.mem_range.mpr hi)] at b
  simp at a b
  omega
#print axioms count
end Miruplex
