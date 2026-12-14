import Cache
namespace Miruplex
-- One controlled linear memory; other live capacities are in base.
structure Heap where
  limit : Nat
  base : Nat := 0
  capacity : Nat := 0
  used : Nat := 0
  maxCapacity : Nat := 0
  generation : Nat := 0
  growth : Nat := 0
  deriving BEq, Repr

def Heap.total (h : Heap) := h.base + h.capacity + h.growth

def reserveGrowth (h : Heap) (delta other : Nat) :=
  if h.growth = 0 ∧ h.capacity + delta ≤ h.maxCapacity ∧ h.total + other + delta ≤ h.limit
  then {h with growth := delta} else h

def grow (h : Heap) (success : Bool) :=
  if success && h.growth > 0 then
    {h with capacity := h.capacity + h.growth, growth := 0, generation := h.generation+1}
  else {h with growth := 0}

def releaseInternal (h : Heap) (n : Nat) := {h with used := h.used - n}

theorem internal (h n) : (releaseInternal h n).total = h.total := rfl

theorem growthCharge (h : Heap) (ok : Bool) : (grow h ok).total ≤ h.total := by
  unfold grow
  split <;> simp [Heap.total, Nat.add_assoc]

structure Lease where
  viewer : Nat
  generation : Nat
  serial : Nat
  deriving DecidableEq, Repr
structure Pool where
  next : Nat := 0
  refs : List Lease := []
  revoked : List (Nat × Nat) := []
  deriving BEq, Repr

-- One shared image identity. Each viewer has an independent URL.
def acquire (p : Pool) (v : Nat) : Lease × Pool :=
  let serial := p.next+1
  let g := ((p.refs.find? (·.viewer == v)).map Lease.generation).getD serial
  let l : Lease := ⟨v,g,serial⟩
  (l,{p with next := serial, refs := l :: p.refs})

def giveBack (p : Pool) (l : Lease) : Pool :=
  if p.refs.contains l then
    let rs := p.refs.erase l
    let id := (l.viewer,l.generation)
    let live := rs.any fun x => (x.viewer,x.generation) == id
    {p with refs := rs, revoked := if live then p.revoked else id :: p.revoked}
  else p

theorem staleLease (p : Pool) (l : Lease) (h : p.refs.contains l = false) :
    giveBack p l = p := by simp only [giveBack,h]; simp

structure Metric where
  key : Nat
  font : Nat
  bytes : Nat
  deriving BEq
-- LRU order oldest first. Keys intern the full measurement context.
def measure (l : List Metric) (m : Metric) (font slots cap available : Nat) :=
  let fresh := l.filter (·.font == font)
  if m.font != font || m.bytes > min cap available || slots == 0 then fresh
  else
    let others := fresh.filter (·.key != m.key)
    let options := (List.range (others.length+1)).map fun n => others.drop n ++ [m]
    (options.find? fun xs =>
      xs.length ≤ slots && (xs.map Metric.bytes).sum ≤ min cap available).getD fresh

namespace Cases
def a := acquire {} 0
def b := acquire a.2 0
def one := giveBack b.2 a.1
def zero := giveBack one b.1
def again := acquire zero 0
#guard a.1.generation == b.1.generation && one.refs == [b.1] && one.revoked.isEmpty
#guard giveBack one a.1 == one && zero.revoked == [(0,1)]
#guard again.1.generation != b.1.generation && giveBack again.2 b.1 == again.2
def heap : Heap := {limit := 128, capacity := 64, used := 48, maxCapacity := 128}
#guard (releaseInternal heap 16).used == 32 && (releaseInternal heap 16).total == 64
#guard grow heap true == heap && reserveGrowth heap 64 1 == heap
#guard grow (reserveGrowth heap 64 0) false == heap
#guard (grow (reserveGrowth heap 64 0) true).generation == 1
def metrics : List Metric := [⟨0,0,4⟩,⟨1,1,4⟩,⟨2,1,4⟩]
#guard measure metrics ⟨3,1,4⟩ 1 2 10 8 == [⟨2,1,4⟩,⟨3,1,4⟩]
#guard measure metrics ⟨1,1,4⟩ 1 2 10 8 == [⟨2,1,4⟩,⟨1,1,4⟩]
end Cases
#print axioms internal
#print axioms growthCharge
#print axioms staleLease
end Miruplex
