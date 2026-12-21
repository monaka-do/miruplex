------------------------------ MODULE Harness ------------------------------
EXTENDS Naturals

CONSTANTS MaxAttempts, LimitAttempts, RequireOverride, LegacyInterruptions
Tasks == {1, 2}
Pairs == {1, 2}

VARIABLES jobs, owners, archive, unauthorized
vars == <<jobs, owners, archive, unauthorized>>

Fresh(n) == [stage |-> "develop", tries |-> n, failures |-> 0,
             changes |-> 0, current |-> FALSE]
Init ==
    /\ jobs = [t \in Tasks |-> [Fresh(0) EXCEPT !.stage = "unassigned"]]
    /\ owners = {}
    /\ archive = {}
    /\ unauthorized = FALSE

Active(j) == j.stage \in {"develop", "revise", "review"}
NeedsAttention(j) ==
    /\ Active(j)
    /\ ((j.stage = "revise" /\ j.changes >= 2) \/ j.failures >= 3)
\* Without the limit the last bucket represents all larger totals too.
Exhausted(j) == LimitAttempts /\ j.tries >= MaxAttempts
Inc(n, cap) == IF n < cap THEN n + 1 ELSE cap
Update(t, j) == jobs' = [jobs EXCEPT ![t] = j]
Release(t) == owners' = owners \ ({t} \X Pairs)

Assign(t, p) ==
    /\ (jobs[t].stage = "unassigned" \/ (jobs[t].stage = "cancelled" /\ t \in archive))
    /\ ~Exhausted(jobs[t])
    /\ \A u \in Tasks : <<u,p>> \notin owners
    /\ Update(t, Fresh(jobs[t].tries))
    /\ owners' = owners \cup {<<t,p>>}
    /\ UNCHANGED <<archive, unauthorized>>

Cancel(t) ==
    /\ Active(jobs[t])
    /\ Update(t, [Fresh(Inc(jobs[t].tries, MaxAttempts)) EXCEPT !.stage = "cancelled"])
    /\ archive' = archive \cup {t}
    /\ UNCHANGED unauthorized
    /\ Release(t)

\* A valid last submission can still be approved at the limit.
Block(t) ==
    /\ Exhausted(jobs[t])
    /\ jobs[t].stage \in {"develop", "revise", "review", "cancelled"}
    /\ ~jobs[t].current
    /\ Update(t, [jobs[t] EXCEPT !.stage = "blocked"])
    /\ Release(t)
    /\ UNCHANGED <<archive, unauthorized>>

\* In review this is recheck, otherwise submit. An interruption consumes
\* a try and invalidates prior success without changing the failure streak.
Check(t, result, override) ==
    LET j == jobs[t]
        ok == result = "success"
    IN /\ Active(j) /\ ~Exhausted(j)
       /\ (override => NeedsAttention(j))
       /\ (RequireOverride /\ NeedsAttention(j) => override)
       /\ unauthorized' = (NeedsAttention(j) /\ ~override)
       /\ Update(t, [j EXCEPT !.tries = Inc(@, MaxAttempts),
                            !.stage = IF ok THEN "review" ELSE @,
                            !.failures = IF ok THEN 0
                                         ELSE IF result = "inputs_changed" /\ ~LegacyInterruptions
                                              THEN @ ELSE Inc(@, 3),
                            !.current = ok])
       /\ UNCHANGED <<owners, archive>>

Edit(t) ==
    /\ jobs[t].stage = "review" /\ jobs[t].current
    /\ Update(t, [jobs[t] EXCEPT !.current = FALSE])
    /\ UNCHANGED <<owners, archive, unauthorized>>

Approve(t) ==
    /\ jobs[t].stage = "review" /\ jobs[t].current
    /\ Update(t, [jobs[t] EXCEPT !.stage = "done"])
    /\ Release(t)
    /\ UNCHANGED <<archive, unauthorized>>

Changes(t) ==
    /\ jobs[t].stage = "review"
    /\ Update(t, [jobs[t] EXCEPT !.stage = "revise", !.current = FALSE,
                                 !.changes = Inc(@, 2), !.failures = 0])
    /\ UNCHANGED <<owners, archive, unauthorized>>

Dispatch(t) == \E p \in Pairs : Assign(t, p)
Verify(t) == \E r \in {"success", "failed", "inputs_changed"}, o \in BOOLEAN : Check(t, r, o)
\* Escalations can be cancelled instead of assuming an override.
Process(t) == Verify(t) \/ Block(t) \/ (NeedsAttention(jobs[t]) /\ Cancel(t))
Review(t) == Approve(t) \/ Changes(t)
Terminal(t) == jobs[t].stage \in {"done", "blocked"}
Next ==
    \/ \E t \in Tasks : Dispatch(t) \/ Cancel(t) \/ Verify(t) \/ Block(t) \/ Edit(t) \/ Review(t)
    \/ (\A t \in Tasks : Terminal(t)) /\ UNCHANGED vars

Spec == Init /\ [][Next]_vars
             /\ \A t \in Tasks : WF_vars(Dispatch(t)) /\ WF_vars(Process(t)) /\ WF_vars(Review(t))

PairExclusive == \A p \in Pairs : \A t,u \in Tasks :
    <<t,p>> \in owners /\ <<u,p>> \in owners => t = u
TaskExclusive == \A t \in Tasks : \A p,q \in Pairs :
    <<t,p>> \in owners /\ <<t,q>> \in owners => p = q
Ownership == \A t \in Tasks : Active(jobs[t]) <=> (\E p \in Pairs : <<t,p>> \in owners)
ApprovedCurrent == \A t \in Tasks : jobs[t].stage = "done" => jobs[t].current
AttentionSafe == ~unauthorized
Finishes == \A t \in Tasks : <>Terminal(t)
=============================================================================
