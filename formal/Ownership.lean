import Contracts
namespace Miruplex

structure Fresh (p : Pool) : Prop where
  unique : p.refs.Nodup
  bounded : ∀ l ∈ p.refs, l.serial ≤ p.next ∧ l.generation ≤ p.next

theorem emptyPool : Fresh {} := by constructor <;> simp

theorem acquired (p : Pool) (v : Nat) (h : Fresh p) :
    Fresh (acquire p v).2 ∧ (acquire p v).1 ∉ p.refs := by
  have new : (acquire p v).1 ∉ p.refs := by
    intro mem
    have b := (h.bounded _ mem).1
    simp [acquire] at b; omega
  refine ⟨⟨List.nodup_cons.mpr ⟨new,h.unique⟩,?_⟩,new⟩
  intro l mem
  rcases List.mem_cons.mp mem with rfl | old
  · simp [acquire]
    cases e : p.refs.find? (·.viewer == v) with
    | none => simp
    | some t =>
      have b := (h.bounded t (List.mem_of_find?_eq_some e)).2
      simp; omega
  · obtain ⟨a,b⟩ := h.bounded l old
    change l.serial ≤ p.next + 1 ∧ l.generation ≤ p.next + 1
    omega

theorem returned (p : Pool) (l : Lease) (h : Fresh p) :
    Fresh (giveBack p l) ∧ l ∉ (giveBack p l).refs := by
  unfold giveBack
  split
  · exact ⟨⟨h.unique.erase l,fun t m => h.bounded t (List.mem_of_mem_erase m)⟩,
            h.unique.not_mem_erase⟩
  next no => exact ⟨h,by simpa using no⟩

theorem doubleReturn (p : Pool) (l : Lease) (h : Fresh p) :
    giveBack (giveBack p l) l = giveBack p l := by
  apply staleLease; simpa using (returned p l h).2

theorem finalRelease (p : Pool) (l : Lease) (m : l ∈ p.refs)
    (last : ∀ t ∈ p.refs.erase l, (t.viewer,t.generation) ≠ (l.viewer,l.generation)) :
    (giveBack p l).revoked = (l.viewer,l.generation) :: p.revoked := by
  have no : (p.refs.erase l).any (fun t => (t.viewer,t.generation) == (l.viewer,l.generation)) = false := by
    rw [Bool.eq_false_iff]
    intro yes
    obtain ⟨t,ht,e⟩ := List.any_eq_true.mp yes
    exact last t ht (eq_of_beq e)
  simp only [giveBack,List.contains_iff_mem.mpr m,if_true,no]
  rfl

theorem cacheDoesNotRelease (cfg : Config) (x : SystemState) (k : Key) :
    (reclaim cfg x k).engine.pool = x.engine.pool ∧
    (reclaim cfg x k).engine.shown = x.engine.shown ∧
    (reclaim cfg x k).engine.pendingFrame = x.engine.pendingFrame ∧
    (reclaim cfg x k).engine.history = x.engine.history := by
  unfold reclaim replaceStore
  dsimp only
  split <;> exact ⟨rfl,rfl,rfl,rfl⟩

theorem noRoom (s : Engine) (d : Demand) (h : s.heap.limit < s.total + d.peak) :
    d ∉ s.queue.filter (runnable s) := by simp [runnable,Nat.not_le.mpr h]

theorem mergeReservation (s : Engine) (j : Running) (d : Demand) (r : s.running = some j)
    (a : j.cancelling = false) (k : j.work.key = d.key) (b : d.peak ≤ j.held)
    (p : d.priority = .display) :
    (mergeDemand s d).running = some {j with work := d} ∧
    (mergeDemand s d).reserved = j.held := by
  have low : d.priority.toCtorIdx ≤ j.work.priority.toCtorIdx := by rw [p]; exact Nat.zero_le _
  simp [mergeDemand,r,a,k,b,low,Engine.reserved]

theorem retainDisplay (s : Engine) (id : Nat) (ok : Bool) (f : Frame)
    (h : s.pendingFrame = some f) (bad : s.latest f.work = false ∨ s.alive = false) :
    (publish s id ok).history = s.history ∧ (publish s id ok).shown = s.shown := by
  rcases bad with b | b <;> simp [publish,h,b,dropPending] <;> split <;> exact ⟨rfl,rfl⟩

theorem noDuplicate (s : Engine) (e t : Nat) (ok p : Bool)
    (j : Running) (r : s.running = some j) (w : j.worker = e) (k : j.ticket = t) :
    (terminal s e t ok p).running = none := by
  unfold terminal
  simp only [r,w,k,bne_self_eq_false,Bool.or_self,Bool.false_eq_true,if_false]
  repeat' first | rfl | split

#print axioms emptyPool
#print axioms acquired
#print axioms returned
#print axioms doubleReturn
#print axioms finalRelease
#print axioms cacheDoesNotRelease
#print axioms noRoom
#print axioms mergeReservation
#print axioms retainDisplay
#print axioms noDuplicate
end Miruplex
