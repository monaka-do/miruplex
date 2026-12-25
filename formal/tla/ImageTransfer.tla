--------------------------- MODULE ImageTransfer --------------------------
EXTENDS Naturals, TLC
VARIABLES held, closed
vars == <<held, closed>>
Cap == 4
Init == /\ held = 0 /\ closed = 0
Step(n) ==
    /\ closed' = IF closed = 1 \/ n = 0 \/ held + n > Cap THEN 1 ELSE 0
    /\ held' = IF closed' = 1 THEN 0 ELSE held + n
    /\ PrintT(<<"transfer",Cap,held,closed,n,held',closed'>>)
Next == \E n \in 0..(Cap + 1) : Step(n)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step(0))
Safe == /\ held \in 0..Cap
        /\ closed \in 0..1
        /\ (closed = 1 => held = 0)
Drains == <>[](closed = 1 /\ held = 0)
=============================================================================
