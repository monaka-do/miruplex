import Navigation
namespace Miruplex

structure Key where
  doc : Nat
  slide : Nat
  rev : Nat
  deriving DecidableEq, Repr

structure Entry where
  key : Key
  bytes : Nat
  seq : Nat
  deriving DecidableEq, Repr

abbrev Index := List Entry
abbrev History := Nat → Nat → Nat

-- Higher scores keep entries longer within one document.
abbrev Retention := (doc size position candidate : Nat) → Nat

def slideRetention : Retention := fun _ n i j => n - distance n i j

structure Context where
  size : Nat → Nat
  position : Nat → Nat
  active : Nat → Bool
  rank : Nat → Nat
  history : History
  retention : Retention

-- rank is an external, injective tie-breaker between same-activity documents.
def orderKey (c : Context) (e : Entry) : List Nat :=
  let doc := e.key.doc
  let i := e.key.slide
  let n := c.size doc
  [if c.active doc then 1 else 0, c.rank doc,
   c.retention doc n (c.position doc) i, c.history doc i, e.seq]

def earlier (c : Context) (a b : Entry) : Bool :=
  decide (orderKey c a < orderKey c b)

def ordered (c : Context) (a b : Entry) : Bool :=
  decide (orderKey c a ≤ orderKey c b)

def tentative (xs : Index) (k : Key) (bytes : Nat) : Entry :=
  ⟨k,bytes,1 + (xs.map Entry.seq).foldr max 0⟩

theorem newest (xs : Index) (k bytes) (e : Entry) (h : e ∈ xs) :
    e.seq < (tentative xs k bytes).seq := by
  have aux : e.seq ≤ (xs.map Entry.seq).foldr max 0 := by
    induction xs with
    | nil => simp at h
    | cons a l ih =>
      simp only [List.map, List.foldr]
      rcases List.mem_cons.mp h with rfl | hm
      · omega
      · have := ih hm; omega
  simp only [tentative]; omega

structure Limits where
  bytes : Nat
  slots : Nat
  -- Actual availability after removing this prefix, including retained references.
  fits : Index → Entry → Bool

def victims (c : Context) (xs : Index) (a : Entry) :=
  (xs.filter (fun e => earlier c e a)).mergeSort (ordered c)

def remaining (xs vs : Index) (n : Nat) :=
  xs.filter fun e => !(vs.take n).contains e

def within (b : Limits) (xs : Index) : Bool :=
  xs.length ≤ b.slots && (xs.map Entry.bytes).sum ≤ b.bytes

def plan (c : Context) (b : Limits) (xs : Index) (k : Key) (bytes : Nat) (valid : Bool) :
    Option Index :=
  if valid && k.slide < c.size k.doc && bytes ≤ b.bytes && !(xs.any (·.key == k)) then
    let a := tentative xs k bytes
    let vs := victims c xs a
    match (List.range (vs.length+1)).find? (fun n => within b (a :: remaining xs vs n)) with
    | none => none
    | some n => if b.fits (vs.take n) a then some (a :: remaining xs vs n) else none
  else none

def commit (before : Index) (p : Option Index) := p.getD before

theorem rejected (c b xs k bytes valid) (h : plan c b xs k bytes valid = none) :
    commit xs (plan c b xs k bytes valid) = xs := by
  rw [h]; rfl

theorem inactiveFirst (c : Context) (a b : Entry)
    (h : c.active a.key.doc = false) (g : c.active b.key.doc = true) :
    earlier c a b = true := by simp [earlier,orderKey,h,g]; exact List.Lex.rel (by decide)

theorem lowerRetentionFirst (c : Context) (a b : Entry)
    (same : a.key.doc = b.key.doc)
    (lt : c.retention b.key.doc (c.size b.key.doc) (c.position b.key.doc) a.key.slide <
          c.retention b.key.doc (c.size b.key.doc) (c.position b.key.doc) b.key.slide) :
    earlier c a b = true := by
  simp only [earlier, orderKey, decide_eq_true_eq, same]
  exact List.Lex.cons (List.Lex.cons (List.Lex.rel lt))

structure PlanState where
  attempted : List Key := []

def enqueue (p : PlanState) (k : Key) (explicitRequest : Bool) : Bool × PlanState :=
  if explicitRequest then (true,p)
  else if p.attempted.contains k then (false,p)
  else (true,⟨k :: p.attempted⟩)

namespace Cases
def key (i : Nat) : Key := ⟨0,i,0⟩
def ent (i b s : Nat) : Entry := ⟨key i,b,s⟩
def ctx (i : Nat) : Context :=
  ⟨fun _ => 100, fun _ => i, fun _ => true, id,
   fun _ j => if j == 49 then 1 else if j == 51 then 2 else if j == 47 then 3 else 0, slideRetention⟩
def cap : Limits := ⟨20,10,fun _ _ => true⟩
def xs := [ent 49 8 1,ent 51 8 2,ent 47 4 3]
-- Pagination without wraparound changes admission at the end of the document.
def linear : Context :=
  {ctx 0 with retention := fun _ n i j => n - ((i-j)+(j-i))}
#guard (plan (ctx 0) cap [ent 99 20 1] (key 2) 5 true).isNone
#guard plan linear cap [ent 99 20 1] (key 2) 5 true == some [ent 2 5 2]
def ct11 := plan (ctx 50) cap xs (key 52) 10 true
#guard victims (ctx 50) xs (tentative xs (key 52) 10) == [ent 47 4 3]
#guard ct11 == none && commit xs ct11 == xs
-- Eager deletion incorrectly loses slide 47.
#guard xs.filter (·.key.slide != 47) != commit xs ct11
#guard (plan (ctx 50) cap xs (key 49) 1 true).isNone
#guard (plan (ctx 50) cap [ent 49 8 1] (key 51) 25 true).isNone
def five := [ent 46 4 1,ent 47 4 2,ent 48 4 3,ent 52 4 4,ent 53 4 5]
#guard plan (ctx 50) cap five (key 51) 19 true == some [ent 51 19 6]
#guard (plan (ctx 50) cap [ent 80 20 1] (key 51) 5 true).isSome
#guard (plan (ctx 80) cap [ent 80 20 1] (key 51) 5 true).isNone
def afterRecovery := xs.take 2
#guard commit afterRecovery (plan (ctx 50) cap afterRecovery (key 52) 10 true) == afterRecovery
def tried := (enqueue {} (key 49) false).2
#guard !(enqueue tried (key 49) false).1 && (enqueue tried (key 49) true).1
#eval (victims (ctx 50) xs (tentative xs (key 52) 10)).map (·.key.slide)
#eval (commit xs ct11).map (·.key.slide)
end Cases
#print axioms newest
#print axioms rejected
#print axioms inactiveFirst
#print axioms lowerRetentionFirst
end Miruplex
